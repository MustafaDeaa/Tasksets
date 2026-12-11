"""loadtest - how much does ping rise while the line is busy? (bufferbloat)"""
import statistics
import threading
import time
import urllib.request

from netdiag import find_gateway_and_dns, ping

DOWN_URL = "https://speed.cloudflare.com/__down?bytes=10000000"
UP_URL = "https://speed.cloudflare.com/__up"
TARGET = "8.8.8.8"
SECONDS = 15
THREADS = 4
HEADERS = {"User-Agent": "Mozilla/5.0"}


def download(stop, total, errors):
    while not stop.is_set():
        try:
            request = urllib.request.Request(DOWN_URL, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=10) as response:
                while not stop.is_set():
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total.append(len(chunk))
        except OSError as e:
            errors.append(str(e))
            time.sleep(1)


def upload(stop, total, errors):
    data = bytes(500_000)
    while not stop.is_set():
        try:
            request = urllib.request.Request(UP_URL, data=data, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read()
            if not stop.is_set():
                total.append(len(data))
        except OSError as e:
            errors.append(str(e))
            time.sleep(1)


def measure(gateway, seconds):
    router, net = [], []
    end = time.time() + seconds
    while time.time() < end:
        router.append(ping(gateway))
        net.append(ping(TARGET))
        time.sleep(0.5)
    return summary(router), summary(net)


def summary(values):
    ok = [v for v in values if v is not None]
    loss = 100 * (len(values) - len(ok)) / len(values)
    return (statistics.median(ok) if ok else None), loss


def under_load(worker, gateway):
    stop, total, errors = threading.Event(), [], []
    for _ in range(THREADS):
        threading.Thread(target=worker, args=(stop, total, errors), daemon=True).start()
    time.sleep(2)  # let the transfer ramp up
    total.clear()
    started = time.time()
    result = measure(gateway, SECONDS)
    elapsed = time.time() - started
    stop.set()
    mbps = sum(total) * 8 / elapsed / 1_000_000
    return result, mbps, sum(total) / 1_000_000, errors


def show(name, result):
    (router, router_loss), (net, net_loss) = result
    print(f"{name:9} router={router}ms (loss {router_loss:.0f}%)  "
          f"net={net}ms (loss {net_loss:.0f}%)")


def verdict(idle, loaded):
    if idle[1][0] is None or loaded[1][0] is None:
        return "no ping replies, can't judge"
    rise = loaded[1][0] - idle[1][0]
    level = "GOOD" if rise < 30 else "MEDIUM" if rise < 100 else "BAD (bufferbloat)"
    text = f"{level}: ping rose by {rise:.0f}ms"
    if idle[0][0] is not None and loaded[0][0] is not None:
        if loaded[0][0] - idle[0][0] >= 30:
            text += " - router ping rose too, so Wi-Fi is part of it"
    return text


def main():
    gateway, _ = find_gateway_and_dns()
    if not gateway:
        print("No gateway found.")
        return
    print("Close downloads on all devices. This test uses data from your plan.\n")
    idle = measure(gateway, 10)
    show("idle", idle)
    for name, worker in (("download", download), ("upload", upload)):
        result, mbps, megabytes, errors = under_load(worker, gateway)
        show(name, result)
        if mbps < 1:
            print(f"  test failed, almost no data moved. {errors[:1]}\n")
        else:
            print(f"  speed ~{mbps:.1f} Mbps ({megabytes:.0f} MB) -> {verdict(idle, result)}\n")
        time.sleep(3)


if __name__ == "__main__":
    main()