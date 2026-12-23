/* ===== 25-invest-templates.js — 투자 체크리스트·종목요약 템플릿 10종 (261219-GM3) =====
   원본: 공유/공부앱_도식화/invest_templates_10.json (IV01~IV10)
   실측 수치가 아닌 개인 체크리스트 템플릿이며, 투자 권유가 아니다. */
const INVEST_TEMPLATES = [
  {
    "id": "IV01",
    "category": "거시",
    "title": "거시 유동성 · 금리차",
    "api_keys": [
      "T10Y2Y",
      "T10Y3M",
      "M2"
    ],
    "checklist": [
      "장단기 금리차 방향",
      "유동성 증감 추세",
      "중앙은행 스탠스"
    ],
    "rule": "금리차 급해소·유동성 축소 동시 발생 시 방어 비중 점검",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV02",
    "category": "거시",
    "title": "신용스프레드 · VIX",
    "api_keys": [
      "BAMLH0A0HYM2",
      "VIXCLS"
    ],
    "checklist": [
      "HY OAS 기울기",
      "VIX 레벨/피크아웃",
      "신용등급별 괴리"
    ],
    "rule": "스프레드 상승 가속 중에는 레버리지 축소 우선",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV03",
    "category": "실적",
    "title": "실적 서프라이즈 · 가이던스",
    "api_keys": [
      "EPS_ACT",
      "REV_ACT",
      "GUIDANCE"
    ],
    "checklist": [
      "매출·EPS 예상 대비",
      "다음 분기 가이던스",
      "마진율 추세"
    ],
    "rule": "과거 실적보다 향후 가이던스 상/하향에 우선 가중치",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV04",
    "category": "가치",
    "title": "밸류에이션 멀티플",
    "api_keys": [
      "PER",
      "PBR",
      "EV_EBITDA"
    ],
    "checklist": [
      "과거 5년 밴드 위치",
      "동종 업계 대비",
      "실질금리 부담"
    ],
    "rule": "단독 저PER보다 이익 역성장(가치함정) 여부 동시 체크",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV05",
    "category": "재무",
    "title": "현금흐름 · 재무건전성",
    "api_keys": [
      "FCF",
      "DEBT_RATIO",
      "ICR"
    ],
    "checklist": [
      "영업현금흐름 흑자",
      "잉여현금흐름(FCF)",
      "이자보상배율"
    ],
    "rule": "적자 지속·고부채 기업은 긴축 국면에서 비중 제한",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV06",
    "category": "수급",
    "title": "수급 (외국인·기관·개인)",
    "api_keys": [
      "FOR_NET",
      "INST_NET",
      "RET_NET"
    ],
    "checklist": [
      "연속 순매수 일수",
      "거래대금 동반 여부",
      "프로그램/ETF 흐름"
    ],
    "rule": "하루 수급보다 주간·월간 누적 방향성 확인",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV07",
    "category": "기술",
    "title": "기술적 추세 · 지지/저항",
    "api_keys": [
      "MA20",
      "MA60",
      "MA200"
    ],
    "checklist": [
      "이동평균 배열",
      "핵심 지지·저항 박스",
      "리테스트 확인"
    ],
    "rule": "추격 돌파보다 지지 확인 후 손익비 확보 진입",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV08",
    "category": "섹터",
    "title": "섹터 로테이션 · 상대강도",
    "api_keys": [
      "RS_LINE",
      "SECTOR_FLOW"
    ],
    "checklist": [
      "지수 대비 상대강도",
      "주도 섹터 변화",
      "시장 폭(Breadth)"
    ],
    "rule": "지수 하락 시 덜 빠지는 섹터를 다음 주도 후보로 기록",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV09",
    "category": "리스크",
    "title": "포지션 사이징 · 손익비(R:R)",
    "api_keys": [
      "ENTRY",
      "STOP_LOSS",
      "RR_RATIO"
    ],
    "checklist": [
      "1회 최대 손실액",
      "진입·손절·목표가",
      "분할 회차"
    ],
    "rule": "R:R 1:2 미만 또는 손절 기준 없음이면 패스 원칙",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  },
  {
    "id": "IV10",
    "category": "점검",
    "title": "주간 리밸런싱 · 리스크 체크",
    "api_keys": [
      "PORT_WEIGHT",
      "CASH_BUF",
      "LOG"
    ],
    "checklist": [
      "목표 비중 이탈폭",
      "현금 버퍼 수준",
      "매매 일지 복기"
    ],
    "rule": "감정 대응 대신 주간 마감 기준 체크리스트로 실행",
    "status_label": "템플릿(예시) — 실측 수치는 N100 API 연동",
    "disclaimer": "※ 투자 권유가 아닌 공부용 투자 원칙 정리",
    "source_type": "창작 정리/템플릿",
    "source_note": "학습·업무·앱 구성을 위한 창작 정리/템플릿 (세부 수치는 최신 원문 대조 필요)"
  }
];
function renderInvestTemplates() {
  const cards = INVEST_TEMPLATES.map((t) => { try{ return ` /* 261220-2051A */
    <div class="card" style="margin:0">
      <h3>${esc(t.id)} · ${esc(t.title)} <span class="tag">${esc(t.category)}</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        ${(Array.isArray(t.checklist)?t.checklist:[]).map((x,i) => { try{ return `<li>${esc(x)} <button type="button" class="principle-check" data-principle="${esc(t.id)}-${i}" title="이해했어요" style="width:22px;height:22px;padding:0;font-size:12px;border-radius:999px;border:1px solid #d6d3d1;background:#fff;cursor:pointer;vertical-align:middle">✓</button></li>`; }catch(e){ return ""; } }).join("")}
      </ul>
      <div class="note" style="margin:0">${esc(t.rule || "")}</div>
      <div class="hint" style="margin-top:7px">${esc(t.status_label || "")}<br>${esc(t.disclaimer || "")}</div>
    </div>`; }catch(e){ return ""; } }).join(""); /* 261220-2051A */
  return `
  <div class="card" id="investTemplatesCard">
    <h2>투자 원칙 공부 <span class="tag ok">${INVEST_TEMPLATES.length}종</span></h2>
    <div class="note" style="margin-top:0">체크리스트가 아니라 공부할 투자 원칙이에요. 하나씩 읽고 이해하면 작은 ✓ 버튼으로 표시해 두세요.</div>
    <div class="card" style="margin:10px 0 0" id="creditAlertCard">
      <h3>신용 경보 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>장단기 금리차(T10Y2Y)</b> · 0 아래면 역전. 역전 뒤 시차는 보통 12~24개월로 보되, 그 자체로 시점을 단정하지 않아요.</li>
        <li><b>하이일드 스프레드</b> · 3~4% 평온, 4~6% 주의, 8% 안팎이면 신용 경계 구간으로 봐요.</li>
        <li><b>금융스트레스(STLFSI)</b> · 0 아래 평온, 0~1 주의, 3 안팎이면 강한 스트레스 구간으로 봐요.</li>
      </ul>
      <div class="hint">출처는 FRED 지표 이름으로 확인하고, 실제 값과 기준일은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="employmentMoneyCard">
      <h3>고용과 통화 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>M2 통화량</b> · 달마다 나오는 돈의 양이에요. 늘면 유동성이 풀리는 쪽, 줄면 조이는 쪽으로 봐요.</li>
        <li><b>실업률</b> · 4% 안팎을 기준선으로 두고, 그 위로 빠르게 오르면 고용이 식는 신호로 봐요.</li>
        <li><b>신규 실업수당 청구</b> · 주마다 나와요. 30만 건 안팎으로 급증하면 고용 충격을 의심해요.</li>
      </ul>
      <div class="hint">다음 발표일과 실제 값·기준일은 연동 전까지 미확인으로 둬요. 출처는 FRED 지표 이름으로 확인하고, 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="liquidityCard">
      <h3>유동성 종합 그림 <span class="tag">2026-12-16 주 기준</span></h3>
      <div class="hint" style="margin:0 0 4px">돈이 풀리는지 조이는지를 다섯 지표의 전주대비 변화(십억달러)로 봐요. 막대 길이는 변화 크기예요. VR Pool과는 다른 시장 전체 유동성이에요.</div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>연준 총자산(WALCL)</b> <span style="color:#2563eb;font-weight:700">공급 쪽</span><br><span style="font-size:12px;opacity:.75">전주 6,743.1 → 이번 주 6,749.7 (십억달러)</span></div>
        <div style="font-weight:800">+6.6</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:28%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>지급준비금(WRESBAL·주간평균)</b> <span style="color:#2563eb;font-weight:700">공급 쪽</span><br><span style="font-size:12px;opacity:.75">전주 2,992.3 → 이번 주 2,995.7 (십억달러)</span></div>
        <div style="font-weight:800">+3.4</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:15%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>역레포(RRPONTSYD)</b> <span style="color:#ea580c;font-weight:700">흡수 쪽</span><br><span style="font-size:12px;opacity:.75">전주 0.3 → 이번 주 9.9 (십억달러)</span></div>
        <div style="font-weight:800">+9.6</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:41%;height:100%;background:#ea580c"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>TGA(WTREGEN·주간평균)</b> <span style="color:#2563eb;font-weight:700">공급 쪽(TGA 감소)</span><br><span style="font-size:12px;opacity:.75">전주 867.5 → 이번 주 849.7 (십억달러)</span></div>
        <div style="font-weight:800">-17.8</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:77%;height:100%;background:#2563eb"></div></div>
      </div>
      <div style="display:grid;grid-template-columns:1fr auto;gap:2px 8px;padding:7px 0;border-bottom:1px solid #e7e5e4">
        <div><b>MMF 잔액(ICI)</b> <span style="color:#64748b;font-weight:700">대기 자금 감소</span><br><span style="font-size:12px;opacity:.75">전주 8,090.8 → 이번 주 8,067.6 (십억달러)</span></div>
        <div style="font-weight:800">-23.2</div>
        <div style="grid-column:1/3;height:8px;background:#e7e5e4;border-radius:999px;overflow:hidden"><div style="width:100%;height:100%;background:#64748b"></div></div>
      </div>
      <div class="hint" style="margin-top:8px">규칙으로만 읽어요: 총자산·지급준비금이 늘고 역레포·TGA가 줄면 공급 쪽, 반대면 흡수 쪽이에요. 이번 주는 총자산·지급준비금 소폭 증가와 TGA 감소가 공급 쪽, 역레포 증가가 흡수 쪽이라 방향이 섞여 있어요. 역레포는 늘어도 잔액 자체가 9.9십억달러로 거의 비어 있는 수준이에요.</div>
      <div class="hint">출처: 연준 H.4.1(FRED WALCL·WRESBAL·WTREGEN), 뉴욕연준 역레포(RRPONTSYD), ICI MMF 주간 잔액. 기준일은 모두 2026-12-16 주(전주는 2026-12-09 주)예요. 자동 연동 전 스냅샷이라 다음 주 값은 아직 확인 안 됨으로 봐야 해요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="optionFearCard">
      <h3>옵션 공포 한눈에 <span class="tag">값 미확인</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>SKEW</b> · 큰 하락에 대비하는 풋옵션 값을 재는 꼬리 위험 지표예요. 100 안팎이면 평온, 130을 넘으면 주의, 140 위면 꼬리 위험 경계 구간으로 봐요.</li>
        <li><b>VVIX</b> · VIX 자체가 얼마나 흔들릴지를 재요. 90~110이면 평온한 편, 130 안팎이면 변동성이 다시 튈 수 있는 구간으로 봐요.</li>
        <li><b>OVX</b> · 원유 가격의 변동성 지표예요. 30~40이면 평온, 60 안팎이면 원유 충격 경계 구간으로 봐요.</li>
        <li><b>풋콜비율(PCR)</b> · 풋 거래량을 콜 거래량으로 나눈 값이에요. 0.7 아래면 낙관이 과한 쪽, 1.0 위면 방어 심리가 강한 쪽으로 봐요.</li>
      </ul>
      <div class="hint">풋콜비율은 만기일 거래와 헤지 거래가 섞여 실시간 값만으로 방향을 단정할 수 없어요. 거래량 기준인지 미결제약정 기준인지도 함께 봐야 해요. 실제 값과 기준일은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="card" style="margin:10px 0 0" id="oilCopperCard">
      <h3>WTI 원유와 구리 경기선행 <span class="tag" id="wtiTag">값 불러오는 중</span></h3>
      <ul style="margin:8px 0 8px 18px;line-height:1.65">
        <li><b>WTI 원유</b> · <span id="wtiValue">미확인</span> <span id="wtiTrend"></span><br>60달러 아래면 물가 압력이 누그러지는 쪽, 80~100달러면 물가·금리 압력이 커지는 쪽, 100달러 위면 성장주에 부담이 커지는 구간으로 봐요. 구간만으로 방향을 단정하지 않아요.</li>
        <li><b>구리</b> · 값 미확인(연동 전, 단위 달러/파운드)<br>전기·건설·제조에 두루 쓰여 경기 수요를 먼저 비추는 금속으로 봐요. 가격이 오르면 수요가 살아나는 쪽, 내리면 식는 쪽으로 읽되, 한국 수출과의 연결은 출처로 확인될 때만 적어요.</li>
      </ul>
      <div class="hint" id="wtiSource">WTI 값은 매크로 자료(Yahoo Finance CL=F)에서 불러오고, 실패하면 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.</div>
    </div>
    <div class="grid" style="margin-top:10px">${cards}</div>
  </div>`;
}
function _tplEl(id){ try{ return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null; }catch(e){ return null; } } /* 261220-2051A */
function _tplText(el,v){ try{ if(el) el.textContent=v; }catch(e){} }
function loadOilCopperCard() {
  var el = _tplEl("wtiValue");
  if (!el) return;
  var _fail=function(){ _tplText(el,"미확인"); _tplText(_tplEl("wtiTag"),"값 미확인"); };
  var _p; try { _p = fetch("/api/investment/macro", { headers: { Accept: "application/json" }, cache: "no-store" }); } catch(e){ _fail(); return; } /* 261220-2051A */
  Promise.resolve(_p)
    .then(function(r) { return r.json(); })
    .then(function(d) {
      var oil = d && d.risk && d.risk.items && d.risk.items.oil;
      if (!oil || typeof oil.value !== "number") throw new Error("oil missing");
      _tplText(el, oil.value.toFixed(1) + "달러/배럴 (기준일 " + (oil.date || "미확인") + ")");
      _tplText(_tplEl("wtiTag"), "WTI 실측");
      try {
        var trend = _tplEl("wtiTrend");
        if (trend && Array.isArray(oil.series) && oil.series.length > 1) {
          var first = oil.series[0], last = oil.series[oil.series.length - 1];
          if (first && last && typeof first.value === "number" && isFinite(first.value) && typeof last.value === "number" && isFinite(last.value)) _tplText(trend, "· 최근 추이 " + first.date + " " + first.value.toFixed(1) + "달러 → " + last.date + " " + last.value.toFixed(1) + "달러"); /* 261221-1555A 16진·지수·참값·빈값 추이가 엉뚱한 가격으로 보임 방지, 가격 수집·투자 판단 아님 */
        }
      } catch(e) {}
      _tplText(_tplEl("wtiSource"), "출처: Yahoo Finance WTI 선물(CL=F), 매크로 자료 기준일 " + (oil.date || "미확인") + ". 구리 값은 연동 전까지 미확인으로 둬요. 사라·팔라 같은 투자 판단은 넣지 않아요.");
    })
    .catch(_fail);
}
const _renderGuideBeforeTemplates = renderGuide;
renderGuide = function() {
  var html = _renderGuideBeforeTemplates() + renderInvestTemplates();
  try { setTimeout(function(){ try{ loadOilCopperCard(); }catch(e){} }, 0); } catch(e) {} /* 261220-2051A */
  return html;
};


/* 261219-GM9: 무한매수법 v2.2 · VR 밴드 개념 계산기 (원본 공유/공부앱_도식화/invest_mu_vr_calc.json/.html) */
function gm9Nf(x) { /* 261221-2046B 참값·배열·문자열 숫자가 숫자로 둔갑하지 않게 숫자만 통과 */ return (typeof x === "number" && Number.isFinite(x)) ? x.toLocaleString("ko-KR", { maximumFractionDigits: 2 }) : "--"; }
function renderMuVrCalcCard() {
  return `
  <div class="card" id="gm9MuVrCalc">
    <h2>무한매수 v2.2 · VR 밴드 개념 계산기 <span class="tag">개념 예시</span></h2>
    <div class="note" style="margin-top:0">개념 계산기(예시)예요. 투자 권유가 아니고, 실측 가격은 N100 API와 따로예요.</div>
    <div class="card" style="margin:10px 0 0">
      <h3>1. 무한매수 v2.2</h3>
      <div style="display:grid;gap:8px">
        <label>총투자금 <input id="gm9m_total" type="number" value="10000" oninput="gm9CalcM()"></label>
        <label>분할 수 <input id="gm9m_splits" type="number" value="40" oninput="gm9CalcM()"></label>
        <label>투입금 <input id="gm9m_inv" type="number" value="2500" oninput="gm9CalcM()"></label>
        <label>보유 수량 <input id="gm9m_qty" type="number" value="50" oninput="gm9CalcM()"></label>
        <label>현재가 <input id="gm9m_price" type="number" value="55" oninput="gm9CalcM()"></label>
      </div>
      <div class="note" id="gm9m_out" style="margin-top:8px"></div>
    </div>
    <div class="card" style="margin:10px 0 0">
      <h3>2. VR (밸류 리밸런싱 ±밴드)</h3>
      <div style="display:grid;gap:8px">
        <label>이전 목표 V <input id="gm9v_prev" type="number" value="5000" oninput="gm9CalcV()"></label>
        <label>현금 Pool <input id="gm9v_pool" type="number" value="1000" oninput="gm9CalcV()"></label>
        <label>기울기 G <input id="gm9v_g" type="number" value="10" oninput="gm9CalcV()"></label>
        <label>주기 적립금 <input id="gm9v_dep" type="number" value="250" oninput="gm9CalcV()"></label>
        <label>밴드 폭 (%) <input id="gm9v_band" type="number" value="15" oninput="gm9CalcV()"></label>
        <label>현재 평가액 (예시) <input id="gm9v_eval" type="number" value="5400" oninput="gm9CalcV()"></label>
      </div>
      <div class="note" id="gm9v_out" style="margin-top:8px"></div>
    </div>
  </div>`;
}
function gm9N(id) { try{ var e=_tplEl(id); /* 261221-2046B 참값(boolean)·배열·객체는 글자 입력이 아니므로 숫자로 바꾸지 않는다(Number(true)=1 방지) */ if (!e || typeof e.value !== "string") return NaN; var _s=e.value.replace(/,/g,"").trim(); return (/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):NaN; /* 261221-1930B 빈값·16진·지수 예시입력 둔갑 방지, 투자판단 아님 */ }catch(err){ return NaN; } } /* 261220-2051A */
function gm9CalcM() {
  var out = _tplEl("gm9m_out"); if (!out) return;
  var tot = gm9N("gm9m_total"), sp = gm9N("gm9m_splits"), inv = gm9N("gm9m_inv"),
      qty = gm9N("gm9m_qty"), pr = gm9N("gm9m_price");
  var one = sp > 0 ? tot / sp : NaN, t = one > 0 ? inv / one : NaN, avg = qty > 0 ? inv / qty : NaN;
  var star = Number.isFinite(t) ? 10 - (t / 2) : NaN, ret = avg > 0 ? (pr - avg) / avg * 100 : NaN;
  var stage = Number.isFinite(t) ? (t < sp / 2 ? "전반전" : "후반전") : "--";
  try { out.innerHTML = "<div>1회 매수금 <b>" + gm9Nf(one) + "</b></div>" +
    "<div>진행 회차 (T) <b>" + gm9Nf(t) + " (" + stage + ")</b></div>" +
    "<div>평단가 <b>" + gm9Nf(avg) + "</b></div>" +
    "<div>별% 예시 <b>" + gm9Nf(star) + "%</b></div>" +
    "<div>평가손익률 <b>" + gm9Nf(ret) + "%</b></div>"; } catch(e) {} /* 261220-2051A */
}
function gm9CalcV() {
  var out = _tplEl("gm9v_out"); if (!out) return;
  var vp = gm9N("gm9v_prev"), pl = gm9N("gm9v_pool"), g = gm9N("gm9v_g"),
      dp = gm9N("gm9v_dep"), bd = gm9N("gm9v_band") / 100, ev = gm9N("gm9v_eval");
  var vn = g > 0 ? vp + (pl / g) + dp : NaN, lo = vn * (1 - bd), hi = vn * (1 + bd);
  var act = "관망 (밴드 내부)";
  if (ev < lo) act = "매수 검토 (" + gm9Nf(lo - ev) + ")";
  else if (ev > hi) act = "매도 검토 (" + gm9Nf(ev - hi) + ")";
  try { out.innerHTML = "<div>다음 목표 V <b>" + gm9Nf(vn) + "</b></div>" +
    "<div>최소 밴드 <b>" + gm9Nf(lo) + "</b></div>" +
    "<div>최대 밴드 <b>" + gm9Nf(hi) + "</b></div>" +
    "<div>신호 <b>" + act + "</b></div>"; } catch(e) {} /* 261220-2051A */
}
var _gm9RenderGuideBeforeCalc = renderGuide;
renderGuide = function () {
  var html = _gm9RenderGuideBeforeCalc() + renderMuVrCalcCard();
  try { setTimeout(function () { try{ gm9CalcM(); }catch(e){} try{ gm9CalcV(); }catch(e){} }, 0); } catch(e) {} /* 261220-2051A */
  return html;
};
