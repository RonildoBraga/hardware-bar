// No hardware access. Times are milliseconds from the host's monotonic clock.
using System;

namespace HardwareBar.Cooling;

internal enum Profile { Auto, Quiet, Balanced, Boost, Manual }

internal sealed class Reading
{
    internal const int MaxAgeMs = 3000;
    internal long Time;
    internal float Cpu, Gpu, Rpm, Pump, PumpDuty, Duty;
    private const double SmoothMs = 8000;
    private float? _average;
    // CPU package temperature jumps 10-15 C for a second at a time. A fan
    // cannot follow that, so levels use the running average instead.
    internal float CpuAverage => _average ?? Cpu;

    internal void Smooth(Reading previous)
    {
        if (previous == null || float.IsNaN(previous.CpuAverage)) return;
        long elapsed = Time - previous.Time;
        if (elapsed <= 0 || elapsed > 10000) return;
        _average = previous.CpuAverage + (float)((Cpu - previous.CpuAverage) *
            (1 - Math.Exp(-elapsed / SmoothMs)));
    }

    internal bool Stale(long now) => now < Time || now - Time > MaxAgeMs;

    internal string Fault(long now, bool allowCoast = false)
    {
        if (Stale(now)) return "Stale sensors";
        if (!(Cpu > 0 && Cpu <= 125 && Gpu > 0 && Gpu <= 125 &&
              Duty >= 0 && Duty <= 100)) return "Check sensors";
        if (!(Rpm >= (allowCoast ? 0 : 250) && Rpm <= 3500)) return "Check fan";
        if (!(Pump >= 1000 && Pump <= 5000 && PumpDuty >= 80 && PumpDuty <= 100)) return "Check pump";
        return null;
    }
}

internal sealed class FanPolicy
{
    internal const int Floor = 20;  // ~724 rpm measured on this fan.
    // Channel 2 calibration: stop at 6%, start at 9%. Skip this band.
    internal const int RunMin = 10;
    internal const int BoostMs = 60000;
    internal const int LeaseMs = 3000;
    internal Profile Mode { get; private set; }
    internal int Target { get; private set; }
    internal int Manual { get; private set; }
    internal bool Limited { get; private set; }
    internal long Expires { get; private set; }
    internal bool Hot { get; private set; }
    internal bool Stopped => _lastSample >= 0 && Target == 0;
    internal bool Restarting => _restartAt >= 0;
    private long _restartAt = -1, _coolSince = -1;
    private bool _cool;
    private readonly bool _allowFanStop;
    private long _lastSample = -1, _fallSince = -1, _peakSince = -1;
    private int _mismatches;
    private bool _guarded;

    // Calibration establishes what the motor can do, not what it cools.
    // Do not enable stop for an unidentified fan, hub or radiator circuit.
    internal FanPolicy(bool allowFanStop = false) => _allowFanStop = allowFanStop;

    // This CPU averages 70-85 C under ordinary load, where the motherboard runs
    // the fan at about 18-36%. Quiet stays near that and only climbs steeply
    // above 80 C. These are choices for this machine, not component limits.
    // The GPU reaches the same duty five degrees sooner.
    internal static int Curve(Profile mode, float cpu, float gpu)
    {
        if (mode == Profile.Boost) return 100;
        var points = mode switch
        {
            Profile.Quiet => new[] {20, 20, 22, 28, 38, 60, 100},
            Profile.Balanced => new[] {20, 25, 32, 45, 62, 80, 100},
            _ => throw new ArgumentOutOfRangeException(nameof(mode))
        };
        int[] degrees = {40, 50, 60, 70, 80, 85, 90};
        double heat = Math.Max(cpu, gpu + 5);
        if (heat <= degrees[0]) return points[0];
        for (int i = 1; i < degrees.Length; i++)
            if (heat <= degrees[i])
                return points[i-1] + (int)Math.Ceiling((points[i] - points[i-1]) *
                    (heat - degrees[i-1]) / (degrees[i] - degrees[i-1]));
        return 100;
    }

    internal void Select(Profile profile, long now, int manual = 30)
    {
        if (profile == Mode) return; // A heartbeat cannot extend a boost.
        Mode = profile;
        Manual = profile == Profile.Manual ? manual : 0;
        Limited = false;
        Expires = profile == Profile.Boost ? now + BoostMs : 0;
        _fallSince = -1;
    }

    // Only a confirmed Manual session accepts steps. No client supplies PWM.
    internal void Adjust(bool up)
    {
        if (Mode != Profile.Manual) return;
        int next = Math.Min(100, Math.Max(_allowFanStop ? 0 : RunMin, Manual + (up ? 5 : -5)));
        Manual = next == 5 ? (up ? RunMin : 0) : next;
    }

    internal string SensorFault(Reading sample, long now)
    {
        // A zero command is distinct from an uninitialized target. Never
        // exempt an uncommanded stall, an absent tach or a failed restart.
        bool coasting = (Stopped && sample.Duty <= 1) ||
                        (Restarting && now - _restartAt < 3000);
        return sample.Fault(now, coasting);
    }

    internal string Check(long now, long pulse, Reading sample, bool conflict)
    {
        if (Mode == Profile.Auto) return "Auto";
        if (now < pulse || now - pulse > LeaseMs) return "Link lost";
        if (conflict) return "Other control";
        if (sample == null) return "No sensors";
        string fault = SensorFault(sample, now);
        if (fault != null) return fault;
        if (Mode == Profile.Boost && now >= Expires) return "Auto";
        return null;
    }

    // Called once per new sensor poll. A missed acknowledgement never leads
    // to an unbounded stream of writes fighting another fan utility.
    internal string Step(Reading sample)
    {
        if (sample.Time <= _lastSample) return null;
        bool first = _lastSample < 0, stopped = Stopped;
        _lastSample = sample.Time;
        if (!first && Math.Abs(sample.Duty - Target) > (stopped ? 1 : 4))
        {
            if (++_mismatches >= 3) return "Level mismatch";
        }
        else _mismatches = 0;
        // Full speed needs sustained heat, or a CPU held close to its 100 C limit.
        if (sample.Cpu < 95) _peakSince = -1;
        else if (_peakSince < 0) _peakSince = sample.Time;
        Hot = sample.CpuAverage >= 90 || sample.Gpu >= 80 ||
              (_peakSince >= 0 && sample.Time - _peakSince >= 3000) ||
              (Hot && (sample.CpuAverage >= 82 || sample.Gpu >= 73));
        float heat = Math.Max(sample.Cpu, sample.Gpu + 5);
        if (heat >= 60) _cool = false;
        if (heat > 55) _coolSince = -1;
        else if (_coolSince < 0) _coolSince = sample.Time;
        else if (sample.Time - _coolSince >= 10000) _cool = true;
        // The manual setting stands until the PC is actually hot. From there its
        // minimum rises from 20% at 80/70 C (CPU/GPU) to 100% at 90/80 C.
        float strain = Math.Max(sample.CpuAverage, sample.Gpu + 10);
        int minimum = Hot ? 100 : _cool ? (_allowFanStop ? 0 : RunMin) :
            Math.Min(100, Floor + (int)Math.Ceiling(Math.Max(0, strain - 80) * 8));
        Limited = Mode == Profile.Manual && Manual < minimum;
        int desired = Mode == Profile.Manual ? Math.Max(Manual, minimum) : Curve(Mode, sample.CpuAverage, sample.Gpu);
        int previous = first ? (int)Math.Ceiling(sample.Duty) : Target;
        if (stopped && desired > 0) _restartAt = sample.Time;
        if (Restarting && sample.Time - _restartAt >= 2000 && sample.Rpm >= 250)
            _restartAt = -1;
        if (Restarting) desired = Math.Max(30, desired);
        int floor = Mode == Profile.Manual && _cool ? RunMin : Floor;
        // A manual level is a direct request, so drop to it within seconds.
        // Wait first only after heat raised it, so the guard cannot hunt.
        bool manual = Mode == Profile.Manual;
        if (Hot || Limited) _guarded = true;
        int wait = manual && !_guarded ? 0 : 5000, fall = manual ? 12 : 3;
        if (Hot || Mode == Profile.Boost)
        {
            Target = 100;
            _fallSince = -1;
        }
        else if (desired >= previous - (Mode == Profile.Manual ? 0 : 2))
        {
            _fallSince = -1;
            if (!Hot && !Limited) _guarded = false;
            Target = stopped && desired == 0 ? 0 :
                Math.Max(Restarting ? 30 : floor, Math.Min(previous + 8, Math.Max(previous, desired)));
        }
        else
        {
            if (_fallSince < 0) _fallSince = sample.Time;
            Target = sample.Time - _fallSince >= wait ? Math.Max(previous - fall, desired) : previous;
            if (desired == 0 && Target < RunMin) Target = 0;
        }
        return null;
    }
}
