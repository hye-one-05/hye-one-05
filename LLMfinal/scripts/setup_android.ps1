param([switch]$WithEmulator)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$eyesRoot = Split-Path -Parent $PSScriptRoot
$runtimeRoot = Join-Path $eyesRoot '.local\android-runtime'
$androidProject = Join-Path $eyesRoot 'android'
$runtimeAlias = Join-Path $env:LOCALAPPDATA 'EYES-AndroidRuntime'
$projectAlias = Join-Path $env:LOCALAPPDATA 'EYES-AndroidProject'
$gradleVersion = '8.13'
$gradleSha = '20f1b1176237254a6fc204d8434196fa11a4cfb387567519c61556e8710aed78'
$commandToolsSha = '54a582f3bf73e04253602f2d1c80bd5868aac115'

function Ensure-AndroidJunction([string]$AliasPath, [string]$TargetPath) {
    if (Test-Path -LiteralPath $AliasPath) {
        $item = Get-Item -LiteralPath $AliasPath -Force
        $target = [string]@($item.Target)[0]
        if ($item.LinkType -ne 'Junction' -or
            [IO.Path]::GetFullPath($target) -ne [IO.Path]::GetFullPath($TargetPath)) {
            throw "Existing path does not point to the expected project folder: $AliasPath"
        }
    } else {
        New-Item -ItemType Junction -Path $AliasPath -Target $TargetPath | Out-Null
    }
}

function Get-VerifiedAndroidDownload([string]$Uri, [string]$Path, [string]$Hash, [string]$Algorithm) {
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "Downloading $([IO.Path]::GetFileName($Path))..."
        $partial = "$Path.partial"
        & curl.exe --silent --show-error --fail --location --http1.1 --retry 2 --connect-timeout 30 --speed-time 60 --speed-limit 1024 --output $partial $Uri
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $Uri" }
        if ((Get-FileHash -LiteralPath $partial -Algorithm $Algorithm).Hash -ne $Hash) {
            throw "Download checksum mismatch: $partial"
        }
        Move-Item -LiteralPath $partial -Destination $Path
    }
    if ((Get-FileHash -LiteralPath $Path -Algorithm $Algorithm).Hash -ne $Hash) {
        throw "Existing download checksum mismatch: $Path"
    }
}

New-Item -ItemType Directory -Path $runtimeRoot,$androidProject -Force | Out-Null
Ensure-AndroidJunction $runtimeAlias $runtimeRoot
Ensure-AndroidJunction $projectAlias $androidProject
New-Item -ItemType Directory -Path (Join-Path $runtimeAlias 'downloads'),(Join-Path $runtimeAlias 'logs') -Force | Out-Null

if (-not $env:JAVA_HOME -or -not (Test-Path -LiteralPath (Join-Path $env:JAVA_HOME 'bin\java.exe'))) {
    $env:JAVA_HOME = 'C:\Program Files\Java\jdk-21'
}
if (-not (Test-Path -LiteralPath (Join-Path $env:JAVA_HOME 'bin\java.exe'))) {
    throw 'Install JDK 17 or 21 and set JAVA_HOME before running this script.'
}
$env:ANDROID_HOME = Join-Path $runtimeAlias 'sdk'
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:ANDROID_USER_HOME = Join-Path $runtimeAlias 'android-user'
$env:ANDROID_AVD_HOME = Join-Path $runtimeAlias 'avd'
$env:GRADLE_USER_HOME = Join-Path $runtimeAlias 'gradle-user-home'
$env:PATH = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\cmdline-tools\19.0\bin;$env:ANDROID_HOME\platform-tools;$env:ANDROID_HOME\emulator;$env:PATH"

$gradleZip = Join-Path $runtimeAlias "downloads\gradle-$gradleVersion-bin.zip"
Get-VerifiedAndroidDownload "https://services.gradle.org/distributions/gradle-$gradleVersion-bin.zip" $gradleZip $gradleSha 'SHA256'
$gradleBin = Join-Path $runtimeAlias "gradle-$gradleVersion\bin\gradle.bat"
if (-not (Test-Path -LiteralPath $gradleBin)) {
    Expand-Archive -LiteralPath $gradleZip -DestinationPath $runtimeAlias -Force
}

if (-not (Test-Path -LiteralPath (Join-Path $androidProject 'gradle\wrapper\gradle-wrapper.jar'))) {
    $wrapperBootstrap = Join-Path $runtimeAlias 'wrapper-bootstrap'
    New-Item -ItemType Directory -Path $wrapperBootstrap -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $wrapperBootstrap 'settings.gradle.kts') -Value 'rootProject.name = "eyes-wrapper"' -Encoding ascii
    & $gradleBin --no-daemon -p $wrapperBootstrap wrapper --gradle-version $gradleVersion --distribution-type bin --gradle-distribution-sha256-sum $gradleSha
    if ($LASTEXITCODE -ne 0) { throw 'Gradle wrapper generation failed.' }
    New-Item -ItemType Directory -Path (Join-Path $androidProject 'gradle\wrapper') -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $wrapperBootstrap 'gradlew'),(Join-Path $wrapperBootstrap 'gradlew.bat') -Destination $androidProject -Force
    Copy-Item -LiteralPath (Join-Path $wrapperBootstrap 'gradle\wrapper\gradle-wrapper.jar'),(Join-Path $wrapperBootstrap 'gradle\wrapper\gradle-wrapper.properties') -Destination (Join-Path $androidProject 'gradle\wrapper') -Force
}

# The official 19.0 Java CLI avoids CLI 24's agent bootstrap and Windows package parsing failure.
$commandToolsZip = Join-Path $runtimeAlias 'downloads\commandlinetools-win-13114758_latest.zip'
Get-VerifiedAndroidDownload 'https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip' $commandToolsZip $commandToolsSha 'SHA1'
$sdkManager = Join-Path $env:ANDROID_HOME 'cmdline-tools\19.0\bin\sdkmanager.bat'
if (-not (Test-Path -LiteralPath $sdkManager)) {
    $toolsStaging = Join-Path $runtimeAlias 'commandline-tools-19.0-staging'
    Expand-Archive -LiteralPath $commandToolsZip -DestinationPath $toolsStaging -Force
    $latestTools = Join-Path $env:ANDROID_HOME 'cmdline-tools\19.0'
    New-Item -ItemType Directory -Path $latestTools -Force | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $toolsStaging 'cmdline-tools') | Copy-Item -Destination $latestTools -Recurse -Force
}

$sdkPackages = @('platform-tools','platforms;android-36','build-tools;35.0.0')
if ($WithEmulator) { $sdkPackages += @('emulator','system-images;android-35;default;x86_64') }
$missingPackages = @($sdkPackages | Where-Object {
    -not (Test-Path -LiteralPath (Join-Path $env:ANDROID_HOME ($_.Replace(';','\') + '\package.xml')))
})
if ($missingPackages.Count) {
    Write-Host ('Installing SDK packages: ' + ($missingPackages -join ', '))
    # Accept only licenses needed for the selected SDK packages.
    try {
        # Windows PowerShell 5 treats redirected native warnings as errors.
        $ErrorActionPreference = 'Continue'
        1..100 | ForEach-Object { 'y' } | & $sdkManager "--sdk_root=$env:ANDROID_HOME" @missingPackages *> (Join-Path $runtimeAlias 'logs\sdk-install.log')
        $sdkExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = 'Stop'
    }
    if ($sdkExitCode -ne 0) { throw 'Android SDK package installation failed. See .local/android-runtime/logs/sdk-install.log.' }
}
foreach ($sdkPackage in $sdkPackages) {
    if (-not (Test-Path -LiteralPath (Join-Path $env:ANDROID_HOME ($sdkPackage.Replace(';','\') + '\package.xml')))) {
        throw "Android SDK package is incomplete: $sdkPackage"
    }
}

if ($WithEmulator -and -not (Test-Path -LiteralPath (Join-Path $env:ANDROID_AVD_HOME 'EYES_API_35.ini'))) {
    New-Item -ItemType Directory -Path $env:ANDROID_AVD_HOME -Force | Out-Null
    $avdPath = Join-Path $env:ANDROID_AVD_HOME 'EYES_API_35.avd'
    if (Test-Path -LiteralPath $avdPath) { throw "Existing incomplete AVD folder: $avdPath" }
    $avdManager = Join-Path $env:ANDROID_HOME 'cmdline-tools\19.0\bin\avdmanager.bat'
    try {
        $ErrorActionPreference = 'Continue'
        'no' | & $avdManager create avd --name EYES_API_35 --package 'system-images;android-35;default;x86_64' --device pixel_6 --path $avdPath *> (Join-Path $runtimeAlias 'logs\avd-create.log')
        $avdExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = 'Stop'
    }
    if ($avdExitCode -ne 0) { throw 'AVD creation failed. See .local/android-runtime/logs/avd-create.log.' }
}

$sdkPropertyPath = $env:ANDROID_HOME.Replace('\','/').Replace(':','\:')
[IO.File]::WriteAllText((Join-Path $androidProject 'local.properties'), "sdk.dir=$sdkPropertyPath`n", [Text.Encoding]::ASCII)
Write-Host "Android SDK ready: $env:ANDROID_HOME"
Write-Host "Android project: $projectAlias"
Write-Host "Gradle: $gradleBin"
