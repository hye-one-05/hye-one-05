[CmdletBinding()]
param(
    [System.Security.SecureString]$ApiKey
)

$ErrorActionPreference = 'Stop'

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'This setup script requires Windows. On Ubuntu, use HACCP_API_KEY in the server environment.'
}

if ($null -eq $ApiKey) {
    $ApiKey = Read-Host 'Paste the HACCP API key (input is hidden)' -AsSecureString
}
if ($ApiKey.Length -eq 0) {
    throw 'An empty API key cannot be stored.'
}

Add-Type -AssemblyName System.Security

$eyesProjectRoot = Split-Path -Parent $PSScriptRoot
$eyesPrivateRoot = Join-Path $eyesProjectRoot '.local'
$eyesCredentialDirectory = Join-Path $eyesPrivateRoot 'credentials'
$eyesCredentialPath = Join-Path $eyesCredentialDirectory 'haccp.dpapi.json'
$eyesIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$eyesInheritance = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit

foreach ($eyesDirectory in @($eyesPrivateRoot, $eyesCredentialDirectory)) {
    New-Item -ItemType Directory -Path $eyesDirectory -Force | Out-Null
    $eyesAcl = New-Object System.Security.AccessControl.DirectorySecurity

    $eyesAcl.SetAccessRuleProtection($true, $false)
    $eyesRule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $eyesIdentity,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        $eyesInheritance,
        [System.Security.AccessControl.PropagationFlags]::None,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
    $eyesAcl.AddAccessRule($eyesRule)
    if ('System.IO.FileSystemAclExtensions' -as [type]) { [System.IO.FileSystemAclExtensions]::SetAccessControl([System.IO.DirectoryInfo]::new($eyesDirectory), $eyesAcl) } else { [System.IO.DirectoryInfo]::new($eyesDirectory).SetAccessControl($eyesAcl) }
}

$eyesEntropy = [System.Text.Encoding]::UTF8.GetBytes('EYES:HACCP_API_KEY:v1')
$eyesSecretPointer = [IntPtr]::Zero
$eyesSecretBytes = $null
try {
    $eyesSecretPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($ApiKey)
    $eyesSecretBytes = [System.Text.Encoding]::UTF8.GetBytes(
        [Runtime.InteropServices.Marshal]::PtrToStringBSTR($eyesSecretPointer).Trim()
    )
    if ($eyesSecretBytes.Length -eq 0) {
        throw 'An empty API key cannot be stored.'
    }
    $eyesEncryptedBytes = [System.Security.Cryptography.ProtectedData]::Protect(
        $eyesSecretBytes,
        $eyesEntropy,
        [System.Security.Cryptography.DataProtectionScope]::CurrentUser
    )
    $eyesEnvelope = [ordered]@{
        version = 1
        protection = 'windows-dpapi-current-user'
        ciphertext = [Convert]::ToBase64String($eyesEncryptedBytes)
        updated_at_utc = [DateTime]::UtcNow.ToString('o')
    }
    $eyesJson = $eyesEnvelope | ConvertTo-Json
    $eyesUtf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($eyesCredentialPath, $eyesJson, $eyesUtf8)

    $eyesFileAcl = New-Object System.Security.AccessControl.FileSecurity

    $eyesFileAcl.SetAccessRuleProtection($true, $false)
    $eyesFileRule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $eyesIdentity,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
    $eyesFileAcl.AddAccessRule($eyesFileRule)
    if ('System.IO.FileSystemAclExtensions' -as [type]) { [System.IO.FileSystemAclExtensions]::SetAccessControl([System.IO.FileInfo]::new($eyesCredentialPath), $eyesFileAcl) } else { [System.IO.FileInfo]::new($eyesCredentialPath).SetAccessControl($eyesFileAcl) }
}
finally {
    if ($null -ne $eyesSecretBytes) {
        [Array]::Clear($eyesSecretBytes, 0, $eyesSecretBytes.Length)
    }
    if ($eyesSecretPointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($eyesSecretPointer)
    }
}

Write-Output 'HACCP key saved with Windows CurrentUser encryption. The key value is not displayed.'
