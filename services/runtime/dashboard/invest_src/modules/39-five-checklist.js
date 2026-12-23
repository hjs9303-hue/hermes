/* ===== 39-five-checklist.js — 261222-INVEST-015 투자앱 5대장 실전 체크리스트 & 1페이지 요약 뷰 (READ_ONLY) ===== */
(function (global) {
  "use strict";

  var STORE_KEY = "mw_five_checklist_v1";

  var FIVE_MASTERS = [
    {
      id: "ziten",
      step: 1,
      name: "지텐",
      role: "큰 판 · 거시 환경",
      headline: "유동성·금리·유가·김프/펀딩비로 위험선호/회피 판별",
      checklistTitle: "Step 1 [지텐] 큰 판 (유동성·금리·유가·김프/펀딩비)",
      checklistDesc: "거시 유동성, 금리·달러 방향, 유가·지정학 변수, 김프·선물 펀딩비 과열 여부를 먼저 점검한다.",
      rules: [
        "근거 없는 물타기 절대 금지 — 진입 근거 훼손 시 계획된 손절 실행",
        "손익비 1:1.5 미만 진입 금지 — 기대 수익폭이 손절폭보다 큰 자리만 대응",
        "차트 + 보조지표 크로스체크 — 이평선 형태와 RSI·MACD 다이버전스, VWAP 위치 동시 확인",
        "자산 배분·현금 비중 준수 — 단일 종목 최대 15~20% 제한, 예비 현금 20% 상시 확보"
      ],
      watchPoints: [
        "금리·달러·BTC 도미넌스 방향 일치 여부",
        "김프·선물 펀딩비 과열 시 레버리지 축소",
        "실물 재고·유가 급변 시 인플레이션 압력 점검"
      ],
      forbidden: "거시 역풍(금리 급등·유동성 축소) 구간에서 근거 없이 레버리지 물타기 금지"
    },
    {
      id: "asset2",
      step: 2,
      name: "자산제곱",
      role: "기관 · 자금 흐름",
      headline: "외인·기관 수급과 주요 일정(D-Day)으로 자금 쏠림 추적",
      checklistTitle: "Step 2 [자산제곱] 기관·자금 흐름",
      checklistDesc: "외인·기관 동반 순매수, 밸류·수급·모멘텀 스코어, 주요 실적·정책 캘린더 일정을 확인한다.",
      rules: [
        "외인·기관 동반 순매수 유입 섹터 및 주도주 우선 선별",
        "수급 쏠림 후 거래량 마름(횡보) 구간에서 눌림 타점 대기",
        "실적·정책·컨퍼런스(D-Day) 일정과 지정학 캘린더 동시 체크",
        "단독 저평가(가치함정)보다 이익 성장·가이던스 상향 동반 여부 확인"
      ],
      watchPoints: [
        "기관 목표가 상향 + 수급 유입 동시 발생 여부",
        "이벤트(신제품·수주·정책) 연기 가능성 대비 비중 조절",
        "주도주 꺾임 시 후발주만 오르는 순환매 막바지 경계"
      ],
      forbidden: "수급 뒷받침 없는 테마 단기 급등 추격 및 재료 발표 직전 과도한 몰빵 금지"
    },
    {
      id: "kobong",
      step: 3,
      name: "코봉",
      role: "본류 · 자리 · 트리거 · 격리",
      headline: "본류(SMMA 50·200) → 자리(B/C구간·VPVR·OI) → 15분봉 마감 → Isolated & SL",
      checklistTitle: "Step 3 [코봉] 본류(SMMA 50·200) → 자리(B/C·VPVR·OI) → 15분봉 마감 → Isolated & SL",
      checklistDesc: "상위 본류 방향을 먼저 정하고, B/C구간·VPVR·OI 정합성이 맞는 자리에서 15분봉 몸통 마감 트리거로만 진입한다.",
      rules: [
        "본류 확인: SMMA 50·200, HMA 55, 이중 선형회귀 채널(100, ±2σ) 추세 정렬 확인",
        "자리 분리: A구간(확인대 선진입 금지) → B구간(1차 경로) · C구간(본류 본진) · VPVR(POC/VAH/VAL) · OI/CVD 정합성",
        "진입 트리거: 15분봉 몸통 안착/이탈 마감 + VW-MACD(12/26/10) 플립·RSI12 다이버전스 확인",
        "리스크 원칙: 크로스 배제, Isolated(격리) + 진입 전 SL 입력 + 1차 익절 시 반익반본, 1회 손실 잔고 2% 이내"
      ],
      watchPoints: [
        "꼬리 달림만으로 돌파 인정 금지(몸통 마감 필수)",
        "OI 증가(신규 유입) vs 감소(청산 정리)와 CVD 방향 일치 여부",
        "재터치 → 몸통 회복 실패 → 종가 아래 마감 4단계 재저항 확인"
      ],
      forbidden: "크로스 모드 사용, SL 미입력 진입, 물타기(마틴게일), A구간 선진입 절대 금지"
    },
    {
      id: "onepunch",
      step: 4,
      name: "원펀치 0.875",
      role: "분할 비중 · 생존 원칙",
      headline: "피보나치 0.875/0.625 대기 + 1회 손실 원금 1% 고정으로 생존 확보",
      checklistTitle: "Step 4 [원펀치 0.875] 분할 비중·생존 원칙",
      checklistDesc: "1차 상승 후 조정 자리에서 분할 비중을 지키고, 손절 한도(원금 1%)를 먼저 고정한 뒤 진입한다.",
      rules: [
        "1차 상승 → 조정 → 2차 상승 종목만 선정, 피보나치 0.875 / 0.625 대기선 확인",
        "1회 손실 한도 원금 1% 이내 고정 (손절가 하향 이동·물타기 절대 금지)",
        "목표가 도달 시 1차 50% 분할 청산 후 잔여 물량 단계별 청산",
        "무한매수(40분할)·VR 5.0(2주 ±15% 밴드·Pool 한도 적립75/거치50/인출25%)과 계좌·비중 분리"
      ],
      watchPoints: [
        "1회 매수금이 분할 규칙(예: 40분할) 및 최소 주문 단위와 맞는지",
        "VR 5.0 운용 시 Pool 사용 한도(적립75/거치50/인출25%) 준수 여부",
        "레버리지 ETF(TQQQ·SOXL) 비중 과다 시 예비 현금 확보"
      ],
      forbidden: "손절선 뒤로 미루기, 감정적 추가 매수, VR·무매·단타 자금 뒤섞기 금지"
    },
    {
      id: "chabun",
      step: 5,
      name: "차분남",
      role: "1년 실전 복기 사례",
      headline: "상위봉(1H·4H) 매물대 + 거래량 리테스트 확인 후 R:R 1:2 이상만 대응",
      checklistTitle: "Step 5 [차분남] 1년 실전 복기 사례 참고",
      checklistDesc: "지지·저항 단순 터치 진입을 피하고, 상위봉 매물대와 거래량 리테스트를 확인한 복기 사례 기준으로 점검한다.",
      rules: [
        "지지선·저항선 단순 도달 진입 금지 — 거래량 실린 캔들 마감 또는 리테스트 확인 후 진입",
        "상위 시간봉(1H·4H) 매물대 우선 해석 후 단기 타점 조율",
        "목표가·손절가 사전 설정 — 최소 손익비(R:R) 1:2 이상 구간 위주 대응",
        "144건 복기 사례 흐름: 진입 시나리오 → 리테스트·거래량 확인 → 목표 매물대 도달 시 전량/분할 익절"
      ],
      watchPoints: [
        "예시 복기(BTC): 89K 조정 후 91K 횡보·저점 리테스트 거래량 확인 → 91.6K 매물대 도달 청산",
        "진입 전 시나리오(어디가 깨지면 틀렸는지) 문장으로 먼저 적기",
        "익절·손절 후 결과와 근거를 기록 탭에 남겨 다음 복기에 반영"
      ],
      forbidden: "리테스트·거래량 확인 없는 성급한 진입 및 손익비 1:2 미만 구간 무리한 대응 금지"
    }
  ];

  function loadState() {
    try {
      var raw = global.localStorage && global.localStorage.getItem(STORE_KEY);
      if (!raw) return { checks: {}, activeId: "ziten" };
      var parsed = JSON.parse(raw);
      return {
        checks: (parsed && parsed.checks && typeof parsed.checks === "object") ? parsed.checks : {},
        activeId: (parsed && typeof parsed.activeId === "string" && FIVE_MASTERS.some(function (m) { return m.id === parsed.activeId; })) ? parsed.activeId : "ziten"
      };
    } catch (e) {
      return { checks: {}, activeId: "ziten" };
    }
  }

  function saveState(st) {
    try {
      if (global.localStorage) global.localStorage.setItem(STORE_KEY, JSON.stringify(st));
    } catch (e) { /* noop */ }
  }

  function renderFiveChecklist() {
    var st = loadState();
    var doneCount = FIVE_MASTERS.filter(function (m) { return !!st.checks[m.id]; }).length;
    var active = FIVE_MASTERS.filter(function (m) { return m.id === st.activeId; })[0] || FIVE_MASTERS[0];
    var pctDone = Math.round((doneCount / FIVE_MASTERS.length) * 100);

    var stepsHtml = FIVE_MASTERS.map(function (m) {
      var checked = !!st.checks[m.id];
      return (
        '<div style="display:flex;align-items:flex-start;gap:10px;padding:10px 0;border-top:1px solid var(--line)">' +
          '<button type="button" class="btn sm ' + (checked ? "" : "ghost") + '" data-act="fiveToggle:' + m.id + '" aria-pressed="' + (checked ? "true" : "false") + '" style="flex:0 0 auto;min-width:56px">' +
            (checked ? "✓ 완료" : "Step " + m.step) +
          '</button>' +
          '<div style="flex:1;min-width:0">' +
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap">' +
              '<b style="font-size:13.5px">' + esc(m.checklistTitle) + '</b>' +
              '<button type="button" class="btn sm ghost" data-act="fiveSelect:' + m.id + '" style="min-height:36px;padding:4px 10px;font-size:12px">요약 보기</button>' +
            '</div>' +
            '<div class="note" style="margin:4px 0 0">' + esc(m.checklistDesc) + '</div>' +
          '</div>' +
        '</div>'
      );
    }).join("");

    var tabsHtml = FIVE_MASTERS.map(function (m) {
      var on = m.id === active.id;
      return '<button type="button" class="btn sm ' + (on ? "" : "ghost") + '" data-act="fiveSelect:' + m.id + '">' + m.step + '. ' + esc(m.name) + '</button>';
    }).join("");

    var rulesHtml = active.rules.map(function (r) {
      return '<li style="margin:4px 0">' + esc(r) + '</li>';
    }).join("");

    var watchHtml = active.watchPoints.map(function (w) {
      return '<li style="margin:4px 0">' + esc(w) + '</li>';
    }).join("");

    return (
      '<div class="card">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">' +
          '<h2 style="margin:0">5대장 실전 체크리스트 <span class="tag ok">READ_ONLY</span></h2>' +
          '<button type="button" class="btn sm ghost" data-act="fiveReset">체크 초기화</button>' +
        '</div>' +
        '<div class="note" style="margin:6px 0 8px">지텐 → 자산제곱 → 코봉 → 원펀치 0.875 → 차분남 순서로 진입 전 5단계를 점검해요. (진행률 <b>' + doneCount + '/' + FIVE_MASTERS.length + ' · ' + pctDone + '%</b>)</div>' +
        '<div style="height:8px;border-radius:999px;background:var(--ghost-bg);overflow:hidden;margin-bottom:8px">' +
          '<div style="height:100%;width:' + pctDone + '%;background:var(--acc);transition:width .2s"></div>' +
        '</div>' +
        stepsHtml +
      '</div>' +

      '<div class="card" style="margin-top:11px">' +
        '<h2>5대장 핵심 1페이지 요약 <span class="hint">' + esc(active.role) + '</span></h2>' +
        '<div class="row" style="margin:6px 0 10px;flex-wrap:wrap;gap:6px">' + tabsHtml + '</div>' +
        '<div style="padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--inp-bg)">' +
          '<div style="font-size:15px;font-weight:700;margin-bottom:4px">Step ' + active.step + ' · ' + esc(active.name) + '</div>' +
          '<div class="note" style="margin:0 0 8px;color:var(--tx)">' + esc(active.headline) + '</div>' +
          '<div style="font-size:13px;font-weight:700;margin:8px 0 4px">핵심 원칙</div>' +
          '<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.55">' + rulesHtml + '</ul>' +
          '<div style="font-size:13px;font-weight:700;margin:10px 0 4px">실전 점검 포인트</div>' +
          '<ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.55">' + watchHtml + '</ul>' +
          '<div class="warn" style="margin-top:10px;padding:8px 10px;border-radius:8px;font-size:12.5px">금지 규칙: ' + esc(active.forbidden) + '</div>' +
        '</div>' +
      '</div>' +

      '<div class="card" style="margin-top:11px">' +
        '<h2>차트 오버레이 · 전략 화면 연결 <span class="hint">INVEST-001 · INVEST-012</span></h2>' +
        '<div class="note" style="margin:4px 0 10px">코봉 B/C구간·VW-MACD·VPVR 차트 오버레이(INVEST-001)와 VR 4종 차트(INVEST-012)로 바로 이동해요.</div>' +
        '<div class="row" style="flex-wrap:wrap;gap:8px">' +
          '<button type="button" class="btn sm" data-act="fiveOpenChartCobong">📈 차트 + 코봉 오버레이(B/C·VW-MACD·VPVR)</button>' +
          '<button type="button" class="btn sm ghost" data-act="fiveOpenVrCharts">📊 VR 5.0 · 4종 차트</button>' +
          '<button type="button" class="btn sm ghost" data-act="fiveOpenCalc">🧮 오늘의 주문 · 원펀치 점검</button>' +
        '</div>' +
      '</div>'
    );
  }

  global.renderFiveChecklist = renderFiveChecklist;

  if (typeof ACT !== "undefined" && ACT && typeof ACT === "object") {
    Object.assign(ACT, {
      fiveToggle: function (btn) {
        if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
        var id = btn.dataset.act.split(":")[1] || "";
        if (!FIVE_MASTERS.some(function (m) { return m.id === id; })) return;
        var st = loadState();
        st.checks[id] = !st.checks[id];
        st.activeId = id;
        saveState(st);
        if (typeof render === "function") render();
      },
      fiveSelect: function (btn) {
        if (!btn || !btn.dataset || typeof btn.dataset.act !== "string") return;
        var id = btn.dataset.act.split(":")[1] || "";
        if (!FIVE_MASTERS.some(function (m) { return m.id === id; })) return;
        var st = loadState();
        st.activeId = id;
        saveState(st);
        if (typeof render === "function") render();
      },
      fiveReset: function () {
        var st = loadState();
        st.checks = {};
        saveState(st);
        if (typeof toast === "function") toast("5대장 체크리스트를 초기화했어요");
        if (typeof render === "function") render();
      },
      fiveOpenChartCobong: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "chart");
        }
        if (typeof render === "function") render();
        setTimeout(function () {
          if (global.INV_CHART_LWC && typeof global.INV_CHART_LWC.setCobong === "function") {
            global.INV_CHART_LWC.setCobong(true);
          }
        }, 120);
      },
      fiveOpenVrCharts: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "vr");
        }
        if (typeof render === "function") render();
      },
      fiveOpenCalc: function () {
        if (typeof INV !== "undefined" && INV && typeof INV.set === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "calc");
        }
        if (typeof render === "function") render();
      }
    });
  }
})(typeof window !== "undefined" ? window : this);
