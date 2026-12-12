"""Small local web dashboard for the netdiag CSV log.

Run: py -3 dashboard.py
Then open: http://127.0.0.1:8765
"""
import csv
import gzip
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, urljoin

from netdiag import (EXTERNAL, LOG_FILE, NET_SPIKE, ROUTER_SPIKE, diagnose,
                     find_gateway_and_dns, stats, wifi_info)
from report import find_events

ROOT = Path(__file__).resolve().parent
STALE_AFTER_SECONDS = 10
monitor_process = None
monitor_was_started = False


def read_rows():
    path = ROOT / LOG_FILE
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def value(raw):
    return None if raw in (None, "", "LOST") else int(raw)


def api_data():
    rows = read_rows()
    if not rows:
        return no_live_data()

    # Do not present an old CSV log as a live measurement.  netdiag writes one
    # sample per second, so anything older than this limit means monitoring is
    # not currently running.
    try:
        age = (datetime.now() - datetime.fromisoformat(rows[-1]["time"])).total_seconds()
    except (KeyError, ValueError):
        age = STALE_AFTER_SECONDS + 1
    if age > STALE_AFTER_SECONDS:
        return no_live_data()

    router = [value(row["router"]) for row in rows]
    networks = {host: [value(row[host]) for row in rows] for host in EXTERNAL}
    dns = [row["dns_ok"] != "False" for row in rows if row["dns_ok"]]
    router_stats = stats(router, ROUTER_SPIKE)
    network_stats = {host: stats(values, NET_SPIKE) for host, values in networks.items()}
    verdict = diagnose(router[-30:], {host: values[-30:] for host, values in networks.items()}, dns[-6:])
    events = []
    for event in find_events(rows):
        start, end = event[0][0], event[-1][0]
        events.append({"type": event[0][1], "start": start.isoformat(), "end": end.isoformat(), "samples": len(event)})

    return {"success": True, "monitor_running": monitor_running(), "rows": rows[-80:], "summary": {
        "samples": len(rows), "start": rows[0]["time"], "end": rows[-1]["time"],
        "router": router_stats, "networks": network_stats, "verdict": verdict, "latest": rows[-1],
    }, "events": events[-8:]}


def monitor_running():
    return monitor_process is not None and monitor_process.poll() is None


def no_live_data():
    message = "Waiting for live readings"
    if monitor_was_started and not monitor_running():
        message = "Monitoring stopped: no network gateway was found. Check your Wi-Fi or cable connection."
    return {"success": True, "rows": [], "summary": None, "events": [],
            "message": message, "monitor_running": monitor_running()}


def start_monitor():
    global monitor_process, monitor_was_started
    if not monitor_running():
        monitor_process = subprocess.Popen([sys.executable, "netdiag.py"], cwd=ROOT)
        monitor_was_started = True
    return monitor_running()


def stop_monitor():
    global monitor_process, monitor_was_started
    if monitor_running():
        monitor_process.terminate()
        try:
            monitor_process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            monitor_process.kill()
            monitor_process.wait(timeout=3)
    monitor_process = None
    monitor_was_started = False


def mac_for(ip):
    output = subprocess.run(["arp", "-a", ip], capture_output=True, text=True,
                            errors="ignore").stdout
    match = re.search(r"\b([0-9a-f]{2}(?:-[0-9a-f]{2}){5})\b", output, re.I)
    return match.group(1).upper() if match else None


OUI_VENDORS = {
    "00-19-30": "ZTE", "48-0F-CF": "ZTE", "00-E0-FC": "Huawei",
    "28-6E-D4": "Huawei", "00-19-E2": "Nokia", "50-C7-BF": "TP-Link",
    "14-EB-B6": "TP-Link", "C0-25-E9": "TP-Link", "60-32-B1": "TP-Link",
    "40-AE-30": "TP-Link", "00-EB-D8": "Mercusys",
}


def vendor_for(mac):
    return OUI_VENDORS.get((mac or "")[:8], "Unknown")


def upnp_device(ip=""):
    """Discover a local UPnP device and read its public description only."""
    request = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
               "MAN: \"ssdp:discover\"\r\nMX: 1\r\nST: ssdp:all\r\n\r\n").encode()
    responses = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as sock:
            sock.settimeout(0.4)
            sock.sendto(request, ("239.255.255.250", 1900))
            deadline = time.monotonic() + 1.2
            while time.monotonic() < deadline:
                try:
                    raw, _ = sock.recvfrom(8192)
                    text = raw.decode("utf-8", errors="ignore")
                    headers = {key.lower(): value.strip() for key, value in
                               (line.split(":", 1) for line in text.split("\r\n")[1:] if ":" in line)}
                    location = headers.get("location")
                    if location:
                        host = urlparse(location).hostname
                        if not ip or host == ip:
                            responses.append(location)
                except socket.timeout:
                    break
    except OSError:
        return None

    for location in dict.fromkeys(responses):
        try:
            with urllib.request.urlopen(location, timeout=1.5) as response:
                root = ET.fromstring(response.read(150_000))
            device = next((node for node in root.iter() if node.tag.endswith("device")), None)
            if device is None:
                continue
            fields = {node.tag.rsplit("}", 1)[-1]: (node.text or "").strip() for node in device}
            return {"name": fields.get("friendlyName"), "manufacturer": fields.get("manufacturer"),
                    "model": fields.get("modelName") or fields.get("modelNumber"), "source": "UPnP"}
        except (OSError, ET.ParseError, ValueError):
            continue
    return None


def router_model_from_version(raw):
    """Turn a firmware string like AX12v1_1.10.2 into 'AX12 (v1)'."""
    token = (raw or "").split("_")[0].strip()
    # Ignore pure firmware numbers like 1.0.4; they are not a model name.
    if not (re.search(r"[A-Za-z]", token) and re.search(r"\d", token)):
        return None
    match = re.match(r"^(.*?)(v\d+)$", token, re.I)
    if match:
        return f"{match.group(1)} ({match.group(2)})"
    return token or None


def parse_admin_page(html, url=""):
    """Extract a model/name from the router's own public page HTML."""
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    name = (title.group(1).strip() if title else "") or None
    if name and name.lower() in ("opening...", "login", "log in", "router", "sign in"):
        name = None

    def meta(*keys):
        for key in keys:
            for pattern in (rf'<meta[^>]+name=["\']{key}["\'][^>]+content=["\']([^"\']+)',
                            rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']{key}["\']'):
                match = re.search(pattern, html, re.I)
                if match:
                    return match.group(1).strip()
        return None

    version = meta("version")
    model = meta("model", "product", "productname", "device")
    if not model and version:
        model = router_model_from_version(version)
    if not model and name and re.search(r"\d", name):
        model = name
    if not (name or model):
        return None
    return {"name": name, "manufacturer": None, "model": model,
            "version": version, "source": "صفحة الراوتر"}


def read_router_page(url, headers=None):
    """GET a router page over the LAN and decode it, handling gzip/deflate."""
    request = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=1.5,
                                context=ssl._create_unverified_context()) as response:
        raw = response.read(150_000)
        encoding = (response.headers.get("Content-Encoding") or "").lower()
        final_url = response.geturl()
    if "gzip" in encoding or raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)[:500_000]
        except (OSError, EOFError):
            pass
    elif "deflate" in encoding:
        try:
            raw = zlib.decompress(raw)[:500_000]
        except zlib.error:
            pass
    return raw.decode("utf-8", errors="ignore"), final_url


def admin_page(gateway):
    """Read the router's own public page (no login) to guess the model."""
    if not gateway:
        return None
    for scheme in ("http", "https"):
        url = f"{scheme}://{gateway}/"
        try:
            html, final_url = read_router_page(url)
        except (OSError, ValueError):
            continue
        refresh = re.search(r'http-equiv=["\']?refresh["\']?[^>]*content=["\'][^"\']*url=([^"\';]+)',
                            html, re.I)
        if refresh:
            try:
                html, _ = read_router_page(urljoin(final_url, refresh.group(1).strip()))
            except (OSError, ValueError):
                pass
        parsed = parse_admin_page(html, final_url)
        if parsed:
            return parsed
    return None


def device_info(onu_ip=""):
    gateway, dns = find_gateway_and_dns()
    router_mac = mac_for(gateway) if gateway else None
    router_upnp = upnp_device(gateway) if gateway else None
    router_page = admin_page(gateway) if gateway and not router_upnp else None
    data = {"gateway": gateway or None, "dns": dns or None, "wifi": wifi_info(),
            "router_mac": router_mac, "router_vendor": vendor_for(router_mac),
            "router_device": router_upnp or router_page, "onu": None}
    if not onu_ip:
        return data
    try:
        address = ipaddress.ip_address(onu_ip)
        if not address.is_private:
            raise ValueError
    except ValueError:
        data["onu"] = {"ip": onu_ip, "error": "Use a private local IP address only."}
        return data
    open_ports = []
    for port in (80, 443):
        try:
            with socket.create_connection((str(address), port), timeout=1):
                open_ports.append(port)
        except OSError:
            pass
    onu_mac = mac_for(str(address))
    data["onu"] = {"ip": str(address), "reachable": bool(open_ports), "web_ports": open_ports,
                   "mac": onu_mac, "vendor": vendor_for(onu_mac), "device": upnp_device(str(address))}
    return data


class DashboardHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # Always serve fresh pages so an edited HTML file is not hidden by a cached copy.
        if self.path.endswith((".html", ".js", ".css")):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/data":
            payload = json.dumps(api_data()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if parsed.path == "/api/device-info":
            onu_ip = parse_qs(parsed.query).get("onu_ip", [""])[0]
            payload = json.dumps({"success": True, **device_info(onu_ip)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path == "/":
            self.path = "/dashboard.html"
        super().do_GET()

    def do_POST(self):
        action = urlparse(self.path).path
        if action == "/api/monitor/start":
            start_monitor()
        elif action == "/api/monitor/stop":
            stop_monitor()
        else:
            self.send_error(404)
            return
        payload = json.dumps({"success": True, "monitor_running": monitor_running()}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8765), DashboardHandler)
    print("Dashboard running at http://127.0.0.1:8765")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()
