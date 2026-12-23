<script>
(function(){
  function el(id){ return document.getElementById(id); }
  function esc(s){ return String(s == null ? "" : s).replace(/[&<>"]/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function renderHoldings(d){
    var b = el("hm-badge"), cnt = el("hm-count"), body = el("hm-body");
    if(!body) return;
    if(!d || !d.ok){ body.textContent = "데이터를 불러오지 못했어요"; return; }
    if(b){ b.textContent = "교차 빈도순"; b.style.color = "#6ee7b7"; b.style.background = "rgba(16,185,129,0.2)"; }
    if(cnt) cnt.textContent = "최근 " + (d.window_days || 14) + "일 · " + (d.message_count || 0) + "건 스캔";
    var items = d.items || [];
    if(!items.length){ body.textContent = "최근 4대 채널에서 매칭된 종목이 없습니다."; return; }
    var h = '<div style="display:flex; flex-direction:column; gap:8px;">';
    items.slice(0, 6).forEach(function(it){
      var chs = (it.channels || []).join(" · ");
      var lat = (it.latest && it.latest[0]) ? it.latest[0] : null;
      var link = (lat && lat.source_url) ? ' <a href="' + esc(lat.source_url) + '" target="_blank" rel="noopener" style="color:#93c5fd;">원문</a>' : '';
      h += '<div style="padding:8px 10px; background:rgba(0,0,0,0.25); border-radius:8px;">';
      h += '<div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; align-items:center;">';
      h += '<span style="font-weight:700; color:#fff;">' + esc(it.name_ko) + ' <span style="color:#94a3b8; font-weight:500;">(' + esc(it.ticker) + ')</span></span>';
      h += '<span style="font-size:0.75rem; color:#6ee7b7; font-weight:700;">' + esc(it.channel_count) + '개 채널 · ' + esc(it.mentions) + '회 (' + esc(chs) + ')</span>';
      h += '</div>';
      if(lat) h += '<div style="font-size:0.78rem; color:#cbd5e1; margin-top:4px; line-height:1.4;">[' + esc(lat.channel) + ' ' + esc(lat.created_at) + '] ' + esc(lat.snippet) + link + '</div>';
      h += '</div>';
    });
    h += '</div>';
    body.innerHTML = h;
  }
  function renderCross(d){
    var b = el("cv-badge"), cnt = el("cv-count"), body = el("cv-body");
    if(!body) return;
    if(!d || !d.ok){ body.textContent = "데이터를 불러오지 못했어요"; return; }
    if(b){ b.textContent = "신뢰도 높음 (2+채널)"; }
    var items = d.items || [];
    if(cnt) cnt.textContent = "교차 검증 " + items.length + "건";
    if(!items.length){ body.textContent = "최근 2개 이상 채널이 같은 날 언급한 이슈가 없습니다."; return; }
    var h = '<div style="display:flex; flex-direction:column; gap:8px;">';
    items.slice(0, 6).forEach(function(it){
      var chs = (it.channels || []).join(" × ");
      var ev0 = (it.evidences && it.evidences[0]) ? it.evidences[0] : null;
      var link = (ev0 && ev0.source_url) ? ' <a href="' + esc(ev0.source_url) + '" target="_blank" rel="noopener" style="color:#93c5fd;">원문</a>' : '';
      h += '<div style="padding:8px 10px; background:rgba(0,0,0,0.25); border-radius:8px; border-left:3px solid #f59e0b;">';
      h += '<div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; align-items:center;">';
      h += '<span style="font-weight:700; color:#fff;">' + esc(it.label) + '</span>';
      h += '<span style="font-size:0.74rem; color:#fcd34d; font-weight:700;">' + esc(it.date) + ' · ' + esc(chs) + ' (' + esc(it.confidence) + ')</span>';
      h += '</div>';
      if(ev0) h += '<div style="font-size:0.78rem; color:#cbd5e1; margin-top:4px; line-height:1.4;">[' + esc(ev0.channel) + '] ' + esc(ev0.snippet) + link + '</div>';
      h += '</div>';
    });
    h += '</div>';
    body.innerHTML = h;
  }
  function bootSignals(){
    if(el("holding-match-card")) fetch("/data/holding_matches.json", {cache:"no-store"}).then(function(r){ return r.json(); }).then(renderHoldings).catch(function(){});
    if(el("cross-verify-card")) fetch("/data/cross_verify.json", {cache:"no-store"}).then(function(r){ return r.json(); }).then(renderCross).catch(function(){});
  }
  if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootSignals);
  else bootSignals();
})();
</script>
