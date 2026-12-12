const $ = (id) => document.getElementById(id),
  number = (n, s = "") => (n == null ? "—" : `${Number(n).toFixed(0)}${s}`),
  time = (iso) => (iso ? iso.replace("T", " ").slice(0, 19) : "—");
function klass(v) {
  return v === "LOST" ? "lost" : Number(v) > 100 ? "slow" : "";
}
function liveValue(id, v) {
  const el = $(id);
  el.textContent = v === "LOST" ? "فقدان" : `${v} ms`;
  el.className =
    "value " +
    (klass(v) === "lost" ? "bad" : klass(v) === "slow" ? "warn" : "good");
}
function render(data) {
  $("monitorState").textContent = data.monitor_running
    ? "المراقبة تعمل الآن"
    : "المراقبة متوقفة";
  const s = data.summary;
  if (!s) {
    $("verdict").textContent =
      data.message ===
      "Monitoring stopped: no network gateway was found. Check your Wi-Fi or cable connection."
        ? "توقفت المراقبة: لا توجد بوابة شبكة. تحقق من اتصال Wi‑Fi أو الكيبل."
        : "بانتظار قراءات مباشرة. اضغط بدء المراقبة.";
    $("chart").innerHTML = '<p class="empty">بانتظار ملف netdiag_log.csv</p>';
    return;
  }
  liveValue("routerNow", s.latest.router);
  liveValue("googleNow", s.latest["8.8.8.8"]);
  liveValue("cloudflareNow", s.latest["1.1.1.1"]);
  $("dnsNow").textContent = s.latest.dns_ok === "False" ? "فشل" : "سليم";
  $("dnsNow").className =
    "value " + (s.latest.dns_ok === "False" ? "bad" : "good");
  $("verdict").textContent = s.verdict;
  $("samples").textContent = s.samples;
  $("routerAvg").textContent = number(s.router.avg, " ms");
  const loss = Math.max(
    s.router.loss,
    ...Object.values(s.networks).map((x) => x.loss),
  );
  $("loss").textContent = number(loss, "%");
  $("loss").className = "value " + (loss ? "warn" : "good");
  $("latest").textContent = time(s.latest.time).slice(11);
  $("range").textContent = `من ${time(s.start)} إلى ${time(s.end)}`;
  const vs = data.rows.map((r) => r["1.1.1.1"]),
    max = Math.max(100, ...vs.filter((x) => x !== "LOST").map(Number));
  $("chart").innerHTML = vs
    .map(
      (v, i) =>
        `<div class="bar ${klass(v)}" style="height:${v === "LOST" ? 100 : Math.max(3, (Number(v) / max) * 100)}%" title="${time(data.rows[i].time)} · ${v === "LOST" ? "فقدان" : v + " ms"}"></div>`,
    )
    .join("");
  $("rows").innerHTML = data.rows
    .slice(-10)
    .reverse()
    .map(
      (r) =>
        `<tr><td dir="ltr">${time(r.time)}</td><td>${r.router} ms</td><td>${r["8.8.8.8"]} ms</td><td>${r["1.1.1.1"]} ms</td><td>${r.dns_ok === "False" ? "فشل" : r.dns_ok ? "سليم" : "—"}</td></tr>`,
    )
    .join("");
  $("events").innerHTML = data.events.length
    ? data.events
        .slice()
        .reverse()
        .map(
          (e) =>
            `<div class="event"><b>${e.type}</b><span>${time(e.start)} · ${e.samples} قياسات متأثرة</span></div>`,
        )
        .join("")
    : '<p class="empty">لم تُرصد مشكلة متواصلة.</p>';
}
async function monitor(action) {
  await fetch("/api/monitor/" + action, { method: "POST" });
  load();
}
async function load() {
  try {
    const res = await fetch("/api/data", { cache: "no-store" });
    render(await res.json());
  } catch {
    $("verdict").textContent =
      "تعذّر الاتصال بالخادم. تأكد من تشغيل dashboard.py.";
  }
}
load();
setInterval(load, 1000);
