<script>
/* 261213-156 (keyring_2): 빅테크·반도체 실적 카드 */
(function(){
  function el(id){ return document.getElementById(id); }
  function esc(s){ return String(s == null ? "" : s).replace(/[&<>"']/g, function(c){
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
  function ddayTone(t){
    var m = /D-?(\d+)/.exec(String(t || ""));
    if(!m) return "#94a3b8";
    var n = (String(t).indexOf("D-") >= 0) ? parseInt(m[1], 10) : -parseInt(m[1], 10);
    if(n <= 2) return "#f87171";
    if(n <= 7) return "#fbbf24";
    return "#94a3b8";
  }
  function upRow(it){
    var h = '<div style="display:flex; gap:10px; align-items:flex-start; padding:7px 9px; margin-bottom:6px; background:rgba(0,0,0,0.22); border-radius:8px;">';
    h += '<div style="flex:0 0 44px; font-weight:800; font-size:0.82rem; color:' + ddayTone(it.d_day) + ';">' + esc(it.d_day) + '</div>';
    h += '<div style="flex:1; min-width:0;">';
    h += '<div style="font-size:0.8rem; color:#e2e8f0; line-height:1.45; word-break:keep-all;">' + esc(it.name) +
         (it.ticker ? ' <span style="color:#94a3b8; font-size:0.74rem;">' + esc(it.ticker) + '</span>' : '') + '</div>';
    h += '<div style="font-size:0.7rem; color:var(--text-muted); margin-top:2px;">' + esc(it.when) +
         (it.consensus ? ' · 컨센서스 ' + esc(it.consensus) : '') + '</div>';
    h += '</div></div>';
    return h;
  }
  function recRow(it){
    var h = '<div style="padding:6px 9px; margin-bottom:5px; background:rgba(0,0,0,0.18); border-radius:8px;">';
    h += '<div style="font-size:0.78rem; color:#e2e8f0;">' + esc(it.date) + ' · ' + esc(it.name) +
         (it.ticker ? ' (' + esc(it.ticker) + ')' : '') + ' <span style="color:#a78bfa;">' + esc(it.status) + '</span></div>';
    h += '<div style="font-size:0.72rem; color:var(--text-muted); line-height:1.45; margin-top:2px; word-break:keep-all;">' + esc(it.summary) + '</div>';
    h += '</div>';
    return h;
  }
  function render(d){
    var card = el("home-earnings-card"), up = el("home-earnings-upcoming"),
        badge = el("home-earnings-badge"), wrap = el("home-earnings-recent-wrap"),
        rec = el("home-earnings-recent");
    if(!card || !up) return;
    card.style.display = "block";
    if(!d || d.ok === false){ up.textContent = "실적 자료를 불러오지 못했어요"; return; }
    if(badge) badge.textContent = "기준 " + String(d.source_updated || d.generated_at || "").slice(0, 16);
    // 261221 muse4: 자료가 오래돼 지난 일정이 '예정 D-3'으로 남지 않게,
    // 오늘(KST) 기준으로 지난 건 빼고 D-day를 다시 센다.
    var todayKst = new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
    var list = (d.upcoming || []).filter(function(it){
      var m = /^(\d{4}-\d{2}-\d{2})/.exec(String(it.when || ""));
      if(!m) return true;
      var diff = Math.round((Date.parse(m[1] + "T00:00:00Z") -
                             Date.parse(todayKst + "T00:00:00Z")) / 86400000);
      if(diff < 0) return false;
      it.d_day = diff === 0 ? "D-Day" : "D-" + diff;
      return true;
    });
    if(!list.length){
      up.innerHTML = '<div style="color:var(--text-sub);">잡힌 실적 일정이 아직 없습니다.</div>';
    } else {
      up.innerHTML = list.map(upRow).join("");
    }
    var past = d.recent || [];
    if(wrap && rec){
      if(past.length){ rec.innerHTML = past.map(recRow).join(""); wrap.style.display = "block"; }
      else { wrap.style.display = "none"; }
    }
  }
  function load(){
    if(!el("home-earnings-card")) return;
    fetch("/earnings_db.json", {cache: "no-store"})
      .then(function(r){ if(!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(function(){ var b = el("home-earnings-upcoming"); if(b) b.textContent = "실적 자료를 불러오지 못했어요"; });
  }
  if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", load);
  else load();
  var prev = window.refreshOverview;
  if(typeof prev === "function"){
    window.refreshOverview = function(){ var r = prev.apply(this, arguments); try{ load(); }catch(_){} return r; };
  }
})();
</script>
