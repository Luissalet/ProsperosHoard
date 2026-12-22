"""How a phone reaches one app of the family: over the person's private network of devices, or inside the home network.

The apps answer on loopback only. Two doors lead a phone to one of them, and neither goes through the internet:

* **Private network** (``tailscale serve``, what the Hub already uses for the apps it places on a Spark): HTTPS on the
  machine's own name, only for the person's devices, at home and away. :func:`publish` opens it, :func:`withdraw`
  closes it, :func:`private_network` says how it is. ``funnel`` (public) is never used, and a port that somebody made
  public is reported as ``public`` so the app can refuse to print links to it.
* **Home network**: :class:`HomeListener` opens a second, plain HTTP port for the handler the app gives it (its phone
  pages, not its whole API) and only talks to private addresses.

Standard library only. ``run`` can be replaced in tests.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from ._process import run_hidden

__all__ = ["private_network", "publish", "withdraw", "home_address", "home_name", "home_hosts", "is_home_peer", "HomeListener"]

STATUS_TIMEOUT_S = 6.0
SERVE_TIMEOUT_S = 25.0
_CGNAT = ipaddress.ip_network("100.64.0.0/10")

Runner = Callable[[list[str], float], tuple[int, str]]


# ================================================================ private network of devices
def _client() -> str:
    found = shutil.which("tailscale")
    if found:
        return found
    for path in (r"C:\Program Files\Tailscale\tailscale.exe", "/Applications/Tailscale.app/Contents/MacOS/Tailscale"):
        if os.path.isfile(path):
            return path
    return ""


def _run(args: list[str], timeout: float) -> tuple[int, str]:
    client = _client()
    if not client:
        return 127, ""
    try:
        done = run_hidden([client, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=timeout)
    except subprocess.TimeoutExpired as exc:           # `serve` waits when HTTPS is not enabled yet: its text says where
        return 124, (exc.stdout or b"").decode("utf-8", "replace")
    except OSError as exc:
        return 126, str(exc)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _json(text: str) -> dict[str, Any]:
    start = text.find("{")
    try:
        data = json.loads(text[start:]) if start >= 0 else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def private_network(port: int, *, https: Optional[int] = None, run: Optional[Runner] = None) -> dict[str, Any]:
    """``{state, name, url, published, public}`` for the app on loopback ``port``.

    ``state``: ``missing`` (no client on this computer), ``off`` (installed, not connected) or ``ready``. ``published``
    is true when this machine's name already leads to ``port``; ``url`` is then where. ``public`` is true when that
    address is also open to the internet, and ``door`` when who leads there is the Hub, which has opened this whole
    computer to the phone (``hub/travel_phone.py``): the address is the same and closing it is not this app's business."""
    run = run or _run
    https = https or port
    code, text = run(["status", "--json"], STATUS_TIMEOUT_S)
    out: dict[str, Any] = {"state": "missing", "name": "", "url": "", "published": False, "public": False}
    if code == 127:
        return out
    status = _json(text)
    name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    if status.get("BackendState") != "Running" or not name:
        return {**out, "state": "off"}
    out.update(state="ready", name=name)
    served = _json(run(["serve", "status", "--json"], STATUS_TIMEOUT_S)[1])
    door = f"http://127.0.0.1:{20000 + port % 10000}"
    wanted = re.compile(rf"^(?:https?://(?:127\.0\.0\.1|localhost|\[::1\]):{port}|{re.escape(door)})/?$")
    for host, site in (served.get("Web") or {}).items():
        proxy = str(((site.get("Handlers") or {}).get("/") or {}).get("Proxy") or "")
        host_name, _, host_port = str(host).rpartition(":")
        if host_name.lower() == name and wanted.match(proxy):
            out.update(published=True, url=f"https://{name}" + ("" if host_port == "443" else f":{host_port}"),
                       public=bool((served.get("AllowFunnel") or {}).get(host)), **({"door": True} if proxy.rstrip("/") == door else {}))
            if host_port == str(https):
                break
    return out


def publish(port: int, *, https: Optional[int] = None, run: Optional[Runner] = None) -> dict[str, Any]:
    """Open the app on loopback ``port`` to the person's own devices. ``error`` carries what the client answered."""
    run = run or _run
    now = private_network(port, https=https, run=run)
    if now["state"] != "ready" or now["published"]:
        return now
    code, text = run(["serve", "--bg", f"--https={https or port}", f"http://127.0.0.1:{port}"], SERVE_TIMEOUT_S)
    now = private_network(port, https=https, run=run)
    if not now["published"]:
        now["error"] = " ".join(text.split())[:400] or f"exit {code}"
        link = re.search(r"https://login\.tailscale\.com/\S+", text)
        if link:                                        # HTTPS has to be enabled once for the whole network
            now["enable_url"] = link.group(0)
    return now


def withdraw(port: int, *, https: Optional[int] = None, run: Optional[Runner] = None) -> dict[str, Any]:
    """Close what :func:`publish` opened. Anything else the machine serves stays, the Hub's door too."""
    run = run or _run
    now = private_network(port, https=https, run=run)
    if now["published"] and not now.get("door"):
        served = now["url"].rpartition(":")[2] if now["url"].count(":") == 2 else "443"
        run(["serve", f"--https={served}", "off"], SERVE_TIMEOUT_S)
        now = private_network(port, https=https, run=run)
    return now


# ================================================================ home network
def home_address() -> str:
    """This computer's address in the home network, or ``""``."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))        # no packet is sent: this only picks the interface
            address = s.getsockname()[0]
    except OSError:
        return ""
    ip = ipaddress.ip_address(address)
    return address if ip.is_private and not ip.is_loopback else ""


def home_name() -> str:
    """The name other devices at home can use (mDNS), which outlives a change of address."""
    name = re.sub(r"[^A-Za-z0-9-]", "", socket.gethostname().split(".")[0]).strip("-").lower()
    return f"{name}.local" if name else ""


def home_hosts() -> set[str]:
    """The ``Host`` values under which a phone at home may ask."""
    name = home_name()
    return {h for h in (home_address(), name, name.removesuffix(".local")) if h}


def is_home_peer(address: str) -> bool:
    """A device at home or in the private network; never a public address."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_private or ip.is_link_local or (ip.version == 4 and ip in _CGNAT)


class HomeListener:
    """The phone pages of an app on a port of the home network, while the person wants it. ``handler`` is the app's own
    request handler class for that port."""

    def __init__(self, handler: type[BaseHTTPRequestHandler], *, host: str = "0.0.0.0") -> None:
        self.handler, self.host = handler, host
        self.port = 0
        self.error = ""
        self._server: Optional[ThreadingHTTPServer] = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self, port: int) -> bool:
        with self._lock:
            if self._server is not None and self.port == port:
                return True
            self._close()
            self.error = ""

            class Server(ThreadingHTTPServer):
                daemon_threads = True

                def verify_request(self, request: Any, client_address: Any) -> bool:
                    return is_home_peer(str(client_address[0]))

            try:
                self._server = Server((self.host, port), self.handler)
            except OSError as exc:
                self.error = str(exc)
                return False
            self.port = self._server.server_address[1]
            threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, name="hoard-home-listener",
                             daemon=True).start()
            return True

    def stop(self) -> None:
        with self._lock:
            self._close()

    def _close(self) -> None:
        server, self._server, self.port = self._server, None, 0
        if server is not None:
            server.shutdown()
            server.server_close()
