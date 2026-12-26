# hardware-bar

Hardware Bar displays live hardware readings on Windows and Apple Silicon Macs.
Windows starts with a tray dashboard and supports direct USB control of the
Loupedeck CT. macOS starts with a floating bar and supports Loupedeck commands
through shell scripts. Both platforms include live charts, display brightness,
audio and blue-light controls.


## Platform support

| Capability                        | Windows                                   | macOS (Apple Silicon)                                  |
|-----------------------------------|-------------------------------------------|--------------------------------------------------------|
| CPU % · clock · RAM · network     | psutil + PDH Processor Utility            | psutil                                                 |
| Volume · mute                     | pycaw (IAudioEndpointVolume)              | `osascript` (always available)                         |
| Audio output switching            | IPolicyConfig COM                         | `SwitchAudioSource` (brew)                             |
| Blue-light toggle                 | Night Light (registry blob)               | Night Shift (`nightlight` CLI, brew)                   |
| External display brightness       | DDC/CI (monitorcontrol) + HDR SDRWhiteLevel | `m1ddc` (brew)                                        |
| Built-in display brightness       | n/a                                       | DisplayServices (private framework, ctypes — no install) |
| CPU/SSD temperature               | LibreHardwareMonitor and Windows NVMe sensors | IOKit IOHID sensors (ctypes — **no sudo**)             |
| Fan RPM                           | LibreHardwareMonitor HTTP                 | AppleSMC IOConnect (ctypes — **no sudo**)              |
| GPU load · CPU/GPU power          | pynvml + LibreHardwareMonitor             | `powermetrics` privileged daemon (one-time sudo install) |
| Smart plugs (Meross) · LAN scan   | cloud / mDNS+SSDP (cross-platform)        | same                                                   |

The architecture: each capability module exposes a stable public API and dispatches to a
`_win.py` / `_mac.py` backend. The bar's hardware sensors sit behind `bar/sensors.py`
(`WindowsBackend` / `MacBackend`). Pure logic that the tests pin — the LHM JSON parser
(`bar/model.py`), the Night Light blob codec (`nightlight/_blob.py`), and the SDR
white-level math (`brightness/_scale.py`) — is platform-free and runs everywhere.

## First-time setup — Windows

```
cd C:\Users\ronildo\Developer\hardware-bar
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

Built-in-display brightness, CPU/SSD temperature, and fan RPM need **no** install —
they're read directly via system frameworks. GPU load and CPU/GPU power need the
optional privileged sampler (see *GPU load & power on macOS* below).

Run it:

```
.venv/bin/python -m bar          # or: scripts/launchers/mac/run.command
```

## GPU load & power on macOS (optional, needs sudo once)

macOS gates GPU activity and package power behind root (`powermetrics`). Rather than run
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
the parser (`macos/powermetrics_daemon.py`) searches the common locations. If GPU%/power
stay `--` after install, run `--dump` and adjust `parse_sample()` to match your build.

## macOS Loupedeck wiring

Point each Loupedeck command at the venv Python with the module form, working dir =
project root — same model as Windows, different paths:

```
Command: ~/Developer/mac-bar/.venv/bin/python
Args:    -m brightness.client 0 +5      (CW/CCW dial -> per-display brightness)
         -m audio --vol +5              (volume up)
         -m audio --cycle               (cycle output device)
         -m nightlight --toggle         (Night Shift)
         -m bar.charts cpu              (toggle a live chart)
Working dir: ~/Developer/mac-bar
```

Thin wrappers are provided in `scripts/launchers/mac/` (`brightness.sh`, `audio.sh`,
`nightlight.sh`, `charts.sh`, `meross.sh`, and `run.command`) if you'd rather bind to a
script than a python invocation.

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
the COM number changes. Check `%TEMP%\hardware-bar-ct-session.log`
for the handshake and display acknowledgments. For foreground diagnostics with
the bridge stopped, run `node deck/main.js --trace`. Run `npm --prefix deck test`
for offline tests.

### CT quick reference

The first four round buttons go straight to a page. The active button lights
up white. Button 8 toggles [tiling mode](#tiling-mode) on the active monitor.
Button 6 always switches audio output. Buttons 5 and 7 and the dials below
show their normal assignments.

| Round button | Page | Round button | Shortcut |
|---|---|---|---|
| 1 | Status | 5 | [Gaming mode](#gaming-mode) on or off |
| 2 | Charts (press again to switch views) | 6 | Switch audio output |
| 3 | Windows | 7 | Task Manager |
| 4 | Edit | 8 | Tile windows or restore their original positions |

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
| Center wheel | Volume (2 percentage points) | Tap the center to mute / unmute |

| Page | Top row | Middle row | Bottom row |
|---|---|---|---|
| Status | CPU and GPU load and temperature | RAM and VRAM usage in percent and GB | P2 and T500 NVMe temperatures, download and upload rates |
| Charts 1/2 | CPU and GPU load | CPU and GPU temperatures | RAM, Arrange, Close All |
| Charts 2/2 | Disk activity and temperature | Combined load and all temperatures | Network, Arrange, Close All |
| Windows | Snap left, maximize, restore or minimize, snap right | Task View, show desktop | Files, Settings, Search, Snip |
| Edit | Copy, paste | Select all, clipboard history, find, redo | Document start, page up, page down, document end |
| Gaming | FPS, 1% low, frame time and 6-second graph | GPU and CPU load and temperature | VRAM usage and pressure, RAM, GPU and CPU power |

**Status** has six pairs of squares. Each square has its own icon, label
and live reading inside the physical dividers. Tap either half of a pair for
the same details on the CT. Tap again, press 1 or press E to return. The
bottom-left pair shows the Crucial P2 and T500 temperatures in that order.
Tap either NVMe square for activity and temperature on all four drives,
including both BX500 SATA SSDs. A dash means that reading is unavailable.

**Charts** opens on the first view. Press round button 2 again to switch
between the two views. The wheel shows the current view. Each pair shows
the current reading on the left and a graph of the last 60 samples on the
right. Tap either half to toggle its floating window. A green dot marks
open charts. Combined readings match their line colors. The previews use
the busiest or hottest disk, while the full charts show individual drives.
**Arrange** groups open charts on the primary monitor without overwriting
saved positions. **Close All** closes only Hardware Bar chart windows.
Both controls work across the two views.

### Gaming mode

Focus a game and press **5**. The wheel compares FPS to a **60 FPS** target
for FlightSimulator2024.exe and FlightSimulator.exe. Other apps use the
primary display refresh rate (120 Hz here). Green means at least 95% of
target, amber at least 75%, pink below that. The reference leaves the game
and monitor settings unchanged. Turn for volume or tap to mute. The gauge
returns after 2.5 seconds. Press **5** again to return, or **1–4** to leave.
While tiling, **5** stays Solo. Exit tiling with **8** first.

**After loading**, tap FPS or 1% LOW, then **RESET** in the third square of
the top row. CLEARED confirms a fresh frame history and power peaks. Tap
Back or press E to return. The game keeps focus. The FPS lows need 100 and
1,000 fresh frames to appear. Power peaks start on entering Gaming or reset.

Tap either square in any pair for details. Tap again outside RESET or press E
to return. System sensors continue without frame data.

- **Frame time** expands to 24 seconds of history. Each bar shows the worst
  frame in 100 ms. The gold line is the budget (16.7 ms at 60 FPS). Pink
  bars mark the onset of hitches. A frame must take at least 50 ms and
  exceed twice the median of the preceding 15 frames (minimum five).
  Consecutive qualifying frames count as one hitch.
- **VRAM** shows usage in GB and as a percentage of graphics memory.
  The meter turns amber at 80% and pink at 90%. Tap for used, free and total
  memory alongside system RAM. These thresholds are usage indicators.
- **CPU load** uses the dashboard's Windows processor utility, bounded to
  0–100% on Gaming. The original counter remains available to charts.
  Tap for clock, temperature, watts and per-core loads (grouped above 16 cores).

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
opens the tiling controls on page **3** and button 8 turns green. Press **8**
again to restore each window's original size, position and maximized state.
**Keep** exits with the current arrangement instead. The other pages remain
available. Return to the tiling controls with button **3**.

| Control | While 8 is green |
|---|---|
| 5 | Toggle Solo, filling the work area while keeping the taskbar visible |
| 6 | Switch audio output, as on every page |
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

**Windows** and **Edit** show wide shortcuts with an icon in the left
square and the action and key combination in the right square. Both halves
run the same shortcut.

Home toggles the dashboard. Keyboard jumps to Edit and back. Undo, Save and
Enter send Ctrl+Z, Ctrl+S and Enter. A/B/C/D are up/down/left/right, and E is
Escape. Shortcuts go to the focused app and depend on its bindings. The bridge
skips key and scroll events while a keyboard modifier is held. USB reconnects do not replay
inputs.

The official bindings below can be used
when the USB bridge is stopped.

### Restore the stable CT setup

The annotated tag `ct-stable-v1` preserves the reboot-tested direct USB setup,
including the six modes, button 5 for Gaming, button 8 for Tiling, the
sign-in task installer and the [quick guide](output/pdf/Loupedeck%20CT%20-%20Quick%20Guide.pdf).

1. Exit Tiling so windows return to their original positions. Stop the bridge
   with `.\deck\control.ps1 Stop`, then choose **Quit hardware monitor** in the
   tray menu.
2. Run `git fetch origin tag ct-stable-v1` to retrieve the milestone.
   Save any local work and check `git status`. Move any `deck/config.local.json`
   override aside so the saved `deck/defaults.json` takes effect.
3. With a clean working tree, run `git switch -c restore-ct-stable-v1 ct-stable-v1`
   from the project root. Use a new branch name if that branch already exists.
4. On the original PC, keep the existing Python environment, Node dependencies
   and FrameView DLL. On a new checkout, follow the Windows setup
   and Gaming Mode build instructions. Machine-specific settings and the
   compiled DLL stay outside Git. Keep the Options+ background plugin switch off.
5. Run `.\scripts\install\install-ct-autostart.ps1` and sign in again, or
   run the **Hardware Bar CT** task in Task Scheduler to start immediately.

## LibreHardwareMonitor on Windows (CPU and SSD temperatures, power and fans)

Hardware Bar reads the P2 and T500 directly from Windows by model ID, even
when a drive has no letter. It checks composite temperature every five seconds
and activity on each poll. LHM supplies fallback readings for these drives,
the SATA temperatures and activity, and CPU package temperature and power.
It needs admin rights (CPU MSR access) and its HTTP remote server on port 8085.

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
| Charts | Tap a graph on the Charts page to open or close a chart |
| Brightness daemon | The CT sign-in launcher requests the current brightness. The client starts the daemon if needed, including on the first manual dial adjustment. |
| LibreHardwareMonitor   | Auto — the bar's Poller calls `schtasks /Run` the first time `localhost:8085` is unreachable    |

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
`cpu-temp`, `gpu`, `gpu-temp`, `ram`, `disk`, `disk-temps`, `net`,
`cpu-gpu`, `temps`). Window positions persist under `.charts/`
(gitignored). Log at `%TEMP%\hardware-bar-charts.log`.

On macOS the metric set is retuned for the unified SoC: `gpu-temp` and `disk`
(activity) are dropped (no discrete GPU temperature, no per-drive activity), the
`disk-temps`/`temps` charts track the single internal SSD, CPU charts use a
0–100% range (no Turbo), and the RAM range follows installed memory.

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
├── bar/                                       dashboard, floating bar and live charts
│   ├── dashboard.py                           Windows tray dashboard
│   ├── deck.py                                Windows CT startup and app profiles
│   ├── nvme.py                                Windows NVMe sensor queries
│   ├── __main__.py                            `python -m bar`
│   ├── main.py                                Qt UI, Poller, render (cross-platform)
│   ├── model.py                               Sample/DiskReading + LHM JSON parser (pure)
│   ├── sensors.py                             make_backend() -> Windows/Mac sensor backend
│   ├── _win.py                                PDH CPU + pynvml GPU + LHM HTTP + schtasks
│   ├── _mac.py                                psutil + IOHID temps + SMC fans + powermetrics
│   ├── iohid.py                               SoC/SSD temperature sensors (macOS, no sudo)
│   ├── smc.py                                 AppleSMC fan RPM (macOS, no sudo)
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
│   ├── launchers/                             Windows .bat launchers
│   │   └── mac/                               macOS launchers: run.command + *.sh wrappers
│   └── install/                               one-time installers
│       ├── register-lhm-task.bat / .ps1       admin on-demand task for LHM (Windows)
│       ├── install-powermetrics-daemon.sh     LaunchDaemon for GPU%/power (macOS)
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
