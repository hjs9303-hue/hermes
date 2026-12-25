<script>
/* 261213-152 (keyring_3): 라오어 VR5 계산기 — 계산만. 매매 판단 없음. */
(function(){
  var KEY = "vrc_last_v1";
  var state = {ticker: "TQQQ"};
  function el(id){ return document.getElementById(id); }
  function won(n){
    if(!isFinite(n)) return "-";
    return "$" + Number(n).toLocaleString(undefined, {maximumFractionDigits: 2});
  }
  window.vrcPickTicker = function(t, btn){
    state.ticker = t;
    var all = document.querySelectorAll(".vrc-ticker");
    for(var i=0;i<all.length;i++){
      var on = all[i].getAttribute("data-ticker") === t;
      all[i].style.background = on ? "rgba(56,189,248,0.18)" : "";
      all[i].style.color = on ? "#38bdf8" : "";
      all[i].style.borderColor = on ? "#38bdf8" : "";
    }
    var b = el("vrc-badge"); if(b) b.textContent = "라오어 VR5 · " + t;
  };
  window.vrcCalc = function(silent){
    var ev = parseFloat((el("vrc-eval")||{}).value);
    var pool = parseFloat((el("vrc-pool")||{}).value);
    var g = parseFloat((el("vrc-g")||{}).value);
    var band = parseFloat((el("vrc-band")||{}).value);
    var out = el("vrc-result");
    if(!out) return null;
    if(!isFinite(ev) || !isFinite(pool)){
      out.innerHTML = '<span style="color:#f87171;">평가금액과 Pool을 숫자로 넣어 주세요.</span>';
      return null;
    }
    if(!isFinite(g)) g = 10;
    if(!isFinite(band)) band = 15;
    var V = ev + pool;
    var lower = V * (1 - band/100);
    var upper = V * (1 + band/100);
    var target2w = V * (1 + g/100);
    var pos = V > 0 ? Math.min(100, Math.max(0, ((ev - lower) / (upper - lower)) * 100)) : 50;
    var res = {ticker: state.ticker, eval: ev, pool: pool, g: g, band: band,
               V: V, lower: lower, upper: upper, target2w: target2w, at: new Date().toISOString()};
    if(!silent){
      out.innerHTML =
        '<div style="display:flex; justify-content:space-between; padding:3px 0;"><span>V (평가금액 + Pool)</span><b style="color:#e2e8f0;">' + won(V) + '</b></div>'
        + '<div style="display:flex; justify-content:space-between; padding:3px 0;"><span>밴드 하단 (−' + band + '%)</span><b style="color:#94a3b8;">' + won(lower) + '</b></div>'
        + '<div style="display:flex; justify-content:space-between; padding:3px 0;"><span>밴드 상단 (+' + band + '%)</span><b style="color:#94a3b8;">' + won(upper) + '</b></div>'
        + '<div style="display:flex; justify-content:space-between; padding:3px 0;"><span>2주 목표 (+' + g + '%)</span><b style="color:#38bdf8;">' + won(target2w) + '</b></div>'
        + '<div style="margin-top:8px; background:rgba(255,255,255,0.06); height:10px; border-radius:5px; overflow:hidden; position:relative;">'
        + '<div style="position:absolute; left:' + pos.toFixed(1) + '%; top:0; width:3px; height:100%; background:#38bdf8;"></div></div>'
        + '<div style="display:flex; justify-content:space-between; font-size:0.7rem; color:var(--text-muted); margin-top:2px;"><span>하단</span><span>V</span><span>상단</span></div>'
        + '<div style="margin-top:6px; font-size:0.74rem; color:var(--text-muted);">현재 평가금액은 밴드 안에서 ' + pos.toFixed(0) + '% 위치입니다.</div>';
    }
    return res;
  };
  window.vrcSave = function(){
    var r = vrcCalc(true);
    if(!r){ vrcCalc(); return; }
    vrcCalc();
    var box = el("vrc-saved");
    try{
      localStorage.setItem(KEY, JSON.stringify(r));
      if(box) box.textContent = "저장했어요 · " + r.ticker + " V " + won(r.V) + " (" + new Date().toLocaleTimeString("ko-KR", {hour:"2-digit", minute:"2-digit"}) + ")";
    }catch(e){
      if(box) box.textContent = "저장하지 못했어요(브라우저 저장소 막힘).";
    }
  };
  function restore(){
    try{
      var s = JSON.parse(localStorage.getItem(KEY) || "null");
      if(!s) return;
      if(el("vrc-eval")) el("vrc-eval").value = s.eval;
      if(el("vrc-pool")) el("vrc-pool").value = s.pool;
      if(el("vrc-g")) el("vrc-g").value = s.g;
      if(el("vrc-band")) el("vrc-band").value = s.band;
      if(s.ticker) vrcPickTicker(s.ticker);
      vrcCalc();
      var box = el("vrc-saved");
      if(box) box.textContent = "지난 계산 불러옴 · " + s.ticker + " V " + won(s.V);
    }catch(e){}
  }
  if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", restore);
  else restore();
  ["vrc-eval","vrc-pool","vrc-g","vrc-band"].forEach(function(id){
    var n = el(id);
    if(n) n.addEventListener("input", function(){ vrcCalc(); });
  });
})();
</script>
