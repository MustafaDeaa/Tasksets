"""chart - turns netdiag_log.csv into report.html"""
import csv
import os
import webbrowser
from pathlib import Path

from netdiag import EXTERNAL, LOG_FILE, NET_SPIKE, ROUTER_SPIKE

OUTPUT = "report.html"
WIDTH, HEIGHT = 1000, 160
RECENT_SAMPLES = 80  # build the chart from the newest monitoring window only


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
    return (f'<section class="panel"><h2>{title}</h2><p>avg {avg:.0f}ms · max {max(values, default=0)}ms · '
            f"lost {lost} ({100 * lost / len(rows):.1f}%) · top of chart {top:.0f}ms</p>"
            f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" preserveAspectRatio="none">{"".join(bars)}</svg></section>')


def build(rows):
    panels = panel(rows, "router", "Router", ROUTER_SPIKE)
    panels += "".join(panel(rows, h, h, NET_SPIKE) for h in EXTERNAL)
    start, end = (rows[i]["time"].replace("T", " ") for i in (0, -1))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Network report</title>
<style>
:root {{
  color-scheme: light dark;
  --bg: #f4f7fc;
  --panel: #ffffff;
  --text: #16203a;
  --muted: #5b6b8c;
  --line: #dde5f2;
  font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
}}
* {{ box-sizing: border-box; }}
body {{
  max-width: 1040px;
  margin: 0 auto;
  padding: 36px 20px 56px;
  color: var(--text);
  line-height: 1.5;
  background:
    radial-gradient(900px 420px at 100% -10%, #dbe7ff, transparent 60%),
    var(--bg);
  -webkit-font-smoothing: antialiased;
}}
h1 {{ margin: 0 0 6px; font-size: clamp(1.5rem, 3vw, 2rem); letter-spacing: -0.01em; }}
p {{ color: var(--muted); }}
.panel {{
  padding: 18px 20px 16px;
  margin: 18px 0;
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 12px 28px rgba(20, 35, 70, 0.08);
}}
.panel h2 {{ margin: 0 0 8px; font-size: 1rem; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 16px; align-items: center; margin: 8px 0 4px; }}
.legend span {{ display: inline-flex; align-items: center; gap: 6px; }}
.dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; box-shadow: 0 0 0 3px rgba(0, 0, 0, 0.04); }}
svg {{ display: block; width: 100%; height: {HEIGHT}px; margin-top: 10px; border-bottom: 1px solid #c9d4e6; }}
svg rect {{ transition: filter 0.15s ease; }}
svg rect:hover {{ filter: brightness(1.12); }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg: #0b1220; --panel: #121c31; --text: #e8efff; --muted: #9aaccd; --line: #24395e; }}
  body {{ background: radial-gradient(900px 420px at 100% -10%, #17325f, transparent 60%), var(--bg); }}
  svg {{ border-bottom-color: #2a4066; }}
}}
@media print {{
  body {{ max-width: none; padding: 0; background: #fff; color: #000; }}
  .panel {{ box-shadow: none; break-inside: avoid; }}
}}
</style>
</head>
<body>
<h1>Network report</h1>
<p>{start} → {end} · {len(rows)} samples</p>
<p class="legend"><span><i class="dot" style="background:#30a46c"></i>Normal</span><span><i class="dot" style="background:#f5a623"></i>Slow</span><span><i class="dot" style="background:#e5484d"></i>Lost</span>Hover any bar for its time.</p>
{panels}
</body>
</html>
"""


def main():
    try:
        with open(LOG_FILE, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))[-RECENT_SAMPLES:]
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
