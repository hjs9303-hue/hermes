/* dismiss-notice.js (261217-9934) - shared dismiss helper */
(function () {
  if (window.HermesDismiss) return;
  var PREFIX = "hd_dismiss_";
  function todayKey() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function isDismissed(id) {
    try { var v = localStorage.getItem(PREFIX + id); if (!v) return false; if (v === "forever") return true; return v === todayKey(); } catch (e) { return false; }
  }
  function dismiss(id, mode) { try { localStorage.setItem(PREFIX + id, mode === "forever" ? "forever" : todayKey()); } catch (e) {} }
  function reset(id) { try { localStorage.removeItem(PREFIX + id); } catch (e) {} }
  function attachControls(el) {
    if (!el || el.__hdAttached) return;
    var id = el.getAttribute("data-dismiss-id");
    if (!id) return;
    if (isDismissed(id)) { el.style.display = "none"; return; }
    el.__hdAttached = true;
    var bar = document.createElement("div");
    bar.style.cssText = "display:flex;gap:8px;justify-content:flex-end;margin-top:6px;font-size:12px;opacity:.88;";
    var bToday = document.createElement("button"); bToday.type = "button"; bToday.textContent = "오늘 하루 보지 않기";
    var bForever = document.createElement("button"); bForever.type = "button"; bForever.textContent = "다시 보지 않기";
    [bToday, bForever].forEach(function (b) { b.style.cssText = "border:1px solid currentColor;background:transparent;color:inherit;border-radius:6px;padding:3px 8px;cursor:pointer;"; });
    bToday.addEventListener("click", function () { dismiss(id, "today"); el.style.display = "none"; });
    bForever.addEventListener("click", function () { dismiss(id, "forever"); el.style.display = "none"; });
    bar.appendChild(bToday); bar.appendChild(bForever); el.appendChild(bar);
  }
  function showBanner(opts) {
    if (!opts || !opts.id || isDismissed(opts.id) || !document.body) return null;
    var box = document.createElement("div"); box.setAttribute("data-dismiss-id", opts.id);
    box.style.cssText = "margin:8px 12px;padding:10px 12px;border-radius:10px;border:1px solid rgba(128,128,128,.35);background:rgba(128,128,128,.08);font-size:13px;line-height:1.45;";
    var h = document.createElement("div"); h.style.fontWeight = "700"; h.textContent = opts.title || "안내";
    var p = document.createElement("div"); p.textContent = opts.body || "";
    box.appendChild(h); box.appendChild(p);
    document.body.insertBefore(box, document.body.firstChild);
    attachControls(box); return box;
  }
  function scan() { document.querySelectorAll("[data-dismiss-id]").forEach(attachControls); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", scan); else scan();
  window.HermesDismiss = { isDismissed: isDismissed, dismiss: dismiss, reset: reset, showBanner: showBanner, scan: scan };
})();
