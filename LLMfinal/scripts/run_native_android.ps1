[CmdletBinding()]
param([string]$Serial, [switch]$Rebuild, [switch]$Demo)
$ErrorActionPreference = 'Stop'
$eyesRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'setup_android.ps1')
$adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
$deviceLines = @(& $adb devices | Where-Object { $_ -match '^\S+\s+device$' })
if (-not $Serial) {
    if ($deviceLines.Count -ne 1) { throw 'Connect exactly one authorized phone/emulator, or pass -Serial. No device settings were changed.' }
    $Serial = ($deviceLines[0] -split '\s+')[0]
}
if (-not ($deviceLines | Where-Object { ($_ -split '\s+')[0] -eq $Serial })) { throw 'The selected device is not connected and authorized.' }
$deliveryFolder = ([string][char]0xBC30) + ([string][char]0xD3EC)
$eyesApk = Join-Path $androidProject "$deliveryFolder\EYES-android.apk"
if ($Rebuild -or -not (Test-Path -LiteralPath $eyesApk)) { & (Join-Path $PSScriptRoot 'build_android.ps1') }
$eyesPython = Join-Path $eyesRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $eyesPython)) { throw 'Run setup.ps1 first.' }
$launcher = if ($Demo) { 'start_demo.py' } else { 'start_laptop.py' }
$launchOutput = & $eyesPython (Join-Path $PSScriptRoot $launcher) --no-browser --port 8796
if ($LASTEXITCODE -ne 0) { throw 'The current backend could not start. See the launcher output above.' }
try { $launch = ($launchOutput | Select-Object -Last 1) | ConvertFrom-Json; $backend = [uri]$launch.url }
catch { throw 'The backend launcher returned an invalid address.' }
if ($backend.Scheme -cne 'http' -or $backend.Host -cne '127.0.0.1' -or
    $backend.Port -notin 8796..8805 -or $launch.build_id -notmatch '^[a-f0-9]{24}$') {
    throw 'The backend launcher did not return the expected local EYES address.'
}
& $adb -s $Serial install -r $eyesApk
if ($LASTEXITCODE -ne 0) { throw 'APK installation failed.' }
& $adb -s $Serial reverse 'tcp:8796' ("tcp:" + $backend.Port)
if ($LASTEXITCODE -ne 0) { throw 'USB port forwarding failed.' }
& $adb -s $Serial shell am start -S -n com.eyes.shopping/.MainActivity --ez eyes_usb true
if ($LASTEXITCODE -ne 0) { throw 'App launch failed.' }
Write-Host "EYES native app opened on $Serial. Keep this laptop and backend running."
Write-Host ("Phone: http://127.0.0.1:8796 -> laptop: " + $launch.url)
