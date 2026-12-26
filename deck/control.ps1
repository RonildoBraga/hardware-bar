param([ValidateSet('Start', 'Stop', 'Restore')][string]$Mode = 'Start', [switch]$Handoff, [switch]$Gaming)
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'main.js'
$root = Split-Path $PSScriptRoot -Parent
$node = (Get-Command node.exe).Source
$log = Join-Path $env:TEMP 'hardware-bar-ct-session.log'
$running = Get-CimInstance Win32_Process -Filter "Name='node.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine.Contains($entry) }
if ($Mode -ne 'Start') {
    & $node $entry --stop
    if ($running) {
        foreach ($item in $running) {
            $proc = Get-Process -Id $item.ProcessId -ErrorAction SilentlyContinue
            if ($proc -and !$proc.WaitForExit(9000)) { throw 'CT bridge did not stop' }
        }
    } else {
        Start-Sleep -Milliseconds 1500
    }
    if ($Mode -eq 'Restore' -and !(Get-Process LogiPluginService -ErrorAction SilentlyContinue)) {
        Start-Process -FilePath "$env:ProgramFiles\Logi\LogiPluginService\LogiPluginService.exe" -ArgumentList '-noui' -WindowStyle Hidden
    }
    return
}
if ($running) { Write-Output 'CT bridge already running'; return }
$sample = Get-Item (Join-Path $env:TEMP 'hardware-bar-sample.json') -ErrorAction SilentlyContinue
if (!$sample -or ((Get-Date) - $sample.LastWriteTime).TotalSeconds -gt 5) {
    Start-Process -FilePath (Join-Path $root '.venv\Scripts\pythonw.exe') -ArgumentList '-m bar' -WorkingDirectory $root -WindowStyle Hidden
}
$arguments = @('"' + $entry + '" --log')
if ($Handoff) { $arguments += '--handoff' }
if ($Gaming) { $arguments += '--gaming' }
$bridge = Start-Process -FilePath $node -ArgumentList $arguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -PassThru
if ($bridge.WaitForExit(3500)) { Get-Content $log -Tail 10; throw 'USB connection failed' }
Get-Content $log -Tail 6
