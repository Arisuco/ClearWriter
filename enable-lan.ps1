param(
    [Parameter(Mandatory)][ipaddress]$LocalAddress,
    [Parameter(Mandatory)][string]$LanSubnet
)
$ErrorActionPreference = 'Stop'
if (-not (Get-NetFirewallRule -Name 'ClearWriter-LAN-8765' -ErrorAction SilentlyContinue)) {
    $adapter = Get-NetIPAddress -IPAddress $LocalAddress.IPAddressToString
    New-NetFirewallRule -DisplayName 'ClearWriter LAN 8765' -Name 'ClearWriter-LAN-8765' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -LocalAddress $LocalAddress.IPAddressToString -InterfaceAlias $adapter.InterfaceAlias -RemoteAddress $LanSubnet -Profile Public,Private -ErrorAction Stop | Select-Object Name,Enabled
}
