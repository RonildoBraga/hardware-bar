# Case fan control on Windows

[Button 2](../README.md#cooling) is the only page where the center wheel
selects cooling profiles. Start in Auto. Leave the firmware fan curve enabled
and keep other fan utilities closed. The PC does not need Fan Control for
operation or recovery.

## Scope and recovery

The controller runs inside the existing elevated LibreHardwareMonitor (LHM)
task. The Windows named pipe `hardware-bar-case-v2` is restricted to the
same local user. Other software running as that user can also select a
mode. The single-byte commands are A (Auto), Q (Quiet), B (Balanced),
X (Boost), M (Manual) and a heartbeat (`.`). Only an active Manual session
accepts speed steps (`+` and `-`). Clients cannot supply a device, register
or arbitrary output value. The HTTP server only serves sensor data via
`GET http://127.0.0.1:8085/data.json`.

* `CasePort.cs` checks the ASUS ROG STRIX B660-I GAMING WIFI, NCT6798D,
  channel 2, tachometer and sensor identities. Recheck the wiring after
  moving fans or replacing hardware. Only the case fan is writable through
  the CT. The AIO pump on channel 6 and GPU fans are monitors only.
* `CtCooling.cs` requires three healthy samples, automatic motherboard mode,
  no detected competing utility and an armed second process before takeover.
  It refuses stale data and watches for a case fan outside 250–3,500 rpm, a
  pump outside 1,000–5,000 rpm or 80–100% duty, and three consecutive duty
  readings more than four percentage points from target. A pump warning
  releases the case fan. The pump setting itself belongs to the motherboard.
* `FanPolicy.cs` uses the higher of CPU package temperature and GPU core
  temperature plus 5 °C. The CPU side is a running average with an
  eight-second time constant, because the package reading jumps 10–15 °C
  for a second at a time under ordinary load. Quiet and Balanced use a 20% minimum. The motherboard
  can run lower in Auto. Normal increases are limited to eight percentage
  points per sample above the minimum. Decreases wait five seconds and fall
  by up to three points per sample. Quiet and Balanced ignore drops of two
  points or less.
* The curves, by that temperature:

  | °C | 50 | 60 | 70 | 80 | 85 | 90 |
  |---|---|---|---|---|---|---|
  | Quiet | 20% | 22% | 28% | 38% | 60% | 100% |
  | Balanced | 25% | 32% | 45% | 62% | 80% | 100% |

* Manual starts at 30%. The wheel moves in five-point steps. Channel 2's
  saved calibration reports a 6% stop and 9% start. The installed build
  uses 10–100% because the wiring behind the channel is unidentified.
  The separate stop and restart path is exercised only in simulation.
  Zero RPM is a fault on this installation.
* Manual allows less than 20% after ten seconds at or below 55 °C CPU and
  50 °C GPU. A CPU reading of 60 °C or GPU reading of 55 °C restores the
  20% floor. The minimum then rises linearly from 80 °C average CPU or 70 °C
  GPU to 100% at 90 °C or 80 °C. The higher of the manual request and
  thermal minimum wins. Manual drops to a lower setting by up to 12 points
  per sample, waiting five seconds first only if heat had raised the speed.
* During an active profile, full speed follows immediately from a CPU average
  of 90 °C, three seconds of CPU readings at 95 °C or more, or a GPU at 80 °C.
  Averages must fall below 82 °C CPU and readings below 73 °C GPU before
  normal ramp-down. These are local policy choices. Boost requests full
  speed for up to 60 seconds and then releases to Auto.
* The bridge closes its connection on stale dashboard data or loss of USB.
  The monitor requests Auto on a broken pipe, three seconds without a
  heartbeat or fresh readings, faults, sleep, reset and normal exit. It
  checks the chip mode after release.
* Late readings, a dropped link or a choice made before readings are ready
  release the fan and hold the profile for up to 60 seconds. It resumes only
  after three healthy samples with a live link. A fan or pump fault shows
  ahead of the "Resuming" status. Boost never resumes. Choosing
  Auto, sleep, shutdown and any fan, pump, output or ownership fault clear the
  held profile. Selections are never saved to disk.
* `FanWatch.cs` runs in a child process while a profile is in use. It saves
  the original automatic settings before the first write and checks or
  restores them on parent exit or after three seconds of silence.

### Diagnosing stale readings

`CoolingScan.cs` publishes one snapshot when the motherboard chip, CPU and
GPU have all refreshed in the same LHM pass. The oldest required device's
start time determines the age. The controller can use the snapshot while
the same worker continues with storage and network checks. An incomplete
pass invalidates the snapshot.

If readings exceed three seconds, the controller releases any override.
Three consecutive healthy samples resume the held profile. A bad
sample restarts the count. A failed return to motherboard control takes
priority over resuming.

The LibreHardwareMonitor task runs at scheduler priority 3 (above normal). At the scheduler
default of 7 it runs below normal, and a busy CPU can delay the sensor reads past the
limit. Run `scripts\install\register-lhm-task.bat` again to update an existing task.
The CT sign-in task uses priority 5 (normal) so heartbeats arrive on time.

In `%TEMP%\hardware-bar-ct-status.json`, `fanSensors` contains the sample age
at the last reply (`ageMs`), the highest age seen at a subsequent poll
(`peakAgeMs`) and the number of late polls (`gaps`) since monitor startup.
`coolingMs` measures time to publish and `scanMs` measures the full pass.
`slowest` and `slowestMs` identify the longest device update in the last
completed pass. These fields are optional diagnostics in the v2 reply.

Each change of mode, guard state or manual setting is written with its time, fan level and
temperatures to `%TEMP%\hardware-bar-ct-session.log`. The bridge starts a new log on launch.

### Recovery limits

The process checks cover known fan utilities. They cannot exclude every
other hardware writer. The watchdog still requires a functioning OS, driver
and motherboard bus. Simultaneous process failure or a system lockup can
prevent recovery. If automatic control cannot be confirmed, stop demanding
work and check fan speed and the firmware settings before continuing.

## Rebuild and rollback

Use Git, Python and the .NET 10 SDK on Windows. Choose a new work directory.
The build script fetches [LHM v0.9.6](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/3d331e3370efb858411f19511373eff65a218701),
verifies the revision and applies the local changes, including the handoff
order from [#2549](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/pull/2549).
It builds x64 .NET Framework 4.7.2 with System.Text.Json 10.0.16. It does
not install or launch anything on the hardware.

```powershell
$work = Join-Path $env:TEMP ("ct-cooling-" + [guid]::NewGuid())
.\.venv\Scripts\python.exe .\cooling\build.py $work
pwsh -NoProfile -File .\tests\test-lhm-handoff.ps1 -Library "$work\build\LibreHardwareMonitorLib.dll"
pwsh -NoProfile -File .\tests\test-fan-policy.ps1
pwsh -NoProfile -File .\tests\test-cooling-samples.ps1
pwsh -NoProfile -File .\tests\test-fan-watch.ps1
```

For the matching 0.9.6 Windows installation, deploy the six files below as
one set from the reviewed build. Select Auto and verify fan response first.
Stop the bridge and dashboard to prevent relaunch, then exit LHM from the
tray. Back up the current files and `LibreHardwareMonitor.config` before a
change. Keep the existing driver, task and remaining dependencies.

* `LibreHardwareMonitor.exe` and `LibreHardwareMonitorLib.dll`
* `Microsoft.Bcl.AsyncInterfaces.dll` and `System.IO.Pipelines.dll`
* `System.Text.Encodings.Web.dll` and `System.Text.Json.dll`

The installed binaries and rollback copies are local to this PC outside Git.
Use the same shutdown steps before restoring files to
`vendor/LibreHardwareMonitor/`. Keep each build's executable, library and
configuration together. Restart monitoring and verify fresh readings and
automatic fan response.

* `vendor/lhm-rollback-ct-cooling7/` restores the build that hid a fan or pump
  fault behind "Resuming" for up to a minute.
* `vendor/lhm-rollback-ct-cooling6/` restores the build with the louder Quiet
  and Balanced curves.
* `vendor/lhm-rollback-ct-cooling5/` restores the build that lowered a manual
  speed slowly.
* `vendor/lhm-rollback-ct-cooling4/` restores the build that judged heat on
  single readings and dropped the profile after a late one.
* `vendor/lhm-rollback-ct-cooling3/` restores the build with pump checks
  that published cooling readings at the end of each full scan.
* `vendor/lhm-rollback-ct2549/` contains the six matching files and saved
  configuration for the earlier build without CT control or local read-only
  HTTP restrictions. Review its web server binding and access before
  starting it.

The original channel calibration is archived locally in
`vendor/fan-calibration/FanControl-265.json`. The controller has no runtime
dependency on that file or Fan Control.
