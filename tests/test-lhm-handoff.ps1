#requires -Version 7.3
<#
Exercise the installed LHM library with a simulated NCT6798D. No Computer,
hardware driver, running LHM instance or HTTP endpoint is opened. Test each
candidate DLL in a fresh pwsh process so assemblies cannot be reused.
#>
param(
    [string]$Library = (Join-Path $PSScriptRoot '..\vendor\LibreHardwareMonitor\LibreHardwareMonitorLib.dll')
)
$ErrorActionPreference = 'Stop'
$path = (Resolve-Path -LiteralPath $Library).Path
$assembly = [Reflection.Assembly]::LoadFrom($path)
if ($assembly.Location -ne $path) { throw 'Run in a fresh pwsh process to load the requested build.' }

# Substitute only the chip and settings store. LHM handles sensor creation,
# SetSoftware, mode changes, conversion to PWM bytes and SetDefault itself.
Add-Type -ReferencedAssemblies 'System.Reflection.DispatchProxy','System.Collections' -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Reflection;
public class FanCapture : DispatchProxy {
    public readonly List<string> Calls = new List<string>();
    public readonly Dictionary<string,string> Settings = new Dictionary<string,string>();
    protected override object Invoke(MethodInfo m, object[] args) {
        switch(m.Name) {
            case "get_Chip": return Enum.Parse(m.ReturnType, "NCT6798D");
            case "get_Controls": case "get_Fans": return new float?[7];
            case "get_Temperatures": case "get_Voltages": return new float?[0];
            case "SetControl": Calls.Add(args[0]+"="+(args[1] ?? "default")); return null;
            case "GetValue": return Settings.TryGetValue((string)args[0], out var value) ? value : args[1];
            case "SetValue": Settings[(string)args[0]]=(string)args[1]; return null;
            case "Contains": return Settings.ContainsKey((string)args[0]);
            case "Remove": Settings.Remove((string)args[0]); return null;
            default: throw new NotSupportedException(m.Name);
        }
    }
}
'@

$chipType = $assembly.GetType('LibreHardwareMonitor.Hardware.Motherboard.Lpc.ISuperIO', $true)
$storeType = $assembly.GetType('LibreHardwareMonitor.Hardware.ISettings', $true)
$boardType = $assembly.GetType('LibreHardwareMonitor.Hardware.Motherboard.SuperIOHardware', $true)
$manufacturer = [LibreHardwareMonitor.Hardware.Motherboard.Manufacturer]::ASUS
$model = [LibreHardwareMonitor.Hardware.Motherboard.Model]::Unknown
$sensor = '/lpc/nct6798d/0/control/1'
$failed = 0
foreach ($start in 'unset', '0', '10', '20', '80') {
    $chip = [Reflection.DispatchProxy]::Create($chipType, [FanCapture])
    $store = [Reflection.DispatchProxy]::Create($storeType, [FanCapture])
    if ($start -ne 'unset') {
        $store.Settings["$sensor/control/value"] = $start
        $store.Settings["$sensor/control/mode"] = [string][int][LibreHardwareMonitor.Hardware.ControlMode]::Default
    }
    $board = $boardType.GetConstructors()[0].Invoke(@($null, $chip, $manufacturer, $model, $store, 0))
    $channel = $board.Sensors | Where-Object { $_.Identifier.ToString() -eq $sensor }
    if ($channel.Name -ne 'Fan #2' -or !$channel.Control) { throw 'Unexpected sensor layout' }
    # A saved Default mode can request a restore during initialization.
    if (@($chip.Calls | Where-Object { $_ -ne '1=default' }).Count) { throw 'Unexpected startup write' }
    $chip.Calls.Clear()
    $channel.Control.SetSoftware(20)
    $channel.Control.SetSoftware(40)
    $channel.Control.SetDefault()
    $channel.Control.SetSoftware(20)
    $channel.Control.SetDefault()
    $trace = $chip.Calls -join ', '
    # The driver takes 0..255, so 20% is 51 and 40% is 102. No stale
    # command is acceptable, even when it is nonzero or on a later handoff.
    $passed = $trace -eq '1=51, 1=102, 1=default, 1=51, 1=default'
    if (!$passed) { $failed++ }
    Write-Output "Initial $start, pass=$passed, channel=byte sequence [$trace]"
}
if ($failed) { throw "$failed handoff traces contained unexpected writes" }

if ($assembly.GetType('HardwareBar.Cooling.CtCooling')) {
    $chip = [Reflection.DispatchProxy]::Create($chipType, [FanCapture])
    $store = [Reflection.DispatchProxy]::Create($storeType, [FanCapture])
    $oldMode = [string][int][LibreHardwareMonitor.Hardware.ControlMode]::Software
    $store.Settings["$sensor/control/value"] = '0'
    $store.Settings["$sensor/control/mode"] = $oldMode
    $board = $boardType.GetConstructors()[0].Invoke(@($null, $chip, $manufacturer, $model, $store, 0))
    $control = ($board.Sensors | Where-Object { $_.Identifier.ToString() -eq $sensor }).Control
    if (!$control -or $chip.Calls.Count -or $control.ControlMode -eq 'Software') {
        throw 'Controller replayed a saved override'
    }
    $control.SetSoftware(20)
    $control.SetDefault()
    if ($store.Settings["$sensor/control/value"] -ne '0' -or
        $store.Settings["$sensor/control/mode"] -ne $oldMode) {
        throw 'Temporary control leaked into persistent settings'
    }
    Write-Output 'Ignored saved manual mode and left persistent settings untouched'
}
