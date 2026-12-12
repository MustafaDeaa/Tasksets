"""report - lists the problem periods found in netdiag_log.csv."""
import csv
from collections import Counter
from datetime import datetime

from netdiag import EXTERNAL, LOG_FILE, NET_SPIKE, ROUTER_SPIKE

MAX_GAP = 5    # seconds between bad samples inside one event
MIN_BAD = 3    # ignore events with fewer bad samples
RECENT_SAMPLES = 80  # show only the newest monitoring window


def is_bad(value, spike):
    try:
        return value == "LOST" or int(value) > spike
    except (TypeError, ValueError):
        return False


def classify(row, router_replies):
    if router_replies and is_bad(row.get("router"), ROUTER_SPIKE):
        return "LOCAL"
    bad = [h for h in EXTERNAL if is_bad(row.get(h), NET_SPIKE)]
    if len(bad) == len(EXTERNAL):
        return "LINE"
    if bad:
        return "PATH " + bad[0]
    if row.get("dns_ok") == "False":
        return "DNS"
    return None


def find_events(rows):
    router_replies = any(r["router"] != "LOST" for r in rows)
    events, current = [], []
    for row in rows:
        kind = classify(row, router_replies)
        if not kind:
            continue
        try:
            when = datetime.fromisoformat(row["time"])
        except (KeyError, TypeError, ValueError):
            continue
        # A different fault kind is a new incident even when it happens immediately.
        if current and ((when - current[-1][0]).total_seconds() > MAX_GAP or
                        kind != current[-1][1]):
            events.append(current)
            current = []
        current.append((when, kind))
    events.append(current)
    return [e for e in events if len(e) >= MIN_BAD]


def main():
    try:
        with open(LOG_FILE, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))[-RECENT_SAMPLES:]
    except FileNotFoundError:
        print("No log yet. Run netdiag.py first.")
        return

    events = find_events(rows)
    print(f"Samples: {len(rows)} | Problem periods: {len(events)}\n")
    for e in events:
        start, end = e[0][0], e[-1][0]
        kind = Counter(k for _, k in e).most_common(1)[0][0]
        seconds = (end - start).total_seconds() + 1
        print(f"{start:%Y-%m-%d %H:%M:%S}  {seconds:4.0f}s  {kind}  ({len(e)} bad samples)")
    if events:
        totals = Counter(Counter(k for _, k in e).most_common(1)[0][0] for e in events)
        print("\nTotals:", ", ".join(f"{k}: {v}" for k, v in totals.most_common()))


if __name__ == "__main__":
    main()
