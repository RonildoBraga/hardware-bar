"""Exercise tiling without moving the test runner's actual desktop windows."""

import json
import time
import unittest

from deck.tiling import LAYOUTS, Plan, Rect, Session, neighbor
from deck.tile_worker import run

ULTRAWIDE = Rect(0, 0, 5120, 1392)


class Desktop:
    def __init__(self):
        self.area = ULTRAWIDE
        self.original = {i: Rect(i * 80, 50, 1000, 700) for i in range(4)}
        self.windows = self.original.copy()
        self.foreground = 2
        self.hidden = set()
        self.moved = []
        self.minimum = {}

    def scan(self):
        return self.area, [k for k in self.windows if k not in self.hidden], self.foreground

    def belongs(self, k):
        return k in self.windows

    def capture(self, k):
        return self.windows[k]

    def place(self, k, rect):
        self.moved.append(k)
        self.windows[k] = rect._replace(w=max(rect.w, self.minimum.get(k, 0)))
        return self.windows[k]

    def activate(self, k):
        self.foreground = k
        return True

    def restore(self, k, original):
        self.windows[k] = original
        return True


class LayoutTests(unittest.TestCase):
    def test_all_layouts_inside_work_area_and_separated_even_at_negative_origins(self):
        for area in (ULTRAWIDE, Rect(-1920, -100, 1920, 1040), Rect(35, 40, 1080, 1880)):
            for n in range(1, 13):
                for layout in LAYOUTS:
                    p = Plan(list(range(n)), layout)
                    p.resize(0, "width", 8)
                    p.resize(0, "height", -5)
                    result = p.arrange(area, {})
                    self.assertEqual(len(result), n)
                    for i, a in result.items():
                        self.assertGreater(min(a.w, a.h), 0)
                        self.assertGreaterEqual(a.x, area.x+p.gap)
                        self.assertGreaterEqual(a.y, area.y+p.gap)
                        self.assertLessEqual(a.x+a.w, area.x+area.w-p.gap)
                        self.assertLessEqual(a.y+a.h, area.y+area.h-p.gap)
                        for j, b in result.items():
                            if i == j:
                                continue
                            self.assertTrue(a.x+a.w+p.gap <= b.x or b.x+b.w+p.gap <= a.x or
                                            a.y+a.h+p.gap <= b.y or b.y+b.h+p.gap <= a.y)

    def test_center_and_directional_focus(self):
        r = Plan([1, 2, 3, 4]).arrange(ULTRAWIDE, {})
        self.assertEqual(r[1], Rect(1290, 10, 2540, 1372))
        self.assertEqual(neighbor(r, 1, "right"), 3)
        self.assertEqual(neighbor(r, 2, "down"), 4)
        self.assertIsNone(neighbor(r, 4, "left"))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.d = Desktop()
        self.s = Session(self.d)
        self.s.refresh()

    def test_focus_poll_never_reorders_or_moves_existing_apps(self):
        self.assertEqual(self.s.plan.order, [2, 0, 1, 3])
        self.d.foreground = 1
        self.d.moved.clear()
        self.s.refresh()
        self.assertEqual(self.s.focus, 1)
        self.assertEqual(self.d.moved, [])
        self.s.action("promote")
        self.assertEqual(self.s.plan.order[0], 1)
        self.s.action("undo")
        self.assertEqual(self.s.plan.order[0], 2)
        self.s.action("left")
        self.assertEqual(self.d.foreground, 2)
        self.s.action("swap-right")
        self.assertEqual(self.s.plan.order[0], 1)
        self.assertEqual(self.s.focus, 2)

    def test_resize_and_rebalance(self):
        self.s.action("grid")
        start = self.s.rects[2]
        for axis in ("width", "height", "gap"):
            self.s.action(axis, 3)
        self.assertGreater(self.s.rects[2].h, start.h)
        self.assertGreater(self.s.rects[2].w, start.w)
        self.assertEqual(self.s.plan.gap, 16)
        self.s.action("balance")
        self.assertEqual(self.s.rects[2], start)
        self.s.action("solo")
        self.assertEqual(self.s.rects[2], ULTRAWIDE)
        self.s.action("solo")
        self.assertEqual(self.s.rects[2], start)

    def test_closed_new_minimized_and_floating_windows(self):
        self.s.action("float")
        self.assertEqual(self.d.windows[2], self.d.original[2])
        self.s.refresh()
        self.assertNotIn(2, self.s.rects)
        self.s.action("float")
        self.assertIn(2, self.s.rects)
        del self.d.windows[1]
        self.d.hidden.add(0)
        self.d.windows[9] = extra = Rect(100, 200, 600, 400)
        self.s.refresh()
        self.assertEqual(set(self.s.rects), {2,3,9})
        self.s.action("undo")
        self.assertEqual(set(self.s.rects), {2,3,9})
        self.s.restore()
        self.assertNotIn(1, self.d.windows)
        self.assertEqual(self.d.windows[9], extra)
        for k in (0,2,3):
            self.assertEqual(self.d.windows[k], self.d.original[k])

    def test_minimums_redistribute_and_unfit_layout_signals_limit(self):
        self.d.minimum[0] = 1550
        self.s.action("columns")
        self.assertGreaterEqual(self.s.rects[0].w, 1550)
        self.assertFalse(self.s.limited)
        self.d.minimum[1] = 4100
        self.s.fit()
        self.assertTrue(self.s.limited)

    def test_keep_restore_eof_and_failure(self):
        def commands(*args):
            return [json.dumps(dict(action=name, at=time.time()*1000)) for name in args]

        for ending in ["restore","keep",None]:
            d, states = Desktop(), []
            run(d, commands("start", "stack", *([ending] if ending else [])), states.append)
            self.assertEqual([s["layout"] for s in states], ["center", "stack"])
            self.assertEqual(d.windows == d.original, ending != "keep")
        d = Desktop()
        with self.assertRaises(ValueError):
            run(d, commands("start")+["invalid"], lambda x: None)
        self.assertEqual(d.windows, d.original)

    def test_no_start_or_stale_start_cannot_move_anything(self):
        d = Desktop()
        for name in ("poll", "stack", "start"):
            run(d, [json.dumps(dict(action=name, at=0))], lambda x: None)
        self.assertEqual(d.moved, [])
        d.windows.clear()
        states = []
        run(d, [json.dumps(dict(action="start", at=time.time()*1000))], states.append)
        self.assertEqual(states, [{"error":"NO APPS"}])
