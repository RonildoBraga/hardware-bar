"""A reversible tiling session, scoped to one monitor and one CT connection."""

from copy import deepcopy
from dataclasses import dataclass, field
from math import ceil, sqrt
from typing import NamedTuple

LAYOUTS = ("center", "stack", "grid", "columns")
DIRECTIONS = ("left", "right", "up", "down")


class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int


def split(start, length, weights, minimums, gap):
    """Round shared edges once, giving small apps their minimum size first."""
    available = length - gap * (len(weights) - 1)
    sizes = [0] * len(weights)
    pending = list(range(len(weights)))
    # When a layout is physically impossible let Windows enforce app minima.
    # The CT warns about the constraint so the user can pick a different layout.
    if sum(minimums) > available:
        minimums = [1] * len(weights)
    while pending:
        scale = available / sum(weights[i] for i in pending)
        small = [i for i in pending if weights[i] * scale < minimums[i]]
        if not small:
            for i in pending:
                sizes[i] = int(scale * weights[i])
            sizes[pending[-1]] += available - sum(sizes[i] for i in pending)
            break
        for i in small:
            sizes[i] = minimums[i]
            available -= sizes[i]
            pending.remove(i)
    for size in sizes:
        yield start, size
        start += size + gap


def columns(order, layout):
    n = len(order)
    if n < 2 or layout == "columns":
        return [[k] for k in order], [1] * n
    if layout == "center" and n >= 3:
        return [order[1::2], order[:1], order[2::2]], [1, 2, 1]
    if layout == "grid":
        count = ceil(sqrt(n))
        return [order[i::count] for i in range(count)], [1] * count
    return [order[:1], order[1:]], [3, 2]


@dataclass
class Plan:
    order: list = field(default_factory=list)
    layout: str = "center"
    gap: int = 10
    widths: dict = field(default_factory=dict)
    heights: dict = field(default_factory=dict)
    floating: set = field(default_factory=set)
    solo: object = None

    def arrange(self, area, minima):
        if not self.order:
            return {}
        groups, factors = columns(self.order, self.layout)
        rows = max(map(len, groups))
        gap = min(self.gap, area.w // (2 * (len(groups) + 1)), area.h // (2 * (rows + 1)))
        widths = [base * self.widths.get(i, 1) for i, base in enumerate(factors)]
        min_widths = [max(minima.get(k, (300, 170))[0] for k in group) for group in groups]
        bands = split(area.x + gap, area.w - 2 * gap, widths, min_widths, gap)
        result = {}
        for i, (group, (left, width)) in enumerate(zip(groups, bands)):
            heights = [self.heights.get((i, j), 1) for j in range(len(group))]
            min_heights = [minima.get(k, (300, 170))[1] for k in group]
            slots = split(area.y + gap, area.h - 2 * gap, heights, min_heights, gap)
            for k, (top, height) in zip(group, slots):
                result[k] = Rect(left, top, width, height)
        if self.solo in result:
            result[self.solo] = area
        return result

    def resize(self, key, axis, ticks):
        groups, _ = columns(self.order, self.layout)
        i = next(i for i, group in enumerate(groups) if key in group)
        if axis == "width":
            weights, slot = self.widths, i
            if len(groups) == 1:
                return
        else:
            weights, slot = self.heights, (i, groups[i].index(key))
            if len(groups[i]) == 1:
                return
        weights[slot] = max(.25, min(4, weights.get(slot, 1) * 1.12 ** ticks))


def neighbor(rects, current, direction):
    """Prefer a tile along the shared edge before considering diagonal ones."""
    ref = rects[current]
    vertical = direction in ("up", "down")
    sign = 1 if direction in ("down", "right") else -1

    def axes(r):
        return (r.y, r.h, r.x, r.w) if vertical else r

    x, w, y, h = axes(ref)
    choices = []
    for key, rect in rects.items():
        left, width, top, height = axes(rect)
        distance = sign * ((left + width / 2) - (x + w / 2))
        if distance <= 0 or (left < x + w and left + width > x):
            continue
        crosses = top < y + h and top + height > y
        choices.append(((not crosses, distance, abs(top + height / 2 - y - h / 2)), key))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


class Session:
    def __init__(self, desktop):
        self.desktop = desktop
        self.plan = Plan()
        self.saved = {}
        self.history = []
        self.rects = {}
        self.minima = {}
        self.area = self.focus = None
        self.limited = False

    def refresh(self):
        """Only reflow on membership or work-area changes, never on focus alone."""
        area, visible, foreground = self.desktop.scan()
        plan = self.plan
        for key in list(self.saved):
            if key not in visible and not self.desktop.belongs(key):
                del self.saved[key]
                self.minima.pop(key, None)
        for key in visible:
            if key not in self.saved:
                placement = self.desktop.capture(key)
                if placement is not None:
                    self.saved[key] = placement
        live = [k for k in visible if k in self.saved]
        plan.floating.intersection_update(self.saved)
        active = [k for k in live if k not in plan.floating]
        retained = [k for k in plan.order if k in active]
        order = retained + [k for k in active if k not in retained]
        if foreground in live:
            self.focus = foreground
        elif self.focus not in live:
            self.focus = order[0] if order else None
        if order != plan.order or self.area != area:
            if not plan.order and self.focus in order:
                order.remove(self.focus)
                order.insert(0, self.focus)
            self.area = area
            plan.order = order
            plan.solo = None
            plan.widths.clear()
            plan.heights.clear()
            self.history.clear()
            self.fit()
        elif plan.solo and self.focus != plan.solo:
            plan.solo = None
            self.fit()

    def fit(self):
        # An app can impose a larger minimum size than its requested slot.
        # Learn that limit from the actual bounds and redistribute once.
        for attempt in range(2):
            self.rects = self.plan.arrange(self.area, self.minima)
            self.limited = False
            changed = False
            for k, target in self.rects.items():
                actual = self.desktop.place(k, target)
                if actual is None:
                    self.limited = True
                    continue
                if actual.w > target.w + 2 or actual.h > target.h + 2:
                    w, h = self.minima.get(k, (300, 170))
                    if actual.w > target.w + 2:
                        w = actual.w
                    if actual.h > target.h + 2:
                        h = actual.h
                    changed |= self.minima.get(k) != (w, h)
                    self.minima[k] = w, h
                    self.limited = True
            if not changed:
                break

    def restore(self):
        failed = []
        # A maximized window can activate on restore. Restore the original
        # foreground app last, and never unminimize a window the user hid.
        for k, placement in reversed(list(self.saved.items())):
            if self.desktop.belongs(k) and not self.desktop.restore(k, placement):
                failed.append(k)
        return failed

    def action(self, name, ticks=1):
        p = self.plan
        order = p.order
        key = self.focus
        if name == "undo":
            if self.history:
                self.plan = self.history.pop()
                self.fit()
            return
        if name == "focus" and order:
            pos = order.index(key) if key in order else 0
            self.select(order[(pos + ticks) % len(order)])
            return
        if name in DIRECTIONS:
            if key in order:
                self.select(neighbor(self.rects, key, name))
            return
        before = deepcopy(p)
        if name in LAYOUTS or name == "cycle":
            p.layout = LAYOUTS[(LAYOUTS.index(p.layout) + 1) % len(LAYOUTS)] if name == "cycle" else name
            p.widths.clear()
            p.heights.clear()
        elif name == "gap":
            p.gap = max(0, min(40, p.gap + ticks * 2))
        elif name in ("balance", "reset-width", "reset-height", "reset-gap"):
            if name in ("balance", "reset-width"):
                p.widths.clear()
            if name in ("balance", "reset-height"):
                p.heights.clear()
            if name in ("balance", "reset-gap"):
                p.gap = 10
        elif name == "float" and key in p.floating:
            p.floating.remove(key)
            order.append(key)
        elif name == "refit":
            self.fit()
            return
        elif key not in order:
            return
        elif name == "float":
            p.floating.add(key)
            order.remove(key)
            self.desktop.restore(key, self.saved[key])
        elif name == "solo":
            p.solo = None if p.solo == key else key
        elif name == "promote":
            i = order.index(key)
            order[0], order[i] = key, order[0]
        elif name.startswith("swap-") and name[5:] in DIRECTIONS:
            target = neighbor(self.rects, key, name[5:])
            if not target:
                return
            i, j = order.index(key), order.index(target)
            order[i], order[j] = order[j], order[i]
        elif name in ("width", "height"):
            p.resize(key, name, ticks)
        else:
            return
        if name != "solo":
            p.solo = None
        if before != p:
            self.history = self.history[-19:] + [before]
            self.fit()

    def select(self, key):
        if key is not None and self.desktop.activate(key):
            self.focus = key
            if self.plan.solo is not None:
                self.plan.solo = None
                self.fit()

    def status(self):
        p, key = self.plan, self.focus
        rect = self.rects.get(key)
        return dict(layout=p.layout, count=len(p.order), gap=p.gap, solo=bool(p.solo),
                    position=p.order.index(key) + 1 if key in p.order else 0,
                    floating=key in p.floating, limited=self.limited,
                    width=rect.w if rect else None, height=rect.h if rect else None)
