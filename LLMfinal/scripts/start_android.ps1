[CmdletBinding()]
param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$eyesRoot = Split-Path -Parent $PSScriptRoot
Write-Output 'Connect the laptop and Android phone to the same trusted private Wi-Fi.'
Write-Output 'Open one of the following addresses in Android Chrome (use the Wi-Fi adapter):'
$eyesNetworks = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address }
foreach ($eyesNetwork in $eyesNetworks) {
    foreach ($eyesAddress in $eyesNetwork.IPv4Address.IPAddress) {
        Write-Output ("{0}: http://{1}:{2}" -f $eyesNetwork.InterfaceAlias, $eyesAddress, $Port)
    }
}
if (-not $eyesNetworks) { Write-Output 'No active network address found. Connect to Wi-Fi first.' }
Write-Output 'If Windows asks about firewall access, allow only your private network.'
& (Join-Path $eyesRoot 'start.ps1') -Port $Port -Lan
