#requires -Version 7.3
# Use the real scan, policy, handoff and status logic with a deterministic
# clock and stand-ins for all hardware, watchdog and pipe I/O.
$ErrorActionPreference = 'Stop'
$base = "$PSScriptRoot\..\cooling"
$sources = foreach ($name in 'FanPolicy','CoolingScan','CtCooling') {
    $code = Get-Content -Raw -LiteralPath "$base\$name.cs"
    if ($name -eq 'CtCooling') {
        $code = $code.Substring(0,$code.IndexOf('    private static void Serve()'))
        $code = $code.Remove($code.IndexOf('    private static bool OtherWriter()'),
            $code.IndexOf('    private static void Tick()') - $code.IndexOf('    private static bool OtherWriter()'))
        $code = $code.Replace('=> Clock.ElapsedMilliseconds;', '{ get; set; }')
        $code = $code.Replace('public static class CtCooling','public static partial class CtCooling')
        $code += '    private static void Serve() {} private static bool OtherWriter() => false; }'
    }
    'namespace HardwareBar.Cooling {' + $code.Replace('namespace HardwareBar.Cooling;', '') + '}'
}
$test = @'
namespace LibreHardwareMonitor.Hardware {
    internal enum ControlMode { Default, Software }
    public enum HardwareType { SuperIO, Cpu, GpuNvidia, Storage }
    public interface IComputer {}
    public class IHardware {
        public string Identifier = "";
        public HardwareType HardwareType;
    }
}
namespace HardwareBar.Cooling {
    using System;
    using LibreHardwareMonitor.Hardware;
    internal sealed class FanWatch {
        internal FanWatch(long now) {}
        internal static int Run() => 0;
        internal bool Ready(long now) => true;
        internal void Dispose() {}
    }
    internal sealed class CasePort : IComputer {
        internal static int Released, Written;
        internal static bool Verified = true, BadPump;
        internal CasePort(IComputer pc) {}
        internal static readonly CasePort Device = new(null);
        internal CasePort Control => Device;
        internal CasePort Chip => Device;
        internal ControlMode ControlMode => ControlMode.Default;
        internal void SetDefault() => Released++;
        internal void SetSoftware(int level) => Written++;
        internal bool CaseAutomatic(bool restore = false) => !restore || Verified;
        internal Reading Snapshot(long started) => new Reading {
            Time=started, Cpu=43, Gpu=48, Rpm=800, Pump=2400, PumpDuty=BadPump?70:80, Duty=25
        };
    }
    public static partial class CtCooling {
        static void Check(bool ok, string reason) {
            if (!ok) throw new Exception(reason);
        }
        static void Sample(long at) {
            Now=at;
            Poll(CasePort.Device, at);
        }
        static bool Status(string state) => Exchange('.').Split('|')[3]==state;
        public static void TestSamples() {
            var scan = new CoolingScan();
            Now=1000;
            scan.Begin(CasePort.Device);
            scan.Updated(new IHardware {Identifier="/lpc/nct6798d/0"}, Now);
            scan.Updated(new IHardware {Identifier="/intelcpu/0"}, Now);
            Check(_reading==null,"must wait for all three devices");
            Now=1100;
            scan.Updated(new IHardware {Identifier="/gpu-nvidia/0"}, Now);
            Check(_reading.Time==1000 && _readyCount==1,"publish early using oldest time");
            Now=2500;
            scan.Updated(new IHardware {Identifier="/ssd/1", HardwareType=HardwareType.Storage},1100);
            scan.End();
            Check(_readyCount==1 && LastScan=="100,1500,Storage,1400","slow storage cannot republish");
            Sample(3000); Sample(4000);
            Check(Status("Auto"),"healthy startup");
            Exchange('M'); Tick();
            Check(Status("Active") && CasePort.Written==1,"simulated takeover");
            Now=7000; Check(Status("Active"),"at boundary");
            Now=7001; Tick();
            Check(Status("Resuming") && _policy.Mode==Profile.Auto && CasePort.Released==1,"timely release");
            Sample(7100); Sample(8100); Tick();
            Check(Status("Resuming") && CasePort.Written==1,"two readings insufficient");
            CasePort.BadPump=true; Sample(9100); Tick();
            Check(Status("Check pump") && CasePort.Written==1,"a pump fault shows and blocks the resume");
            CasePort.BadPump=false; Sample(10100); Sample(11100); Tick();
            Check(Status("Resuming") && CasePort.Written==1,"recovery must be consecutive");
            Sample(12100); Tick();
            Check(Status("Active") && _policy.Mode==Profile.Manual && CasePort.Written==2,"resumes the chosen mode");
            Exchange('+'); Exchange('+');
            Check(_policy.Manual==40,"manual level");
            Now=15000; Exchange('.');
            Sample(15200);
            Check(Status("Resuming") && CasePort.Released==2 && _readyCount==1,"gap between ticks");
            Check(Exchange('.').Split('|')[0]=="Manual" && Exchange('.').Split('|')[4]=="40","reports the held choice");
            Sample(16200); Sample(17200); Tick();
            Check(Status("Active") && _policy.Manual==40 && CasePort.Written==3,"resumes the manual level");
            // A dead link never resumes by itself, and a held choice expires.
            Stop("Link lost");
            Sample(21000); Tick(); Check(CasePort.Written==3,"no resume without a link");
            Now=17200+60000; for(int i=0;i<4;i++) { Sample(Now+1000); Tick(); }
            Exchange('.'); Tick();
            Check(_resume==null && _policy.Mode==Profile.Auto && CasePort.Written==3,"held choice expires");
            // Auto cancels a held choice, and a real fault never holds one.
            Exchange('B'); Tick(); Check(Status("Active"),"explicit selection");
            Stop("Stale sensors"); Exchange('A');
            for(int i=0;i<4;i++) { Sample(Now+1000); Exchange('.'); Tick(); }
            Check(Status("Auto") && _resume==null,"Auto cancels");
            Exchange('B'); Tick(); Check(Status("Active"),"selection after Auto");
            Stop("Level mismatch"); Check(_resume==null && Status("Level mismatch"),"real fault releases for good");
            Exchange('A');
            for(int i=0;i<4;i++) { Sample(Now+1000); Exchange('.'); Tick(); }
            // An early pick waits for readings instead of being dropped.
            _readyCount=2; Exchange('Q'); Tick();
            Check(Status("Resuming"),"early pick waits");
            Sample(Now+1000); Tick(); Check(Status("Active") && _policy.Mode==Profile.Quiet,"early pick applies");
            Stop("Auto"); Now=0; _reading=null; _cooldown=0; _message="Link lost"; _readyCount=0; _pulse=0;
            Sample(21500); Sample(22500); Sample(23500);
            Check(Status("Link lost"),"do not erase unrelated warnings");
            Exchange('A'); Exchange('Q'); Tick();
            CasePort.Verified=false;
            Now=26500; Exchange('.'); Now=26501; Tick();
            Sample(27000); Sample(28000); Sample(29000);
            Check(Status("Restore error"),"unverified restore remains visible");
            CasePort.Verified=true; Tick();
            Check(Status("Resuming"),"held choice survives a verified restore");
            Exchange('A');
            scan.Begin(CasePort.Device); scan.End();
            Check(Status("Check sensors") && _readyCount==0,"incomplete scan invalidates readings");
        }
    }
}
'@
Add-Type -TypeDefinition (($sources -join [Environment]::NewLine) + $test)
[HardwareBar.Cooling.CtCooling]::TestSamples()
Write-Output 'Cooling scan, stale cutoff, recovery and fault priority passed with simulated hardware'
