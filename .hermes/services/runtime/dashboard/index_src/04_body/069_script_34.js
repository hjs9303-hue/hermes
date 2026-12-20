<script>
/* 261212-96: 오늘의 무한매수·VR 매수/매도 가이드 카드 */
(function(){
  function el(id){ return document.getElementById(id); }
  function money(v){ return (v === null || v === undefined || isNaN(Number(v))) ? "--" : "$" + Number(v).toLocaleString(undefined, {maximumFractionDigits: 2}); }
  function badge(text, color, bg){ var b = el("dg-badge"); if(!b) return; b.textContent = text; b.style.color = color; b.style.background = bg; }
  function row(label, value, accent){ return '<div style="display:flex; justify-content:space-between; gap:10px; padding:2px 0;"><span style="color:var(--text-muted);">' + label + '</span><span style="color:' + (accent || '#e2e8f0') + '; font-weight:600;">' + value + '</span></div>'; }
  function render(d){
    var body = el("dg-body");
    if(!body) return;
    if(!d || !d.ok){ body.textContent = (d && d.error) || "가이드를 불러오지 못했어요"; badge("오류", "#fca5a5", "rgba(239,68,68,0.2)"); return; }
    var sym = el("dg-symbol"); if(sym) sym.textContent = (d.symbol || "TQQQ") + " · 종가 " + money(d.close) + (d.change_pct !== null && d.change_pct !== undefined ? " (" + (d.change_pct > 0 ? "+" : "") + Number(d.change_pct).toFixed(2) + "%)" : "");
    badge("기준 " + (d.data_as_of || "확인 중"), "#94a3b8", "rgba(255,255,255,0.08)");
    var ib = d.infinite_buy || {}, vr = d.vr5 || {};
    var h = '<div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap:14px;">';
    h += '<div><div style="font-weight:700; color:#e2e8f0; margin-bottom:6px;">무한매수 V2.2 · ' + (ib.action || "-") + '</div>';
    h += row("T값 / 별%", (ib.T !== undefined ? Number(ib.T).toFixed(1) : "--") + " / " + (ib.star_pct !== undefined ? (Number(ib.star_pct) > 0 ? "+" : "") + Number(ib.star_pct).toFixed(1) + "%" : "--"));
    h += row("단계", ib.phase || "--");
    if(ib.avg_price) h += row("평단 대비", (ib.gap_to_avg_pct !== null && ib.gap_to_avg_pct !== undefined ? (ib.gap_to_avg_pct > 0 ? "+" : "") + Number(ib.gap_to_avg_pct).toFixed(1) + "%" : "--"));
    if(ib.quarter_cut) h += row("경고", "쿼터손절 구간 (39 < T ≤ 40)", "#f87171");
    (ib.buy_orders || []).forEach(function(o){ h += row(o.label, money(o.price) + (o.amount ? " · " + money(o.amount) : ""), "#38bdf8"); });
    (ib.sell_orders || []).forEach(function(o){ h += row(o.label, money(o.price), "#fbbf24"); });
    if(!(ib.buy_orders || []).length && !(ib.sell_orders || []).length) h += row("단가", "평단 미입력 — 상태 파일을 채우면 계산됩니다");
    if(ib.reason) h += '<div style="color:var(--text-sub); font-size:0.76rem; margin-top:4px;">' + ib.reason + '</div>';
    h += '</div>';
    h += '<div><div style="font-weight:700; color:#e2e8f0; margin-bottom:6px;">VR 5.0 · ' + (vr.action || "-") + '</div>';
    if(vr.ok === false){ h += row("상태", vr.error || "계산 불가", "#f87171"); }
    else {
      h += row("V / P", money(vr.V) + " / " + money(vr.P) + " (G " + vr.G + " · 밴드 ±" + vr.band_pct + "%)");
      h += row("밴드", "하단 " + money(vr.lower) + " · 상단 " + money(vr.upper));
      h += row("현재 평가금", money(vr.current_value));
      h += row("오늘 주문", (vr.action === "BUY" ? "매수 " + money(vr.trade_value) + " · " + (vr.shares_to_trade || 0) + "주" : (vr.action === "SELL" ? "매도 " + money(vr.trade_value) + " · " + (vr.shares_to_trade || 0) + "주" : "없음 (밴드 내 유지)")), vr.action === "BUY" ? "#38bdf8" : (vr.action === "SELL" ? "#fbbf24" : "#94a3b8"));
      if(vr.reason) h += '<div style="color:var(--text-sub); font-size:0.76rem; margin-top:4px;">' + vr.reason + '</div>';
    }
    h += '</div></div>';
    if(ib.assume_note) h += '<div style="color:#fbbf24; font-size:0.76rem; margin-top:6px;">' + ib.assume_note + '</div>';
    if(!d.state_filled) h += '<div style="color:#fbbf24; font-size:0.76rem; margin-top:6px;">보유 상태가 비어 있어 금액·수량은 비워 두었습니다.</div>';
    body.innerHTML = h;
  }
  function load(){
    fetch("/data/invest_daily_guide.json", {cache: "no-store"}).then(function(r){ return r.json(); }).then(render).catch(function(){ var b = el("dg-body"); if (b) b.textContent = "가이드를 불러오지 못했어요"; badge("오류", "#fca5a5", "rgba(239,68,68,0.2)"); });
  }
  function boot(){ if (el("invest-daily-guide-card")) load(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
