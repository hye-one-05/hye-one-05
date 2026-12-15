[CmdletBinding()]
param([int]$Port = 8765, [switch]$Lan)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$eyesPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $eyesPython)) { throw 'Run setup.ps1 first to create the project environment.' }
& $eyesPython (Join-Path $PSScriptRoot 'scripts\prepare_runtime.py')
if ($LASTEXITCODE -ne 0) { throw 'OCR cache path preparation failed.' }
$eyesBind = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
$env:PYTHONIOENCODING = 'utf-8'
Write-Output "EYES local URL: http://127.0.0.1:$Port"
& $eyesPython -m uvicorn app:app --host $eyesBind --port $Port
