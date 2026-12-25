#Requires -Version 5.1
#Requires -RunAsAdministrator
# Windows PC1 only. For a first-time OpenSSH setup with the interactive Herdr account.
[CmdletBinding()]
param(
    [Parameter(Mandatory, ParameterSetName='Auto')] [ValidatePattern('^[a-f0-9]{16}$')] [string] $MasterNode,
    [Parameter(Mandatory, ParameterSetName='Explicit')] [ipaddress] $MasterIP,
    [Parameter(Mandatory, ParameterSetName='Status')] [switch] $Check
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'ssh'
$config = Join-Path $root 'sshd_config'
$authorized = Join-Path $root 'herdr_authorized_keys'
$public = Join-Path $PSScriptRoot 'pc0.pub'
$bin = Join-Path $env:SystemRoot 'System32\OpenSSH'
$rule = 'OpenSSH-Server-In-TCP'

function Get-DflinkSources([int] $Port) {
    $links = Get-NetTCPConnection -LocalPort $Port -State Established -ErrorAction SilentlyContinue
    foreach ($link in $links) {
        $owner = Get-Process -Id $link.OwningProcess -ErrorAction SilentlyContinue
        if ($owner.ProcessName -ne 'dflink') { continue }
        $ip = [ipaddress]$link.RemoteAddress
        if ($ip.IsIPv4MappedToIPv6) { $ip = $ip.MapToIPv4() }
        $ip.ToString()
    }
}

if ($Check) {
    $service = Get-CimInstance Win32_Service -Filter "Name='sshd'"
    $listeners = Get-NetTCPConnection -LocalPort 22 -State Listen -ErrorAction SilentlyContinue
    $firewall = Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue
    $allowed = if ($firewall) { ($firewall | Get-NetFirewallAddressFilter).RemoteAddress }
    [pscustomobject]@{
        Service = if ($service) { $service.State } else { 'Not installed' }
        SshdPid = $service.ProcessId
        Port22Pids = @($listeners.OwningProcess) -join ', '
        DflinkSources = @(Get-DflinkSources 24801 | Sort-Object -Unique) -join ', '
        RuleEnabled = $firewall.Enabled
        RuleSources = @($allowed) -join ', '
        Account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        ConfiguredLogin = if (Test-Path -LiteralPath $config) {
            (Select-String -LiteralPath $config -Pattern '^\s*AllowUsers\s+').Line -join ', '
        }
    } | Format-List
    return
}

# PC0's route may be a VPN adapter. Use the source as it arrives at PC1.
if ($MasterNode) {
    $peer = & dflink.exe slave status --json | Out-String | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or !$peer.master_connected -or $peer.connected_master -ne $MasterNode) {
        throw 'The paired PC0 is not the active dflink master. Check dflink slave status.'
    }
    $sources = @(Get-DflinkSources $peer.control_port | Sort-Object -Unique)
    if ($sources.Count -ne 1) {
        throw 'No unique dflink source. Run with -Check and verify the PC0 address before using -MasterIP.'
    }
    $MasterIP = [ipaddress]$sources[0]
}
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
if (!$cap) { throw 'OpenSSH Server Windows feature unavailable. Check with your Windows administrator.' }
if ($cap.State -ne 'Installed') {
    Write-Host 'Installing the Windows OpenSSH Server optional feature...'
    $result = Add-WindowsCapability -Online -Name $cap.Name -ErrorAction Stop
    if ($result.RestartNeeded) { throw 'Windows needs a restart. Rerun this script afterwards.' }
}
if (!(Get-Service -Name sshd -ErrorAction SilentlyContinue) -or
    !(Test-Path -LiteralPath (Join-Path $bin 'sshd.exe'))) {
    throw 'OpenSSH Server installation did not create sshd. Check Windows optional features before retrying.'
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
$server = Get-CimInstance Win32_Service -Filter "Name='sshd'"
if ($server.State -ne 'Running' -or !(Get-NetTCPConnection -LocalPort 22 -State Listen -OwningProcess $server.ProcessId -ErrorAction SilentlyContinue)) {
    throw 'sshd did not start listening on TCP 22. Check the OpenSSH/Operational event log.'
}
Set-Service -Name sshd -StartupType Automatic
Write-Host "Verified sshd is listening on TCP 22. Firewall source: $MasterIP"
Write-Host "PC1 account for --user: $account"
Write-Host 'Compare this PC1 host fingerprint at the PC0 add prompt:'
& $keygen -lf (Join-Path $root 'ssh_host_ed25519_key.pub')
