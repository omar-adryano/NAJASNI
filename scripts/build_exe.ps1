<#
Builds the نجسني (NAJASNI) Windows desktop app with PyInstaller.

Usage (from the repo root):
  powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
  powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1 -OneFile

Output (onedir default):
  dist\NAJASNI\NAJASNI.exe

Notes:
- Run inside the project venv (or a Python env with requirements + pyinstaller).
- The build bundles assets/ and the default data/messages.json. User data is
  stored outside the bundle at %APPDATA%\NAJASNI.
- QtMultimedia backends (ffmpeg/windows) are collected so notification sounds
  and local music playback work in the packaged app.
#>
[CmdletBinding()]
param(
    [switch]$OneFile,
    [switch]$Clean,
    [string]$DistPath
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }

$name = 'NAJASNI'
$icon = Join-Path $root 'assets\icons\app_icon.ico'
$dist = if ($DistPath) { [System.IO.Path]::GetFullPath($DistPath) } else { Join-Path $root 'dist' }
$build = Join-Path $root 'build'
$spec = Join-Path $root 'build\NAJASNI.spec'

if ($Clean) {
    if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
    if (Test-Path $build) { Remove-Item -Recurse -Force $build }
}
New-Item -ItemType Directory -Force -Path $build | Out-Null

# Version resource (visible in Windows file properties).
$versionFile = Join-Path $build 'file_version_info.txt'
@"
# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 2, 0, 0),
    prodvers=(1, 2, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'NAJASNI'),
        StringStruct('FileDescription', 'نجسني Desktop Companion'),
        StringStruct('FileVersion', '1.2.0'),
        StringStruct('InternalName', 'NAJASNI'),
        StringStruct('LegalCopyright', 'Copyright (c) NAJASNI'),
        StringStruct('OriginalFilename', 'NAJASNI.exe'),
        StringStruct('ProductName', 'نجسني'),
        StringStruct('ProductVersion', '1.2.0')])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Encoding UTF8 $versionFile

# Locate PySide6 multimedia plugins to bundle explicitly (ffmpeg/windows backends).
$prevPyUtf8 = $env:PYTHONUTF8
$prevPyIo = $env:PYTHONIOENCODING
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
try {
    $pyside = & $python -c "import PySide6, pathlib; print(pathlib.Path(PySide6.__file__).resolve().parent)"
} finally {
    $env:PYTHONUTF8 = $prevPyUtf8
    $env:PYTHONIOENCODING = $prevPyIo
}
if ($LASTEXITCODE -ne 0 -or -not $pyside) { throw 'Could not locate the PySide6 package.' }
$mmPlugins = Join-Path $pyside 'plugins\multimedia'
$mmBins = Join-Path $pyside 'Qt6\bin'

$args = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--clean',
    '--name', $name,
    '--icon', $icon,
    '--version-file', $versionFile,
    '--distpath', $dist,
    '--workpath', (Join-Path $build 'pyinstaller'),
    '--specpath', $build,
    '--noconsole',
    '--hidden-import', 'PySide6.QtMultimedia',
    '--hidden-import', 'PySide6.QtMultimediaWidgets',
    '--hidden-import', 'PySide6.QtNetwork',
    '--collect-submodules', 'PySide6.QtMultimedia',
    '--add-data', "$(Join-Path $root 'assets');assets",
    '--add-data', "$(Join-Path $root 'data\messages.json');data"
)

# Bundle Qt multimedia plugins when present (required for audio playback).
if (Test-Path $mmPlugins) {
    $args += @('--add-data', "$mmPlugins;PySide6\plugins\multimedia")
}
# Bundle Qt6 multimedia DLLs (PySide6 hook usually does this; explicit = safer).
Get-ChildItem $mmBins -Filter '*Multimedia*.dll' -ErrorAction SilentlyContinue | ForEach-Object {
    $args += @('--add-binary', "$($_.FullName);PySide6\Qt6\bin")
}
Get-ChildItem $mmBins -Filter '*ffmpeg*.dll' -ErrorAction SilentlyContinue | ForEach-Object {
    $args += @('--add-binary', "$($_.FullName);PySide6\Qt6\bin")
}
Get-ChildItem $mmBins -Filter 'av*.dll' -ErrorAction SilentlyContinue | ForEach-Object {
    $args += @('--add-binary', "$($_.FullName);PySide6\Qt6\bin")
}

if ($OneFile) { $args += '--onefile' } else { $args += '--onedir' }
$args += 'main.py'

Write-Host "Building $name ($(@('onedir','onefile')[$OneFile.IsPresent]))..." -ForegroundColor Cyan
Write-Host "$python $($args -join ' ')"
& $python @args
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed (exit $LASTEXITCODE)." }

if ($OneFile) {
    $exe = Join-Path $dist "$name.exe"
} else {
    $exe = Join-Path $dist "$name\$name.exe"
}
if (-not (Test-Path $exe)) { throw "Build finished but EXE not found: $exe" }

Write-Host "Built: $exe" -ForegroundColor Green
