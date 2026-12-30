"""Bounded HTTP(S) transport for untrusted public media links."""

import http.client
import ipaddress
import os
import re
import socket
import ssl
import time
from contextlib import closing, contextmanager
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from adfilter import is_ad_host


class LinkError(ValueError):
    """A message suitable for showing to the user without exposing their URL."""


_TIMEOUT = 12
_REDIRECTS = 4
_PUBLIC_ONLY = "Use a public media host. Private and local addresses are blocked."
_INVALID = "Enter a valid HTTP or HTTPS link without login details."


def _require_public(ip):
    # is_global alone includes multicast. Exclude transition mechanisms which
    # can indirectly route to IPv4, and Azure's internal platform address.
    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or str(ip) == "168.63.129.16"
        or (
            ip.version == 6
            and (ip.is_site_local or ip.sixtofour or ip.teredo or ip.ipv4_mapped)
        )
    ):
        raise LinkError(_PUBLIC_ONLY)


def validate_url(url: str, *, filter_ads=False) -> str:
    """Normalize a reference without contacting the site or resolving DNS."""
    if (
        not isinstance(url, str)
        or len(url) > 8192
        or re.search(r"[\x00-\x1f\x7f\ud800-\udfff\\]", url)
    ):
        raise LinkError(_INVALID)
    try:
        parts = urlsplit(url.strip())
        port = parts.port
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
    except ValueError:
        raise LinkError(_INVALID) from None
    if (
        parts.scheme not in ("http", "https")
        or not host
        or parts.username is not None
        or "%" in host
    ):
        raise LinkError(_INVALID)
    if port is not None and port != (443 if parts.scheme == "https" else 80):
        raise LinkError("Only standard HTTP and HTTPS ports are supported.")

    host = host.removesuffix(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Reject noncanonical numeric IP forms and unqualified local names.
        labels = host.split(".")
        label_pattern = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if (
            len(host) > 253
            or len(labels) < 2
            or "[" in parts.netloc
            or re.fullmatch(r"\d+|0x[0-9a-f]+", labels[-1])
            or labels[-1] in {"localhost", "local", "internal", "lan", "home"}
            or not all(re.fullmatch(label_pattern, label) for label in labels)
        ):
            raise LinkError(_PUBLIC_ONLY)
    else:
        _require_public(ip)
        host = f"[{ip}]" if ip.version == 6 else str(ip)

    if filter_ads and is_ad_host(host):
        raise LinkError("Cadence blocked a request to an advertising domain.")

    safe = "/%:@!$&'()*+,;=-._~"
    path = quote(parts.path or "/", safe=safe)
    query = quote(parts.query, safe=safe + "?")
    return urlunsplit((parts.scheme, host, path, query, ""))


def check_media_source(url):
    """Keep playback-only services out of media requests, even on redirects."""
    host = urlsplit(url).hostname.lower().rstrip(".")

    def within(*domains):
        return any(host == domain or host.endswith("." + domain) for domain in domains)

    if within("youtube.com", "youtube-nocookie.com", "youtu.be", "googlevideo.com"):
        raise LinkError("YouTube links play in the embedded player only.")
    if within("spotify.link", "spotify.app.link"):
        raise LinkError("Open the short link and copy its full open.spotify.com URL.")
    if within("spotify.com", "scdn.co", "spotifycdn.com"):
        raise LinkError("Spotify links play in the embedded player only.")
    if within("music.apple.com"):
        raise LinkError("Subscription catalogs are unsupported. Use a public media page or playlist.")


class _Connection(http.client.HTTPConnection):
    def connect(self):
        # Validate *all* answers before connecting. Use the exact sockaddr
        # returned by this lookup, retaining the hostname for Host and TLS.
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        for _, _, _, _, addr in addresses:
            _require_public(ipaddress.ip_address(addr[0]))

        deadline = time.monotonic() + _TIMEOUT
        for family, kind, proto, _, addr in addresses:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(remaining)
                sock.connect(addr)
            except OSError:
                sock.close()
                continue
            self.sock = sock
            if self.port == 443:
                self.sock = ssl.create_default_context().wrap_socket(
                    sock, server_hostname=self.host
                )
            return
        raise LinkError("Could not connect to the media host.")


# A managed network may require its own DNS resolver and egress proxy. Only
# delegate to that proxy for HTTPS hosts explicitly named by the operator.
_proxy_hosts = set()


def enable_proxy(hosts):
    proxy = urlsplit(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy", ""))
    if proxy.scheme != "http" or not proxy.hostname or proxy.username is not None:
        raise LinkError("Set HTTPS_PROXY to an HTTP CONNECT proxy without credentials.")
    for host in hosts:
        if urlsplit(validate_url("https://" + host)).hostname != host:
            raise LinkError("Specify an exact lowercase hostname for --proxy-host.")
    _proxy_hosts.update(hosts)


def _connection(parts, port):
    if port == 443 and parts.hostname in _proxy_hosts:
        proxy = urlsplit(os.environ.get("HTTPS_PROXY") or os.environ["https_proxy"])
        conn = http.client.HTTPSConnection(
            proxy.hostname, proxy.port or 80, timeout=_TIMEOUT
        )
        conn.set_tunnel(parts.hostname, port)
        return conn
    return _Connection(parts.hostname, port, timeout=_TIMEOUT)


@contextmanager
def open_remote(url: str, method="GET", *, filter_ads=True, allow_redirects=True):
    """Yield (final URL, response). Callers limit bytes and overall read time."""
    if method not in ("GET", "HEAD"):
        raise LinkError("Unsupported request method.")
    url = validate_url(url, filter_ads=filter_ads)
    for _ in range(_REDIRECTS + 1):
        check_media_source(url)
        parts = urlsplit(url)
        target = urlunsplit(("", "", parts.path, parts.query, ""))
        port = 443 if parts.scheme == "https" else 80
        with closing(_connection(parts, port)) as conn:
            try:
                conn.request(
                    method,
                    target,
                    headers={
                        "Host": parts.netloc,
                        "User-Agent": "Cadence/1.0",
                        "Connection": "close",
                        "Accept-Encoding": "identity",
                    },
                )
                response = conn.getresponse()
            except ssl.SSLError:
                raise LinkError(
                    "Could not verify the media host’s TLS connection."
                ) from None
            except TimeoutError:
                raise LinkError("The media host timed out.") from None
            except socket.gaierror:
                raise LinkError(
                    "Could not resolve the media hostname. Check DNS or network access."
                ) from None
            except (OSError, http.client.HTTPException):
                raise LinkError("Could not reach the media host.") from None

            with response:
                if response.status in (301, 302, 303, 307, 308):
                    if not allow_redirects:
                        raise LinkError("Unexpected redirect from the recording catalog.")
                    location = response.getheader("Location")
                    if not location:
                        raise LinkError("The media host sent an incomplete redirect.")
                    try:
                        next_url = urljoin(url, location)
                    except ValueError:
                        raise LinkError(_INVALID) from None
                    url = validate_url(next_url, filter_ads=filter_ads)
                    if parts.scheme == "https" and not url.startswith("https://"):
                        raise LinkError(
                            "The media host redirected to an insecure connection."
                        )
                    continue
                if not 200 <= response.status < 300:
                    raise LinkError(f"The media host returned HTTP {response.status}.")
                if (
                    response.getheader("Content-Encoding", "identity").lower()
                    != "identity"
                ):
                    raise LinkError("The host sent an unsupported compressed response.")
                yield url, response
                return
    raise LinkError("The media host sent too many redirects.")
