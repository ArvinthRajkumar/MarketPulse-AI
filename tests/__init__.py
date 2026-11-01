"""Test package setup: the suite never touches the network for DNS.

socket.getaddrinfo is replaced for the whole run (CI runs
`python -m unittest discover -s tests -t .`, which imports this package first).
IP literals, including the legacy IPv4 forms inet_aton accepts ("2130706433",
"0x7f.0.0.1", "0"), resolve locally. A few fixed hostnames map to known
addresses; any other hostname fails like NXDOMAIN. Tests that need a specific
answer still patch app.services.whatsapp_utils.socket.getaddrinfo themselves.
"""
from __future__ import annotations

import ipaddress
import socket

FAKE_HOSTS = {
    "localhost": "127.0.0.1",
    "example.com": "93.184.215.14",
    "cdn.example.com": "93.184.215.14",
}


def offline_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    host = (host.decode() if isinstance(host, bytes) else str(host or "")).strip("[]").lower()
    address = FAKE_HOSTS.get(host)
    if address is None:
        try:
            address = str(ipaddress.ip_address(host))
        except ValueError:
            try:
                address = socket.inet_ntoa(socket.inet_aton(host))
            except OSError:
                raise socket.gaierror(socket.EAI_NONAME, f"offline test resolver: unknown host {host!r}") from None
    if ":" in address:
        return [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port or 0, 0, 0))]
    return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port or 0))]


socket.getaddrinfo = offline_getaddrinfo
