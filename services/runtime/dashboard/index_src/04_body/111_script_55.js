<script>
/* 261213-151 (keyring_3): 6종목 핵심요약 카드 — 정보만 표시. 매매 판단 없음. */
(function(){
  var DATA = [
    {name:"엔비디아", ticker:"NVDA", price:"127.53달러", rsi:"RSI 51.1 ↓",
     support:"124.50~125.53달러 (52주 저점)", resist:"130.74달러 → 132.82달러",
     event:"차기 실적일 미확인(공시 확인 필요) · CEO 하원 정보위 출석 · 대만발 수출통제 벌금 공시 주시"},
    {name:"테슬라", ticker:"TSLA", price:"349.17달러", rsi:"RSI 51.0 ↓",
     support:"327.45~327.95달러 (12/8~9 저점)", resist:"362.45달러 → 380.11달러(200일선) → 410.65달러",
     event:"12/15(화) EU TCMV FSD 전역 승인 투표 · 2027-01-27 Q4 실적(집계 기준, 공시 재확인 필요)"},
    {name:"구글", ticker:"GOOGL", price:"268.85달러", rsi:"RSI 52.1 ↓",
     support:"270.56달러 → 262.73달러 (52주 저점)", resist:"282.54달러 → 297~300달러",
     event:"12/14(월) 배당 지급 · 2027-02-03 Q4 실적(집계 기준, 공시 재확인 필요)"},
    {name:"비트코인", ticker:"BTC-USD", price:"46,867달러", rsi:"RSI 27.9 ↓ · 과매도",
     support:"45,014달러 → 45,300~45,542달러", resist:"48,031~48,750달러 → 51,833달러(실현가격)",
     event:"실적 해당 없음(가상자산) · 주말 변동성 및 양자암호 이슈 흐름 체크"},
    {name:"현대차", ticker:"005380", price:"273,000원", rsi:"RSI 62.6 ↓",
     support:"274,500원 → 240,500원 (52주 저점)", resist:"282,500원",
     event:"차기 실적일 미확인(공시 확인 필요) · CES 2027 사전 보도 및 관세·금리 변수"},
    {name:"삼성전자", ticker:"005930", price:"176,600원", rsi:"RSI 49.5 ↓",
     support:"177,000원 → 179,900원", resist:"180,000원 → 186,200원",
     event:"차기 실적일 미확인(공시 확인 필요) · 177,000원 지지 유지 여부 및 메모리 피크아웃 우려 체크"}
  ];
  function esc(s){ return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
  function build(){
    var grid = document.getElementById("home-stock-cards-grid");
    if(!grid || grid.getAttribute("data-ready") === "1") return;
    var html = "";
    for(var i=0;i<DATA.length;i++){
      var d = DATA[i];
      html += '<details class="home-stock-card" style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px;">'
        + '<summary style="cursor: pointer; list-style: none; outline: none;">'
        + '<div style="display:flex; justify-content:space-between; align-items:baseline; gap:6px;">'
        + '<span style="font-weight:700; font-size:0.9rem;">' + esc(d.name) + '</span>'
        + '<span style="font-size:0.7rem; color:var(--text-muted);">' + esc(d.ticker) + '</span>'
        + '</div>'
        + '<div style="margin-top:4px; font-size:1rem; font-weight:700; color:#e2e8f0;">' + esc(d.price) + '</div>'
        + '<div style="font-size:0.72rem; color:var(--text-muted); margin-top:2px;">' + esc(d.rsi) + '</div>'
        + '<div style="font-size:0.74rem; color:var(--text-sub); margin-top:6px; line-height:1.45; word-break:keep-all;">'
        + '지지 ' + esc(d.support) + '</div>'
        + '<div style="font-size:0.68rem; color:var(--text-muted); margin-top:4px;">눌러서 일정 보기 ▾</div>'
        + '</summary>'
        + '<div style="margin-top:8px; padding-top:8px; border-top:1px solid rgba(255,255,255,0.07); font-size:0.76rem; color:var(--text-sub); line-height:1.55; word-break:keep-all;">'
        + '<div style="margin-bottom:4px;"><span style="color:var(--text-muted);">저항</span> ' + esc(d.resist) + '</div>'
        + '<div><span style="color:var(--text-muted);">일정</span> ' + esc(d.event) + '</div>'
        + '</div>'
        + '</details>';
    }
    grid.innerHTML = html;
    grid.setAttribute("data-ready", "1");
  }
  if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
  window.addEventListener("load", build);
})();
</script>
