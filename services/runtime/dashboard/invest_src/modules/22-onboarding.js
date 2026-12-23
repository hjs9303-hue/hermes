/* ===== 22-onboarding.js — 사용 가이드 5단계 첫 안내 모달 · 다시 보기 · 항목별 도움말(i) 버튼 (261217-IB15) ===== */
(() => {
  const TOUR_KEY = "mw_invest_tour_v1_done";

  /* 5단계 처음 열기 안내 (쉬운 우리말 · IB01 정본 공식 기준 · 매매 추천/자동주문 배제) */
  const TOUR_STEPS = [
    {
      step: 1,
      badge: "1단계 · 앱 소개",
      title: "무한매수 · VR 5.0 계산 도우미",
      summary: "정해진 규칙대로 분할 매수·매도 가격을 계산해 주는 도구예요.",
      points: [
        "이 앱은 계산만 해요. 종목 추천, 사라·팔라 판단, 자동주문은 하지 않아요.",
        "아래 5개 탭(홈 · 차트 · 뉴스 · 전략 · 기록)으로 오늘 확인할 숫자를 한곳에 모았어요.",
        "처음 쓰신다면 5단계 안내를 끝까지 넘겨 보시고, 언제든 화면 위 '? 안내'로 다시 열 수 있어요."
      ],
      tip: "모든 입력값은 서버가 아니라 내 기기 브라우저에만 저장돼요."
    },
    {
      step: 2,
      badge: "2단계 · 버전과 원금",
      title: "내 방식과 투자원금(Seed) 정하기",
      summary: "전략 → 오늘의 주문에서 버전과 분할 수를 먼저 맞춰요.",
      points: [
        "V4.0(기본 · 40분할): 남은 현금을 남은 회차(분할수 − T)로 나누어 1회 매수금을 정해요.",
        "V3.0(20분할)은 회전이 빠르고, V2.2(40분할)는 평단 +10%를 목표로 잡아요.",
        "투자원금(Seed)은 중간에 생활비로 빼지 않을 여유 달러 금액으로 정하는 게 좋아요."
      ],
      tip: "1회 매수금이 대상 종목 1~2주 가격보다 작으면 0주가 될 수 있어요."
    },
    {
      step: 3,
      badge: "3단계 · 오늘의 주문 읽기",
      title: "별지점과 LOC · 지정가 주문",
      summary: "IB01 검증 공식으로 오늘의 기준선(별지점)을 계산해요.",
      points: [
        "별% 공식: V4.0 기준 TQQQ는 15 − (0.75 × T), SOXL은 20 − T예요.",
        "매수 LOC: 정규장 종가가 내가 적은 가격 이하일 때만 체결돼요. (큰수 매수는 별지점 − $0.01)",
        "목표 매도(+10% / +15% / +20%)는 장중에도 체결되는 일반 지정가로 걸어 둬요."
      ],
      tip: "실제 주문 전에는 증권사 화면에서 가격과 수량을 한 번 더 확인하세요."
    },
    {
      step: 4,
      badge: "4단계 · 회차 T와 기록",
      title: "체결 후 기록 남기고 흐름 이어가기",
      summary: "기록 탭에 체결 내역을 적으면 보유 수량과 회차(T)가 자동으로 맞춰져요.",
      points: [
        "회차 T는 누적 투입금을 1회 매수금으로 나눈 진행 단계예요. (소수 둘째 자리 올림)",
        "분할 수(예: 40회)를 모두 쓴 뒤에도 매도가 안 되면 V4.0 리버스모드 규칙으로 방어해요.",
        "VR 5.0은 매일 주문 대신 2주마다 목표 평가금(V)과 밴드(±15%)를 비교해 판단해요."
      ],
      tip: "설정 탭의 내보내기(JSON)로 매매 기록을 언제든 백업할 수 있어요."
    },
    {
      step: 5,
      badge: "5단계 · 도움말(i) 활용",
      title: "궁금한 칸 옆의 i 버튼을 눌러 보세요",
      summary: "입력칸마다 쉬운말 도움말과 지표사전 연결을 붙였어요.",
      points: [
        "투자원금, 분할수, 회차 T, Pool, G값 등 라벨 옆 i 버튼을 누르면 바로 뜻과 예시가 열려요.",
        "더 깊은 설명이 필요하면 전략 → 가이드(6편)와 기초 칼럼(9편 · 용어사전)을 참고하세요.",
        "이제 아래 '완료하고 시작하기'를 누르면 바로 계산기를 쓸 수 있어요."
      ],
      tip: "다시 보고 싶을 때는 상단 '? 안내' 버튼이나 설정 → '5단계 안내 다시 보기'를 누르세요."
    }
  ];

  /* 항목별 도움말 사전 (21-columns.js COL_GLOSSARY 재사용 + 입력칸별 쉬운말) */
  function getHelpTip(key) {
    const g = (typeof COL_GLOSSARY === "object" && COL_GLOSSARY) ? COL_GLOSSARY : {};
    const dict = {
      "calc.ticker": {
        title: "종목 (티커)",
        body: "계산할 미국 ETF 종목 코드예요. 주로 나스닥 3배(TQQQ), 반도체 3배(SOXL), 나스닥 2배(QLD) 등을 입력해요.",
        example: "위 버튼(TQQQ · SOXL · QLD · UPRO)을 누르면 바로 바뀌고 종가도 함께 불러와요."
      },
      "calc.capital": {
        title: "투자원금 (Seed, $)",
        body: "한 사이클에 투입하기로 정한 전체 달러 금액이에요. 이 금액을 분할수로 나누어 1회 매수금을 계산해요.",
        example: "예: $4,000을 40분할로 시작하면 1회 매수금은 $100예요."
      },
      "calc.split": {
        title: "분할수",
        body: "투자원금을 몇 번에 나누어 살지 정하는 숫자예요. 숫자가 클수록 하락장이 길어질 때 현금이 더 오래 버텨요.",
        example: "V2.2 · V4.0 기본은 40분할, V3.0 기본은 20분할이에요."
      },
      "calc.qty": {
        title: "보유수량 (주)",
        body: "이번 사이클에서 지금까지 체결되어 계좌에 실제로 들고 있는 주식 수예요.",
        example: "아직 첫 매수 전이라면 0을 입력해요."
      },
      "calc.price": {
        title: "현재가 ($)",
        body: "주문 수량을 계산할 때 기준으로 쓰는 1주 가격이에요. '현재가 불러오기'를 누르면 최근 수집 종가가 들어가요.",
        example: "장 시작 전에는 전일 종가를 기준으로 넣으면 돼요."
      },
      "calc.invested": {
        title: "누적 투입금 ($)",
        body: "이번 사이클을 시작하고 지금까지 매수에 쓴 총 달러 금액이에요. 회차 T와 남은 현금을 계산할 때 쓰여요.",
        example: "V4.0은 (투자원금 − 누적 투입금) ÷ (분할수 − T)로 1회 매수금을 계산해요."
      },
      "calc.avgOverride": {
        title: "평단가 ($)",
        body: g["별지점"]
          ? "내 보유 주식의 평균 매수 단가예요. 비워 두면(0) 누적 투입금 ÷ 보유수량으로 자동 계산해요. " + g["별지점"]
          : "내 보유 주식의 평균 매수 단가예요. 비워 두면(0) 누적 투입금 ÷ 보유수량으로 자동 계산해요.",
        example: "증권사 앱에 찍힌 평단가와 소수점 차이가 날 때 직접 입력해 맞출 수 있어요."
      },
      "calc.tOverride": {
        title: "회차 T",
        body: "전체 분할 중 몇 회차까지 진행됐는지 보여 주는 숫자예요. 비워 두면 누적 투입금 ÷ 1회 매수금으로 자동 계산돼요.",
        example: "T가 분할수의 절반 미만이면 전반전, 절반 이상이면 후반전으로 나뉘어요."
      },
      "vr.v": {
        title: "V (목표 평가금, $)",
        body: "VR 5.0에서 기준이 되는 목표 주식 평가금이에요. 2주마다 현재 평가금이 V의 ±밴드 밖으로 나가면 매수·매도를 계산해요.",
        example: "다음 V = 현재 V + (Pool ÷ G) + 적립/인출금"
      },
      "vr.pool": {
        title: "Pool (대기 현금, $)",
        body: "주가가 밴드 아래로 내려갔을 때 매수에 쓸 수 있도록 따로 떼어 둔 현금이에요.",
        example: "매도하면 Pool이 늘어나고, 매수하면 Pool이 줄어들어요."
      },
      "vr.g": {
        title: "G (완충 계수)",
        body: g["G값 (완충 계수)"] || "대기 현금(Pool)을 목표 평가금(V)에 얼마나 천천히 반영할지 정하는 숫자예요. G가 클수록 보수적으로 움직여요.",
        example: "초기·소액은 /10, 자산이 커지거나 보수적 운용은 /20 ~ /40을 많이 써요."
      },
      "vr.deposit": {
        title: "사이클 적립 / 인출 ($)",
        body: "2주 사이클마다 계좌에 새로 넣는 돈(+)이나 생활비로 빼는 돈(−)이에요. 거치식은 0을 입력해요.",
        example: "적립식이면 +250, 인출식이면 −250처럼 적어요."
      },
      "vr.band": {
        title: "밴드폭 (%)",
        body: "목표 평가금(V)에서 위아래 몇 % 이상 벗어났을 때 거래할지 정하는 기준이에요.",
        example: "기본 ±15%를 쓰면 V의 85% ~ 115% 안에서는 거래하지 않고 기다려요."
      },
      "vr.poolLimit": {
        title: "Pool 한도 (%)",
        body: "한 번의 2주 사이클에서 대기 현금(Pool) 중 최대 몇 %까지만 매수에 쓸지 제한하는 안전장치예요.",
        example: "보통 적립식 75%, 거치식 50%, 인출식 25%를 기준으로 잡아요."
      }
    };
    return (typeof key === "string" && Object.prototype.hasOwnProperty.call(dict, key)) ? dict[key] : null; /* 261221-2036B 상속 이름 도움말이 빈 창으로 열림 방지, 투자판단 아님 */
  }

  function injectTourStyles() {
    if (document.getElementById("invTourStyles")) return;
    const st = document.createElement("style");
    st.id = "invTourStyles";
    st.textContent = `
      .tour-reopen-btn{margin-left:auto;border:1px solid var(--line,#243149);background:#151f33;color:#93a4bf;border-radius:999px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap}
      .tour-reopen-btn:hover{color:#e6edf7;border-color:#38bdf8}
      .lbl-row{display:flex;align-items:center;justify-content:space-between;gap:4px;margin-bottom:3px}
      .lbl-row label{margin-bottom:0}
      .info-i{display:inline-flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:999px;border:1px solid rgba(56,189,248,.45);background:rgba(56,189,248,.12);color:#7dd3fc;font-size:11px;font-weight:800;font-style:italic;cursor:pointer;padding:0;flex:0 0 auto;line-height:1;font-family:Georgia,serif}
      .info-i:hover{background:rgba(56,189,248,.25);color:#fff}
      .inv-modal-back{position:fixed;inset:0;background:rgba(5,9,18,.76);backdrop-filter:blur(3px);z-index:100;display:flex;align-items:center;justify-content:center;padding:14px}
      .inv-modal{width:100%;max-width:460px;background:#151f33;border:1px solid #2b3c5a;border-radius:16px;padding:16px;color:#e6edf7;box-shadow:0 18px 48px rgba(0,0,0,.55);max-height:88vh;overflow-y:auto}
      .inv-modal-top{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
      .inv-modal-badge{display:inline-block;padding:3px 9px;border-radius:999px;background:rgba(56,189,248,.16);color:#7dd3fc;font-size:11.5px;font-weight:700}
      .inv-modal-x{border:0;background:#1d2b45;color:#93a4bf;width:28px;height:28px;border-radius:8px;font-size:14px;font-weight:700;cursor:pointer}
      .inv-dots{display:flex;gap:5px;margin-bottom:12px}
      .inv-dot{flex:1;height:4px;border-radius:999px;background:#243149;transition:background .2s}
      .inv-dot.on{background:#38bdf8}
      .inv-dot.done{background:rgba(56,189,248,.45)}
      .inv-modal h3{margin:0 0 6px;font-size:17px;line-height:1.35;color:#f8fafc}
      .inv-modal-sum{font-size:13px;color:#93a4bf;margin:0 0 12px;line-height:1.5}
      .inv-modal-pts{margin:0;padding-left:18px;font-size:13.5px;line-height:1.6;color:#e6edf7}
      .inv-modal-pts li{margin-bottom:7px}
      .inv-modal-tip{margin-top:12px;padding:9px 11px;border-radius:10px;background:#0e1728;border:1px solid #243149;font-size:12px;color:#93a4bf;line-height:1.5}
      .inv-modal-foot{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:14px;padding-top:12px;border-top:1px solid #243149}
      .inv-help-card{max-width:400px}
    `;
    document.head.appendChild(st);
  }

  let _tourIdx = 0;

  function closeModal() {
    const m = document.getElementById("invGuideModal");
    if (m) m.remove();
  }

  function markTourDone() {
    try { localStorage.setItem(TOUR_KEY, "1"); } catch (e) {}
  }

  function renderTourModal() {
    injectTourStyles();
    closeModal();
    const s = TOUR_STEPS[_tourIdx] || TOUR_STEPS[0];
    const dots = TOUR_STEPS.map((_, i) =>
      `<div class="inv-dot ${i === _tourIdx ? "on" : (i < _tourIdx ? "done" : "")}"></div>`
    ).join("");
    const isFirst = _tourIdx === 0;
    const isLast = _tourIdx === TOUR_STEPS.length - 1;
    const wrap = document.createElement("div");
    wrap.id = "invGuideModal";
    wrap.className = "inv-modal-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.innerHTML = `
      <div class="inv-modal">
        <div class="inv-modal-top">
          <span class="inv-modal-badge">${escLocal(s.badge)} (${s.step}/${TOUR_STEPS.length})</span>
          <button type="button" class="inv-modal-x" data-tour-act="skip" aria-label="안내 닫기">✕</button>
        </div>
        <div class="inv-dots">${dots}</div>
        <h3>${escLocal(s.title)}</h3>
        <p class="inv-modal-sum">${escLocal(s.summary)}</p>
        <ul class="inv-modal-pts">${s.points.map((p) => `<li>${escLocal(p)}</li>`).join("")}</ul>
        <div class="inv-modal-tip">${escLocal(s.tip)}</div>
        <div class="inv-modal-foot">
          <button type="button" class="btn sm ghost" data-tour-act="skip">건너뛰기</button>
          <div class="row" style="gap:6px">
            ${isFirst ? "" : `<button type="button" class="btn sm ghost" data-tour-act="prev">이전</button>`}
            <button type="button" class="btn sm" data-tour-act="${isLast ? "finish" : "next"}">${isLast ? "완료하고 시작하기" : "다음"}</button>
          </div>
        </div>
      </div>`;
    wrap.addEventListener("click", (e) => {
      if (e.target === wrap) {
        markTourDone();
        closeModal();
        return;
      }
      const btn = e.target.closest("[data-tour-act]");
      if (!btn) return;
      const act = btn.dataset.tourAct;
      if (act === "prev" && _tourIdx > 0) {
        _tourIdx--;
        renderTourModal();
      } else if (act === "next" && _tourIdx < TOUR_STEPS.length - 1) {
        _tourIdx++;
        renderTourModal();
      } else if (act === "finish") {
        markTourDone();
        closeModal();
        if (typeof toast === "function") toast("5단계 사용 안내를 마쳤어요");
      } else if (act === "skip") {
        markTourDone();
        closeModal();
      }
    });
    document.body.appendChild(wrap);
  }

  function openHelpModal(key) {
    const tip = getHelpTip(key);
    if (!tip) return;
    injectTourStyles();
    closeModal();
    const wrap = document.createElement("div");
    wrap.id = "invGuideModal";
    wrap.className = "inv-modal-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.innerHTML = `
      <div class="inv-modal inv-help-card">
        <div class="inv-modal-top">
          <span class="inv-modal-badge">항목 도움말 (i)</span>
          <button type="button" class="inv-modal-x" data-help-close="1" aria-label="도움말 닫기">✕</button>
        </div>
        <h3>${escLocal(tip.title)}</h3>
        <p class="inv-modal-sum" style="color:#e6edf7;margin-top:6px">${escLocal(tip.body)}</p>
        ${tip.example ? `<div class="inv-modal-tip">${escLocal(tip.example)}</div>` : ""}
        <div class="inv-modal-foot">
          ${typeof INV === "object" && typeof renderGuide === "function"
            ? `<button type="button" class="btn sm ghost" data-help-guide="1">가이드 탭 보기</button>`
            : `<span></span>`}
          <button type="button" class="btn sm" data-help-close="1">확인</button>
        </div>
      </div>`;
    wrap.addEventListener("click", (e) => {
      if (e.target === wrap || e.target.closest("[data-help-close]")) {
        closeModal();
        return;
      }
      if (e.target.closest("[data-help-guide]")) {
        closeModal();
        if (typeof INV === "object" && typeof render === "function") {
          INV.set("tab", "strategy");
          INV.set("stab", "guide");
          render();
        }
      }
    });
    document.body.appendChild(wrap);
  }

  function escLocal(s) {
    return typeof esc === "function"
      ? esc(s)
      : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* 261221-1552A 16진·지수·참거짓·배열 표기 단계값이 엉뚱한 단계로 열리는 것 방지, 투자판단 아님 */
  function _tourStepNum(v) {
    let n = NaN;
    if (typeof v === "number") n = v;
    else if (typeof v === "string") {
      const t = v.trim();
      if (/^[+-]?\d+(\.\d+)?$/.test(t)) n = Number(t);
    }
    if (!Number.isFinite(n)) return 0;
    n = Math.floor(n);
    if (!Number.isFinite(n) || n < 0) return 0;
    return Math.min(TOUR_STEPS.length - 1, n);
  }

  window.openInvestTour = function openInvestTour(stepIdx) {
    _tourIdx = _tourStepNum(stepIdx);
    renderTourModal();
  };

  window.openFieldHelp = function openFieldHelp(key) {
    openHelpModal(key);
  };

  window.INV_TOUR_STEPS = TOUR_STEPS;
  window.getInvestHelpTip = getHelpTip;

  if (typeof ACT === "object" && ACT) {
    ACT.openTour = () => window.openInvestTour(0);
  }

  document.addEventListener("click", (e) => {
    const h = e.target.closest("[data-help]");
    if (h) {
      e.preventDefault();
      e.stopPropagation();
      openHelpModal(h.dataset.help);
      return;
    }
    const t = e.target.closest("#tourReopenBtn");
    if (t) {
      e.preventDefault();
      window.openInvestTour(0);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const m = document.getElementById("invGuideModal");
      if (m) {
        markTourDone();
        closeModal();
      }
    }
  });

  function initTour() {
    injectTourStyles();
    let done = false;
    try { done = localStorage.getItem(TOUR_KEY) === "1"; } catch (e) {}
    const slim = (typeof document !== "undefined" && document.documentElement.getAttribute("data-ui-slim") === "1");
    if (!done && !slim && window.INV_TOUR_AUTO !== false) {
      setTimeout(() => window.openInvestTour(0), 180);
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTour);
  } else {
    initTour();
  }
})();
