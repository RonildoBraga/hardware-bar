param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$root = Convert-Path (Join-Path $PSScriptRoot '..\..')
$python = Join-Path $root '.venv\Scripts\pythonw.exe'
$arguments = '-m bar --ct-startup'
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$name = "Hardware Bar CT - $sid"
$path = Join-Path ([Environment]::GetFolderPath('Startup')) 'Hardware Bar CT.lnk'

# Migrate only the two shortcut variants installed by this checkout.
$legacy = Test-Path -LiteralPath $path
if ($legacy) {
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    if ($shortcut.TargetPath -ne $python -or $shortcut.WorkingDirectory -ne $root -or
        $shortcut.Arguments -cnotin @($arguments, "$arguments --handoff")) {
        throw "An unrelated shortcut already exists at $path"
    }
}

function Test-LoginUser([string]$Account) {
    if ($Account -eq $sid) { return $true }
    # The scheduler may return a resolved account name instead of its SID.
    if (!$Account) { return $false }
    return [Security.Principal.NTAccount]::new($Account).Translate([Security.Principal.SecurityIdentifier]).Value -eq $sid
}

function Assert-CTTask($Registered) {
    $definition = $Registered.Definition
    if ($definition.Actions.Count -ne 1 -or $definition.Triggers.Count -ne 1 -or
        $definition.Principal.LogonType -ne 3 -or $definition.Principal.RunLevel -ne 0 -or
        !(Test-LoginUser $definition.Principal.UserId)) {
        throw "Unexpected sign-in task settings for $name"
    }
    $action = $definition.Actions.Item(1)
    $trigger = $definition.Triggers.Item(1)
    if ($action.Type -ne 0 -or $action.Path -ne $python -or $action.Arguments -cne $arguments -or
        $action.WorkingDirectory -ne $root -or $trigger.Type -ne 9 -or !(Test-LoginUser $trigger.UserId)) {
        throw "An unrelated task already exists at $name"
    }
}

$scheduler = New-Object -ComObject Schedule.Service
$scheduler.Connect()
$folder = $scheduler.GetFolder('\')
try { $existing = $folder.GetTask($name) }
catch [System.IO.FileNotFoundException] { $existing = $null }
if ($existing) { Assert-CTTask $existing }

if ($Uninstall) {
    if ($existing) { $folder.DeleteTask($name, 0) }
    if ($legacy) { Remove-Item -LiteralPath $path }
    Write-Output 'Hardware Bar CT sign-in launch disabled.'
    return
}

foreach ($file in @($python, "$root\deck\main.js", "$root\deck\node_modules\loupedeck\package.json")) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing dependency: $file" }
}
Get-Command node.exe -ErrorAction Stop | Out-Null

# Start in the interactive desktop at sign-in, without storing a password.
$task = $scheduler.NewTask(0)
$task.RegistrationInfo.Description = 'Start the Hardware Bar tray and Loupedeck CT USB bridge at sign-in.'
$task.Principal.UserId = $sid
$task.Principal.LogonType = 3 # Interactive token
$task.Principal.RunLevel = 0 # Least privilege
$task.Settings.StartWhenAvailable = $true
$task.Settings.DisallowStartIfOnBatteries = $false
$task.Settings.StopIfGoingOnBatteries = $false
$task.Settings.ExecutionTimeLimit = 'PT0S'
$task.Settings.MultipleInstances = 2 # Ignore duplicate launches
$task.Settings.Priority = 5 # Normal. The default (7) delays cooling heartbeats under load
$trigger = $task.Triggers.Create(9) # Logon
$trigger.UserId = $sid
$action = $task.Actions.Create(0) # Exec
$action.Path = $python
$action.Arguments = $arguments
$action.WorkingDirectory = $root
$mode = if ($existing) { 4 } else { 2 } # Update only a verified task, otherwise create only
$folder.RegisterTaskDefinition($name, $task, $mode, $sid, $null, 3) | Out-Null
$installed = $folder.GetTask($name)
Assert-CTTask $installed
if (!$installed.Enabled -or !$installed.Definition.Triggers.Item(1).Enabled) {
    throw "Sign-in task is disabled: $name"
}
if ($legacy) { Remove-Item -LiteralPath $path }
Write-Output "Installed sign-in task $name"
