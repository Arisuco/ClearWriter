"""Start a single writer instance on loopback and the physical LAN."""
import ipaddress
import os
import socket
import subprocess
import uvicorn

def lan():
    if os.name != "nt":
        return os.getenv("CLEARWRITER_LAN", "")
    command = """
    Get-NetAdapter -Physical | Where-Object Status -eq Up | ForEach-Object {
        Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 |
        ForEach-Object { "$($_.IPAddress)/$($_.PrefixLength)" }
    }
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command],
                            stdout=subprocess.PIPE, timeout=20)
    for line in result.stdout.decode("ascii", errors="ignore").splitlines():
        try:
            addr = ipaddress.IPv4Interface(line.strip())
        except ValueError:
            continue
        if any(addr.network.subnet_of(ipaddress.ip_network(net))
               for net in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")):
            return str(addr)
    return ""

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
        interface = lan()
        if interface:
            sockets.append(listener(str(ipaddress.IPv4Interface(interface).ip)))
            os.environ["CW_INTERFACE"] = interface
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print("LAN unavailable:", exc)
    config = uvicorn.Config("backend.main:app", proxy_headers=False, access_log=False)
    uvicorn.Server(config).run(sockets=sockets)
