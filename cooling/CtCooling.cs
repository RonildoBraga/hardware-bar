using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;
using LibreHardwareMonitor.Hardware;

namespace HardwareBar.Cooling;

// Runs in the monitor process, independently of the USB bridge and of the
// WinForms event loop. Commands select a mode or step a bounded manual setting.
public static class CtCooling
{
    private static readonly object Gate = new();
    private static readonly Stopwatch Clock = Stopwatch.StartNew();
    public static long Now => Clock.ElapsedMilliseconds;
    private static CasePort _port;
    private static Reading _reading;
    private static FanWatch _watch;
    // The board exposes channel numbers only. Channel 2 may drive the radiator.
    private static readonly bool AllowFanStop = false;
    private static FanPolicy _policy = new(AllowFanStop);
    private static long _pulse, _lastCheck, _lastApply, _cooldown;
    private static string _message = "Starting";
    private static bool _conflict, _closed, _suspended, _owned, _restoring;
    private static int _readyCount;
    private static long _maxAge;
    private static int _gaps;
    internal static volatile string LastScan = "0,0,None,0";
    private static Profile? _selection;
    private static long _selectionAt;
    // A profile interrupted by a passing fault. The motherboard has control
    // until fresh readings and a live link return, then the profile resumes.
    private static Profile? _resume;
    private static int _resumeManual;
    private static long _resumeUntil;
    private const int ResumeMs = 60000;
    private const string Pipe = "hardware-bar-case-v2";

    public static int RunWatch() => FanWatch.Run();

    public static void Start()
    {
        new Thread(Loop) { IsBackground = true, Name = "Case fan supervision" }.Start();
        new Thread(Serve) { IsBackground = true, Name = "Local cooling profiles" }.Start();
    }

    internal static void Poll(IComputer pc, long started)
    {
        CasePort port = null;
        Reading next = null;
        try
        {
            if (pc != null)
            {
                port = new CasePort(pc);
                next = port.Snapshot(started);
            }
        }
        catch { /* Missing, renamed or disabled sensors cannot grant control. */ }
        lock (Gate)
        {
            if (_closed || _suspended) return;
            if (_owned && _port?.Control != port?.Control) Stop("Sensors changed");
            if (_restoring) return;
            long now = Now;
            if (_reading != null) _maxAge = Math.Max(_maxAge, now - _reading.Time);
            // A late sample can arrive between watchdog ticks. Account for
            // the gap before replacing the old reading, including in Auto.
            if (_reading?.Stale(now) == true || next?.Stale(now) == true)
            {
                _gaps++;
                _readyCount = 0;
                if (_policy.Mode != Profile.Auto) Stop("Stale sensors");
                else if (_message == "Auto" || _message == "Starting") _message = "Stale sensors";
                if (_restoring) return;
            }
            next?.Smooth(_reading);
            _reading = next;
            _port = port;
            _readyCount = next != null && _policy.SensorFault(next, Now) == null ? Math.Min(3, _readyCount + 1) : 0;
            // Clear only the transient data warning. Never replay a profile,
            // acknowledge a restore failure or dismiss a different fault.
            if (_readyCount == 3 && _message == "Stale sensors" && _policy.Mode == Profile.Auto &&
                !_owned && !_restoring && _selection == null) _message = "Auto";
        }
    }

    public static void Suspend(bool shutdown)
    {
        lock (Gate)
        {
            _closed |= shutdown;
            _suspended = true;
            Stop("Auto");
            _readyCount = 0;
            _reading = null;
        }
    }

    public static void Resume()
    {
        lock (Gate) { _suspended = false; _message = "Starting"; }
    }

    // Late data, a dropped link or an early pick pass by themselves. A fan,
    // pump, output or ownership fault needs a fresh choice from the user.
    private static bool Passing(string reason) => reason is "Stale sensors" or "No sensors" or
        "Check sensors" or "Link lost" or "Try again" or "Wait 2 sec";

    private static void Stop(string reason)
    {
        var wanted = _selection ?? _policy.Mode;
        if (!Passing(reason) || wanted == Profile.Boost) _resume = null;
        else if (wanted != Profile.Auto && _resume == null)
        {
            _resume = wanted;
            _resumeManual = _policy.Mode == Profile.Manual ? _policy.Manual : 30;
            _resumeUntil = Now + ResumeMs;
        }
        _selection = null;
        _policy = new FanPolicy(AllowFanStop);
        _message = reason;
        if (reason == "Stale sensors") _readyCount = 0;
        if (_watch != null) _cooldown = Now + 2000;
        try
        {
            if (_owned)
            {
                _restoring = true;
                _port.Control.SetDefault();
                // LHM's SetDefault has no success result. Confirm the chip's
                // mode and retry a missed bus lock before reporting Auto.
                if (!_port.Chip.CaseAutomatic(restore: true)) return;
                _owned = _restoring = false;
            }
        }
        catch { _restoring = _owned; }
        finally
        {
            _watch?.Dispose();
            _watch = null;
        }
    }

    private static bool OtherWriter()
    {
        foreach (string name in new[] { "FanControl", "FanControl.Service", "ASUSFanControlService", "ArgusMonitor", "SpeedFan" })
        {
            var processes = Process.GetProcessesByName(name);
            foreach (var process in processes) process.Dispose();
            if (processes.Length > 0) return true;
        }
        return false;
    }

    private static void Tick()
    {
        long now = Now;
        if (_restoring) { Stop(_message); return; }
        if (_closed || _suspended) return;
        if (_resume != null && _selection == null)
        {
            if (now >= _resumeUntil) _resume = null;
            else if (_readyCount == 3 && now >= _cooldown && now - _pulse <= FanPolicy.LeaseMs)
            {
                _selection = _resume;
                _selectionAt = now;
            }
        }
        if (_selection == null && _policy.Mode == Profile.Auto) return;
        if (_selection != null || now - _lastCheck >= 1000)
        {
            _conflict = OtherWriter();
            _lastCheck = now;
        }
        if (_selection != null)
        {
            if (now - _selectionAt > 1200) { Stop("Try again"); return; }
            if (now < _cooldown) { Stop("Wait 2 sec"); return; }
            if (_readyCount < 3 || _port == null)
            {
                Stop(_message == "Stale sensors" ? _message : "Check sensors");
                return;
            }
            _policy.Select(_selection.Value, now, _resume == null ? 30 : _resumeManual);
            _selection = _resume = null;
            _message = "";
        }
        string fault = _policy.Check(now, _pulse, _reading, _conflict);
        if (fault != null) { Stop(fault); return; }
        if (_watch == null)
        {
            if (_port.Control.ControlMode == ControlMode.Software || !_port.Chip.CaseAutomatic())
            { Stop("Other control"); return; }
            _watch = new FanWatch(now);
            _lastApply = 0;
        }
        if (!_watch.Ready(now)) return;
        if (_lastApply == _reading.Time) return;
        _lastApply = _reading.Time;
        if (!_owned && !_port.Chip.CaseAutomatic()) { Stop("Other control"); return; }
        int previous = _policy.Target;
        fault = _policy.Step(_reading);
        if (fault != null) { Stop(fault); return; }
        int target = _policy.Target;
        bool intentionalStop = AllowFanStop && _owned && _policy.Mode == Profile.Manual &&
                               _policy.Manual == 0 && _policy.Stopped;
        int minimum = _policy.Mode == Profile.Manual ? FanPolicy.RunMin : FanPolicy.Floor;
        if (!intentionalStop && (target < minimum || target > 100)) { Stop("Invalid level"); return; }
        if (target != previous)
        {
            _owned = true; // Even a failed write takes the release path.
            _port.Control.SetSoftware(target);
        }
    }

    private static void Loop()
    {
        while (true)
        {
            lock (Gate)
            {
                if (_closed) return;
                try { Tick(); }
                catch { Stop("Guard fault"); }
            }
            Thread.Sleep(150);
        }
    }

    private static string Exchange(int command)
    {
        lock (Gate)
        {
            long now = Now;
            if (_policy.Mode != Profile.Auto && now - _pulse > FanPolicy.LeaseMs)
                Stop("Link lost");
            if (command == 'A') Stop("Auto");
            else if (command != '.')
            {
                if (_closed || _suspended || _restoring)
                    Stop("Unavailable");
                else if (command == '+' || command == '-')
                {
                    // A stale step must never start or re-arm a session.
                    if (_owned && _selection == null) _policy.Adjust(command == '+');
                }
                else
                {
                    _selection = command switch {
                        'Q' => Profile.Quiet, 'B' => Profile.Balanced,
                        'X' => Profile.Boost, 'M' => Profile.Manual,
                        _ => null
                    };
                    _resume = null; // A new choice replaces the interrupted one.
                    if (_selection == null) Stop("Unavailable");
                    else _selectionAt = now;
                }
            }
            _pulse = now;
            // A fan or pump fault must show even while a profile waits to resume.
            string issue = _reading == null ? "Check sensors" : _reading.Fault(now);
            string state = _restoring ? "Restore error" : _suspended ? "Suspended" :
                _selection != null || (_watch != null && !_owned) ? "Starting" :
                _owned ? (_policy.Hot ? "High temp" : _policy.Limited ? "Heat guard" : "Active") :
                _resume != null && (issue == null || Passing(issue)) ? "Resuming" :
                issue ?? (_message == "Starting" && _readyCount == 3 ? "Auto" : _message);
            long seconds = Math.Max(0, (_policy.Expires - now + 999) / 1000);
            var mode = _selection ?? _resume ?? _policy.Mode;
            int manual = _resume == Profile.Manual ? _resumeManual : _policy.Manual;
            long age = _reading == null ? 0 : Math.Max(0, now - _reading.Time);
            return $"{mode}|{_policy.Target}|{seconds}|{state}|{manual}|{age},{_maxAge},{_gaps},{LastScan}\n";
        }
    }

    private static void Serve()
    {
        var acl = new PipeSecurity();
        acl.SetAccessRuleProtection(true, false);
        acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null),
            PipeAccessRights.FullControl, AccessControlType.Deny));
        acl.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User,
            PipeAccessRights.ReadWrite | PipeAccessRights.CreateNewInstance, AccessControlType.Allow));
        while (!_closed)
        {
            try
            {
                using var pipe = new NamedPipeServerStream(Pipe, PipeDirection.InOut, 1,
                    PipeTransmissionMode.Byte, PipeOptions.None, 128, 128, acl);
                pipe.WaitForConnection();
                try
                {
                    int b;
                    while ((b = pipe.ReadByte()) >= 0)
                    {
                        var response = Encoding.ASCII.GetBytes(Exchange(b));
                        pipe.Write(response, 0, response.Length);
                    }
                }
                finally
                {
                    lock (Gate)
                        if (_watch != null || _selection != null) Stop("Link lost");
                }
            }
            catch { Thread.Sleep(500); }
        }
    }
}
