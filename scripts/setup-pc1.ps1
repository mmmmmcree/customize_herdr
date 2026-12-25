#Requires -Version 5.1
#Requires -RunAsAdministrator
# Windows PC1 only. For a first-time OpenSSH setup with the interactive Herdr account.
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ipaddress] $MasterIP
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'ssh'
$config = Join-Path $root 'sshd_config'
$authorized = Join-Path $root 'herdr_authorized_keys'
$public = Join-Path $PSScriptRoot 'pc0.pub'
$bin = Join-Path $env:SystemRoot 'System32\OpenSSH'
$rule = 'OpenSSH-Server-In-TCP'
if ((Test-Path -LiteralPath $config) -or (Test-Path -LiteralPath $authorized) -or
    (Get-Service -Name sshd -ErrorAction SilentlyContinue | Where-Object Status -ne 'Stopped')) {
    throw 'Existing SSH configuration or active server detected. Nothing changed. Use the manual setup notes.'
}
if (!(Test-Path -LiteralPath "$env:LOCALAPPDATA\Programs\herdr-core\herdr-core.exe")) {
    throw 'Open Herdr once on PC1. Run this script as the same Windows account.'
}
if ([ipaddress]::IsLoopback($MasterIP) -or $MasterIP.Equals([ipaddress]::Any) -or
    $MasterIP.Equals([ipaddress]::IPv6Any)) {
    throw 'Specify the single PC0 address used to reach PC1.'
}
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name.ToLowerInvariant()
if ($account.StartsWith($env:COMPUTERNAME.ToLowerInvariant() + '\')) {
    $account = $account.Split('\')[-1]
}
if ($account -notmatch '^[a-z0-9._-]+(\\[a-z0-9._-]+)?$') {
    throw 'Use the manual setup notes for this Windows account.'
}
$key = [IO.File]::ReadAllText($public).Trim()
if ($key -cnotmatch '^ssh-ed25519 [A-Za-z0-9+/]{68}$') {
    throw 'Expected the single PC0 Ed25519 public key created by prepare.'
}
$keygen = Join-Path $bin 'ssh-keygen.exe'
if (!(Test-Path -LiteralPath $keygen)) {
    throw 'Enable the Windows OpenSSH Client optional feature on PC1 first.'
}
Write-Host "Allow SSH to $account from $MasterIP only. PC0 public key fingerprint:"
& $keygen -lf $public
if ($LASTEXITCODE -ne 0) { throw 'Invalid PC0 public key.' }
if ((Read-Host 'Compare this fingerprint with PC0. Type YES to install and start OpenSSH') -cne 'YES') {
    return
}

$cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0'
if ($cap.State -ne 'Installed') {
    $result = Add-WindowsCapability -Online -Name $cap.Name
    if ($result.RestartNeeded) { throw 'Windows needs a restart. Rerun this script afterwards.' }
}
if (Test-Path -LiteralPath $config) { throw 'Found an existing sshd_config. Left it unchanged.' }
if ((Get-Service -Name sshd).Status -ne 'Stopped') { throw 'sshd is already running. Left it unchanged.' }

# Limit the built-in rule before the service starts. Never add an unrestricted rule.
if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule -Name $rule -RemoteAddress $MasterIP.ToString() -Enabled True | Out-Null
} else {
    New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH Server (Herdr)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 22 -RemoteAddress $MasterIP.ToString() | Out-Null
}
New-Item -ItemType Directory -Path $root -Force | Out-Null
& $keygen -A
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the SSH host keys.' }
# Use a dedicated file instead of distributing access to every administrator.
$lines = @(
    'Port 22'
    'HostKey __PROGRAMDATA__/ssh/ssh_host_ed25519_key'
    'PubkeyAuthentication yes'
    'PasswordAuthentication no'
    'AuthenticationMethods publickey'
    'AllowAgentForwarding no'
    'AllowTcpForwarding no'
    'AuthorizedKeysFile __PROGRAMDATA__/ssh/herdr_authorized_keys'
    "AllowUsers $account"
)
New-Item -ItemType File -Path $authorized -Value ($key + [Environment]::NewLine) | Out-Null
& icacls.exe $authorized /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cannot restrict public key file ACLs. Server not started.' }
New-Item -ItemType File -Path $config -Value (($lines -join [Environment]::NewLine) + [Environment]::NewLine) | Out-Null
& (Join-Path $bin 'sshd.exe') -t -f $config
if ($LASTEXITCODE -ne 0) { throw 'OpenSSH configuration check failed. Server not started.' }
Start-Service -Name sshd
Set-Service -Name sshd -StartupType Automatic
Write-Host "PC1 account for --user: $account"
Write-Host 'Compare this PC1 host fingerprint at the PC0 add prompt:'
& $keygen -lf (Join-Path $root 'ssh_host_ed25519_key.pub')
