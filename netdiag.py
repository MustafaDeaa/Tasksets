"""netdiag - finds where lag/drops come from (Windows). Stop with Ctrl+C."""
import csv
import argparse
import os
import re
import socket
import statistics
import struct
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

EXTERNAL = ["8.8.8.8", "1.1.1.1"]
WINDOW = 30            # samples per diagnosis
ROUTER_SPIKE = 30      # ms
NET_SPIKE = 100        # ms
LOG_FILE = "netdiag_log.csv"


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="ignore").stdout


def powershell(command):
    return run(["powershell", "-NoProfile", "-Command", command]).strip()


def find_gateway_and_dns():
    route = ("(Get-NetRoute -DestinationPrefix 0.0.0.0/0 | "
            "Sort-Object RouteMetric | Select-Object -First 1)")
    gateway = powershell(f"{route}.NextHop")
    dns = powershell(f"(Get-DnsClientServerAddress -InterfaceIndex {route}.ifIndex "
                    "-AddressFamily IPv4).ServerAddresses | Select-Object -First 1")
    return gateway, dns or gateway


def ping(host):
    """Round trip in ms, or None if lost."""
    out = run(["ping", "-n", "1", "-w", "1000", host])
    match = re.search(r"[=<](\d+)\s*ms.*TTL=", out, re.IGNORECASE)
    return int(match.group(1)) if match else None


def dns_ok(server):
    """Send a real DNS query, so the Windows cache can't hide failures."""
    query = struct.pack(">6H", 0x1234, 0x0100, 1, 0, 0, 0)
    query += b"\x06google\x03com\x00" + struct.pack(">2H", 1, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(2)
            s.sendto(query, (server, 53))
            reply = s.recv(512)
        return reply[:2] == query[:2] and (reply[3] & 0x0F) == 0
    except OSError:
        return False


def wifi_info():
    out = run(["netsh", "wlan", "show", "interfaces"])
    info = {}
    for key in ("Signal", "Channel", "Radio type"):
        match = re.search(rf"^\s*{key}\s*:\s*(.+)$", out, re.MULTILINE)
        if match:
            info[key] = match.group(1).strip()
    return info


def stats(values, spike):
    if not values:
        return {"avg": 0, "jitter": 0, "loss": 0, "bad": 0}
    ok = [v for v in values if v is not None]
    jumps = [abs(a - b) for a, b in zip(ok, ok[1:])]
    return {
        "avg": statistics.mean(ok) if ok else 0,
        "jitter": statistics.mean(jumps) if jumps else 0,
        "loss": 100 * (len(values) - len(ok)) / len(values),
        # a sample is bad if it is lost or too slow
        "bad": 100 * sum(v is None or v > spike for v in values) / len(values),
    }


def diagnose(router, nets, dns_results):
    """router: list of ms/None, nets: {host: list}, dns_results: list of bool."""
    r = stats(router, ROUTER_SPIKE)
    n = {host: stats(v, NET_SPIKE) for host, v in nets.items()}
    router_silent = r["loss"] == 100 and any(s["loss"] < 100 for s in n.values())
    bad = [host for host, s in n.items() if s["bad"] >= 10]

    if not router_silent and r["bad"] >= 10:
        return "LOCAL: problem between this PC and the router (Wi-Fi / cable)"
    if len(bad) == len(n):
        return "LINE: router is fine, internet is bad (heavy download or ISP)"
    if bad:
        return f"PATH: only {', '.join(bad)} is bad (that server or its route)"
    if dns_results and dns_results.count(False) / len(dns_results) >= 0.5:
        return "DNS: ping works but name lookups fail"
    return "OK: no clear problem"


def parse_args():
    parser = argparse.ArgumentParser(description="Monitor router, internet paths, and DNS.")
    parser.add_argument("--samples", type=int, default=0,
                        help="Stop after this many samples (0 = run until Ctrl+C).")
    parser.add_argument("--interval", type=float, default=1.0,
                        help="Seconds between samples (default: 1).")
    parser.add_argument("--log", default=LOG_FILE, help="CSV file to append to.")
    return parser.parse_args()


def main():
    args = parse_args()
    gateway, dns_server = find_gateway_and_dns()
    if not gateway:
        print("No gateway found. Are you connected?")
        return
    hosts = [gateway] + EXTERNAL
    print(f"Router: {gateway} | DNS: {dns_server} | Wi-Fi: {wifi_info() or 'not used'}")

    history = {h: [] for h in hosts}
    dns_history = []
    new_file = not os.path.exists(args.log) or os.path.getsize(args.log) == 0

    with open(args.log, "a", newline="", encoding="utf-8") as f, ThreadPoolExecutor(len(hosts)) as pool:
        log = csv.writer(f)
        if new_file:
            log.writerow(["time", "router"] + EXTERNAL + ["dns_ok"])
        count = 0
        try:
            while True:
                started = time.time()
                results = list(pool.map(ping, hosts))
                for host, ms in zip(hosts, results):
                    history[host].append(ms)

                dns_state = ""
                if count % 5 == 0:
                    dns_state = dns_ok(dns_server)
                    dns_history.append(dns_state)
                count += 1

                shown = ["LOST" if ms is None else ms for ms in results]
                now = datetime.now()
                log.writerow([now.isoformat(timespec="seconds")] + shown + [dns_state])
                f.flush()
                print(f"{now:%H:%M:%S}  " + "  ".join(
                    f"{name}={v}" for name, v in zip(["router"] + EXTERNAL, shown)))

                if count % WINDOW == 0:
                    verdict = diagnose(history[gateway][-WINDOW:],
                                    {h: history[h][-WINDOW:] for h in EXTERNAL},
                                    dns_history[-6:])
                    print(f"--- {verdict}\n")

                if args.samples and count >= args.samples:
                    break

                time.sleep(max(0, args.interval - (time.time() - started)))
        except KeyboardInterrupt:
            pass

    size = min(len(v) for v in history.values())
    if not size:
        return
    print("\n=== SUMMARY ===")
    for name, host in zip(["router"] + EXTERNAL, hosts):
        s = stats(history[host][:size], ROUTER_SPIKE if host == gateway else NET_SPIKE)
        print(f"{name:10} avg={s['avg']:.0f}ms jitter={s['jitter']:.0f}ms loss={s['loss']:.1f}%")
    print(diagnose(history[gateway][:size],
                {h: history[h][:size] for h in EXTERNAL}, dns_history))
    print(f"Full log: {os.path.abspath(args.log)}")


if __name__ == "__main__":
    main()
