using LibreHardwareMonitor.Hardware;

namespace HardwareBar.Cooling;

// Runs on the existing LHM update worker. Publish one snapshot as soon as
// all three required devices have been read, before slower unrelated I/O.
public sealed class CoolingScan
{
    private IComputer _pc;
    private long _start, _first, _published, _slowMs;
    private HardwareType _slowest;
    private int _seen;
    private const int Required = 1 | 2 | 4;

    public void Begin(IComputer pc)
    {
        _pc = pc;
        _start = CtCooling.Now;
        _first = _published = _slowMs = _seen = 0;
    }

    public void Updated(IHardware hardware, long started)
    {
        long elapsed = CtCooling.Now - started;
        if (elapsed >= _slowMs)
        {
            _slowMs = elapsed;
            _slowest = hardware.HardwareType;
        }
        if (_seen == Required) return;
        int part = hardware.Identifier.ToString() switch
        {
            "/lpc/nct6798d/0" => 1,
            "/intelcpu/0" => 2,
            "/gpu-nvidia/0" => 4,
            _ => 0
        };
        if (part == 0) return;
        if (_seen == 0) _first = started;
        _seen |= part;
        if (_seen != Required) return;
        // Keep the oldest required acquisition time, never the delivery time.
        CtCooling.Poll(_pc, _first);
        _published = CtCooling.Now;
    }

    public void End()
    {
        if (_seen != Required) CtCooling.Poll(null, 0);
        long elapsed = CtCooling.Now - _start;
        long cooling = _published == 0 ? 0 : _published - _start;
        CtCooling.LastScan = $"{cooling},{elapsed},{_slowest},{_slowMs}";
        _pc = null;
    }
}
