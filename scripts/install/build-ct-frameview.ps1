# Build locally against the installed NVIDIA SDK. No SDK files are copied.
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$sdk = Join-Path $env:ProgramFiles 'NVIDIA Corporation\FrameViewSDK\SDK\Public_Release'
if (!(Test-Path "$sdk\FvSDK.h")) { throw "FrameView SDK not found in $sdk" }
$vswhere = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'Install the Visual Studio C++ x64 build tools first.' }
& "$vs\Common7\Tools\Launch-VsDevShell.ps1" -Arch amd64 -HostArch amd64 -SkipAutomaticLocation | Out-Null
$out = New-Item -ItemType Directory -Force -Path "$root\vendor\ct-frameview"
Push-Location $out.FullName
try {
    & cl.exe /nologo /LD /MD /O2 /EHsc /I "$sdk" "$root\deck\frameview.cpp" "$sdk\FvSDK_x64.lib" /link /OUT:ct-frameview.dll advapi32.lib shell32.lib user32.lib ole32.lib
    if ($LASTEXITCODE) { throw 'FrameView bridge build failed.' }
} finally {
    Pop-Location
}
