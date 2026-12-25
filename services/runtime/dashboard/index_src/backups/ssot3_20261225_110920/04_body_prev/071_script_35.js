<script>
/* 261212-107: 자산제곱 채널 일정 D-Day 카드 */
(function(){
  function el(id){ return document.getElementById(id); }
  function badge(text, color, bg){ var b = el("ax2-badge"); if(!b) return; b.textContent = text; b.style.color = color; b.style.background = bg; }
  function esc(s){ return String(s == null ? "" : s).replace(/[&<>"]/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function dd(v){
    if (v === null || v === undefined) return "--";
    if (v === 0) return "D-DAY";
    return v > 0 ? "D-" + v : "D+" + Math.abs(v);
  }
  function ddColor(v){
    if (v === 0) return "#f87171";
    if (v > 0 && v <= 3) return "#fbbf24";
    return "#94a3b8";
  }
  function render(d){
    var body = el("ax2-body");
    if(!body) return;
    if(!d || d.ok === false){ body.textContent = (d && d.error) || "일정을 불러오지 못했어요"; badge("오류", "#fca5a5", "rgba(239,68,68,0.2)"); return; }
    var items = d.items || [];
    var cnt = el("ax2-count"); if(cnt) cnt.textContent = "원문 " + (d.message_count || 0) + "건 → 일정 " + items.length + "건";
    badge("기준 " + (d.generated_at || "").slice(0, 10), "#94a3b8", "rgba(255,255,255,0.08)");
    if(!items.length){ body.innerHTML = '<div style="color:var(--text-sub);">최근 원문에 날짜가 명시된 일정이 없습니다.</div>'; return; }
    var h = '<div style="display:flex; flex-direction:column; gap:8px;">';
    items.forEach(function(it){
      var range = it.date_end ? (it.date + " ~ " + it.date_end) : it.date;
      var link = it.source_url ? ' <a href="' + esc(it.source_url) + '" target="_blank" rel="noopener" style="color:#93c5fd; font-size:0.74rem;">원문</a>' : '';
      h += '<div style="display:flex; gap:10px; align-items:flex-start; padding:8px 10px; background:rgba(0,0,0,0.25); border-radius:8px;">';
      h += '<div style="flex:0 0 62px; font-weight:800; color:' + ddColor(it.d_day) + '; font-size:0.9rem;">' + dd(it.d_day) + '</div>';
      h += '<div style="flex:1; min-width:0;">';
      h += '<div style="font-size:0.82rem; color:#e2e8f0; line-height:1.45;">' + esc(it.title) + '</div>';
      h += '<div style="font-size:0.72rem; color:var(--text-muted); margin-top:2px;">' + esc(range) + (it.confidence === "낮음" ? " · 전망 표현 포함" : "") + link + '</div>';
      h += '</div></div>';
    });
    h += '</div>';
    body.innerHTML = h;
  }
  function load(){
    fetch("/data/assetsx2_calendar.json", {cache: "no-store"}).then(function(r){ return r.json(); }).then(render)
      .catch(function(){ var b = el("ax2-body"); if (b) b.textContent = "일정을 불러오지 못했어요"; badge("오류", "#fca5a5", "rgba(239,68,68,0.2)"); });
  }
  function boot(){ if (el("assetsx2-calendar-card")) load(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
