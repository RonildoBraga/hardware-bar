# hardware-bar

Hardware Bar displays live hardware readings on Windows and Apple Silicon Macs.
Both start with the same dashboard, opened from the Windows tray or the macOS
menu bar, and both drive the Loupedeck CT directly over USB. Both platforms include live charts,
display brightness, audio and blue-light controls.

The current stable milestone is [`ct-stable-v3`](#restore-the-stable-ct-setup).
The [CT quick guide](output/pdf/Loupedeck%20CT%20-%20Quick%20Guide.pdf)
covers the four pages, charts, shortcuts and tiling controls.

## Platform support

| Capability                        | Windows                                   | macOS (Apple Silicon)                                  |
|-----------------------------------|-------------------------------------------|--------------------------------------------------------|
| CPU % · clock · RAM · network     | psutil + PDH, as in Task Manager            | psutil                                                 |
| Volume · mute                     | pycaw (IAudioEndpointVolume)              | `osascript` (always available)                         |
| Audio output switching            | IPolicyConfig COM                         | `SwitchAudioSource` (brew)                             |
| Blue-light toggle                 | Night Light (registry blob)               | Night Shift (`nightlight` CLI, brew)                   |
| External display brightness       | DDC/CI (monitorcontrol) + HDR SDRWhiteLevel | `m1ddc` (brew)                                        |
| Built-in display brightness       | n/a                                       | DisplayServices (private framework, ctypes — no install) |
| CPU/SSD temperature               | LibreHardwareMonitor and Windows NVMe sensors | IOKit IOHID sensors (ctypes — **no sudo**)             |
| Fan RPM                           | LibreHardwareMonitor HTTP                 | AppleSMC IOConnect (ctypes — **no sudo**)              |
| GPU load · graphics memory        | pynvml                                    | `ioreg` (**no sudo**), memory shared with the CPU      |
| GPU temperature                   | pynvml                                    | AppleSMC, median of undocumented GPU sensors (**no sudo**) |
| Disk activity                     | LibreHardwareMonitor and Windows NVMe sensors | psutil, share of time the SSD is busy              |
| CPU/GPU power · macOS clocks      | pynvml + LibreHardwareMonitor             | `powermetrics` privileged daemon (one-time sudo install) |
| Smart plugs (Meross) · LAN scan   | cloud / mDNS+SSDP (cross-platform)        | same                                                   |

The architecture: each capability module exposes a stable public API and dispatches to a
`_win.py` / `_mac.py` backend. The bar's hardware sensors sit behind `bar/sensors.py`
(`WindowsBackend` / `MacBackend`). Pure logic that the tests pin — the LHM JSON parser
(`bar/model.py`), the Night Light blob codec (`nightlight/_blob.py`), and the SDR
white-level math (`brightness/_scale.py`) — is platform-free and runs everywhere.

## First-time setup — Windows

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## First-time setup — macOS

The following setup uses Python 3.13.

```
cd ~/Developer/mac-bar
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`requirements.txt` uses environment markers, so `pip` installs only the relevant
backends per OS (pycaw/monitorcontrol/nvidia-ml-py on Windows; PyObjC on macOS).

Optional Homebrew tools — install only the features you want; each degrades to `--`
or a hidden field if its tool is absent:

```
brew install m1ddc                  # external-display brightness (DDC)
brew install switchaudio-osx        # audio output-device cycling
brew install smudge/smudge/nightlight   # Night Shift toggle
```

Built-in-display brightness, temperatures, GPU load, and fan RPM need **no** install —
they're read directly from the system. CPU/GPU power and clocks need the
optional privileged sampler (see *Power & clocks on macOS* below).

Run it:

```
.venv/bin/python -m bar          # or: scripts/launchers/mac/run.command
```

This opens the same dashboard as on Windows. Click the chip in the menu bar, or run the
command again, to show or hide it. Right-click the chip for the menu. The panel starts out
pinned. Unpin it to have it hide when you click another app. The shortcuts use ⌘ in place of
Ctrl. Add `--classic` for the original single-line bar.

### Start at login on macOS

```
./scripts/install/install-bar-autostart.sh                   # dashboard only
./scripts/install/install-bar-autostart.sh --ct              # dashboard and CT
./scripts/install/install-bar-autostart.sh --ct-startup      # CT with dashboard hidden
./scripts/install/install-bar-autostart.sh --uninstall       # turn off
```

Choose one command and run it without sudo. For CT modes, complete the
[Mac USB setup](#direct-usb-control-for-loupedeck-ct-on-macos) first.
The per-user LaunchAgent takes effect at your next login. Running the installer
again replaces the previous selection and leaves the current session alone.
Repeat the installation if you move the project folder.

## Power & clocks on macOS (optional, needs sudo once)

macOS gates package power and live clock speeds behind root (`powermetrics`). Rather than run
the GUI as root, a tiny stdlib-only sampler runs as root via a LaunchDaemon and writes
samples to `/tmp/hardware-bar-powermetrics.json`, which the user-level bar reads — the
same privileged-service pattern LibreHardwareMonitor uses on Windows.

The installer copies the sampler to `/usr/local/libexec/hardware-bar/` and runs that
root-owned copy, so nothing running as your user can edit what root executes. Re-run the
installer after changing `macos/powermetrics_daemon.py`. The daemon logs to
`/var/log/hardware-bar-powermetrics-daemon.log`.

```
sudo ./scripts/install/install-powermetrics-daemon.sh        # install + start
sudo ./scripts/install/install-powermetrics-daemon.sh -u     # uninstall
```

Verify it's producing data:

```
cat /tmp/hardware-bar-powermetrics.json                      # gpu_pct / *_power_w within ~2s
sudo /usr/bin/python3 macos/powermetrics_daemon.py --dump    # inspect raw powermetrics keys
```

The plist key names powermetrics uses for GPU residency/power vary across macOS releases;
the parser (`macos/powermetrics_daemon.py`) searches the common locations. If power or clocks
stay blank after install, run `--dump` and adjust `parse_sample()` to match your build.

## Direct USB control for Loupedeck CT on macOS

The same bridge that drives the CT on Windows runs on the Mac, so the Loupedeck
app isn't needed. It draws the same four pages, side displays and wheel. It needs
Node 24 for the tested setup. Install the dependencies after the Python setup above:

```
npm --prefix deck ci
```

Open **… → Loupedeck CT** in the dashboard or menu bar menu to start or stop USB.
`.venv/bin/python -m bar --ct` starts the dashboard and the bridge together.
Use `--ct-startup` to keep the dashboard hidden. The Mac requests 100% CT
brightness on connection. Windows requests 80%.

**Allow Accessibility once.** Shortcuts, scrolling, window snapping and tiling
control other apps, so macOS asks for this permission the first time you use one.
Turn on the entry macOS adds under **System Settings → Privacy & Security →
Accessibility**. It is named after the program that started the bridge, usually
Python. Until then the wheel shows **ALLOW ACCESS**. Readings, volume, brightness,
Night Shift and audio output work without it.

If the CT is connected but the bridge reports **Port busy**, the Logi Plugin Service
from Options+ probably holds it. Turn it off as described for Windows below.

| Where the Mac differs | What it does |
|---|---|
| Shortcuts | Use the Mac equivalents, such as Cmd+C to copy, Ctrl+Tab for the next tab, and Cmd+[ and Cmd+] for back and forward |
| Button 5 | Select an area and copy it to the clipboard (Ctrl+Shift+Cmd+4) |
| Button 7 | Activity Monitor |
| Left, Max, Right | Move the active window within the work area. Restore returns it, or minimizes a window that was never moved |
| Task View, Desktop, Files, Search | Mission Control, Show Desktop, Finder, Spotlight |
| Clipboard | Spotlight's clipboard history (macOS 26 or newer) |
| Cooling | CPU, GPU and SSD temperature, both fans and CPU power. Fan speed is read only |
| Gaming | GPU, CPU, memory, power, network and fan readings. FPS needs NVIDIA FrameView, which is Windows only |
| Tiling | Same controls. It arranges the windows of the current Space on the active display |

The shortcuts are in `deck/mac.json`. Check `$TMPDIR/hardware-bar-ct-session.log` for
the connection log. For foreground diagnostics with the bridge stopped, run
`node deck/main.js --trace`.

To use the official Loupedeck software instead, point each command at the venv Python
with the project root as working directory, or at the wrappers in `scripts/launchers/mac/`.

## Direct USB control for Loupedeck CT on Windows

The optional Node 24 bridge uses [loupedeck](https://github.com/foxxyz/loupedeck)
over USB serial. It selects one CT with USB ID `2ec2:0007`, regardless of COM
number. It draws its own controls and reads the dashboard's local samples.
Install once with `npm --prefix deck ci` after the Python setup above.

Open **… → Loupedeck CT** in the dashboard or tray menu to check the active
page, start USB or stop USB. If the port is busy, the bridge retries automatically
when the other controller releases it.

For **Logi Options+** users, the plugin service can claim the CT even after
uninstalling the standalone Loupedeck app. If you use Hardware Bar exclusively
for the CT, open **Options+ → Settings → Logi Services**, turn off **Run Logi
Plugin Service in the background**, then close the Options+ window. Opening the
window can temporarily start the service again. If you reconnect the CT while
the window is open and see *Port busy*, close the window.

This setting is shared. Check for [Actions Ring, Marketplace plugins or MX
Creative Console dependencies](https://support.logi.com/hc/en-in/articles/31987211971991-What-is-Logi-Plugin-Service-LPS-in-Logi-Options)
before turning it off. Keep the Options+ agent and updater enabled for other devices.

### Layouts and profiles

The bridge loads `deck/config.local.json` when present and otherwise uses
`deck/defaults.json`. Future layout changes can be requested in chat. The
bridge reloads changes while running. Keep the dashboard running for live
readings and application switching.

Each page fills a 4 × 3 grid. A tile with `"span": 2` covers two adjacent
touch zones within the same row. Shared `buttons` and `turns` define the
physical controls, with optional page overrides. Available actions, colors and
[Lucide](https://lucide.dev/) icon names are in `deck/catalog.json`. Use
`app` for an optional executable name such as `Code.exe`. An app-specific page
activates on focus and the previous manual page returns on focus loss.

### Optional PowerShell 7 commands

Run these commands from the project root.

| Command | Effect |
|---|---|
| `.\scripts\install\install-ct-autostart.ps1` | Install or update the current user's CT sign-in task and migrate this checkout's old CT shortcut |
| `.\scripts\install\install-ct-autostart.ps1 -Uninstall` | Remove the CT sign-in task and any matching legacy CT shortcut, leaving the running session alone |
| `.\deck\control.ps1 Start` | Starts the dashboard if needed and connects when the CT is free |
| `.\deck\control.ps1 Start -Gaming` | Start a stopped bridge directly on Gaming for this launch |
| `.\deck\control.ps1 Stop` | Releases USB and leaves the dashboard running |

The installer leaves firmware, Logitech profiles and Options+ settings unchanged.
The bridge retries the USB connection after a disconnect, including when
the COM number changes. On Windows the bridge requests 80% CT brightness
before the first redraw on each connection. The top-left dial still controls
the PC monitor.

Check `%TEMP%\hardware-bar-ct-session.log` for the handshake, brightness
and display acknowledgments. These confirm command delivery. Check the
screen itself to verify the backlight. For foreground diagnostics with the
bridge stopped, run `node deck/main.js --trace`. Run `npm --prefix deck test`
for offline tests.

### CT quick reference

The active page button lights up white. Button 8 toggles [tiling mode](#tiling-mode)
on the active monitor. Buttons 5 and 7 and the dials below show their normal
assignments. Press 6 to cycle audio outputs on any page.

| Round button | Page | Round button | Shortcut |
|---|---|---|---|
| 1 | System (press again for charts) | 5 | Screenshot (Win+Shift+S) |
| 2 | [Cooling](#cooling) | 6 | Next audio output |
| 3 | [Gaming](#gaming-mode) | 7 | Task Manager |
| 4 | Desktop | 8 | Tile windows or restore their original positions |

The Fn keys step through pages 1–4. Press the bottom-right dial to see the
button guide and tap to dismiss it. Each side display shows the turn action
above the press label. The bridge uses IDs 0–7 for physical buttons 1–8.

| Dial | Turn | Press |
|---|---|---|
| Top left | Main display brightness (index 0) | Night Light (gold when on) |
| Middle left | Zoom out / in | Reset zoom (Ctrl+0) |
| Bottom left | Previous / next tab | New tab |
| Top right | Browser back / forward | Reopen closed tab |
| Middle right | Previous / next track | Play / pause |
| Bottom right | Scroll up / down | Button guide |
| Center wheel on Cooling | Change mode, or adjust case fan speed in Manual | Manual toggles speed editing. Quiet, Balanced and Boost return to Auto. |
| Center wheel elsewhere | Volume (2 percentage points) | Tap the center to mute / unmute |

| Page | Top row | Middle row | Bottom row |
|---|---|---|---|
| System | CPU and GPU load | RAM and VRAM usage | Disk activity and network traffic |
| Charts (1 again) | CPU, GPU, RAM and network | CPU, GPU and disk temperatures, disk activity | Combined load, all temperatures, Arrange, Close All |
| Cooling | CPU and GPU temperature | Case fan and AIO pump | GPU fan 1 and GPU fan 2 |
| Gaming | FPS, 1% low, frame time and hitches | GPU and CPU load and power | VRAM, RAM, average FPS and history |
| Desktop | Left, maximize, restore, right | Task View, desktop, files, search | Copy, paste, clipboard history, find |

**System** pairs each reading with a graph covering up to 60 samples.
The disk tile shows the busiest drive’s current letter and activity. Its graph
tracks the highest activity at each sample, even when the drive changes.
When idle or unmapped the label reads **DISK BUSY**. Network plots downloads in green and
uploads in gold. Tap either square for details. Disk details show the Windows
letter, model, activity and temperature for the P2, T500 and both BX500 drives.
Windows volume assignments are refreshed every minute. Tap **PC Chart** in
the third square of the top row to open the related graph on the computer,
including the dedicated VRAM graph. Tap **Close** there to dismiss it.
Tap Back, press 1 or press E to return to the six pairs.

**Charts** opens when you press 1 again on the six readings. Tap any of
ten graphs to toggle its window. A green dot marks an open window. The
combined CT graphs use blue for CPU, purple for GPU and gold for drives.
The disk previews use the busiest or hottest drive. Their windows show each
drive individually. **Arrange** groups open charts on the primary monitor
and preserves saved positions. **Close All** closes only Hardware Bar
charts. Both commands include VRAM. Press 1 to return to System.

### Cooling

Press **2** for six live pairs. On the left is the current temperature or RPM.
On the right is its trend over the last 60 samples (about a minute). The
CPU and GPU tiles graph the temperature and show how busy the part is under
the reading. The caption above the other graphs is the reported fan control
level as a percentage.
Tap either half for the current, low and high readings. Tap again, press **2**
or press **E** to return.

The page uses the dashboard's existing sensors. On this build the case fan
is channel 2 and the pump is channel 6. The two GPU fans report separately.
**0 rpm** means the sensor reports no rotation. Missing or cached readings
show a dash and leave gaps in the trace.

**Only the case fan can be adjusted.** With the [local Windows monitor
build](#checking-the-fan-handoff), turn the wheel on Cooling one mode at a
time. Each change takes six wheel ticks in the same direction. Small bumps
are ignored. Pause for a quarter second between turns. The mode applies
0.3 seconds after the last movement (0.7 seconds for Boost). The list wraps,
so one turn left from Auto goes straight to Manual. Tap the center in Quiet, Balanced
or Boost to return to Auto.

| Profile | What it does |
|---|---|
| Auto | Let the motherboard control fan speed. This is the startup and recovery setting. |
| Quiet | Use a gentler response to moderate temperatures. |
| Balanced | Adjust airflow for everyday use based on CPU and GPU heat. |
| Boost | Run at full speed for 60 seconds, then return to Auto. |
| Manual | Start at 30%. Tap the center, turn in five-point steps from 10% to 100% and tap again to browse modes. |

The second tap keeps Manual running. Turn one step right to return to Auto.
The wheel shows requested speed separately from reported RPM and percentage.
Reductions wait five seconds, then fall gradually. Below 20% the controller
requires ten seconds of cool readings.

Speeds follow the average CPU temperature over several seconds, so a brief
spike does not change the fan. Manual keeps your setting until the average
passes 80 °C on the CPU, or the GPU passes 70 °C. **Heat guard** then raises
the speed gradually. **High temp** means full speed, from 90 °C average on the CPU,
three seconds at 95 °C or more, or 80 °C on the GPU. The wheel shows **Cooling at** the
raised level and returns to your setting once the PC cools. Channel 2 may also cool the radiator, so the
installed build keeps it spinning. Tap **AIO Pump** to check its 80–100%
range. The pump is read-only. An out-of-range pump reading blocks case fan
control and displays **Check pump**.

The profile stays active when you leave the page. On other pages button 2
glows green for an active profile and pink for a warning. Press **2** to read
the wheel. **Link offline** means control is unavailable. Check the monitor
and fresh sensor readings. **Resuming** means readings were late or the
link dropped. The motherboard has the fan until three consecutive healthy
readings arrive, then your mode and manual speed continue. After a minute
without recovery the fan stays in Auto. For **Restore error**, stop heavy workloads and
verify motherboard control and fan speed before continuing. Fan, pump and
control faults never resume a profile. Check the current state in
`%TEMP%\hardware-bar-ct-status.json` under `fan` and the monitor timings
under `fanSensors`.

Fan Control is unnecessary. Leave other fan utilities closed. The pump
and GPU fans remain under their existing controllers. See the [safety checks,
limits and rollback instructions](cooling/README.md).

### Gaming mode

Focus a game and press **3**. The wheel compares FPS to a **60 FPS** target
for FlightSimulator2024.exe and FlightSimulator.exe. Other apps use the
primary display refresh rate (120 Hz here). Green means at least 95% of
target, amber at least 75%, pink below that. The reference leaves the game
and monitor settings unchanged. Turn for volume or tap to mute. The gauge
returns after 2.5 seconds. Leave with 1, 2 or 4 to end the frame
session. Gaming works while tiling is active.

**After loading**, tap FPS or 1% LOW, then **RESET** in the third square of
the top row. CLEARED confirms a fresh frame history and power peaks. Tap
Back or press E to return. The game keeps focus. The FPS lows need 100 and
1,000 fresh frames to appear. Power peaks start on entering Gaming or reset.

Tap either square in any pair for details. Tap again outside RESET or press E
to return. System sensors continue without frame data.

- **Average FPS** is paired with a minute of one-second FPS readings.
  Tap for the average, target, lowest and highest one-second rates.
  Gaps indicate missing data.
- **Frame time** expands to 24 seconds of history. Each bar shows the worst
  frame in 100 ms. The gold line is the budget (16.7 ms at 60 FPS). Pink
  bars mark the onset of hitches. A frame must take at least 50 ms and
  exceed twice the median of the preceding 15 frames (minimum five).
  Consecutive qualifying frames count as one hitch.
- **VRAM** shows usage in GB and as a percentage of graphics memory.
  The meter turns amber at 80% and pink at 90%. Tap for used, free and total
  memory alongside system RAM. These thresholds are usage indicators.
- **CPU load, CPU clock, GPU load, VRAM, RAM, disk activity and network** match
  Task Manager's Performance page, apart from refresh timing. Its CPU load also
  counts turbo speed, so it can show 100% while some cores are still free.
  GPU work in WSL or Docker is hidden from Windows' counters, so then the GPU
  load comes from NVIDIA and can differ from Task Manager by a few points.
  Tap the CPU card for clock, temperature, peak watts and the load of each thread
  (grouped above 20 threads).
  GPU details include fan speed, temperature, clock and peak watts.

The bridge starts a separate worker only on this page. It reads NVIDIA
FrameView's per-frame pipe and selects the busiest swap chain of the
foreground process, skipping the desktop, common browsers and launchers.
Check the app name on the wheel. Other graphics apps can also produce
frames. FPS uses the last second of intervals between presents. The simulator
can report slow loading screens once five intervals arrive. Average,
hitches, worst frame and lows use up to 60 seconds in memory. Lows convert
the mean of the slowest 1% and 0.1% of frame times to FPS after 100 and
1,000 frames respectively. A dash indicates missing or insufficient data.
Focus changes reset frame history. No overlay, injection or session files.

**FrameView setup on a new checkout** requires x64 Python, the installed
NVIDIA FrameView SDK with its Public_Release headers and libraries, and
Visual Studio C++ x64 build tools. Run
`.\scripts\install\build-ct-frameview.ps1` from the project root with Gaming
closed. The script builds a local DLL under `vendor/ct-frameview` without
copying the SDK. Reopen Gaming to retry if the wheel says FPS unavailable.
The tag `ct-pre-gaming-v1` is the last build before Gaming mode.

### Tiling mode

Focus the window you want to give the most space, then press **8**. The CT
opens the tiling controls on page **4** and button 8 turns green. Press **8**
again to restore each window's original size, position and maximized state.
**Keep** exits with the current arrangement instead. The other pages remain
available. Return to the tiling controls with button **4**.

| Control | While 8 is green |
|---|---|
| 5 | Toggle Solo, filling the work area while keeping the taskbar visible |
| 6 | Cycle audio output devices |
| 7 | Promote the focused window to the main position |
| 8 | Restore original positions and exit tiling |
| A / B / C / D | Focus up / down / left / right |
| Hold either Fn and press A / B / C / D | Swap windows in that direction |
| E | Reset proportions and gaps |
| Middle left dial | Resize the focused column. Press to reset widths |
| Bottom left dial | Resize a window within a vertical stack. Press to reset heights |
| Top right dial | Cycle focus. Press to promote |
| Middle right dial | Adjust gaps in pixels. Press to reset to 10 px |

Tap **Center**, **Stack**, **Grid** or **Columns** in the top row of the
tiling touchscreen to switch layouts. Center puts the main window in the
middle with stacks to either side. With two windows, Center and Stack use a
60/40 split. Grid shares rows and columns. Columns gives each app its own
full-height strip. A single window occupies the available area.

**Prev** and **Next** cycle focus. **Float** releases the current app to
its original position. Focus it and tap **Rejoin** to tile it again.
**Re-fit** reapplies the layout after a manual move. **Snip** captures a
region, **Balance** resets sizes and gaps, and **Undo** steps back through
recent layout adjustments. A change in the set of tiled windows clears
that undo history. Brightness, scrolling, volume and the guide remain available.

The session follows the monitor where you started. It leaves other displays,
minimized windows, dialogs, overlays and Hardware Bar charts alone. New
resizable windows join automatically. Apps with large minimum sizes can force
overlap. If the wheel shows **Size limit**, try a different layout or float
an app. A bridge stop or USB disconnect requests restoration. Snapshots live
only in the worker's memory and cannot survive a forced worker termination.

The annotated tag `ct-pre-tiling-v1` marks the last working
pre-tiling build. To try that version with a clean checkout, stop the
bridge, run `git switch --detach ct-pre-tiling-v1` and restart the bridge.
Return with `git switch main` while the bridge is stopped.
The stock profile is versioned in `deck/defaults.json`. A local profile
overrides it, so keep any custom profile backed up separately.

**Desktop** combines window positioning, navigation and editing in three
rows of four single-square shortcuts. Search opens Windows Search and Find
searches inside the active app. The bottom-right dial scrolls.

Home toggles the dashboard. Keyboard jumps to Desktop and back. Undo, Save and
Enter send Ctrl+Z, Ctrl+S and Enter. A/B/C/D are up/down/left/right, and E is
Escape. Shortcuts go to the focused app and depend on its bindings. The bridge
skips key and scroll events while a keyboard modifier is held. USB reconnects do not replay
inputs.

The official bindings below can be used
when the USB bridge is stopped.

### Restore the stable CT setup

The annotated tag `ct-stable-v3` includes the four-page CT layout, Gaming,
Tiling, the Windows cooling controller source, and the
[quick guide](output/pdf/Loupedeck%20CT%20-%20Quick%20Guide.pdf).
`ct-stable-v2` is the Windows and macOS merge before the cooling controller.
`ct-stable-v1` is the earlier Windows sign-in milestone.

1. Select Auto on Cooling and confirm motherboard control. Exit Tiling
   so windows return to their original positions. Stop the bridge
   with `.\deck\control.ps1 Stop`, then choose **Quit hardware monitor** in the
   tray menu.
2. Check the local tag with `git show --no-patch ct-stable-v3`. If the tag is
   published and missing locally, run `git fetch origin tag ct-stable-v3`.
   Save any local work and check `git status`. Move any `deck/config.local.json`
   override aside so the saved `deck/defaults.json` takes effect.
3. With a clean working tree, run `git switch -c restore-ct-stable-v3 ct-stable-v3`
   from the project root. Use a new branch name if that branch already exists.
4. Follow the Windows setup, run `npm --prefix deck ci` and retain or rebuild
   the FrameView DLL. The Git tag does not include local binaries, credentials
   or machine settings. For fan control, verify that the monitor matches
   `0.9.6+ct.cooling.4` or follow [the build instructions](cooling/README.md).
   Verify the board and fan wiring before using software control.
5. Run `.\scripts\install\install-ct-autostart.ps1` and sign in again, or
   run the **Hardware Bar CT** task in Task Scheduler to start immediately.

## LibreHardwareMonitor on Windows (CPU and SSD temperatures, power and fans)

Hardware Bar reads the P2 and T500 directly from Windows by model ID, even
when a drive has no letter. It checks composite temperature every five seconds
and activity on each poll. LHM supplies fallback readings for these drives,
the SATA temperatures and activity, and CPU package temperature and power.
It needs admin rights (CPU MSR access) and its HTTP server on port 8085.
The local build accepts only `GET http://127.0.0.1:8085/data.json`. Stock
LHM has a different web interface and lacks the CT profile controller.

**One-time LHM settings** — launch `vendor\LibreHardwareMonitor\LibreHardwareMonitor.exe`
once, then in the tray icon:

- `Options → Remote Web Server → Port` → `8085`
- `Options → Remote Web Server → Run` → on
- (optional) `Options → Minimize To Tray`, `Minimize On Close`, `Start Minimized`

Close LHM via the tray icon so these settings persist.

**Register the on-demand task** — right-click
**`scripts\install\register-lhm-task.bat`** → Run as administrator. This
registers a Task Scheduler entry with `/RL HIGHEST` and **no triggers**, so
LHM never starts on its own. What it buys you is the permission grant: the
bar can fire `schtasks /Run /TN LibreHardwareMonitor` and LHM launches
elevated silently, no UAC prompt.

### Checking the fan handoff

Stock LibreHardwareMonitor 0.9.6 can apply the previous software fan level
(initially zero) when taking over from firmware. The Windows installation on
this PC uses a local build of the 0.9.6 application and library with
[upstream fix #2549](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/pull/2549).
The fix sets the requested level before switching modes. The dashboard
reads sensors over HTTP. The CT uses a separate local named pipe for mode
selection and bounded speed steps while Manual is active.

After replacing LHM, run the following offline check from the project root
in PowerShell 7.3 or later. It loads the specified DLL into a new process
and substitutes a simulated NCT6798D and in-memory settings. It checks
first use, takeover with a saved level, changes, release and re-entry.

```powershell
pwsh -NoProfile -File .\tests\test-lhm-handoff.ps1
pwsh -NoProfile -File .\tests\test-fan-policy.ps1
pwsh -NoProfile -File .\tests\test-cooling-samples.ps1
pwsh -NoProfile -File .\tests\test-fan-watch.ps1
```

Use `-Library <path>` to check a candidate DLL before installing it. All five
traces must pass. The other checks exercise the policy and watchdog with
simulated sensors, a frozen host and a disconnected host. They cannot prove
physical wiring or cooling performance. [Build and rollback](cooling/README.md)
cover the matching executable, library and dependencies.

## Windows startup model

The optional CT installer registers `Hardware Bar CT - <user SID>` in
Windows Task Scheduler. It runs `.venv\Scripts\pythonw.exe -m bar --ct-startup`
from this checkout at the current user's sign-in, with normal permissions
and no configured delay. Keep Node on the Windows PATH. The launcher starts
USB before loading Qt. The dashboard starts in the tray. Home opens it.
Repeated launches leave the dashboard visibility and existing bridge alone.

The bridge waits for a single CT to become available and never stops another
app to open the port. To return control to Logitech, uninstall the sign-in
task, run `.\deck\control.ps1 Stop` and re-enable the background plugin service
in Options+ if you previously switched it off.

| Component              | How it starts                                                                                   |
|------------------------|-------------------------------------------------------------------------------------------------|
| Dashboard and CT | Sign-in task if installed, or start manually with `.\deck\control.ps1 Start` |
| Charts | Tap PC Chart in System details or press 1 again for the chart launcher |
| Brightness daemon | The CT sign-in launcher requests the current brightness. The client starts the daemon if needed, including on the first manual dial adjustment. |
| LibreHardwareMonitor   | Auto — the bar's Poller calls `schtasks /Run` the first time `127.0.0.1:8085` is unreachable    |

Only LHM needs a one-time admin install (see *Register the on-demand task*
above). The brightness daemon needs nothing — the client spawns it via
`pythonw -m brightness.daemon` on demand. Both auto-launch paths are
idempotent: if the service is already running, nothing extra happens.

The legacy Startup-folder installers
(`install-bar-autostart.*`, `install-brightness-daemon-autostart.*`) are kept
in `scripts/install/` for anyone who wants the old login-start behaviour back;
pass `-Uninstall` to remove a shortcut they previously installed.

## Run / usage

Manual run:

```
scripts\launchers\run.bat       # or: .venv\Scripts\pythonw.exe -m bar
```

- Click the chip in the notification area or run the launcher again to show or hide
  the panel. Esc and × hide it. Sampling continues until Ctrl+Q or Quit in the menu.
- Pin to keep the panel visible when another app gets focus. Drag the header to
  pin and move it. The position is saved in `.charts/hardware.json`.
- Ctrl+1 through Ctrl+4 select Overview, Cooling, Storage and Desktop.
  The … menu switches between light and dark themes.
- Missing values appear as a dash or “No sensor data”. Storage uses model names.
  The two BX500 numbers reflect sensor enumeration order, not Windows drive letters.
- After quitting the dashboard, run `.venv\Scripts\pythonw.exe -m bar --classic`
  to use the original single-line bar. Its position stays in `config.local.json`.

## Brightness control

Per-monitor brightness for a mixed HDR/SDR setup. HDR displays use Windows'
`SDRWhiteLevel` API (DDC/CI brightness is ignored by HDR firmware); SDR displays
use DDC/CI via `monitorcontrol`.

A tiny daemon holds display state in memory so Loupedeck dial ticks don't pay
Python startup + DDC enumeration every time.

### Loupedeck wiring

Point each dial CW/CCW event at `pythonw.exe` directly — bypassing any `.bat`
avoids the `cmd.exe` console flash on every tick:

```
File: C:\Users\ronildo\Developer\hardware-bar\.venv\Scripts\pythonw.exe
Args: -m brightness.client <idx> <delta>
Working dir: C:\Users\ronildo\Developer\hardware-bar
```

The **Working dir must be the project root** for `-m` imports to resolve.

Indices match `python -m brightness.client --list` (Windows display-config order;
on this machine: `0=KAMN49QDQUCLA, 1=Smart TV, 2=Cintiq 16`). The bar's `BRI`
field is reordered independently via `BRIGHTNESS_DISPLAY_ORDER` in `bar/main.py`.

### Handy commands

```powershell
.\.venv\Scripts\python.exe -m brightness.client --ping    # is daemon alive?
.\.venv\Scripts\python.exe -m brightness.client --list    # what does it see?
.\.venv\Scripts\python.exe -m brightness.client 0 +5      # manual adjust
.\.venv\Scripts\python.exe -m brightness --list           # offline list (no daemon)
.\scripts\launchers\brightness-daemon-debug.bat           # run daemon in foreground
Get-Content $env:TEMP\hardware-bar-brightness-daemon.log -Tail 20 -Wait
```

## Night Light toggle

Windows 11's Night Light has no CLI, so the `nightlight` package flips a
2-byte marker inside the CloudStore registry blob the settings service
watches (and adjusts the preceding length byte + varint timestamp so
the display broker re-reads the state). No daemon — the cost is just
Python cold-start per press, which is fine for a button.

The exact registry path and blob layout are documented in
`nightlight/core.py`'s module docstring, since they vary across Windows
builds and older articles reference stale paths.

### Loupedeck wiring

```
File: C:\Users\ronildo\Developer\hardware-bar\.venv\Scripts\pythonw.exe
Args: -m nightlight --toggle
Working dir: C:\Users\ronildo\Developer\hardware-bar
```

### Handy commands

```powershell
.\.venv\Scripts\python.exe -m nightlight --status    # on | off | unknown
.\.venv\Scripts\python.exe -m nightlight --toggle
.\.venv\Scripts\python.exe -m nightlight --on
.\.venv\Scripts\python.exe -m nightlight --off
.\scripts\launchers\nightlight-debug.bat --toggle    # visible console
Get-Content $env:TEMP\hardware-bar-nightlight.log -Tail 20 -Wait
```

The bar's `NL` field reads the same registry blob every tick and shows
`NL on` (warm orange) or `NL off`.

## Audio (volume, mute, output device cycling)

Master volume and mute via pycaw (IAudioEndpointVolume); default-output
switching via the undocumented `IPolicyConfig` COM interface. Cycling
rotates through active render endpoints in Windows' enumeration order,
skipping anything matching `audio_filter.local.json` (gitignored, at
project root). No daemon — COM calls are sub-millisecond.

### Loupedeck wiring

```
Volume up:    Args: -m audio --vol +5
Volume down:  Args: -m audio --vol -5
Mute toggle:  Args: -m audio --mute
Cycle output: Args: -m audio --cycle
```
(File = `pythonw.exe`, Working dir = project root, same as brightness.)

### Filter file (optional)

Drop a file called `audio_filter.local.json` in the project root with:

```json
{
  "exclude_patterns": [
    "HDMI",
    "NVIDIA"
  ]
}
```

Patterns are case-insensitive regex matched against the FriendlyName.
Devices matching any pattern are skipped by `--cycle` but still listed
by `--list`.

### Handy commands

```powershell
.\.venv\Scripts\python.exe -m audio --status    # vol=88% device=Smart TV ...
.\.venv\Scripts\python.exe -m audio --list      # all active outputs, * marks default
.\.venv\Scripts\python.exe -m audio --vol +5
.\.venv\Scripts\python.exe -m audio --mute
.\.venv\Scripts\python.exe -m audio --cycle
.\scripts\launchers\audio-debug.bat --list      # visible console
Get-Content $env:TEMP\hardware-bar-audio.log -Tail 20 -Wait
```

The bar's `VOL` field shows `VOL 88%` (or `VOL MUTE` in red when muted),
and `OUT` shows the current device name with the driver suffix stripped.

## Smart plugs (Meross)

Control Meross Wi-Fi smart plugs (and anything else in your Meross account)
via the `meross_iot` Python library. Authenticates to the Meross cloud
once with your account credentials, caches the resulting token, and talks
to the plugs over Meross's MQTT broker. Works for this ExpressVPN-router
network where multicast/LAN-local discovery is suppressed — control traffic
is cloud-routed, not LAN-broadcast.

### One-time credentials

Create `meross_creds.local.json` at the project root (gitignored):

```json
{
  "email": "you@example.com",
  "password": "your-meross-app-password",
  "api_base_url": null
}
```

Use the same email + password you log in to the Meross app with.
`api_base_url` can stay `null` — the code defaults to the Asia-Pacific
endpoint for Australia; Meross auto-redirects regardless.

On first run the code logs in via HTTPS, saves the resulting token to
`meross_token.local.json` (also gitignored), and re-uses it on every
subsequent call so the slow login only happens once.

### Loupedeck wiring

```
File: C:\Users\ronildo\Developer\hardware-bar\.venv\Scripts\pythonw.exe
Args: C:\Users\ronildo\Developer\hardware-bar\meross\core.py --toggle Dehumidifier
```

Names are matched case-insensitively against the names shown in the Meross
app (not the router dashboard). Use `--list` to confirm the exact strings.

### Handy commands

```powershell
.\.venv\Scripts\python.exe -m meross --list                 # all plugs, with on/off + power
.\.venv\Scripts\python.exe -m meross --status Dehumidifier
.\.venv\Scripts\python.exe -m meross --on     Dehumidifier
.\.venv\Scripts\python.exe -m meross --off    Dehumidifier
.\.venv\Scripts\python.exe -m meross --toggle Dehumidifier
.\scripts\launchers\meross-debug.bat --list                 # visible console
Get-Content $env:TEMP\hardware-bar-meross.log -Tail 20 -Wait
```

Latency budget: first cold call ~1-2s (HTTP login + MQTT connect).
Subsequent calls ~300-500ms (cached token, only MQTT connect). If this
becomes uncomfortable for rapid buttons, we can add a daemon like
`brightness/daemon.py` that keeps MQTT open; start without one.

### Live energy chart

`python -m meross.chart` opens a stacked-area window showing per-plug
power draw over the last 20 minutes. Each device is a coloured band;
the top edge of the stack is the total draw; a text header shows
live TOTAL and top-3 consumers.

```
File: C:\Users\ronildo\Developer\hardware-bar\.venv\Scripts\pythonw.exe
Args: -m meross.chart
Working dir: C:\Users\ronildo\Developer\hardware-bar
```

Architecture: background asyncio thread keeps the Meross MQTT
connection open and polls all `ElectricityMixin` devices in parallel
every 10 s (`POLL_INTERVAL_S`). Qt timer at 1 Hz repaints from the
shared buffer. Each sample is also appended to `.charts/meross-energy
.csv` for later analysis (ISO timestamp, device name, watts).

Launching it while already open closes the existing window, same
single-instance toggle pattern as the other charts.

## Live charts

Per-metric live history plots (`bar.charts`), toggled from a Loupedeck key.
Each metric gets its own `pyqtgraph` window that stays on top; a second press
on the same Loupedeck key closes it (single-instance via `QLocalServer`).

```
File: C:\Users\ronildo\Developer\hardware-bar\.venv\Scripts\pythonw.exe
Args: -m bar.charts <metric>
Working dir: C:\Users\ronildo\Developer\hardware-bar
```

Supported metric names: keys of `METRICS` in `bar/charts.py` (e.g. `cpu`,
`cpu-temp`, `gpu`, `gpu-temp`, `ram`, `vram`, `disk`, `disk-temps`, `net`,
`cpu-gpu`, `temps`). Window positions persist under `.charts/`
(gitignored). Log at `%TEMP%\hardware-bar-charts.log`.

On macOS the `vram` chart shows how much of the Mac's shared memory the GPU is
using, the disk charts track the single internal SSD, and the RAM range follows installed memory.

## Development checks

Run these from the repository root with the virtual environment active.

```text
python -m unittest discover -v
ruff check --select E9,F .
```

Both CI jobs run `npm --prefix deck test`. Windows also runs the simulated
cooling tests. [Test the handoff](#checking-the-fan-handoff) separately
when a matching local monitor library is available. Use Python 3.13,
Node 24 and PowerShell 7.3 or newer for the Windows checks. Ruff is a
development dependency installed separately from the desktop app.

To regenerate the guide on Windows, install ReportLab in a Python
environment, install the bridge dependencies with `npm --prefix deck ci`
and run `python scripts/ct-guide/build.py`. The script uses Segoe UI and
the bridge renderer, removes intermediate screenshots and writes the PDF
to `output/pdf/`.

## Project layout

Platform backends are split into `_win.py` / `_mac.py` behind each module's
`core.py` dispatcher; pure, OS-free logic lives in leaf modules (`_blob.py`,
`_scale.py`, `model.py`) so the unit tests run on any OS.

```
hardware-bar/  (cloned as mac-bar/ on macOS)
├── README.md
├── requirements.txt                          env-marker deps (Windows vs macOS)
├── _common.py                                shared helpers + IS_WINDOWS/IS_MACOS flags
├── config.local.json                         saved bar position (gitignored)
│
├── deck/                                      Windows CT bridge, layouts and input workers
├── cooling/                                   Monitor build, case fan policy and watchdog
├── tests/                                     Python and PowerShell tests
├── output/pdf/                                CT quick guide
├── bar/                                       dashboard, floating bar and live charts
│   ├── dashboard.py                           Windows tray / macOS menu bar dashboard
│   ├── deck.py                                Windows CT startup and app profiles
│   ├── nvme.py                                Windows NVMe sensor queries
│   ├── __main__.py                            `python -m bar`
│   ├── main.py                                Qt UI, Poller, render (cross-platform)
│   ├── model.py                               Sample/DiskReading + LHM JSON parser (pure)
│   ├── sensors.py                             make_backend() -> Windows/Mac sensor backend
│   ├── _win.py                                PDH CPU + pynvml GPU + LHM HTTP + schtasks
│   ├── _mac.py                                psutil + IOHID temps + SMC fans + powermetrics
│   ├── iohid.py                               SoC/SSD temperature sensors (macOS, no sudo)
│   ├── smc.py                                 AppleSMC fan RPM and GPU temperature (macOS, no sudo)
│   ├── macwin.py                              macOS accessory mode + all-Spaces floating
│   └── charts.py                              `python -m bar.charts <metric>`
│
├── brightness/                                per-monitor brightness control
│   ├── __main__.py                            `python -m brightness` (offline CLI)
│   ├── core.py                                platform dispatcher + offline CLI
│   ├── _scale.py                              SDR white-level <-> percent math (pure, tested)
│   ├── _win.py                                DisplayConfig DDC/CI + HDR SDRWhiteLevel
│   ├── _mac.py                                DisplayServices (built-in) + m1ddc (external)
│   ├── _displayservices.py                    built-in-panel brightness via ctypes (macOS)
│   ├── protocol.py                            dependency-free wire constants + status codec
│   ├── daemon.py                              `python -m brightness.daemon`
│   └── client.py                              `python -m brightness.client` (Loupedeck)
│
├── nightlight/                                blue-light toggle (Night Light / Night Shift)
│   ├── __main__.py                            `python -m nightlight`
│   ├── core.py                                platform dispatcher + CLI
│   ├── _blob.py                               Night Light registry-blob codec (pure, tested)
│   ├── _win.py                                Windows registry read/write
│   └── _mac.py                                Night Shift via the `nightlight` CLI
│
├── audio/                                     master volume / mute / output cycling
│   ├── __main__.py                            `python -m audio`
│   ├── core.py                                platform dispatcher + CLI
│   ├── _types.py, _filter.py                  OutputDevice + output-filter file (shared)
│   ├── _win.py                                pycaw + IPolicyConfig COM
│   └── _mac.py                                osascript volume/mute + SwitchAudioSource
│
├── discovery/                                 LAN reconnaissance (mDNS + SSDP, cross-platform)
├── meross/                                    Meross smart-plug control (cross-platform)
│
├── macos/                                     macOS-only privileged helper
│   └── powermetrics_daemon.py                root sampler -> GPU%/power JSON (stdlib only)
│
├── scripts/
│   ├── ct-guide/                              PDF source, device drawing and sample data
│   ├── launchers/                             Windows .bat launchers
│   │   └── mac/                               macOS launchers: run.command + *.sh wrappers
│   └── install/                               one-time installers
│       ├── register-lhm-task.bat / .ps1       admin on-demand task for LHM (Windows)
│       ├── install-powermetrics-daemon.sh     LaunchDaemon for GPU%/power (macOS)
│       ├── install-bar-autostart.sh           LaunchAgent that opens the bar at login (macOS)
│       ├── build-ct-frameview.ps1             local Windows Gaming Mode DLL
│       ├── install-ct-autostart.ps1            per-user tray dashboard and direct CT startup
│       ├── install-bar-autostart.bat / .ps1   user Startup shortcut for the bar (legacy)
│       └── install-brightness-daemon-autostart.bat / .ps1   ditto for the daemon (legacy)
│
└── vendor/
    └── LibreHardwareMonitor/                  vendored LHM (gitignored, Windows)
```

## Migrating existing Loupedeck bindings

If you bound buttons before the `scripts/` + package reorganisation, update
each binding to the module-invocation form. The File field stays the same
(`pythonw.exe`); the Args field changes, and the Working Directory must
be the project root.

| Old Args                                             | New Args                              |
|------------------------------------------------------|---------------------------------------|
| `C:\...\hardware-bar\brightness_client.py 0 +5`      | `-m brightness.client 0 +5`           |
| `C:\...\hardware-bar\charts.py cpu`                  | `-m bar.charts cpu`                   |
| `C:\...\hardware-bar\nightlight.py --toggle`         | `-m nightlight --toggle`              |
| `C:\...\hardware-bar\bar.py`                         | `-m bar`                              |

If you previously ran the old Startup-folder installers, they're already
obsolete under the current lazy-launch model — uninstall any leftovers with
`scripts\install\install-*-autostart.bat -Uninstall`.
