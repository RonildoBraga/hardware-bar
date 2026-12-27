"""Build the illustrated Windows CT guide with the bridge's real renderer."""

from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from reportlab.lib.utils import ImageReader
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor

source = Path(__file__).resolve().parent
root = source.parents[1]


def render_screens():
    tmp = root / "tmp/pdfs"
    tmp.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=tmp) as folder:
        subprocess.run(["node", source / "print-layout.mjs", folder], cwd=root, check=True)
        return {path.stem: ImageReader(BytesIO(path.read_bytes())) for path in Path(folder).glob("*.png")}


images = render_screens()
images["device"] = ImageReader(str(source / "device.png"))
catalog = json.loads((root / "deck/catalog.json").read_text(encoding="utf-8"))["actions"]
out = root / "output/pdf/Loupedeck CT - Quick Guide.pdf"
out.parent.mkdir(parents=True, exist_ok=True)
W, H = landscape(A4)
for f, name in [("R", "segoeui"), ("S", "seguisb"), ("B", "segoeuib"), ("X", "seguisym")]:
    fm.registerFont(TTFont(f, str(Path(os.environ["WINDIR"]) / "Fonts" / (name + ".ttf"))))
navy = "#101F33"
ink = "#152C44"
teal = "#00766D"
blue = "#175F9F"
gray = "#425B70"
line = "#CEDCE5"
white = "#FFFFFF"
mint = "#6EF2CA"
pale = "#E9F6F4"
muted = "#51697E"
frost = "#EFF5F9"
c = Canvas(str(out), pagesize=(W, H), pageCompression=1, invariant=1)
c.setTitle("Loupedeck CT | Pages and shortcuts")
c.setAuthor("Hardware Bar")
c.setSubject(
    "Loupedeck CT quick guide for Windows. System, Charts, Cooling, Gaming, Desktop, shortcuts and tiling."
)
c.setViewerPreference("DisplayDocTitle", "true")
M = 34
R = W - M
buttons = [None, None, 1, 1, 2, 3, 4, 8]
titles = [
    "Loupedeck CT at a glance",
    "Dials, wheel and keys",
    "System",
    "Chart launcher",
    "Cooling",
    "Gaming",
    "Desktop",
    "Tiling mode",
]
targets = ["overview", "controls", "system", "charts", "cooling", "gaming", "desktop", "tiling"]
labels = [
    "Overview",
    "Controls",
    "1   System",
    "Charts",
    "2   Cooling",
    "3   Gaming",
    "4   Desktop",
    "8   Tiling",
]


def col(x):
    return HexColor(x)


def rect(x, y, w, h, color, r=0):
    c.setFillColor(col(color))
    if r:
        c.roundRect(x, H - y - h, w, h, r, stroke=0, fill=1)
    else:
        c.rect(x, H - y - h, w, h, fill=1, stroke=0)


def dot(x, y, r, color):
    c.setFillColor(col(color))
    c.circle(x, H - y, r, stroke=0, fill=1)


def rule(x, y, x1, y1, color=line, w=0.65):
    c.setStrokeColor(col(color))
    c.setLineWidth(w)
    c.line(x, H - y, x1, H - y1)


def tx(x, y, s, sz=11, font="R", color=ink, al="l", limit=None):
    width = fm.stringWidth(s, font, sz)
    if limit and width > limit + 0.1:
        print("Wide", round(width, 1), "vs", limit, s)
    c.setFont(font, sz)
    c.setFillColor(col(color))
    if al == "r":
        x -= width
    elif al == "c":
        x -= width / 2
    c.drawString(x, H - y, s)


def lines(x, y, ls, sz=11, step=15, color=gray, limit=360):
    for i, s in enumerate(ls):
        tx(x, y + i * step, s, sz, "R", color, limit=limit)


def cap(x, y, s):
    tx(x, y, s, 10, "B", teal)


def link(i, x, y, w, h):
    c.linkRect("", targets[i], (x, H - y - h, x + w, H - y), relative=0, thickness=0)


def img(name, x, y, w, ratio=0.75):
    c.drawImage(images[name], x, H - y - w * ratio, w, w * ratio, mask="auto")


def screen(name, x, y, w):
    rect(x - 4, y - 4, w + 8, w * 0.75 + 8, "#080D16", 7)
    img(name, x, y, w)


def chev(x, y, color=blue):
    rule(x - 3, y - 4, x + 1, y, color, 1.5)
    rule(x + 1, y, x - 3, y + 4, color, 1.5)


def number(x, y, n, r=11, color=blue, fg=white):
    dot(x, y, r, color)
    tx(x, y + r * 0.38, str(n), r * 1.11, "B", fg, "c")


def header(i, sub):
    global idx
    idx = i
    c.bookmarkPage(targets[i], fit="Fit")
    c.addOutlineEntry(labels[i].replace("   ", "  "), targets[i], level=0)
    rect(0, 0, W, 45, navy)
    for r in range(3):
        for j in range(4):
            rect(M + j * 6.8, 14 + r * 6.6, 5, 4.9, mint if j < 2 and r == 0 else "#91C9E9", 1)
    tx(M + 36, 28, "Loupedeck CT", 15, "B", white)
    link(0, 25, 5, 157, 34)
    edges = [184, 259, 334, 414, 480, 566, 649, 738, R + 5]
    for j, s in enumerate(labels):
        l, h = edges[j : j + 2]
        if j == i:
            rect(l + 5, 42, h - l - 10, 3, mint)
        tx((l + h) / 2, 27, s, 11, "B" if i == j else "S", mint if j == i else "#D9E7F1", "c")
        link(j, l, 4, h - l, 40)
    x = M
    if i > 1:
        number(M + 16, 77, buttons[i], 16, blue)
        x += 44
    tx(x, 87, titles[i], 29, "B")
    tx(M, 111, sub, 12.5, "R", gray, limit=R - M)


def foot(hint):
    rule(M, 552, R, 552)
    tx(M, 573, hint, 10, "S", muted, limit=565)
    tx(R - 85, 573, "Overview", 10.4, "B", teal, "r")
    link(0, R - 150, 554, 76, 30)
    rule(R - 69, 562, R - 69, 576, line)
    tx(R, 573, f"{idx + 1:02}  /  {len(buttons):02}", 10.5, "S", gray, "r")
    c.showPage()


def key(action):
    names = {"PGUP": "Page Up", "PGDN": "Page Down", "ESC": "Esc", "PLUS": "+", "MINUS": "-"}
    return " + ".join(names.get(k, k.title()) for k in catalog[action]["keys"].split("+"))


def little(x, y, heading, body, maxw=368):
    tx(x, y, heading, 12, "B", ink, limit=maxw)
    lines(x, y + 16, body, 11.1, 15, limit=maxw)


def quickrow(x, y, n, title, details):
    number(x + 12, y, n, 11, blue)
    tx(x + 35, y - 1, title, 13.7, "B")
    tx(x + 35, y + 14, details, 10.9, "R", gray, limit=284)
    chev(R - 7, y + 3)
    link(buttons.index(n), x, y - 17, R - x, 39)


def table_head(x, y, width, cols):
    rule(x, y + 9, x + width, y + 9, teal, 1.1)
    for a, label in cols:
        cap(x + a, y, label)


header(0, "Press a round button to choose a page or run a shortcut. The active page button lights up white.")
img("device", 24, 137, 434, 648 / 742)
# Draw the current screen and profile directly over the reusable device outline.
scale = 434 / 742
img("status", 24 + 191 * scale, 137 + 65 * scale, 360 * scale)
c.saveState()
cut = c.beginPath()
cut.circle(24 + 371 * scale, H - 137 - 512 * scale, 78 * scale)
c.clipPath(cut, stroke=0, fill=0)
img("wheel", 24 + 293 * scale, 137 + 434 * scale, 156 * scale, 1)
c.restoreState()
dot(24 + 414.5 * scale, 137 + 388 * scale, 10, "#353E49")
tx(24 + 414.5 * scale, 137 + 397 * scale, "5", 14, "B", "#FFD078", "c")
for i, n in enumerate(buttons):
    if n and i != 3:
        link(i, 24 + (33 + 87.14 * (n - 1)) * scale, 137 + 356 * scale, 38, 38)
link(2, 24 + 191 * scale, 137 + 65 * scale, 360 * scale, 270 * scale)
for a in [38, 643]:
    link(1, 24 + 434 * a / 742, 177, 36, 155)
link(1, 178, 379, 122, 125)
x = 477
cap(x, 145, "PAGES   /   BUTTONS 1 TO 4")
rule(x, 154, R, 154, teal, 1.1)
for j, (title, description) in enumerate(
    [
        ("System", "View trends. Press 1 again for PC charts."),
        ("Cooling", "Check temperatures and control the case fan."),
        ("Gaming", "Track FPS, hitches, memory and power."),
        ("Desktop", "Arrange windows, navigate and edit text."),
    ]
):
    quickrow(x, 176 + 43 * j, j + 1, title, description)
    if j < 3:
        rule(x + 34, 197 + 43 * j, R, 197 + 43 * j)
cap(x, 353, "SHORTCUTS   /   BUTTONS 5 TO 8")
rule(x, 362, R, 362, teal, 1.1)
for j, (s, shortcut, cl) in enumerate(
    [
        ("Screenshot", key("snip"), "#FFD078"),
        ("Audio output", "Cycle devices", "#CBA2FF"),
        ("Task Manager", key("task-manager"), "#65DFB5"),
        ("Tiling mode", "Tile / restore", "#FF99B5"),
    ]
):
    y = 384 + 31 * j
    number(x + 12, y, j + 5, 10, cl, navy)
    tx(x + 34, y + 4, s, 11.9, "S")
    tx(R - 4, y + 4, shortcut, 10.7, "S", muted, "r")
    if j + 5 in buttons:
        link(buttons.index(j + 5), x, y - 12, R - x, 26)
    if j < 3:
        rule(x + 34, y + 15.5, R, y + 15.5)
tx(x, 519, "Dials, wheel and keys", 12, "B", teal)
chev(x + 136, 515, teal)
link(1, x - 3, 501, 164, 28)
tx(241, 530, "Press the bottom-right dial for help on the CT.", 11, "S", gray, "c")
foot("Click a tab, a page name or buttons 1 to 4 and 8 in the diagram. The readings are examples.")

header(
    1,
    "These are the normal controls. When button 8 glows green, use the Tiling tab for the alternate shortcuts.",
)


def dial_table(x, title, rows):
    tx(x, 148, title, 16, "B")
    table_head(x, 171, 371, [(0, "POSITION"), (72, "TURN LEFT / RIGHT"), (251, "PRESS")])
    for j, (position, turn, press) in enumerate(rows):
        y = 201 + 27 * j
        tx(x, y, position, 11.4, "S")
        tx(x + 72, y, turn, 11.4, "R", gray, limit=173)
        tx(x + 251, y, press, 11.4, "S", ink, limit=120)
        rule(x, y + 9, x + 371, y + 9)


dial_table(
    M,
    "Left dials",
    [
        ("Top", "Dim / brighten main display", "Night Light"),
        ("Middle", "Zoom out / in", "Reset (Ctrl + 0)"),
        ("Bottom", "Previous / next tab", "New tab (Ctrl + T)"),
    ],
)
dial_table(
    R - 371,
    "Right dials",
    [
        ("Top", "Go back / forward", "Reopen closed tab"),
        ("Middle", "Previous / next track", "Play / pause"),
        ("Bottom", "Scroll up / down", "Button guide"),
    ],
)
rect(M, 281, R - M, 47, pale, 6)
tx(M + 14, 301, "Center wheel", 12.4, "B", teal)
tx(M + 14, 316, "See Cooling  ›", 10.6, "S", teal)
link(4, M, 281, 135, 47)
tx(
    M + 139,
    300,
    "On Cooling, turn to change modes. In Manual, tap the center to switch between speed and modes.",
    11.5,
    "S",
    ink,
    limit=620,
)
tx(
    M + 139,
    316,
    "Elsewhere, turn for volume (2% per step) or tap to mute. Gaming returns to FPS after a moment.",
    10.9,
    "R",
    gray,
)
tx(M, 358, "Keys around the wheel", 16, "B")
for x, entries in [
    (
        M,
        [
            ("Home (O)", "Toggle the PC dashboard."),
            ("Enter", "Confirm or start a new line."),
            ("Undo", "Undo the last edit (Ctrl + Z)."),
            ("Save", "Save your work (Ctrl + S)."),
            ("Keyboard", "Switch to Desktop and back."),
        ],
    ),
    (
        M + 272,
        [
            ("A / B", "Move up / down."),
            ("C / D", "Move left / right."),
            ("E", "Send Esc or leave a detail view."),
            ("Left Fn", "Go to the previous page."),
            ("Right Fn", "Go to the next page."),
        ],
    ),
]:
    for j, (keyname, desc) in enumerate(entries):
        y = 386 + 26 * j
        tx(x, y, keyname, 11.1, "B", ink)
        tx(x + 68, y, desc, 10.9, "R", gray, limit=187)
        rule(x, y + 8, x + 249, y + 8)
screen("guide", R - 215, 350, 210)
tx(R - 110, 533, "Tap the screen to dismiss the guide.", 10.4, "S", gray, "c")
tx(
    M,
    526,
    "Press E to dismiss the guide. Fn cycles all four pages. Press 1 again on System to reach Charts.",
    10.7,
    "S",
    teal,
    limit=524,
)
foot(
    "Browser tabs     Ctrl + Tab moves forward. Ctrl + Shift + Tab moves back. Ctrl + Shift + T reopens a closed tab."
)


def duo(title1, image1, title2, image2):
    for x, t, n in [(M, title1, image1), (R - 371, title2, image2)]:
        tx(x + 14, 145, t, 14.2, "B", ink, limit=354)
        screen(n, x + 15, 160, 340)
    rule(W / 2, 133, W / 2, 532, line)


def shortcut_table(rows, start, step):
    x = 414
    table_head(x, start, R - x, [(0, "TILE"), (96, "WHAT IT DOES"), (280, "SHORTCUT")])
    for j, (id, t, description) in enumerate(rows):
        y = start + 31 + step * j
        tx(x, y, t, 11.6, "B", ink, limit=90)
        tx(x + 96, y, description, 11.25, "R", gray, limit=179)
        tx(x + 280, y, key(id), 11.0, "S", blue, limit=115)
        rule(x, y + step * 0.36, x + (R - x), y + step * 0.36)


def demo(heading, first, second):
    tx(M, 445, heading, 15.6, "B")
    for n, txt in [(1, first), (2, second)]:
        number(M + 10, 469 + (n - 1) * 37, n, 9, pale, teal)
        lines(M + 29, 473 + (n - 1) * 37, txt, 11.4, 15, gray, 318)


def single_screen(name):
    screen(name, M + 4, 146, 343)


def tip(x, y, title, rows):
    rect(x, y, R - x, 66, pale, 6)
    tx(x + 14, y + 18, title, 11.4, "B", teal)
    lines(x + 14, y + 36, rows, 11.05, 15, ink, R - x - 24)


header(
    2,
    "Press 1 to see your PC at a glance. Tap either half of a pair for details. Tap Back, press E or press 1 to return.",
)
duo("Six readings with live trends", "status", "After tapping Disk D:", "drives")
a = M + 14
b = R - 357
little(
    a,
    447,
    "CPU, GPU and memory",
    ["Tap a processor for temperature, clock and power.", "Tap RAM or VRAM for used, free and total memory."],
)
little(
    a,
    502,
    "Network",
    [
        "Green shows download speed and gold shows upload.",
        "The graphs cover about a minute. Gaps mean no data.",
    ],
)
little(
    b,
    447,
    "Which drive is busy?",
    [
        "The letter follows the busiest drive. Tap either square",
        "to see each drive’s letter, model, activity and temperature.",
    ],
)
little(
    b,
    502,
    "Open a chart from any detail view",
    [
        "Tap PC Chart in the third square of the top row. Tap",
        "Close in the same square to close that window.",
    ],
)
foot(
    "Press 1 again from the six readings to open the full chart launcher. The wheel shows which view is active."
)

header(
    3,
    "On System, press 1 again. Tap a graph to open or close its window on the PC. Press 1 to return to System.",
)
single_screen("charts")
demo(
    "Compare two readings",
    ["Tap CPU Load and Disk °C. A green dot marks each", "open chart."],
    ["Tap Arrange to put the charts side by side. Tap", "Close All to dismiss the Hardware Bar charts."],
)
x = 414
cap(x, 147, "WHAT EACH GRAPH SHOWS")
rule(x, 156, R, 156, teal, 1.1)
little(
    x,
    181,
    "Top row   /   Utilization and traffic",
    [
        "CPU Load and GPU Load show processor activity. RAM tracks",
        "system memory. Network shows download and upload speeds.",
    ],
)
little(
    x,
    249,
    "Middle row   /   Heat and disk activity",
    [
        "CPU °C and GPU °C show processor temperatures. Disk °C tracks",
        "the hottest drive and Disk Busy tracks the busiest one. Both PC",
        "charts break down all four drives individually.",
    ],
)
little(
    x,
    333,
    "Bottom row   /   Compare and arrange",
    [
        "CPU+GPU compares load. All °C compares temperatures.",
        "On the CT, blue is CPU, purple is GPU and gold is storage.",
        "Arrange groups charts on the main screen and preserves their",
        "saved positions. Close All affects only Hardware Bar charts.",
    ],
)
tip(
    x,
    454,
    "Looking for graphics memory?",
    [
        "Press 1 to return to System, tap VRAM, then tap PC Chart.",
        "That window also works with Arrange and Close All.",
    ],
)
foot("The charts stay open as you change pages. To close a single chart on the PC, focus it and press Esc.")

header(
    4,
    "Press 2. Turn six ticks in one direction, then pause to activate the mode. The wheel adjusts only the case fan.",
)
tx(a, 145, "Tap a reading or its graph", 14.2, "B")
screen("cooling", a, 160, 340)
rule(W / 2, 133, W / 2, 532, line)
screen("cooling-detail", a, 435, 128)
little(
    a + 145,
    445,
    "Case Fan details",
    [
        "Low and High cover the last minute.",
        "Level is the reported percentage.",
        "A dash means no fresh reading.",
        "AIO Pump is read-only (80–100%).",
        "Tap again or press E to go back.",
    ],
    202,
)
tx(b, 145, "Set the case fan speed", 14.2, "B")
for x, n, label in [
    (b + 78, "case-preview", "1   Turn to Manual"),
    (b + 265, "case-active", "2   Tap, then turn"),
]:
    c.saveState()
    cut = c.beginPath()
    cut.circle(x, H - 225, 66)
    c.clipPath(cut, stroke=0, fill=0)
    img(n, x - 66, 159, 132, 1)
    c.restoreState()
    tx(x, 308, label, 11.8, "B", teal, "c")
chev(b + 170, 224)
for j, (name, description) in enumerate(
    [
        ("Auto", "The motherboard controls fan speed."),
        ("Quiet", "Gentler airflow at lower temperatures."),
        ("Balanced", "Everyday cooling based on CPU and GPU heat."),
        ("Boost", "Full speed for 60 seconds, then Auto."),
        ("Manual", "Starts at 30%. Set 10–100% in steps of 5%."),
    ]
):
    y = 335 + j * 23
    tx(b, y, name, 11.5, "B")
    tx(b + 74, y, description, 11, "R", gray, limit=280)
    if j < 4:
        rule(b, y + 7, R - 13, y + 7)
rect(b - 8, 443, 359, 91, pale, 6)
tx(b + 4, 463, "Tap again to keep the speed and browse modes.", 11.8, "B", teal)
lines(
    b + 4,
    480,
    [
        "Turn left once from Auto for Manual, right once to return.",
        "In Quiet, Balanced or Boost, tap once for Auto. The fan",
        "slows gradually. Speeds below 20% require cool readings",
        "for 10 seconds. Heat protection can raise the speed.",
    ],
    10.9,
    14,
    gray,
    339,
)
foot(
    "Stale sensors returns the fan to Auto. The warning clears after three healthy readings. Select a mode to resume."
)
header(
    5,
    "Focus a game and press 3. Leaving Gaming ends the frame session. You can also use this page while tiling.",
)
single_screen("gaming")
dot(M + 57, 479, 54, navy)
c.saveState()
cut = c.beginPath()
cut.circle(M + 57, H - 479, 53)
c.clipPath(cut, stroke=0, fill=0)
img("gaming-wheel", M + 4, 426, 106, 1)
c.restoreState()
little(
    M + 122,
    440,
    "Watch the wheel",
    [
        "Flight Simulator uses a 60 FPS target.",
        "Other games use your display refresh",
        "rate (120 Hz here). Turn for volume or",
        "tap the center to mute. The FPS gauge",
        "returns after a moment.",
    ],
    235,
)
x = 414
cap(x, 147, "TAP EITHER SQUARE IN A PAIR FOR DETAILS")
rule(x, 156, R, 156, teal, 1.1)
for j, (label, body) in enumerate(
    [
        (
            "FPS and 1% low",
            [
                "View average FPS and lows over the last minute. The 1% and 0.1%",
                "lows appear after 100 and 1,000 frames respectively.",
            ],
        ),
        (
            "Frame time and hitches",
            [
                "Tap to see 24 seconds of frame times. Gold marks the frame budget.",
                "Pink marks a pause of at least 50 ms that took more than twice",
                "as long as a typical recent frame.",
            ],
        ),
        ("GPU load and power", ["Check temperature, clock speed, fan speed and peak watts."]),
        ("CPU load and power", ["Check temperature, clock speed, peak watts and per-core activity."]),
        (
            "VRAM and RAM",
            ["The VRAM meter turns amber at 80% and pink at 90%. Tap for", "used, free and total memory."],
        ),
        ("Average FPS and history", ["The graph shows up to 60 seconds. Tap for the high, low and target."]),
    ]
):
    little(x, [178, 232, 301, 341, 381, 435][j], label, body, 390)
tip(
    x,
    467,
    "After loading, tap FPS or 1% Low",
    [
        "Tap Reset in the third square of the top row. Cleared confirms",
        "that frame history and power peaks have restarted. Tap Back.",
    ],
)
foot(
    "Press E to leave details. To adjust the case fan, press 2 and use the wheel. Press 3 to start a fresh frame session."
)

header(
    6,
    "Press 4 to manage the focused window or edit text. The keyboard key switches between Desktop and the previous page.",
)
single_screen("desktop")
shortcut_table(
    [
        ("snap-left", "Left", "Snap to the left side"),
        ("maximize", "Max", "Maximize the window"),
        ("restore", "Restore", "Restore or minimize"),
        ("snap-right", "Right", "Snap to the right side"),
        ("task-view", "Task view", "See open windows"),
        ("desktop", "Desktop", "Hide or restore windows"),
        ("explorer", "Files", "Open File Explorer"),
        ("search", "Search", "Open Windows Search"),
        ("copy", "Copy", "Copy the selection"),
        ("paste", "Paste", "Paste from the clipboard"),
        ("clipboard", "Clipboard", "Open clipboard history"),
        ("find", "Find", "Search within the app"),
    ],
    149,
    23.5,
)
demo(
    "Copy text between tabs",
    ["Select the text, press 4 and tap Copy."],
    ["Turn the bottom-left dial to the destination tab.", "Click in the text field and tap Paste."],
)
tip(
    414,
    465,
    "Press 8 to tile the current monitor",
    [
        "While button 8 glows green, page 4 shows tiling controls.",
        "Press 8 again to restore the windows and Desktop tools.",
    ],
)
link(7, 414, 465, R - 414, 66)
foot("Undo and Save are physical keys. Button 5 takes a snip outside tiling. Button 6 cycles audio outputs.")
header(
    7,
    "Focus an app and press 8. Windows tile on its monitor and button 8 lights up green. Press 8 again to restore.",
)
tx(M, 146, "Page 4 while tiling is active", 15, "B")
rect(M, 161, 396, 221, navy, 8)
img("tiling", M + 4, 165, 388, 270 / 492)
little(
    M,
    409,
    "Tap a layout in the top row",
    [
        "Center gives the main app the middle of the screen. Stack puts",
        "it on the left. With two apps, both use a 60/40 split. Grid and",
        "Columns share the available space more evenly.",
    ],
    395,
)
little(
    M,
    489,
    "Work with one app",
    [
        "Float releases the focused app. Select it and tap Rejoin to bring",
        "it back. Re-fit rearranges the tiles after a manual move.",
    ],
    395,
)
x = 458
table_head(x, 145, R - x, [(0, "BUTTON"), (114, "ACTION WHILE TILING")])
for j, (k, s) in enumerate(
    [
        ("5", "Toggle Solo for the focused app"),
        ("6", "Cycle audio output devices"),
        ("7", "Make the focused app the main tile"),
        ("8", "Restore windows and exit tiling"),
        ("A / B / C / D", "Focus up / down / left / right"),
        ("Fn + A / B / C / D", "Swap tiles in that direction"),
        ("E or Balance", "Reset the sizes and gaps"),
    ]
):
    y = 173 + j * 21
    tx(x, y, k, 11.1, "B", limit=112)
    tx(x + 114, y, s, 11.1, "R", gray, limit=234)
    rule(x, y + 8, R, y + 8)
table_head(x, 327, R - x, [(0, "DIAL"), (114, "TURN / PRESS")])
for j, (k, s) in enumerate(
    [
        ("Middle left", "Resize column / reset widths"),
        ("Bottom left", "Resize a stacked tile / reset heights"),
        ("Top right", "Cycle apps / promote to main"),
        ("Middle right", "Adjust gaps / reset to 10 pixels"),
    ]
):
    y = 356 + j * 24
    tx(x, y, k, 11.1, "B")
    tx(x + 114, y, s, 11.1, "R", gray, limit=234)
    rule(x, y + 8, R, y + 8)
tip(
    x,
    464,
    "Three ways to go back",
    [
        "Undo reverses a layout adjustment. Keep exits with the",
        "new positions. Button 8 restores the original positions.",
    ],
)
foot(
    "Buttons 1–3 still work while tiling. Press 4 to return to these controls. Tap Snip here to take a screenshot."
)
c.save()
print(out)
