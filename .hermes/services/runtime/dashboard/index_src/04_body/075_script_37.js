<script>
/* 261212-120: 매매 판단 근거 스냅샷 */
(function(){
  function el(id){ return document.getElementById(id); }
  function esc(s){ return String(s === null || s === undefined ? "" : s).replace(/[&<>"]/g, function(c){ return ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"})[c]; }); }
  function num(v, suffix){ return (v === null || v === undefined) ? "미수집" : (v + (suffix || "")); }
  function badge(text, color, bg){ var b = el("ds-badge"); if(!b) return; b.textContent = text; b.style.color = color; b.style.background = bg; }
  function render(d){
    var body = el("ds-body");
    if (!body) return;
    var snaps = (d && d.snapshots) || [];
    if (!snaps.length){
      badge("기록 없음", "#94a3b8", "rgba(255,255,255,0.08)");
      body.innerHTML = '<div style="color:var(--text-muted);">아직 남긴 스냅샷이 없어요. 판단을 내린 직후 "지금 기록"을 눌러 두면 나중에 복기할 수 있어요.</div>';
      return;
    }
    badge("최근 " + snaps.length + "건", "#e2e8f0", "rgba(255,255,255,0.08)");
    /* 261217-68: 정기 갱신이 없어 3일 낡은 값이 오늘 것처럼 보이던 문제 — 나이를 또렷이 적는다. */
    var ageLine = "";
    var newestTs = 0;
    snaps.forEach(function(s){
      var t = new Date(String(s.captured_at || "").replace(" ", "T")).getTime();
      if (!isNaN(t) && t > newestTs) newestTs = t;
    });
    if (newestTs){
      var hoursOld = Math.floor((Date.now() - newestTs) / 3600000);
      if (hoursOld >= 24){
        ageLine = '<div style="color:#fbbf24; font-weight:700; font-size:0.78rem; margin-bottom:6px;">⚠ 최신 기록이 ' + Math.floor(hoursOld / 24) + '일 ' + (hoursOld % 24) + '시간 전이에요 — 정기 기록이 멈춰 있어요. "지금 기록"으로 새로 남겨 주세요.</div>';
      } else {
        ageLine = '<div style="color:var(--text-sub); font-size:0.74rem; margin-bottom:6px;">최신 기록 ' + hoursOld + '시간 전</div>';
      }
    }
    var h = ageLine;
    snaps.forEach(function(s){
      var m = s.market || {}, c = s.channel || {}, items = (s.chart && s.chart.items) || {};
      h += '<div style="padding:9px 0; border-bottom:1px solid rgba(255,255,255,0.06);">';
      h += '<div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; align-items:center;">';
      h += '<span style="font-weight:700; color:#e2e8f0;">' + esc((s.captured_at || "").replace("T", " ").slice(5, 16)) + '</span>';
      h += '<span style="font-size:0.74rem; color:#94a3b8;">' + esc(s.note || s.source || "") + '</span>';
      h += '</div>';
      h += '<div style="font-size:0.78rem; color:#cbd5e1; margin-top:4px; line-height:1.45;">'
         + '시장온도 ' + esc(num(m.temperature, "도")) + ' (' + esc(m.zone_label || "미수집") + ')'
         + ' · 공포탐욕 ' + esc(num(m.fear_greed)) + ' (' + esc(m.fear_greed_label || "미수집") + ')'
         + ' · VIX ' + esc(num(m.vix))
         + '<br>역발상 ' + esc(num(c.score)) + ' (' + esc(c.zone || "미수집") + ')'
         + ' · 채널 톤 ' + esc(c.channel_heat === null || c.channel_heat === undefined ? "근거 부족" : c.channel_heat)
         + '</div>';
      var keys = Object.keys(items);
      if (keys.length){
        h += '<div style="font-size:0.76rem; color:var(--text-sub); margin-top:4px; line-height:1.45;">'
           + keys.map(function(k){
               var v = items[k] || {};
               if (v.price === null || v.price === undefined) return esc(k) + " 자료 없음";
               var chg = (v.change_pct === null || v.change_pct === undefined) ? "" : " (" + (v.change_pct > 0 ? "+" : "") + v.change_pct + "%)";
               return esc(k) + " " + esc(v.price) + esc(chg) + " · RSI " + esc(num(v.rsi14))
                    + " · 20일선 " + esc(num(v.gap20_pct, "%")) + " · 60일선 " + esc(num(v.gap60_pct, "%"));
             }).join(" &nbsp;|&nbsp; ")
           + '</div>';
      }
      if (s.missing && s.missing.length){
        h += '<div style="font-size:0.74rem; color:#fbbf24; margin-top:3px;">미수집: ' + esc(s.missing.join(", ")) + '</div>';
      }
      h += '</div>';
    });
    body.innerHTML = h;
  }
  function load(){
    fetch("/api/investment/decision-snapshot?limit=5", {cache:"no-store"})
      .then(function(r){ return r.json(); }).then(render)
      .catch(function(){ var b = el("ds-body"); if (b) b.textContent = "스냅샷을 불러오지 못했어요"; });
  }
  function capture(){
    var btn = el("ds-capture");
    var noteEl = el("ds-note");
    if (btn){ btn.disabled = true; btn.textContent = "기록 중…"; }
    var payload = { note: noteEl ? noteEl.value : "" };
    fetch("/api/investment/decision-snapshot/capture", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    })
      .then(function(r){ return r.json(); })
      .then(function(d){
        if (!d || !d.ok){ alert((d && d.error) || "스냅샷을 남기지 못했어요"); return; }
        if (noteEl) noteEl.value = "";
        load();
      })
      .catch(function(){ alert("스냅샷을 남기지 못했어요"); })
      .then(function(){ if (btn){ btn.disabled = false; btn.textContent = "지금 기록"; } });
  }
  function boot(){
    var b = el("ds-capture");
    if (b) b.addEventListener("click", capture);
    if (el("decision-snap-card")) load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
