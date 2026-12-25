"""Where the server may connect on a user's say-so (CalDAV servers, push endpoints)."""

import ipaddress
import socket
from urllib.parse import urlsplit

from app.services import server_settings
from app.services.safe_fetch import _is_allowed_ip

# Web Push services of the browsers people actually use. A subscription
# endpoint is a URL the server POSTs to, so it must not be a free-form field.
_PUSH_HOST_SUFFIXES = (
    "fcm.googleapis.com",              # Chrome, Edge, Brave, Samsung Internet, Android
    ".push.services.mozilla.com",      # Firefox
    ".push.apple.com",                 # Safari, iOS home-screen apps
    ".notify.windows.com",             # legacy Edge / Windows
)


def is_push_endpoint_allowed(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or "@" in parts.netloc or port not in (None, 443):
        return False
    return any(host == s or host.endswith(s if s.startswith(".") else "." + s) for s in _PUSH_HOST_SUFFIXES)


def _caldav_allowlist() -> tuple[set[str], list]:
    """Calendar servers on the home network (Settings): comma-separated host names and/or CIDR ranges."""
    hosts: set[str] = set()
    networks = []
    for entry in server_settings.caldav_allowed_hosts().split(","):
        entry = entry.strip().lower()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            hosts.add(entry)
    return hosts, networks


def check_caldav_url(url: str) -> None:
    """Raise ValueError unless the URL points at a public server or an allowlisted local one.

    Blocking (does a DNS lookup): call it from a worker thread.
    """
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
    except ValueError:
        raise ValueError("Invalid URL")
    if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc:
        raise ValueError("Invalid URL")

    hosts, networks = _caldav_allowlist()
    host_allowed = host in hosts
    if parts.scheme == "http" and not host_allowed:
        raise ValueError("Use https:// for calendar servers")

    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise ValueError(f"Cannot resolve hostname: {host}")
    ips = {info[4][0] for info in infos}
    if not ips:
        raise ValueError(f"Cannot resolve hostname: {host}")
    if host_allowed:
        return
    for ip in ips:
        if _is_allowed_ip(ip):
            continue
        addr = ipaddress.ip_address(ip.split("%", 1)[0])
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if any(addr.version == net.version and addr in net for net in networks):
            continue
        raise ValueError("URL resolves to a private/internal address")
