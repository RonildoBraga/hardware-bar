#requires -Version 7.3
# Exercise the real watchdog loop in a disposable process. The test compiles
# only FanWatch and simulated hardware, and cannot connect to a live monitor.
param([switch]$Child)
$ErrorActionPreference = 'Stop'
if ($Child) {
    $watch = Get-Content -Raw -LiteralPath "$PSScriptRoot\..\cooling\FanWatch.cs"
    # Use a block namespace so the stand-in Computer can share this compilation.
    $watch = $watch.Replace('namespace HardwareBar.Cooling;', 'namespace HardwareBar.Cooling {')
    Add-Type -TypeDefinition ($watch + [Environment]::NewLine + @'
public static class CtCooling {
    static readonly Stopwatch Timer = Stopwatch.StartNew();
    internal static long Now => Timer.ElapsedMilliseconds;
    public static int TestWatch() => FanWatch.Run();
}
internal sealed class CasePort {
    public CasePort(Computer computer, bool backup) {
        if (!backup || !computer.IsMotherboardEnabled) throw new Exception();
    }
    public CasePort Chip => this;
    private bool saved;
    private int tries;
    public bool CaseAutomatic(bool save = false, bool restore = false) {
        if (save && !saved && !restore) return saved = true;
        if (!restore || !saved || save) throw new Exception();
        if (++tries == 1) return false; // First bus lock missed.
        Console.WriteLine("restored");
        return true;
    }
}
}
namespace LibreHardwareMonitor.Hardware {
    internal sealed class Computer {
        public bool IsMotherboardEnabled;
        public void Open() {}
        public void Close() {}
    }
}
'@)
    exit [HardwareBar.Cooling.CtCooling]::TestWatch()
}

foreach ($scenario in 'exit','freeze') {
    $info = [Diagnostics.ProcessStartInfo]::new((Join-Path $PSHOME 'pwsh.exe'))
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    foreach ($arg in '-NoProfile','-NonInteractive','-File',$PSCommandPath,'-Child') {
        $info.ArgumentList.Add($arg)
    }
    $process = [Diagnostics.Process]::Start($info)
    try {
        $ready = $process.StandardOutput.ReadLineAsync()
        if (!$ready.Wait(10000) -or $ready.Result -ne 'ready') { throw 'Failed to arm mock watchdog' }
        $process.StandardInput.WriteLine('.')
        if ($scenario -eq 'exit') {
            $process.StandardInput.Close()
            $limit = 2500
        } else {
            # Keep the parent pipe open and stop sending heartbeats.
            if ($process.WaitForExit(2000)) { throw 'Early timeout' }
            $limit = 3500
        }
        if (!$process.WaitForExit($limit) -or $process.ExitCode -ne 0 -or
            $process.StandardOutput.ReadToEnd().Trim() -ne 'restored') {
            throw "No verified mock restore after host $scenario"
        }
        Write-Output "Watchdog restored simulated control after host $scenario"
    } finally {
        if (!$process.HasExited) { $process.StandardInput.Close(); $null = $process.WaitForExit(5000) }
        $process.Dispose()
    }
}
