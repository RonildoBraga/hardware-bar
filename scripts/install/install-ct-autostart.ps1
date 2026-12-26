param([switch]$Handoff, [switch]$Uninstall)

# A per-user shortcut works without an elevated task or a shell at logon.
$ErrorActionPreference = 'Stop'
$root = Convert-Path (Join-Path $PSScriptRoot '..\..')
$python = Join-Path $root '.venv\Scripts\pythonw.exe'
$path = Join-Path ([Environment]::GetFolderPath('Startup')) 'Hardware Bar CT.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($path)
if ((Test-Path -LiteralPath $path) -and
    ($shortcut.TargetPath -ne $python -or $shortcut.Arguments -notlike '-m bar --ct-startup*')) {
    throw "An unrelated shortcut already exists at $path"
}
if ($Uninstall) {
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
    Write-Output 'Hardware Bar CT sign-in launch disabled.'
    return
}

foreach ($file in @($python, "$root\deck\main.js", "$root\deck\node_modules\loupedeck\package.json")) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing dependency: $file" }
}
Get-Command node.exe -ErrorAction Stop | Out-Null
$shortcut.TargetPath = $python
$shortcut.Arguments = '-m bar --ct-startup'
if ($Handoff) { $shortcut.Arguments += ' --handoff' }
$shortcut.WorkingDirectory = $root
$shortcut.Description = 'Start the Hardware dashboard in the tray and connect the Loupedeck CT'
$shortcut.Save()
Write-Output "Installed $path"
