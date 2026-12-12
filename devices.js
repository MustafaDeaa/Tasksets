const $ = (id) => document.getElementById(id),
  unknown = "غير مكتشف";

function set(id, value) {
  $(id).textContent = value || unknown;
}

function router(data) {
  const device = data.router_device || {};
  set("routerModel", device.model);
  set("routerMaker", device.manufacturer || data.router_vendor);
  set("gateway", data.gateway);
  set("dns", data.dns);
  set("routerMac", data.router_mac);
  set("signal", data.wifi?.Signal);
  set("channel", data.wifi?.Channel);
  set("radio", data.wifi?.["Radio type"]);
  $("routerSource").textContent = device.source
    ? `تم الكشف عبر ${device.source}.`
    : "لم يُكشف الموديل؛ الشركة مقدّرة من MAC فقط.";
}

function onu(info) {
  if (!info) return;
  const result = $("onuResult"),
    details = $("onuDetails");
  if (info.error) {
    result.textContent = "العنوان غير صالح: استخدم IP محلياً فقط.";
    result.className = "result warn";
    details.classList.remove("show");
    return;
  }
  if (!info.reachable) {
    result.textContent = `لا يمكن الوصول إلى ${info.ip} عبر لوحة الويب.`;
    result.className = "result warn";
    details.classList.remove("show");
    return;
  }
  const device = info.device || {};
  result.textContent =
    `تم الوصول إلى ${info.ip} عبر المنفذ: ${info.web_ports.join(", ")}` +
    (device.source ? "، واكتُشف عبر UPnP." : "، لكن لم يكشف UPnP الموديل.");
  result.className = "result ok";
  set("onuMaker", device.manufacturer || info.vendor);
  set("onuModel", device.model);
  set("onuMac", info.mac);
  details.classList.add("show");
}

async function load(ip = "") {
  try {
    const response = await fetch(
      "/api/device-info?onu_ip=" + encodeURIComponent(ip),
      { cache: "no-store" },
    );
    if (!response.ok) throw new Error(response.status);
    const data = await response.json();
    router(data);
    onu(data.onu);
  } catch {
    $("routerSource").textContent = "تعذّر الاتصال بخادم اللوحة.";
    $("onuResult").textContent = "تعذّر الاتصال بخادم اللوحة.";
    $("onuResult").className = "result warn";
  }
}

$("onuForm").addEventListener("submit", (event) => {
  event.preventDefault();
  load($("onuIp").value.trim());
});
load();
