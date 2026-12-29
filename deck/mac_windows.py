"""Window control on macOS through the Accessibility API.

Everything here needs the Accessibility permission. Coordinates are global
points with the origin at the top left of the primary display.
"""

import time

import objc
from AppKit import NSRunningApplication, NSScreen
from ApplicationServices import (
    AXIsProcessTrustedWithOptions, AXUIElementCopyAttributeValue, AXUIElementCreateApplication,
    AXUIElementIsAttributeSettable, AXUIElementPerformAction, AXUIElementSetAttributeValue,
    AXUIElementSetMessagingTimeout, AXValueCreate, AXValueGetValue,
    kAXTrustedCheckOptionPrompt, kAXValueCGPointType, kAXValueCGSizeType,
)
from Foundation import NSBundle, NSDate, NSRunLoop
from Quartz import (
    CGDisplayBounds, CGGetActiveDisplayList, CGMainDisplayID, CGPoint, CGSize,
    CGWindowListCopyWindowInfo, kCGNullWindowID, kCGWindowListExcludeDesktopElements,
    kCGWindowListOptionOnScreenOnly,
)

from .tiling import Rect

# The public API has no link from an accessibility element to its window
# number. This call has been stable for years and window managers rely on it.
_private = {}
objc.loadBundleFunctions(
    NSBundle.bundleWithPath_(
        "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework"),
    _private, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")])
TIMEOUT = 0.25  # an unresponsive app must not hold up the other windows


def trusted(prompt=False):
    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: prompt}))


def get(element, name):
    error, value = AXUIElementCopyAttributeValue(element, name, None)
    return None if error else value


def put(element, name, value):
    return AXUIElementSetAttributeValue(element, name, value) == 0


def application(pid):
    element = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(element, TIMEOUT)
    return element


def number(element):
    error, wid = _private["_AXUIElementGetWindow"](element, None)
    return None if error else wid


def frame(element):
    position, size = get(element, "AXPosition"), get(element, "AXSize")
    if position is None or size is None:
        return None
    ok, point = AXValueGetValue(position, kAXValueCGPointType, None)
    fits, extent = AXValueGetValue(size, kAXValueCGSizeType, None)
    if not ok or not fits:
        return None
    return Rect(*(round(n) for n in (point.x, point.y, extent.width, extent.height)))


def move(element, pid, target):
    """Resize on both sides of the move, since macOS clamps to each display."""
    app = application(pid)
    # Assistive animations make some apps report stale sizes while moving.
    animated = bool(get(app, "AXEnhancedUserInterface"))
    if animated:
        put(app, "AXEnhancedUserInterface", False)
    try:
        size = AXValueCreate(kAXValueCGSizeType, CGSize(target.w, target.h))
        put(element, "AXSize", size)
        moved = put(element, "AXPosition",
                    AXValueCreate(kAXValueCGPointType, CGPoint(target.x, target.y)))
        return put(element, "AXSize", size) and moved
    finally:
        if animated:
            put(app, "AXEnhancedUserInterface", True)


def eligible(element):
    return (get(element, "AXSubrole") == "AXStandardWindow"
            and not get(element, "AXMinimized") and not get(element, "AXFullScreen")
            and all(AXUIElementIsAttributeSettable(element, name, None) == (0, True)
                    for name in ("AXPosition", "AXSize")))


def regular(pid):
    """Leave menu bar apps and overlays alone, including Hardware Bar itself."""
    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return app is not None and app.activationPolicy() == 0


def on_screen():
    """Identities of normal windows in the current Space, front to back."""
    listing = CGWindowListCopyWindowInfo(
        kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID)
    apps = {}
    for info in listing or ():
        pid = int(info["kCGWindowOwnerPID"])
        if info["kCGWindowLayer"] == 0 and apps.setdefault(pid, regular(pid)):
            yield int(info["kCGWindowNumber"]), pid


def elements(pids):
    found = {}
    for pid in pids:
        for element in get(application(pid), "AXWindows") or ():
            wid = number(element)
            if wid is not None:
                found[wid, pid] = element
    return found


def focused():
    """The active window as (identity, element), or None."""
    for _, pid in on_screen():
        element = get(application(pid), "AXFocusedWindow")
        wid = None if element is None else number(element)
        return None if wid is None else ((wid, pid), element)
    return None


def holds(bounds, rect):
    return (bounds.x <= rect.x + rect.w / 2 < bounds.x + bounds.w
            and bounds.y <= rect.y + rect.h / 2 < bounds.y + bounds.h)


def displays():
    _, ids, count = CGGetActiveDisplayList(16, None, None)
    found = {}
    for display in ids[:count]:
        box = CGDisplayBounds(display)
        found[display] = Rect(*(round(n) for n in (
            box.origin.x, box.origin.y, box.size.width, box.size.height)))
    return found


def display_of(rect):
    if rect:
        for display, bounds in displays().items():
            if holds(bounds, rect):
                return display
    return CGMainDisplayID()


def work_area(display):
    """The display without its menu bar and Dock."""
    # AppKit only refreshes screens and Dock changes from a run loop.
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0))
    screens = NSScreen.screens()
    for screen in screens:
        if screen.deviceDescription()["NSScreenNumber"] == display:
            area, primary = screen.visibleFrame(), screens[0].frame()
            return Rect(round(area.origin.x),
                        round(primary.size.height - area.origin.y - area.size.height),
                        round(area.size.width), round(area.size.height))
    raise OSError("The display was disconnected")


class Snapper:
    """Half-screen, full-size and restore commands for the active window."""

    def __init__(self):
        self.saved = {}

    def run(self, action):
        window = focused()
        if window is None or not eligible(window[1]):
            return False
        key, element = window
        if action == "restore":
            original = self.saved.pop(key, None)
            return move(element, key[1], original) if original else put(element, "AXMinimized", True)
        current = frame(element)
        if current is None:
            return False
        area = work_area(display_of(current))
        half = area.w // 2
        target = {"maximize": area, "snap-left": area._replace(w=half),
                  "snap-right": area._replace(x=area.x + half, w=area.w - half)}[action]
        self.saved.setdefault(key, current)
        return move(element, key[1], target)


class Desktop:
    """The same interface as window_api.Desktop, for one tiling session."""

    def __init__(self):
        self.known = {}
        window = focused()
        self.display = display_of(frame(window[1]) if window else None)

    def rect(self, key):
        element = self.known.get(key)
        return None if element is None else frame(element)

    def belongs(self, key):
        rect, bounds = self.rect(key), displays().get(self.display)
        return bool(rect and bounds and holds(bounds, rect))

    def scan(self):
        area = work_area(self.display)
        order = list(on_screen())
        found = elements(dict.fromkeys(pid for _, pid in order))
        self.known.update(found)
        windows = [key for key in order if key in found and eligible(found[key]) and self.belongs(key)]
        return area, windows, order[0] if order else None

    def capture(self, key):
        return self.rect(key) if self.belongs(key) else None

    def place(self, key, target):
        if not self.belongs(key) or not eligible(self.known[key]):
            return None
        current = self.rect(key)
        if current == target:
            return current
        return self.rect(key) if move(self.known[key], key[1], target) else None

    def restore(self, key, original):
        if not self.belongs(key):
            return False
        # Never bring back a window that the user minimized or made full screen.
        if get(self.known[key], "AXMinimized") or get(self.known[key], "AXFullScreen"):
            return True
        return self.rect(key) == original or move(self.known[key], key[1], original)

    def activate(self, key):
        if not self.belongs(key) or not eligible(self.known[key]):
            return False
        element = self.known[key]
        put(element, "AXMain", True)
        AXUIElementPerformAction(element, "AXRaise")
        # A background process cannot activate another app through AppKit.
        put(application(key[1]), "AXFrontmost", True)
        for _ in range(20):
            if next(on_screen(), None) == key:
                return True
            time.sleep(.01)
        return False
