param([string]$Serial = 'emulator-5568')

$ErrorActionPreference = 'Stop'
if ($Serial -notmatch '^emulator-[0-9]{4,5}$') {
    throw 'This check accepts an already running EYES_API_35 emulator only.'
}
. (Join-Path $PSScriptRoot 'setup_android.ps1')
$adb = Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe'
$packageName = 'com.eyes.shopping'
$checkDirectory = Join-Path $eyesRoot '.local\android_20261211'
$nativeLog = Join-Path $checkDirectory 'native-tests.log'

function Invoke-EyesTestAdb([string[]]$Arguments, [switch]$AllowFailure) {
    try {
        $ErrorActionPreference = 'Continue'
        $lines = & $adb -s $Serial @Arguments 2>&1
        $adbCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = 'Stop'
    }
    $text = ($lines | ForEach-Object { [string]$_ }) -join [Environment]::NewLine
    if ($adbCode -ne 0 -and -not $AllowFailure) {
        throw 'An emulator ADB command failed. No other device will be used.'
    }
    return $text
}

Push-Location -LiteralPath $projectAlias
try {
    & $gradleBin --no-daemon --console plain assembleDebug assembleDebugAndroidTest testDebugUnitTest lintDebug
    if ($LASTEXITCODE -ne 0) { throw 'Android build, unit tests or lint failed.' }
} finally {
    Pop-Location
}

$fixtureHelp = 'Start the isolated fixture in another terminal: .\.venv\Scripts\python.exe -X utf8 .\scripts\android_fixture_server.py --port 8897'
try {
    $response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8897/api/health' -TimeoutSec 5 -MaximumRedirection 0
    $body = if ($response.Content -is [byte[]]) {
        [Text.Encoding]::UTF8.GetString($response.Content)
    } else { [string]$response.Content }
    $health = $body | ConvertFrom-Json
} catch {
    throw "The isolated replay fixture is unavailable. $fixtureHelp"
}
if ($response.StatusCode -ne 200 -or
    ([string]$response.Headers['X-Eyes-Test-Fixture']).Trim() -cne 'replay-only' -or
    $health.offline_demo -isnot [bool] -or -not $health.offline_demo -or
    $health.external_ai_enabled -isnot [bool] -or $health.external_ai_enabled) {
    throw "Port 8897 is not the isolated offline replay fixture. $fixtureHelp"
}

try {
    $fixtureSession = Get-Content -LiteralPath (Join-Path $checkDirectory 'fixture_session.json') -Raw -Encoding UTF8 | ConvertFrom-Json
} catch {
    throw "Fixture session metadata is missing or invalid. $fixtureHelp"
}
if ($fixtureSession.base_url -cne 'http://127.0.0.1:8897' -or
    $fixtureSession.external_calls_allowed -isnot [bool] -or $fixtureSession.external_calls_allowed -or
    $fixtureSession.production_accounts_opened -isnot [bool] -or $fixtureSession.production_accounts_opened) {
    throw 'The session metadata does not describe an isolated local replay fixture.'
}
$adminUsername = [string]$fixtureSession.credentials.admin.username
$adminPassword = [string]$fixtureSession.credentials.admin.password
# These fixture-generated values enter an Android shell command, so accept token-safe characters only.
if ($adminUsername -notmatch '\A[A-Za-z0-9_-]{1,80}\z' -or $adminPassword -notmatch '\A[A-Za-z0-9_-]{16,128}\z') {
    throw 'The fixture administrator credentials are missing or have an unexpected format.'
}

if ((Invoke-EyesTestAdb -Arguments @('get-state')).Trim() -cne 'device' -or
    (Invoke-EyesTestAdb -Arguments @('shell','getprop','ro.kernel.qemu')).Trim() -cne '1') {
    throw 'The selected device is not a running Android emulator.'
}
$avdName = ((Invoke-EyesTestAdb -Arguments @('emu','avd','name')) -split '\r?\n')[0].Trim()
if ($avdName -cne 'EYES_API_35' -or
    (Invoke-EyesTestAdb -Arguments @('shell','getprop','sys.boot_completed')).Trim() -cne '1' -or
    (Invoke-EyesTestAdb -Arguments @('shell','am','get-current-user')).Trim() -cne '0') {
    throw 'Use the fully booted EYES_API_35 emulator with its primary user. This script does not start an emulator.'
}

$appApk = Join-Path $projectAlias 'app\build\outputs\apk\debug\app-debug.apk'
$testApk = Join-Path $projectAlias 'app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk'
foreach ($apkPath in @($appApk,$testApk)) {
    if (-not (Test-Path -LiteralPath $apkPath)) { throw 'A required debug or instrumentation APK is missing.' }
}

$permissions = @('android.permission.CAMERA','android.permission.RECORD_AUDIO')
$permissionBefore = @{}
$installedBefore = (Invoke-EyesTestAdb -Arguments @('shell','pm','path','--user','0',$packageName) -AllowFailure) -match '(?m)^package:'
$packageDump = if ($installedBefore) { Invoke-EyesTestAdb -Arguments @('shell','dumpsys','package',$packageName) } else { '' }
foreach ($permission in $permissions) {
    $permissionState = [regex]::Match($packageDump, ([regex]::Escape($permission) + ':\s+granted=(true|false)'))
    $permissionBefore[$permission] = $permissionState.Success -and $permissionState.Groups[1].Value -ceq 'true'
}
$previousReverse = $null
$reverseList = Invoke-EyesTestAdb -Arguments @('reverse','--list')
foreach ($line in ($reverseList -split '\r?\n')) {
    if ($line.Trim() -match '^(?:\S+\s+)?tcp:8796\s+(\S+)$') {
        if ($null -ne $previousReverse) { throw 'Cannot safely snapshot the existing reverse mapping.' }
        $previousReverse = $Matches[1]
    }
}

$appMayHaveChanged = $false
$reverseMayHaveChanged = $false
$nativeOutput = $null
$runnerArguments = $null
$summary = $null
try {
    $appMayHaveChanged = $true
    $null = Invoke-EyesTestAdb -Arguments @('install','-r',$appApk)
    $null = Invoke-EyesTestAdb -Arguments @('install','-r',$testApk)
    $reverseMayHaveChanged = $true
    $null = Invoke-EyesTestAdb -Arguments @('reverse','tcp:8796','tcp:8897')
    $runnerArguments = @('shell','am','instrument','-w','-r',
        '-e','fixtureAdminUsername',$adminUsername,
        '-e','fixtureAdminPassword',$adminPassword,
        'com.eyes.shopping.test/androidx.test.runner.AndroidJUnitRunner')
    $nativeOutput = Invoke-EyesTestAdb -Arguments $runnerArguments -AllowFailure
    $safeOutput = $nativeOutput.Replace($adminPassword,'[redacted]').Replace($adminUsername,'[fixture-admin]')
    New-Item -ItemType Directory -Path $checkDirectory -Force | Out-Null
    Set-Content -LiteralPath $nativeLog -Value $safeOutput -Encoding UTF8
    $summary = [regex]::Match($safeOutput, '(?m)^\s*OK \(([0-9]+) tests?\)\s*$')
    if (-not $summary.Success -or [int]$summary.Groups[1].Value -lt 1 -or
        $safeOutput -match '(?im)^\s*(FAILURES\b|INSTRUMENTATION_FAILED\b|INSTRUMENTATION_ABORTED\b)') {
        throw "Native tests failed or produced no complete OK summary. See $nativeLog"
    }
} finally {
    $runnerArguments = $null
    $adminPassword = $null
    $adminUsername = $null
    $fixtureSession = $null
    $nativeOutput = $null
    $cleanupFailed = $false
    if ($appMayHaveChanged) {
        foreach ($permission in $permissions) {
            try {
                $operation = if ($permissionBefore[$permission]) { 'grant' } else { 'revoke' }
                $null = Invoke-EyesTestAdb -Arguments @('shell','pm',$operation,'--user','0',$packageName,$permission)
            } catch { $cleanupFailed = $true }
        }
        foreach ($stoppedPackage in @($packageName,"$packageName.test")) {
            try { $null = Invoke-EyesTestAdb -Arguments @('shell','am','force-stop','--user','0',$stoppedPackage) }
            catch { $cleanupFailed = $true }
        }
    }
    if ($reverseMayHaveChanged) {
        try {
            if ($null -ne $previousReverse) {
                $null = Invoke-EyesTestAdb -Arguments @('reverse','tcp:8796',$previousReverse)
            } else {
                $null = Invoke-EyesTestAdb -Arguments @('reverse','--remove','tcp:8796')
            }
        } catch { $cleanupFailed = $true }
    }
    if ($cleanupFailed) { throw 'Emulator cleanup failed. Check its camera/microphone permissions, stopped apps and tcp:8796 reverse mapping.' }
}

Write-Host ("Native Android tests passed: {0} tests. Log: {1}" -f $summary.Groups[1].Value,$nativeLog)
