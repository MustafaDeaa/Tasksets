"""chart - turns netdiag_log.csv into report.html"""
import csv
import os
import webbrowser
from pathlib import Path

from netdiag import EXTERNAL, LOG_FILE, NET_SPIKE, ROUTER_SPIKE

OUTPUT = "report.html"
WIDTH, HEIGHT = 1000, 160


def panel(rows, column, title, limit):
    size = max(1, -(-len(rows) // WIDTH))  # samples per bar (rounded up)
    buckets = [rows[i:i + size] for i in range(0, len(rows), size)]
    values = [int(r[column]) for r in rows if r[column] != "LOST"]
    lost = len(rows) - len(values)
    top = max(values + [limit]) * 1.1
    step = WIDTH / len(buckets)
    bars = []
    for i, bucket in enumerate(buckets):
        ok = [int(r[column]) for r in bucket if r[column] != "LOST"]
        dropped = len(ok) < len(bucket)
        worst = max(ok, default=0)
        height = HEIGHT if dropped else worst / top * HEIGHT
        color = "#e5484d" if dropped else "#f5a623" if worst > limit else "#30a46c"
        tip = f"{bucket[0]['time'].replace('T', ' ')} | {'LOST' if dropped else f'{worst}ms'}"
        bars.append(f'<rect x="{i * step:.2f}" y="{HEIGHT - height:.1f}" width="{step:.2f}" '
                    f'height="{height:.1f}" fill="{color}"><title>{tip}</title></rect>')
    avg = sum(values) / len(values) if values else 0
    return (f"<h2>{title}</h2><p>avg {avg:.0f}ms · max {max(values, default=0)}ms · "
            f"lost {lost} ({100 * lost / len(rows):.1f}%) · top of chart {top:.0f}ms</p>"
            f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" preserveAspectRatio="none">{"".join(bars)}</svg>')


def build(rows):
    panels = panel(rows, "router", "Router", ROUTER_SPIKE)
    panels += "".join(panel(rows, h, h, NET_SPIKE) for h in EXTERNAL)
    start, end = (rows[i]["time"].replace("T", " ") for i in (0, -1))
    return f"""<!doctype html><meta charset="utf-8"><title>Network report</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root {{ color-scheme: light dark; }}
body {{ font-family: sans-serif; max-width: 1000px; margin: auto; padding: 16px; }}
svg {{ width: 100%; height: {HEIGHT}px; border-bottom: 1px solid gray; }}
</style>
<h1>Network report</h1><p>{start} → {end} · {len(rows)} samples<br>
Green = normal, orange = slow, red = lost. Hover a bar to see its time.</p>{panels}"""


def main():
    try:
        with open(LOG_FILE, newline="") as f:
            rows = [r for r in csv.DictReader(f) if r["dns_ok"] is not None]
    except FileNotFoundError:
        rows = []
    if not rows:
        print("No data yet. Run netdiag.py first.")
        return
    path = Path(OUTPUT).resolve()
    path.write_text(build(rows), encoding="utf-8")
    print(f"Saved: {path}")
    webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()