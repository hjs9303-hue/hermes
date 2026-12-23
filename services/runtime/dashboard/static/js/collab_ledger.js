/* 협업관제 · 통합 업무 장부 (261217-ORG07) — 2026-12-18 keyring1-4
   다섯 칸을 한 화면에: 대기 · 진행 · 검토 · 완료 · 실패
   API: GET /api/ticket-ledger  (routes/ledger.py, 읽기 전용 · 캐시)
   탭을 새로 만들지 않고 「작업」 탭 안 세그먼트로 붙는다(TABGROUPS.ledger). */
(function () {
  if (window.__collabLedger) return;
  window.__collabLedger = true;

  var $ = function (id) { return document.getElementById(id); };

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var css = ""
    + ".lg-wrap{display:flex;flex-direction:column;gap:10px;padding:2px 0 24px}"
    + ".lg-dup{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;background:#f4faf5;border:1px solid #cfe3d4;border-radius:10px;padding:7px 10px;color:#245c3d}"
    + ".lg-dup b{font-size:13px}"
    + ".lg-cols{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}"
    + "@media(max-width:820px){.lg-cols{grid-template-columns:repeat(2,minmax(0,1fr))}}"
    + ".lg-col{background:#fffdf6;border:1px solid #e7dfcd;border-radius:12px;padding:8px;min-width:0}"
    + ".lg-col h3{margin:0 0 4px;font-size:12.5px;display:flex;align-items:center;justify-content:space-between;gap:6px;color:#4c473c}"
    + ".lg-col h3 .n{font-size:14px;font-weight:700}"
    + ".lg-col .hint{font-size:11px;color:#8a8578;margin:0 0 6px;line-height:1.35;min-height:2.7em}"
    + ".lg-col ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px}"
    + ".lg-it{font-size:11.5px;line-height:1.35;padding:5px 6px;border-radius:8px;background:#faf7ee;border:1px solid #efe8d8;overflow-wrap:anywhere}"
    + ".lg-it .id{display:block;font-size:10.5px;color:#8a8578;letter-spacing:.2px}"
    + ".lg-it .meta{display:block;font-size:10.5px;color:#7a7264;margin-top:2px}"
    + ".lg-col.k-wait{border-top:3px solid #b7791f} .lg-col.k-doing{border-top:3px solid #2d6a4f}"
    + ".lg-col.k-review{border-top:3px solid #3b6ea5} .lg-col.k-done{border-top:3px solid #4a7c59}"
    + ".lg-col.k-fail{border-top:3px solid #a33b2e}"
    + ".lg-note{font-size:11.5px;color:#8a8578}"
    + "html[data-ds-theme='dark'] .lg-col,html[data-theme='dark'] .lg-col{background:#26251f;border-color:#3a3833}"
    + "html[data-ds-theme='dark'] .lg-it,html[data-theme='dark'] .lg-it{background:#2e2c26;border-color:#403d34;color:#d8d2c4}"
    + "html[data-ds-theme='dark'] .lg-col h3,html[data-theme='dark'] .lg-col h3{color:#cfc9bb}"
    + "html[data-ds-theme='dark'] .lg-dup,html[data-theme='dark'] .lg-dup{background:#1b3327;border-color:#2a4c39;color:#9fd8b4}";

  function addStyle() {
    if ($("lg-css")) return;
    var st = document.createElement("style");
    st.id = "lg-css";
    st.textContent = css;
    document.head.appendChild(st);
  }

  function inject() {
    if ($("pane-ledger")) return true;
    if (!$("tabs")) return false;
    var pane = document.createElement("div");
    pane.className = "pane";
    pane.id = "pane-ledger";
    pane.innerHTML = '<section>'
      + '<h2>통합 업무 장부 <span class="count" id="lg-at"></span></h2>'
      + '<div class="sub2">대기·진행·검토·완료·실패를 한 화면에 모았습니다. 숫자는 티켓 DB와 큐 폴더에서 직접 셉니다.</div>'
      + '<div class="lg-wrap">'
      + '<div class="lg-dup" id="lg-dup"><span>중복 차단 …</span></div>'
      + '<div class="lg-cols" id="lg-cols">'
      + '<div class="lg-col"><div class="hint">불러오는 중…</div></div>'
      + '</div>'
      + '<div class="lg-note" id="lg-note"></div>'
      + '</div></section>';
    var main = document.querySelector("main") || document.body;
    main.appendChild(pane);
    addStyle();
    return true;
  }

  function colCard(c) {
    var items = (c.items || []);
    var lis = items.slice(0, 8).map(function (it) {
      var meta = [];
      if (it.who) meta.push(it.who);
      if (it.owner && it.owner !== "any") meta.push(it.owner);
      if (it.lease) meta.push("~" + String(it.lease).slice(11, 16));
      return '<li class="lg-it"><span class="id">' + esc(it.id || "") + "</span>"
        + esc(it.title || "") + (meta.length ? '<span class="meta">' + esc(meta.join(" · ")) + "</span>" : "")
        + "</li>";
    }).join("");
    var total = (c.count != null ? c.count : (c.total != null ? c.total : items.length));
    var more = items.length > 8 ? '<li class="lg-note">… ' + (items.length - 8) + "건 더</li>" : "";
    return '<div class="lg-col k-' + esc(c.key) + '">'
      + "<h3><span>" + esc(c.title) + '</span><span class="n">' + esc(String(total)) + "</span></h3>"
      + '<p class="hint">' + esc(c.hint || "") + "</p>"
      + "<ul>" + (lis || '<li class="lg-note">없음</li>') + more + "</ul></div>";
  }

  function render(d) {
    if (!d || d.ok === false) return;
    var dup = d.dup || {};
    $("lg-dup").innerHTML = "<span>중복 차단 <b>" + esc(String(dup.intake_blocked || 0)) + "</b>건</span>"
      + "<span>입구 반려 " + esc(String(dup.intake_total_rejects || 0)) + "건</span>"
      + "<span>회수 " + esc(String(dup.reaped || 0)) + "회</span>"
      + '<span class="lg-note">' + esc(dup.note || "") + "</span>";
    $("lg-cols").innerHTML = (d.columns || []).map(colCard).join("");
    $("lg-at").textContent = d.ts || "";
  }

  function load() {
    var box = $("lg-cols");
    if (box && !box.querySelector(".k-wait")) box.innerHTML = '<div class="lg-col"><div class="hint">불러오는 중…</div></div>';
    fetch("/api/ticket-ledger", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("장부를 읽지 못했어요 (" + r.status + ")"); return r.json(); })
      .then(render)
      .catch(function (e) {
        var b = $("lg-cols");
        if (b) b.innerHTML = '<div class="lg-col"><div class="hint">' + esc(e.message) + "</div></div>";
      });
  }

  window.__ledgerRender = load;

  function hook() {
    document.addEventListener("click", function (e) {
      var s = e.target.closest('.seg[data-sub="ledger"]');
      if (!s) return;
      setTimeout(load, 0);
    }, true);
    if (location.hash === "#ledger") setTimeout(function () {
      try { if (typeof activate === "function") activate("ledger"); } catch (err) {}
      load();
    }, 120);
  }

  function boot() {
    if (!inject()) { setTimeout(boot, 200); return; }
    hook();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
