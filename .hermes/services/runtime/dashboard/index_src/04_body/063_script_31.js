<script>
/* 261212-116: 가용 현금 분할매수 래더 */
(function(){
  function money(v){ return (v === null || v === undefined) ? "--" : "$" + Number(v).toLocaleString(undefined, {maximumFractionDigits: 0}); }
  function el(id){ return document.getElementById(id); }
  function render(d){
    var body = el("cl-body"), badge = el("cl-badge");
    if (!body) return;
    if (!d || !d.ok){ body.textContent = (d && d.error) || "래더를 만들지 못했어요"; if (badge) badge.textContent = "오류"; return; }
    if (badge) badge.textContent = d.cash ? ("현금 " + money(d.cash)) : "현금 미입력";
    var h = "";
    if (!d.cash) h += '<div style="color:#fbbf24; margin-bottom:8px;">가용 현금을 넣으면 금액·수량까지 채워요.</div>';
    (d.levels || []).forEach(function(lv){
      h += '<div style="margin-bottom:10px;">';
      h += '<div style="font-weight:700; color:#e2e8f0; margin-bottom:4px;">-' + lv.drop_pct + '% 구간 · 투입 ' + money(lv.deploy_amount) + ' (' + lv.weight_pct + '%)</div>';
      h += '<table style="width:100%; border-collapse:collapse; font-size:0.78rem;">';
      h += '<tr style="color:var(--text-muted);"><th style="text-align:left; padding:2px 4px;">종목</th><th style="text-align:right; padding:2px 4px;">목표가</th><th style="text-align:right; padding:2px 4px;">금액</th><th style="text-align:right; padding:2px 4px;">수량</th></tr>';
      (lv.rows || []).forEach(function(r){
        h += '<tr><td style="padding:2px 4px; color:#cbd5e1;">' + r.symbol + (r.stale ? ' <span style="color:#f59e0b;">*</span>' : '') + '</td>'
           + '<td style="text-align:right; padding:2px 4px;">' + money(r.target_price) + '</td>'
           + '<td style="text-align:right; padding:2px 4px;">' + money(r.amount) + '</td>'
           + '<td style="text-align:right; padding:2px 4px; color:#38bdf8;">' + (r.qty === null || r.qty === undefined ? "--" : r.qty + "주") + '</td></tr>';
      });
      h += '</table></div>';
    });
    if (d.stale_symbols && d.stale_symbols.length) h += '<div style="color:#f59e0b; font-size:0.75rem;">* 기준가가 오래된 종목: ' + d.stale_symbols.join(", ") + ' (portfolio_targets.json 값)</div>';
    body.innerHTML = h;
  }
  function load(){
    fetch("/api/investment/cash-ladder").then(function(r){ return r.json(); }).then(function(d){
      render(d);
      var inp = el("cl-cash");
      if (inp && d && d.cash && !inp.value) inp.value = d.cash;
    }).catch(function(){ var b = el("cl-body"); if (b) b.textContent = "래더를 불러오지 못했어요"; });
  }
  function save(){
    var inp = el("cl-cash"), v = inp ? parseFloat(inp.value) : NaN;
    if (isNaN(v) || v < 0){ alert("가용 현금을 숫자로 넣어 주세요"); return; }
    fetch("/api/investment/cash-ladder/set", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cash: v }) })
      .then(function(r){ return r.json(); }).then(render)
      .catch(function(){ alert("저장하지 못했어요"); });
  }
  function boot(){
    var b = el("cl-save");
    if (b) b.addEventListener("click", save);
    if (el("cash-ladder-card")) load();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
