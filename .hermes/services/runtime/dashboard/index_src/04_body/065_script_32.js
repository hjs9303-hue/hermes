<script>
/* 261212-113: 공포탐욕 × 채널 심리 역발상 지표 */
(function(){
  function el(id){ return document.getElementById(id); }
  function render(d){
    var body = el("ci-body"), sc = el("ci-score"), zone = el("ci-zone"), bar = el("ci-bar");
    if (!body) return;
    if (!d || !d.ok){
      body.innerHTML = '<div style="color:#fbbf24;">' + ((d && d.error) || "역발상 지표를 아직 만들지 않았어요") + '</div>';
      if (zone){ zone.textContent = "자료 없음"; }
      return;
    }
    var s = d.score;
    if (sc) sc.textContent = (s === null || s === undefined) ? "--" : s;
    if (zone){ zone.textContent = d.zone || "미수집"; zone.style.color = d.zone_color || "#94a3b8"; zone.style.background = "rgba(255,255,255,0.08)"; }
    if (bar && s !== null && s !== undefined){ bar.style.width = Math.max(0, Math.min(100, s)) + "%"; bar.style.background = d.zone_color || "#38bdf8"; }
    var c = d.components || {};
    function line(label, val, extra){
      return '<div style="display:flex; justify-content:space-between; gap:10px; padding:2px 0;">'
        + '<span style="color:var(--text-muted);">' + label + '</span>'
        + '<span style="color:#e2e8f0; font-weight:600; text-align:right;">' + val + (extra ? '<span style="color:#64748b; font-weight:400; font-size:0.72rem;"> ' + extra + '</span>' : '') + '</span></div>';
    }
    var h = '';
    var fg = c.fear_greed || {};
    h += line("공포탐욕", (fg.value === null || fg.value === undefined) ? "미수집" : (fg.value + " (" + (fg.label || "-") + ")"),
              (fg.fear_score === null || fg.fear_score === undefined) ? "" : "역점수 " + fg.fear_score);
    var vx = c.vix || {};
    h += line("VIX", (vx.value === null || vx.value === undefined) ? "미수집" : vx.value,
              (vx.fear_score === null || vx.fear_score === undefined) ? "" : "공포 " + vx.fear_score);
    var ch = c.channel || {};
    h += line("채널 톤", (ch.heat === null || ch.heat === undefined) ? "근거 부족" : ("heat " + ch.heat),
              (ch.fear_score === null || ch.fear_score === undefined) ? "" : "공포 " + ch.fear_score);
    h += '<div style="margin-top:8px; font-size:0.78rem; color:#cbd5e1; line-height:1.45;">' + (d.guide || "") + '</div>';
    if (d.missing_components && d.missing_components.length){
      h += '<div style="margin-top:6px; font-size:0.74rem; color:#fbbf24;">미수집으로 뺀 지표: ' + d.missing_components.join(", ") + '</div>';
    }
    var chs = d.channels || [];
    if (chs.length){
      h += '<div style="margin-top:8px; font-size:0.74rem; color:var(--text-sub);">'
        + chs.map(function(x){ return x.channel + " " + x.tone + (x.heat === null ? "" : "(" + x.heat + ")"); }).join(" · ") + '</div>';
    }
    body.innerHTML = h;
  }
  function load(){
    fetch("/api/investment/contrarian-index").then(function(r){ return r.json(); }).then(render)
      .catch(function(){ var b = el("ci-body"); if (b) b.textContent = "역발상 지표를 불러오지 못했어요"; });
  }
  function refresh(){
    var btn = el("ci-refresh");
    if (btn){ btn.disabled = true; btn.textContent = "계산 중…"; }
    fetch("/api/investment/contrarian-index/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ days: 7 }) })
      .then(function(r){ return r.json(); })
      .then(function(d){ if (!d || !d.ok) alert((d && d.error) || "재계산하지 못했어요"); load(); })
      .catch(function(){ alert("재계산하지 못했어요"); })
      .then(function(){ if (btn){ btn.disabled = false; btn.textContent = "다시 계산"; } });
  }
  function boot(){
    var b = el("ci-refresh");
    if (b) b.addEventListener("click", refresh);
    if (el("contrarian-card")) load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
