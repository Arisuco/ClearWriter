"""Start a single writer instance on loopback, the physical LAN, and Radmin VPN."""
import ipaddress
import os
import socket
import subprocess
import uvicorn

from .network import RADMIN, read_options

PRIVATE = ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")

def interfaces(options):
    if os.name != "nt":
        addresses = [ipaddress.IPv4Interface(item.strip()) for item in
                     os.getenv("CLEARWRITER_LAN", "").split(";") if item.strip()]
        return [str(a) for a in addresses if (options.radmin if a.ip in RADMIN else options.lan)]
    command = """
    Get-NetAdapter | Where-Object Status -eq 'Up' | ForEach-Object {
        $adapter = $_
        Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue |
        ForEach-Object {
            '{0}|{1}|{2}|{3}/{4}' -f [int]$adapter.HardwareInterface, $adapter.Name, $adapter.InterfaceDescription, $_.IPAddress, $_.PrefixLength
        }
    }
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command],
                            stdout=subprocess.PIPE, timeout=20)
    return select_interfaces(result.stdout.decode("ascii", errors="ignore"), options)


def select_interfaces(output, options):
    private = []
    radmin = []
    for line in output.splitlines():
        parts = line.replace("\x00", "").strip().split("|")
        if len(parts) != 4:
            continue
        hardware, _, description, cidr = parts
        try:
            addr = ipaddress.IPv4Interface(cidr)
        except ValueError:
            continue
        if addr.ip.is_loopback:
            continue
        if options.lan and hardware == "1" and any(addr.network.subnet_of(ipaddress.ip_network(net)) for net in PRIVATE):
            private.append(str(addr))
        elif options.radmin and hardware == "0" and "radmin vpn" in description.lower() and addr.ip in RADMIN:
            radmin.append(f"{addr.ip}/8")
    chosen = private[:1]
    chosen.extend(dict.fromkeys(radmin))
    return chosen

def listener(host):
    sock = socket.socket()
    sock.bind((host, 8765))
    sock.setblocking(False)
    print(f"ClearWriter http://{host}:8765", flush=True)
    return sock

if __name__ == "__main__":
    sockets = [listener("127.0.0.1")]
    os.environ.pop("CW_INTERFACE", None)
    try:
        options = read_options()
        found = interfaces(options) if options.lan or options.radmin else []
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print("LAN unavailable:", exc)
        found = []
    bound = []
    for interface in found:
        try:
            sockets.append(listener(str(ipaddress.IPv4Interface(interface).ip)))
            bound.append(interface)
        except OSError as exc:
            print("interface unavailable:", interface, exc)
    if bound:
        os.environ["CW_INTERFACE"] = ";".join(bound)
    config = uvicorn.Config("backend.main:app", proxy_headers=False, access_log=False)
    uvicorn.Server(config).run(sockets=sockets)
