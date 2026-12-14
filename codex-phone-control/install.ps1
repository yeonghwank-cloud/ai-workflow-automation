[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'CodexPhoneControl'),
    [string]$SkillRoot = (Join-Path $env:USERPROFILE '.codex\skills'),
    [switch]$IncludeCloudMcp,
    [switch]$ValidateOnly
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:DO_NOT_TRACK = '1'
$env:PHONE_HARNESS_TELEMETRY = '0'
$env:PHONE_HARNESS_NO_UPDATE_CHECK = '1'
if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { throw 'This package targets Windows x64. Obtain an appropriate official build on other architectures.' }
$sourceRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$installPath = [IO.Path]::GetFullPath($InstallRoot)
$skillPath = [IO.Path]::GetFullPath($SkillRoot)
$manifestPath = Join-Path $sourceRoot 'SHA256SUMS.json'
if (-not (Test-Path -LiteralPath $manifestPath)) { throw 'Checksum manifest is missing. Do not run an incomplete package.' }
$manifest = Get-Content -Raw -Encoding UTF8 -LiteralPath $manifestPath | ConvertFrom-Json
foreach ($entry in $manifest.files.PSObject.Properties) {
    $target = [IO.Path]::GetFullPath((Join-Path $sourceRoot $entry.Name))
    if (-not $target.StartsWith($sourceRoot.TrimEnd('\') + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Unsafe manifest path.' }
    if (-not (Test-Path -LiteralPath $target)) { throw ('Missing package file: ' + $entry.Name) }
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash.ToLowerInvariant() -ne $entry.Value) { throw ('Checksum mismatch: ' + $entry.Name) }
}
$official = @{
    'scrcpy-win64-v5.0.1.zip' = 'b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5'
    'uv-x86_64-pc-windows-msvc-0.13.7.zip' = '0cdc5b38fe5a8168ed6a25814f5ba43c21d313dd3187314fccb37b7cec46e021'
}
foreach ($name in $official.Keys) {
    $archive = Join-Path $sourceRoot ('payload\' + $name)
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant() -ne $official[$name]) { throw ('Official payload hash mismatch: ' + $name) }
}
if ($ValidateOnly) { Write-Output 'PASS: package checksums and official binary hashes. No installation or device action performed.'; exit 0 }
New-Item -ItemType Directory -Path $installPath -Force | Out-Null
$backupRoot = Join-Path $installPath ('backups\' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
foreach ($entry in $manifest.files.PSObject.Properties) {
    $relative = $entry.Name
    $source = Join-Path $sourceRoot $relative
    $destination = Join-Path $installPath $relative
    if ([IO.Path]::GetFullPath($source) -eq [IO.Path]::GetFullPath($destination)) { continue }
    if (Test-Path -LiteralPath $destination) {
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $destination).Hash.ToLowerInvariant() -eq $entry.Value) { continue }
        $backup = Join-Path $backupRoot $relative
        New-Item -ItemType Directory -Path (Split-Path -Parent $backup) -Force | Out-Null
        Copy-Item -LiteralPath $destination -Destination $backup
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
    Copy-Item -LiteralPath $source -Destination $destination
}
if ($sourceRoot -ne $installPath) { Copy-Item -LiteralPath $manifestPath -Destination (Join-Path $installPath 'SHA256SUMS.json') -Force }
$tools = Join-Path $installPath 'tools'
New-Item -ItemType Directory -Path $tools -Force | Out-Null
Expand-Archive -LiteralPath (Join-Path $installPath 'payload\scrcpy-win64-v5.0.1.zip') -DestinationPath $tools -Force
$uvDir = Join-Path $tools 'uv-0.13.7'
Expand-Archive -LiteralPath (Join-Path $installPath 'payload\uv-x86_64-pc-windows-msvc-0.13.7.zip') -DestinationPath $uvDir -Force
$uvCandidates = @(Get-ChildItem -LiteralPath $uvDir -Filter uv.exe -File -Recurse)
if ($uvCandidates.Count -ne 1) { throw 'Unexpected uv archive layout.' }
$uv = $uvCandidates[0].FullName
$venv = Join-Path $installPath '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & $uv venv --python 3.12 $venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed. Internet may be needed for managed Python.' }
}
& $uv pip install --python $python --no-index --no-deps (Join-Path $installPath 'payload\phone_harness-0.3.3-py3-none-any.whl')
if ($LASTEXITCODE -ne 0) { throw 'Phone Harness installation failed.' }
if ($IncludeCloudMcp) {
    & $uv pip install --python $python --require-hashes -r (Join-Path $installPath 'payload\cloud-requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Hash-locked cloud dependencies failed to install.' }
    & $uv pip install --python $python --no-index --no-deps (Join-Path $installPath 'payload\phone_harness_mcp-0.1.0-py3-none-any.whl')
    if ($LASTEXITCODE -ne 0) { throw 'Optional cloud MCP installation failed.' }
}
$adb = Join-Path $tools 'scrcpy-win64-v5.0.1\adb.exe'
$env:PHONE_HARNESS_HOME = Join-Path $installPath 'phone-data'
$env:PH_AGENT_WORKSPACE = Join-Path $installPath 'agent-workspace'
$env:PHONE_HARNESS_ADB = $adb
$env:PHONE_HARNESS_PLATFORM = 'android'
$harness = Join-Path $venv 'Scripts\phone-harness.exe'
foreach ($configArgs in @(@('telemetry','false'),@('platform','android'),@('android.adb',$adb))) {
    & $harness config set @configArgs
    if ($LASTEXITCODE -ne 0) { throw 'Isolated phone configuration failed.' }
}
New-Item -ItemType Directory -Path $skillPath -Force | Out-Null
foreach ($name in @('phone-control-usb','phone-control-wifi','phone-harness')) {
    $skillSource = Join-Path $installPath ('skills\' + $name)
    $skillTarget = Join-Path $skillPath $name
    if (-not (Test-Path -LiteralPath (Join-Path $skillSource 'SKILL.md'))) { throw ('Missing reviewed skill: ' + $name) }
    if (Test-Path -LiteralPath $skillTarget) {
        $backup = Join-Path $backupRoot ('skills\' + $name)
        New-Item -ItemType Directory -Path $backup -Force | Out-Null
        Copy-Item -LiteralPath $skillTarget -Destination $backup -Recurse
    }
    New-Item -ItemType Directory -Path $skillTarget -Force | Out-Null
    Get-ChildItem -LiteralPath $skillSource | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $skillTarget -Recurse -Force }
    $referenceDir = Join-Path $skillTarget 'references'
    New-Item -ItemType Directory -Path $referenceDir -Force | Out-Null
    $locationJson = @{ install_root = $installPath; scope = 'local-only-not-for-distribution' } | ConvertTo-Json
    [IO.File]::WriteAllText((Join-Path $referenceDir 'install-location.json'),$locationJson,(New-Object Text.UTF8Encoding($false)))
}
& $harness --version
if ($LASTEXITCODE -ne 0) { throw 'Installed CLI did not execute.' }
& (Join-Path $tools 'scrcpy-win64-v5.0.1\scrcpy.exe') --version
if ($LASTEXITCODE -ne 0) { throw 'Installed scrcpy did not execute.' }
& $uv pip check --python $python
if ($LASTEXITCODE -ne 0) { throw 'Installed dependency verification failed.' }
if (-not (Test-Path -LiteralPath (Join-Path $installPath 'phone-control.ps1'))) { throw 'Installed launcher is missing.' }
& $python (Join-Path $installPath 'phone_control.py') --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Installed controller did not execute.' }
Write-Output ('Installed: ' + $installPath)
Write-Output ('Skills: ' + $skillPath)
Write-Output 'No phone paired or controlled. No credentials copied. No cloud login or public listener configured.'
