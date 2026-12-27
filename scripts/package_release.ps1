[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$release = Join-Path $root 'dist\release'
$staging = Join-Path $root 'build\release-staging'
$appSource = Join-Path $staging 'NAJASNI'
$appRelease = Join-Path $release 'NAJASNI'
$portable = Join-Path $release 'NAJASNI-Portable'
$zip = Join-Path $release 'NAJASNI-Portable.zip'

New-Item -ItemType Directory -Force -Path $release | Out-Null
& (Join-Path $PSScriptRoot 'build_exe.ps1') -DistPath $staging
if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $appSource 'NAJASNI.exe'))) {
    throw 'The staged PyInstaller build failed.'
}

if (Test-Path $appRelease) { Remove-Item -LiteralPath $appRelease -Recurse -Force }
Copy-Item -LiteralPath $appSource -Destination $appRelease -Recurse
if (Test-Path $portable) { Remove-Item -LiteralPath $portable -Recurse -Force }
Copy-Item -LiteralPath $appSource -Destination $portable -Recurse
New-Item -ItemType File -Path (Join-Path $portable 'portable.flag') -Force | Out-Null
@'
NAJASNI Portable

Run NAJASNI.exe directly. Portable settings, messages, and imported notification sounds
are stored in the UserData folder next to this executable.
'@ | Set-Content -LiteralPath (Join-Path $portable 'PORTABLE-README.txt') -Encoding UTF8
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $portable '*') -DestinationPath $zip -CompressionLevel Optimal

$isccCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6 compiler (ISCC.exe) is not installed; portable output was staged, installer was not compiled.' }
& $iscc (Join-Path $PSScriptRoot 'NAJASNI.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (exit $LASTEXITCODE)." }
Write-Host "Portable: $zip" -ForegroundColor Green
Write-Host "Installer: $(Join-Path $release 'NAJASNI-Setup.exe')" -ForegroundColor Green
