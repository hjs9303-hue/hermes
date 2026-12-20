<script>
/* 261212-111: 4대 채널 사후 적중률 */
(function(){
  function el(id){ return document.getElementById(id); }
  function pct(v){ return (v === null || v === undefined) ? "—" : v + "%"; }
  function badge(text, color, bg){ var b = el("ca-badge"); if(!b) return; b.textContent = text; b.style.color = color; b.style.background = bg; }
  function render(d){
    var body = el("ca-body");
    if (!body) return;
    if (!d || !d.ok){
      body.innerHTML = '<div style="color:#fbbf24;">' + ((d && d.error) || "적중률을 아직 만들지 않았어요") + '</div>';
      badge("자료 없음", "#fcd34d", "rgba(251,191,36,0.18)");
      return;
    }
    badge((d.generated_at || "").replace("T", " ").slice(5, 16), "#e2e8f0", "rgba(255,255,255,0.08)");
    var picked = window.__caPickedChannel || "all";
    var order = d.ranked_by_confidence && d.ranked_by_confidence.length ? d.ranked_by_confidence : Object.keys(d.summary || {});
    if (picked !== "all") order = order.filter(function(n){ return n === picked; });
    var h = '<table style="width:100%; border-collapse:collapse; font-size:0.78rem;">'
          + '<tr style="color:var(--text-muted);"><th style="text-align:left; padding:3px 4px;">채널</th>'
          + '<th style="text-align:right; padding:3px 4px;">언급</th>'
          + '<th style="text-align:right; padding:3px 4px;">7일</th>'
          + '<th style="text-align:right; padding:3px 4px;">30일</th>'
          + '<th style="text-align:right; padding:3px 4px;">신뢰도</th></tr>';
    order.forEach(function(name){
      var c = (d.summary || {})[name]; if (!c) return;
      var w7 = c.windows["7"] || {}, w30 = c.windows["30"] || {};
      function cell(w){
        if (w.accuracy_pct === null || w.accuracy_pct === undefined) return '<span style="color:#64748b;">—</span>';
        var col = w.accuracy_pct >= 60 ? '#34d399' : (w.accuracy_pct >= 40 ? '#fbbf24' : '#f87171');
        return '<span style="color:' + col + '; font-weight:700;">' + w.accuracy_pct + '%</span>'
             + '<span style="color:#64748b; font-size:0.7rem;"> (' + w.judged + ')</span>';
      }
      h += '<tr><td style="padding:3px 4px; color:#e2e8f0; font-weight:600;">' + name + '</td>'
         + '<td style="text-align:right; padding:3px 4px; color:#cbd5e1;">' + c.mentions + '</td>'
         + '<td style="text-align:right; padding:3px 4px;">' + cell(w7) + '</td>'
         + '<td style="text-align:right; padding:3px 4px;">' + cell(w30) + '</td>'
         + '<td style="text-align:right; padding:3px 4px; color:#38bdf8; font-weight:600;">' + pct(c.confidence) + '</td></tr>';
    });
    h += '</table>';
    h += '<div style="margin-top:8px; font-size:0.72rem; color:var(--text-sub);">'
       + '괄호 안은 판정에 쓰인 건수. 미확인 ' + (d.unverified_count || 0) + '건은 분모에서 제외했습니다.</div>';
    var top = order[0];
    if (top && (d.summary || {})[top] && d.summary[top].by_ticker){
      var tk = Object.keys(d.summary[top].by_ticker).slice(0, 6);
      if (tk.length) h += '<div style="margin-top:6px; font-size:0.74rem; color:#cbd5e1;">' + top + ' 채널이 가장 많이 언급한 종목: '
        + tk.map(function(t){ return t + " " + d.summary[top].by_ticker[t]; }).join(" · ") + '</div>';
    }
    body.innerHTML = h;
  }
  window.__caRender = render;
  function load(){
    fetch("/api/investment/channel-accuracy", {cache:"no-store"}).then(function(r){ return r.json(); }).then(function(d){ window.__caData = d; render(d); return d; })
      .catch(function(){ var b = el("ca-body"); if (b) b.textContent = "적중률을 불러오지 못했어요"; });
  }
  /* 261217-68: 재계산은 서버가 뒤에서 한다. 화면은 3초마다 결과만 확인한다. */
  function refresh(){
    var btn = el("ca-refresh");
    var before = (window.__caData && window.__caData.generated_at) || "";
    if (btn){ btn.disabled = true; btn.textContent = "계산 중…"; }
    var done = function(){ if (btn){ btn.disabled = false; btn.textContent = "다시 계산"; } };
    fetch("/api/investment/channel-accuracy/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ days: 120 }) })
      .then(function(r){ return r.json(); })
      .then(function(d){
        if (!d || !d.ok){ alert((d && d.error) || "재계산하지 못했어요"); done(); return; }
        var tries = 0;
        var tick = setInterval(function(){
          tries += 1;
          fetch("/api/investment/channel-accuracy", {cache:"no-store"}).then(function(r){ return r.json(); }).then(function(v){
            if (v && v.ok && v.generated_at && v.generated_at !== before){
              clearInterval(tick); window.__caData = v; render(v); done();
            }
          }).catch(function(){});
          if (tries >= 40){ clearInterval(tick); done(); }
        }, 3000);
      })
      .catch(function(){ alert("재계산하지 못했어요"); done(); });
  }
  window.refreshChannelAccuracy = refresh;
  function boot(){
    var b = el("ca-refresh");
    if (b) b.addEventListener("click", refresh);
    if (el("channel-accuracy-card")) load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
