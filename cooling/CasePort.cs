// Compiled into LibreHardwareMonitorLib 0.9.6. Only the configured NCT6798D
// channel is eligible. All writes use LHM's own control and restore routines.
using System;
using System.Linq;
using LibreHardwareMonitor.Hardware;
using LibreHardwareMonitor.Hardware.Motherboard;
using LibreHardwareMonitor.Hardware.Motherboard.Lpc;

namespace LibreHardwareMonitor.Hardware.Motherboard
{
    internal sealed partial class SuperIOHardware
    {
        internal Nct677X CaseChip => _superIO as Nct677X;
    }
}

namespace LibreHardwareMonitor.Hardware.Motherboard.Lpc
{
    internal partial class Nct677X
    {
        internal long CasePoll;
        private const int Case = 1; // LHM index 1 = Fan #2

        // Never take over a channel which is already in manual mode.
        // The second process saves its own copy before the first software
        // write. It never accepts a requested duty or register from a client.
        internal bool CaseAutomatic(bool save = false, bool restore = false)
        {
            if (Chip != Chip.NCT6798D || !_isNuvotonVendor || !Mutexes.WaitIsaBus(150))
                return false;
            try
            {
                byte mode = ReadByte(FAN_CONTROL_MODE_REG[Case]);
                if (mode == 0xff) return false;
                if (restore && _restoreDefaultFanControlRequired[Case])
                {
                    if ((mode & 0x70) == 0)
                    {
                        RestoreDefaultFanControl(Case);
                        mode = ReadByte(FAN_CONTROL_MODE_REG[Case]);
                        if (mode != _initialFanControlMode[Case])
                        {
                            _restoreDefaultFanControlRequired[Case] = true;
                            return false;
                        }
                    }
                    // An already-automatic board must not be rewritten on close.
                    _restoreDefaultFanControlRequired[Case] = false;
                }
                if ((mode & 0x70) == 0) return false;
                if (save)
                {
                    SaveDefaultFanControl(Case);
                    if (_initialFanControlMode[Case] != mode)
                    {
                        _restoreDefaultFanControlRequired[Case] = false;
                        return false;
                    }
                }
                return true;
            }
            finally { Mutexes.ReleaseIsaBus(); }
        }
    }
}

namespace HardwareBar.Cooling
{
    internal sealed class CasePort
    {
        internal const string Channel = "/lpc/nct6798d/0/control/1";
        internal readonly Nct677X Chip;
        internal readonly IControl Control;
        private readonly ISensor _fan, _pump, _pumpLevel, _level, _cpu, _gpu;

        private static ISensor Find(IHardware device, string id, string name, SensorType type)
        {
            return device.Sensors.Single(s => s.Identifier.ToString() == id &&
                s.Name == name && s.SensorType == type);
        }

        internal CasePort(IComputer pc, bool backup = false)
        {
            var devices = pc.Hardware;
            var board = devices.OfType<Motherboard>().Single();
            if (board.Manufacturer != Manufacturer.ASUS || board.SMBios.Board?.ProductName != "ROG STRIX B660-I GAMING WIFI")
                throw new InvalidOperationException("Unknown board");
            var io = board.SubHardware.OfType<SuperIOHardware>().Single(h => h.Identifier.ToString() == "/lpc/nct6798d/0");
            Chip = io.CaseChip ?? throw new InvalidOperationException("No case chip");
            if (backup) return;
            _level = Find(io, Channel, "Fan #2", SensorType.Control);
            Control = _level.Control ?? throw new InvalidOperationException("No fan control");
            _fan = Find(io, "/lpc/nct6798d/0/fan/1", "Fan #2", SensorType.Fan);
            _pump = Find(io, "/lpc/nct6798d/0/fan/5", "Fan #6", SensorType.Fan);
            _pumpLevel = Find(io, "/lpc/nct6798d/0/control/5", "Fan #6", SensorType.Control);
            _cpu = Find(devices.Single(h => h.Identifier.ToString() == "/intelcpu/0"),
                "/intelcpu/0/temperature/14", "CPU Package", SensorType.Temperature);
            _gpu = Find(devices.Single(h => h.Identifier.ToString() == "/gpu-nvidia/0"),
                "/gpu-nvidia/0/temperature/0", "GPU Core", SensorType.Temperature);
        }

        internal Reading Snapshot(long start)
        {
            // A successful tree traversal alone is insufficient. Each required
            // sensor and the LPC poll must have updated during this pass.
            float Read(ISensor s) => s is Sensor actual && actual.CaseUpdated >= start
                ? s.Value ?? float.NaN : float.NaN;
            if (Chip.CasePoll < start) return null;
            return new Reading { Time = start, Cpu = Read(_cpu), Gpu = Read(_gpu),
                Rpm = Read(_fan), Pump = Read(_pump), PumpDuty = Read(_pumpLevel), Duty = Read(_level) };
        }
    }
}
