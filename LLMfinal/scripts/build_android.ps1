param(
    [switch]$SkipTests,
    [switch]$Install
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'setup_android.ps1')

$tasks = @('assembleDebug')
if (-not $SkipTests) { $tasks += @('testDebugUnitTest','lintDebug') }
Push-Location -LiteralPath $projectAlias
try {
    & $gradleBin --no-daemon @tasks
    if ($LASTEXITCODE -ne 0) { throw 'Android build or checks failed.' }
} finally {
    Pop-Location
}

$apk = Join-Path $projectAlias 'app\build\outputs\apk\debug\app-debug.apk'
if (-not (Test-Path -LiteralPath $apk)) { throw 'Gradle finished without producing app-debug.apk.' }
$distributionName = ([string][char]0xBC30) + ([string][char]0xD3EC)
$distribution = Join-Path $androidProject $distributionName
New-Item -ItemType Directory -Path $distribution -Force | Out-Null
$deliveryApk = Join-Path $distribution 'EYES-android.apk'
Copy-Item -LiteralPath $apk -Destination $deliveryApk -Force
Write-Host "Installable debug APK: $deliveryApk"
Write-Host "SHA256: $((Get-FileHash -LiteralPath $deliveryApk -Algorithm SHA256).Hash)"

if ($Install) {
    $adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
    & $adb install -r $apk
    if ($LASTEXITCODE -ne 0) { throw 'APK installation failed. Connect one authorized Android device or emulator.' }
}
