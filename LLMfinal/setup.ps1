[CmdletBinding()]
param([string]$PythonExecutable = '', [switch]$Demo)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$eyesVenvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $eyesVenvPython)) {
    if ($PythonExecutable) {
        & $PythonExecutable -m venv .venv
    } elseif (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv .venv
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3,12) else 1)"
        if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 is required. Pass -PythonExecutable with its absolute path.' }
        & python -m venv .venv
    } else {
        throw 'Install Python 3.12 or pass -PythonExecutable with its absolute path.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 environment creation failed.' }
}
& $eyesVenvPython -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3,12) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'This dependency lock targets Python 3.12. Choose a Python 3.12 executable.' }
$eyesRequirements = if ($Demo) { 'requirements-demo-lock.txt' } else { 'requirements-lock.txt' }
& $eyesVenvPython -m pip install --disable-pip-version-check -r $eyesRequirements
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if ($Demo) {
    Write-Output 'Saved-analysis demo ready. Run start-demo.cmd. No API key or OCR model is required.'
} else {
    & $eyesVenvPython (Join-Path $PSScriptRoot 'scripts\prepare_ocr.py')
    if ($LASTEXITCODE -ne 0) { throw 'Korean OCR model preparation failed. Retry scripts/prepare_ocr.py with an internet connection.' }
    & $eyesVenvPython (Join-Path $PSScriptRoot 'scripts\prepare_front_english.py')
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Optional English OCR model is unavailable. Korean OCR remains ready.' }
    Write-Output 'Setup complete. Run start.cmd.'
}
