param(
    [Parameter(Mandatory)][ipaddress]$LocalAddress,
    [Parameter(Mandatory)][string]$LanSubnet
)
$ErrorActionPreference = 'Stop'
$ip = $LocalAddress.IPAddressToString
$adapter = @(Get-NetIPAddress -IPAddress $ip -AddressFamily IPv4 -AddressState Preferred)
if ($adapter.Count -ne 1) { throw 'Expected a unique active local IPv4 address.' }
$nic = Get-NetAdapter -InterfaceIndex $adapter[0].InterfaceIndex
$vpn = $ip.StartsWith('26.')
if ($nic.Status -ne 'Up') { throw 'Adapter is down.' }
if ($vpn) {
    if ($nic.HardwareInterface -or $nic.InterfaceDescription -notlike '*Radmin VPN*') {
        throw 'Expected the Radmin VPN adapter.'
    }
    $scope = '26.0.0.0/8'
} else {
    if (-not $nic.HardwareInterface) { throw 'Expected a physical LAN adapter.' }
    $scope = "$ip/$($adapter[0].PrefixLength)"
}
$validate = @'
from ipaddress import ip_network
import sys
scope = ip_network(sys.argv[1], strict=False)
trusted = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '26.0.0.0/8')
if not any(scope.subnet_of(ip_network(net)) for net in trusted):
    sys.exit(1)
print(ip_network(sys.argv[2]) if ip_network(sys.argv[2]).subnet_of(scope) else '')
'@
$subnet = & "$PSScriptRoot\.venv\Scripts\python.exe" -I -c $validate $scope $LanSubnet
if ($LASTEXITCODE -ne 0 -or -not $subnet) { throw 'Invalid subnet or outside the adapter network.' }
$rule = 'ClearWriter-8765-' + ($ip -replace '\.','-')
$params = @{
    Name = $rule; Direction = 'Inbound'; Action = 'Allow'; Enabled = 'True'
    Protocol = 'TCP'; LocalPort = 8765; LocalAddress = $ip
    InterfaceAlias = $nic.Name; RemoteAddress = $subnet; Profile = @('Public','Private')
}
if (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule @params
} else {
    New-NetFirewallRule @params -DisplayName "ClearWriter $ip" | Out-Null
}
if (-not $vpn) {
    Get-NetFirewallRule -Name 'ClearWriter-LAN-8765' -ErrorAction SilentlyContinue |
        Disable-NetFirewallRule
}
Get-NetFirewallRule -Name $rule | Select-Object Name,Enabled
