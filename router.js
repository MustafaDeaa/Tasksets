const $ = (id) => document.getElementById(id),
  unknown = "غير مكتشف";
function set(id, value) {
  $(id).textContent = value || unknown;
}
function router(d) {
  const x = d.router_device || {};
  set("routerName", x.name);
  set("routerMaker", x.manufacturer || d.router_vendor);
  set("routerModel", x.model);
  set("gateway", d.gateway);
  set("routerMac", d.router_mac);
  $("routerSource").textContent = x.source
    ? "تم الكشف عبر " + x.source
    : "الشركة مقدّرة من MAC؛ لم يُكشف موديل عبر UPnP";
  set("signal", d.wifi?.Signal);
  set("channel", d.wifi?.Channel);
  set("radio", d.wifi?.["Radio type"]);
  set("dns", d.dns);
}
function onu(x) {
  if (!x) return;
  const result = $("onuResult");
  if (x.error) {
    result.textContent = "العنوان غير صالح: استخدم IP محلياً فقط.";
    result.className = "result warn";
    return;
  }
  if (!x.reachable) {
    result.textContent = `لا يمكن الوصول إلى ${x.ip} عبر لوحة الويب.`;
    result.className = "result warn";
    $("onuDetails").classList.remove("show");
    return;
  }
  const device = x.device || {};
  result.textContent = `تم الوصول إلى ${x.ip} عبر المنفذ: ${x.web_ports.join(", ")}${device.source ? "، واكتُشف عبر UPnP." : "، لكن لم يكشف UPnP الموديل."}`;
  result.className = "result ok";
  set("onuMaker", device.manufacturer || x.vendor);
  set("onuModel", device.model);
  set("onuMac", x.mac);
  $("onuDetails").classList.add("show");
}
async function load(ip = "") {
  try {
    const response = await fetch(
      "/api/device-info?onu_ip=" + encodeURIComponent(ip),
      { cache: "no-store" },
    );
    const data = await response.json();
    router(data);
    onu(data.onu);
  } catch {
    $("routerSource").textContent = "تعذّر الاتصال بخادم اللوحة.";
  }
}
$("onuForm").addEventListener("submit", (event) => {
  event.preventDefault();
  load($("onuIp").value.trim());
});
load();
