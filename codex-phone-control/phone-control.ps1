[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('usb','wifi')][string]$Mode,
    [ValidateSet('Status','Discover','Pair','Connect','Disconnect','Verify','Mirror','Reflect')][string]$Action = 'Status',
    [string]$Serial,
    [string]$ExpectedDevice,
    [string]$Endpoint,
    [switch]$Interact,
    [switch]$Capture,
    [switch]$Background
)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:DO_NOT_TRACK = '1'
$env:PHONE_HARNESS_TELEMETRY = '0'
$env:PHONE_HARNESS_NO_UPDATE_CHECK = '1'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run the verified install.ps1 first.' }
$controllerArgs = @((Join-Path $PSScriptRoot 'phone_control.py'),'--root',$PSScriptRoot,'--mode',$Mode,$Action.ToLowerInvariant())
if ($Serial) { $controllerArgs += @('--serial',$Serial) }
if ($ExpectedDevice) { $controllerArgs += @('--expected-device',$ExpectedDevice) }
if ($Endpoint) { $controllerArgs += @('--endpoint',$Endpoint) }
if ($Interact) { $controllerArgs += '--interact' }
if ($Capture) { $controllerArgs += '--capture' }
if ($Background) { $controllerArgs += '--background' }
& $python @controllerArgs
exit $LASTEXITCODE
