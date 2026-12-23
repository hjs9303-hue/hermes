/* ============================================================
   261221-ICT-UI1 · 35-ict-lab.js
   독립 ICT 오버레이·KST 세션 시계·커버리지 배지·30일 플랜 탭 (/invest 전용)
   261221-ICT-EXT1 실전확장 탭: 아침1장·1초브레이크·1년궁합표·내선복기 (window.ICT_EXT_V1=0 즉시 OFF, READ_ONLY)
   - study.html, routes/study.py, 34-chart-lwc.js, 09-chart.js 무수정
   - window.ICT_LAB_V1 === 0 시 즉시 OFF
   - window.lwcChartHook 존재 시 연동, 미존재 시 독립 카드 안전 렌더
   ============================================================ */
(function () {
  "use strict";
  if (typeof window === "undefined" || !window) return;
  if (window.ICT_LAB_V1 === 0) return;
  // 261221-ICT-SKILL1: ICT 스킬(오버레이·타점 연동)만 따로 끄는 스위치. window.ICT_SKILL_V1 = 0 이면 즉시 OFF
  if (window.ICT_SKILL_V1 === 0) return;
  if (window.__investIctLabLoaded) return;
  window.__investIctLabLoaded = true;

  var ROOT_ID = "invest-ict-lab-root";
  var STYLE_ID = "invest-ict-lab-style";
  var API_OVL = "/api/investment/ict-overlay";
  var API_PLAN = "/api/investment/ict-30day-plan";
  var API_EXT = "/api/investment/ict-ext"; // 261221-ICT-EXT1
  var STATIC_EXT = "/ict_ext.json"; // 261221-ICT-EXT1 정적 폴백(사전계산 사본)

  var TOGGLES = [
    { id: "ict-toggle-master", key: "master", label: "ICT 전체" },
    { id: "ict-toggle-fvg", key: "fvg", label: "FVG" },
    { id: "ict-toggle-ob", key: "ob", label: "OB" },
    { id: "ict-toggle-sweep", key: "sweep", label: "스윕" },
    { id: "ict-toggle-mss", key: "mss", label: "MSS" },
    { id: "ict-toggle-ote", key: "ote", label: "OTE" },
    { id: "ict-toggle-pd", key: "pd", label: "P/D" },
    { id: "ict-toggle-killzone", key: "killzone", label: "킬존" }
  ];

  var TABS = [
    { id: "ict-tab-drill", key: "drill", label: "🎯 타점 드릴" },
    { id: "ict-tab-quiz", key: "quiz", label: "📝 퀴즈" },
    { id: "ict-tab-score", key: "score", label: "⚖️ 교차합의" },
    { id: "ict-tab-plan30", key: "plan30", label: "📘 30일 플랜" }
  ];
  if (window.ICT_EXT_V1 !== 0) TABS.push({ id: "ict-tab-ext", key: "ext", label: "🚀 실전확장" });

  var state = {
    toggles: { master: true, fvg: true, ob: true, sweep: true, mss: true, ote: false, pd: false, killzone: true },
    tab: "score",
    ovl: null,
    plan: null,
    ext: null,
    extErr: "",
    ovlErr: "",
    planErr: "",
    busy: false,
    planDay: null,
    quizAns: null,
    planQuiz: {}
  };

  // 261221-ICT-UPG1: Day 완료·퀴즈 진행은 localStorage ict_30d_progress 한 곳
  function loadProgress() {
    try {
      var p = JSON.parse(localStorage.getItem("ict_30d_progress") || "{}");
      return (p && typeof p === "object") ? p : {};
    } catch (e) { return {}; }
  }
  function saveProgress(p) {
    try { localStorage.setItem("ict_30d_progress", JSON.stringify(p)); } catch (e) {}
  }
  function mountFeedback(root) {
    if (window.ICT_FEEDBACK_V1 === 0) return;  // 261221-ICT-QUAL-UI1 즉시 OFF
    try {
      var host = root && root.querySelector ? root.querySelector("[data-textbook-feedback]") : null;
      if (!host || host.getAttribute("data-tb-mounted")) return;
      var doMount = function () {
        if (window.TextbookFeedback && window.TextbookFeedback.mount) {
          host.setAttribute("data-tb-mounted", "1");
          window.TextbookFeedback.mount(host, { scope: "ict_chart", docId: host.getAttribute("data-doc-id") || "" });
        }
      };
      if (window.TextbookFeedback) { doMount(); return; }
      var s = document.createElement("script");
      s.src = "/static/shared/textbook-feedback.js";
      s.onload = doMount;
      document.head.appendChild(s);
    } catch (e) {}
  }

  try {
    var savedT = sessionStorage.getItem("invest_ict_toggles_v1");
    if (savedT) {
      var parsed = JSON.parse(savedT);
      if (parsed && typeof parsed === "object") state.toggles = Object.assign({}, state.toggles, parsed);
    }
    var savedTab = sessionStorage.getItem("invest_ict_tab_v1");
    if (savedTab && ["drill", "quiz", "score", "plan30", "ext"].indexOf(savedTab) >= 0) state.tab = savedTab;
  } catch (e) {}

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function kstClockText(ovl) {
    if (ovl && ovl.kst_session_clock && ovl.kst_session_clock.label) {
      return String(ovl.kst_session_clock.label);
    }
    var d = new Date();
    var kst = new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000);
    var hh = kst.getHours(), mm = kst.getMinutes();
    var pad = function (n) { return n < 10 ? "0" + n : String(n); };
    var sess = (hh >= 9 && hh < 15) ? "아시아/서울 장중" : (hh >= 16 && hh < 21) ? "런던 세션" : (hh >= 21 || hh < 5) ? "뉴욕 세션·킬존 구간" : "프리/애프터 대기";
    return "KST " + pad(hh) + ":" + pad(mm) + " · " + sess;
  }

  function injectStyle() {
    if (typeof document === "undefined" || document.getElementById(STYLE_ID)) return;
    var st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = [
      "#" + ROOT_ID + "{margin:12px 0;padding:14px;border-radius:14px;background:#faf7f0;border:1px solid #e6dfd1;color:#2c2620;font-size:13px}",
      "#" + ROOT_ID + " .ict-hd{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}",
      "#" + ROOT_ID + " .ict-title{font-weight:700;font-size:15px}",
      "#" + ROOT_ID + " .ict-badges{display:flex;flex-wrap:wrap;gap:6px}",
      "#" + ROOT_ID + " .ict-b{padding:3px 8px;border-radius:999px;font-size:11px;font-weight:600;background:#ece5d6;color:#4a4035}",
      "#" + ROOT_ID + " .ict-b.warn{background:#fbe8d3;color:#9a4d0c}",
      "#" + ROOT_ID + " .ict-b.conf{background:#fde2e1;color:#9b1c1c}",
      "#" + ROOT_ID + " .ict-row{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}",
      "#" + ROOT_ID + " .ict-btn{border:1px solid #d7cebc;background:#fff;color:#4a4035;border-radius:999px;padding:4px 10px;font-size:12px;cursor:pointer}",
      "#" + ROOT_ID + " .ict-btn.on{background:#2c5e4f;border-color:#2c5e4f;color:#fff}",
      "#" + ROOT_ID + " .ict-tab.on{background:#3c342b;border-color:#3c342b;color:#fff}",
      "#" + ROOT_ID + " .ict-box{background:#fff;border:1px solid #e8e1d3;border-radius:10px;padding:10px 12px;line-height:1.5}"
    ].join("");
    (document.head || document.documentElement).appendChild(st);
  }

  // 261221-INV-CHART-PRESET: 오버레이를 단일 ChartLayerRegistry 로 넘긴다.
  // master(ICT 전체) 가 켜지면 ICT_TACTICAL 프리셋, 꺼지면 프리셋을 놓는다.
  function syncChartRegistry() {
    try {
      var reg = window.INV_CHART_LAYERS;
      if (!reg) return;
      if (window.CHART_PRESET_V1 === 0) return;
      var on = !!state.toggles.master;
      if (on && reg.current() !== "ICT_TACTICAL") reg.setPreset("ICT_TACTICAL");
      if (!on && reg.current() === "ICT_TACTICAL") reg.setPreset("SWING_TREND");
    } catch (e) {}
  }

  function pushIctMarkers() {
    try {
      var ovl = state.ovl || {};
      var raw = Array.isArray(ovl.markers) ? ovl.markers : [];
      var out = [];
      for (var i = 0; i < raw.length; i++) {
        var m = raw[i];
        if (!m || !m.time) continue;
        var txt0 = String(m.text || m.label || m.kind || "");
        if (!state.toggles.master) continue;
        if (m.kind === "sweep" && !state.toggles.sweep) continue;
        if (m.kind === "mss" && !state.toggles.mss) continue;
        if (m.kind === "fvg" && !state.toggles.fvg) continue;
        if (m.kind === "ob" && !state.toggles.ob) continue;
        out.push({ time: String(m.time).slice(0, 10), position: m.position || "aboveBar",
                   color: m.color || "#f59e0b", shape: m.shape || "circle", text: txt0.slice(0, 12) });
      }
      window.INV_ICT_MARKERS = out;
      if (window.INV_CHART_LAYERS && typeof window.INV_CHART_LAYERS.setMarkers === "function") {
        window.INV_CHART_LAYERS.setMarkers(out);
      }
    } catch (e) {}
  }

  function notifyLwcHook() {
    try {
      syncChartRegistry();
      pushIctMarkers();
      if (typeof window.lwcChartHook === "function") {
        window.lwcChartHook({ source: "35-ict-lab", toggles: Object.assign({}, state.toggles), overlay: state.ovl });
      }
    } catch (e) {}
  }

  function renderBody() {
    var ovl = state.ovl;
    if (state.tab === "score") {
      if (!ovl) {
        return '<div class="ict-box">교차합의 데이터를 불러오는 중이거나 아직 사전계산 전입니다.' +
          (state.ovlErr ? ' <span style="color:#888">(' + esc(state.ovlErr) + ')</span>' : '') + '</div>';
      }
      var trustOn = (typeof isInvestDataTrust === "function") ? isInvestDataTrust() : true;
      var mods = Array.isArray(ovl.modules) ? ovl.modules : [];
      var activeMods = mods.filter(function (m) { return m && m.active === true; });
      var sc = ovl.confluence_score != null ? ovl.confluence_score : "-";
      if (trustOn && ovl.confluence_score == null) {
        var sumScore = 0, sumMax = 0;
        activeMods.forEach(function (m) {
          sumScore += Number(m.score) || 0;
          sumMax += Number(m.max || m.weight) || 0;
        });
        sc = sumMax > 0 ? (Math.round(sumScore / sumMax * 100) + "점 (수신 " + activeMods.length + "/" + mods.length + "개 기준)") : "미집계(-)";
      }
      var rows = mods.map(function (m) {
        var unreceived = trustOn && m && m.active === false;
        var sigTxt = unreceived ? "미집계(-)" : (m.signal || "-");
        return "<li><b>" + esc(m.name || m.id) + "</b>: " + esc(sigTxt) + " (가중 " + esc(m.weight || "-") + ")</li>";
      }).join("");
      return '<div class="ict-box"><b>정규화 교차합의 점수: ' + esc(sc) + '</b>' + (rows ? "<ul style='margin:6px 0 0 16px'>" + rows + "</ul>" : "<div style='margin-top:4px'>활성 모듈 요약 대기 중</div>") + "</div>";
    }
    if (state.tab === "drill") {
      var active = TOGGLES.filter(function (t) { return t.key !== "master" && state.toggles[t.key]; }).map(function (t) { return t.label; });
      return '<div class="ict-box"><b>오늘의 타점 드릴 체크리스트</b><ul style="margin:6px 0 0 16px">' +
        '<li>현재 켠 오버레이: ' + esc(active.join(", ") || "없음") + '</li>' +
        '<li>① 상위 타임프레임(1d/1w) 프리미엄·디스카운트 위치 먼저 확인</li>' +
        '<li>② 유동성 스윕 직후 MSS(시장구조 전환) + FVG 발생 여부 확인</li>' +
        '<li>③ 손익비 1:2 이상 무효화(손절) 자리 고정 후 진입</li></ul></div>';
    }
    if (state.tab === "quiz") {
      var ansMsg = state.quizAns === "B" ? "✅ 정답! 유동성 스윕 후 MSS와 함께 생긴 FVG가 핵심 타점 근거입니다." : (state.quizAns ? "❌ 다시 생각해 보세요. 스윕+MSS 동반 FVG가 정석입니다." : "");
      return '<div class="ict-box"><b>미니 퀴즈</b><div>Q. ICT에서 단순 FVG보다 신뢰도가 가장 높은 조건은?</div>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px">' +
        '<button class="ict-btn" data-ict-quiz="A">A. 거래량 없는 횡보 FVG</button>' +
        '<button class="ict-btn" data-ict-quiz="B">B. 유동성 스윕 + MSS 직후 FVG</button>' +
        '<button class="ict-btn" data-ict-quiz="C">C. 이평선 역배열 무시 진입</button></div>' +
        (ansMsg ? '<div style="margin-top:6px;font-weight:600">' + esc(ansMsg) + '</div>' : '') + '</div>';
    }

    if (state.tab === "ext") { // 261221-ICT-EXT1 실전확장 4종
      var ex = state.ext;
      if (!ex) return '<div class="ict-box">실전확장 사전계산(ict_ext_build.py) 대기 중입니다.' +
        (state.extErr ? ' <span style="color:#888">(' + esc(state.extErr) + ')</span>' : '') + '</div>';
      var bl = (ex.briefing_lines || []).map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("");
      var warn = (ex.brakes || []).filter(function (b) { return b.warn; });
      var brakeHtml = warn.length ? warn.map(function (b) {
        return '<div style="margin-top:4px"><span class="ict-b warn">' + esc(b.name || b.symbol) + "</span> " + esc(b.badge) + "</div>";
      }).join("") : '<div style="margin-top:4px">브레이크 경고 없음 (전 종목 Premium·유동성 직전 아님)</div>';
      function stat(s) {
        if (!s || !s.n) return "표본 0";
        return s.n + "회·승률 " + s.win_rate + "%·평균 " + s.avg_r + "R";
      }
      var rows = (ex.compat_table || []).map(function (r) {
        return '<div style="margin-top:6px;padding-top:6px;border-top:1px solid #eee5d3;word-break:keep-all">' +
          "<b>" + esc(r.name || r.symbol) + "</b> <span style=\"color:#776c5e\">" + esc(r.symbol) + "</span>" +
          (r.kojro_stage ? ' · 고지로 ' + esc(r.kojro_stage) + "단계 " + esc(r.kojro_label || "") : "") +
          "<br>ICT 1년: " + esc(stat(r.ict_1y)) + "<br>고지로 1년: " + esc(stat(r.kojro_1y)) + "</div>";
      }).join("");
      var rev = ex.my_lines_review || {};
      var revHtml = rev.status === "OK"
        ? "내선 " + esc(rev.n) + "개 · 정석 겹침률 " + esc(rev.overlap_rate) + "% · +7일 적중률 " +
          (rev.hit7_rate == null ? "채점대기" : esc(rev.hit7_rate) + "% (" + esc(rev.hit7_n) + "개)")
        : esc(rev.note || "그린 선 채점 대기");
      return '<div class="ict-box"><b>☀️ 아침 1장 ICT 브리핑</b>' +
        (bl ? '<ul style="margin:6px 0 0 16px">' + bl + "</ul>"
            : '<div style="margin-top:4px">' + esc(ex.briefing_note || "걸린 종목 없음") + "</div>") +
        '<div style="margin-top:10px"><b>🛑 매수 전 1초 브레이크</b></div>' + brakeHtml +
        '<div style="margin-top:10px"><b>📊 종목별 1년 궁합표</b> <span style="color:#776c5e;font-size:12px">(ICT vs 고지로 5·20·40·200)</span></div>' + rows +
        '<div style="margin-top:10px"><b>✏️ 내선 vs ICT 정석 복기</b><div style="margin-top:4px">' + revHtml + "</div></div>" +
        '<div style="margin-top:8px;color:#776c5e;font-size:12px">' + esc(ex.rules || "") +
        " 기준 " + esc(String(ex.generated_at || "").slice(0, 16).replace("T", " ")) + "</div></div>";
    }
    // plan30
    var plan = state.plan;
    if (window.ICT_DRILL_V1 === 0) return "";  // 261221-ICT-QUAL-UI1 즉시 OFF
    if (plan && plan.enabled === false) return "";  // 261221-ICT-UPG1 OFF 즉시 숨김
    var days = (plan && Array.isArray(plan.days)) ? plan.days : [];
    if (!days.length) {
      return '<div class="ict-box"><b>ICT 30일 플랜 교재</b><div>Day 1~10 기초(유동성·FVG·OB) → Day 11~20 구조(MSS·OTE·킬존) → Day 21~30 실전(SMT·복합 타점) 순으로 연동됩니다.</div>' +
        '<div style="margin-top:4px;color:#776c5e;font-size:12px">상세 JSON은 <code>261221-ICT-PLAN30</code> 완료 시 자동 연결됩니다.</div></div>';
    }
    var picked = state.planDay ? days.filter(function (x) { return String(x.day) === String(state.planDay); })[0] : null;
    var pickedHtml = "";
    if (picked && picked.evidence_slot) {
      var ev = picked.evidence_slot;
      var slotKeys = ["원리", "비유", "판별조건", "함정", "영상인용", "수치사례"];
      pickedHtml = '<div class="ict-box hp-card" id="ict-plan-v2" style="margin-top:8px">' +
        '<b>Day ' + esc(picked.day) + ' · ' + esc(picked.title) + '</b>' +
        '<div style="margin-top:4px">' + esc(picked.principle) + '</div>' +
        '<div style="margin-top:4px;color:#776c5e;font-size:12px">' + esc(picked.analogy) + '</div>' +
        slotKeys.map(function (k) {
          var rows = (ev[k] || []).slice(0, 2).map(function (t) { return "<li>" + esc(String(t).slice(0, 180)) + "</li>"; }).join("");
          return rows ? '<div style="margin-top:6px"><b>' + esc(k) + '</b><ul style="margin:2px 0 0 16px">' + rows + "</ul></div>" : "";
        }).join("") +
        '<div style="margin-top:6px;color:#776c5e;font-size:12px">체크리스트: ' + esc((picked.checklist || []).join(" / ")) + '</div>' +
        ((picked.drills || []).length ? '<div style="margin-top:8px"><b>드릴</b><ul style="margin:4px 0 0 16px">' +
          picked.drills.map(function (dr) { return "<li>" + esc(dr.type || "") + " · " + esc(dr.prompt || "") + "</li>"; }).join("") + "</ul></div>" : "") +
        ((picked.quiz || []).length ? '<div style="margin-top:8px"><b>퀴즈</b>' +
          picked.quiz.map(function (q, qi) {
            var key = picked.day + ":" + qi;
            var chosen = state.planQuiz[key];
            var opts = (q.options || []).map(function (op, oi) {
              var mark = chosen == null ? "" : (oi === q.answer ? " ✅" : (oi === chosen ? " ❌" : ""));
              return '<button class="ict-btn" data-ict-plan-quiz="' + esc(key + ":" + oi) + '">' + esc(op) + mark + "</button>";
            }).join(" ");
            var exp = chosen == null ? "" : '<div style="margin-top:4px;color:#4a4035">' + esc(q.explain || "") + "</div>";
            return '<div style="margin-top:6px">' + esc(q.q || "") + '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px">' + opts + "</div>" + exp + "</div>";
          }).join("") + "</div>" : "") +
        '<label style="display:block;margin-top:10px"><input type="checkbox" data-ict-progress="' + esc(picked.day) + '"' +
          (loadProgress()[String(picked.day)] ? " checked" : "") + "> Day " + esc(picked.day) + " 완료</label>" +
        '<div data-textbook-feedback data-scope="ict_chart" data-doc-id="ict-day-' + esc(picked.day) + '" style="margin-top:10px"></div>' +
        '</div>';
    }
    return '<div class="ict-box"><b>ICT 30일 플랜 (' + days.length + '일)</b>' +
      '<div style="margin-top:4px;color:#776c5e;font-size:12px">날짜를 누르면 그날의 6슬롯 근거 카드를 봅니다.</div>' +
      '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px">' +
      days.map(function (d) {
        var done = loadProgress()[String(d.day)] ? "✓ " : "";
        return '<button class="ict-btn" data-ict-day="' + esc(d.day) + '">' + done + esc(d.day) + '. ' + esc(String(d.title || "").slice(0, 14)) + '</button>';
      }).join("") + '</div></div>' + pickedHtml;
  }

  function render() {
    if (window.ICT_LAB_V1 === 0 || typeof document === "undefined") return;
    var root = document.getElementById(ROOT_ID);
    if (!root) return;
    var ovl = state.ovl;
    var cov = (ovl && ovl.coverage_badge) || (ovl ? "NORMAL" : "WAIT_OVL1");
    var conflict = ovl && ovl.conflict_badge;
    var trustOn = (typeof isInvestDataTrust === "function") ? isInvestDataTrust() : true;
    var covLabel = trustOn ? ({ "LOW_COVERAGE": "일부 엔진만 수신", "NORMAL": "전체 수신", "WAIT_OVL1": "불러오는 중" }[cov] || cov) : cov;
    var badges = '<span class="ict-b">' + esc(kstClockText(ovl)) + '</span>' +
      '<span class="ict-b' + (cov === "LOW_COVERAGE" ? " warn" : "") + '">수신 상태: ' + esc(covLabel) + '</span>' +
      (conflict ? '<span class="ict-b conf">' + (trustOn ? "의견 갈림" : "CONFLICT") + '</span>' : '');

    var tBtns = TOGGLES.map(function (t) {
      var on = !!state.toggles[t.key];
      return '<button id="' + t.id + '" class="ict-btn' + (on ? " on" : "") + '" data-ict-toggle="' + t.key + '">' + esc(t.label) + '</button>';
    }).join("");

    var planOff = state.plan && state.plan.enabled === false;
    if (planOff && state.tab === "plan30") state.tab = "score";
    var tabBtns = TABS.filter(function (t) { return !(planOff && t.key === "plan30"); }).map(function (t) {
      var on = state.tab === t.key;
      return '<button id="' + t.id + '" class="ict-btn ict-tab' + (on ? " on" : "") + '" data-ict-tab="' + t.key + '">' + esc(t.label) + '</button>';
    }).join("");

    root.innerHTML =
      '<div class="ict-hd"><div class="ict-title">🧭 ICT Lab · 차트 오버레이 &amp; 30일 학습</div><div class="ict-badges">' + badges + '</div></div>' +
      '<div class="ict-row" aria-label="ICT 오버레이 토글">' + tBtns + '</div>' +
      '<div class="ict-row" aria-label="ICT 학습 탭">' + tabBtns + '</div>' +
      renderBody();
    mountFeedback(root);
  }

  function loadData(force) {
    // 2026-12-21 전앱검수: mount가 반복될 때마다 같은 API를 다시 불러
    // 실패가 6건으로 불었다. 한 번 시도했으면 force일 때만 다시 부른다.
    if (state.busy || (state.attempted && !force) || typeof fetch !== "function") return;
    state.busy = true;
    state.attempted = true;
    Promise.all([
      fetch(API_OVL).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); }).catch(function (e) { state.ovlErr = String(e); return null; }),
      fetch(API_PLAN).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); }).catch(function (e) { state.planErr = String(e); return null; }),
      (window.ICT_EXT_V1 === 0 ? Promise.resolve(null)
        : fetch(API_EXT).then(function (r) { return r.ok ? r.json() : Promise.reject("HTTP " + r.status); })
            // 261221-ICT-EXT1: 라우트가 아직 프로세스에 안 실렸을 때 정적 사본으로 폴백
            .catch(function () { return fetch(STATIC_EXT).then(function (r) { return r.ok ? r.json() : null; }); })
            .catch(function (e) { state.extErr = String(e); return null; }))
    ]).then(function (res) {
      state.ovl = res[0];
      state.plan = res[1];
      state.ext = res[2];
      pushIctMarkers();
      state.busy = false;
      notifyLwcHook();
      render();
    });
  }

  function mount() {
    if (window.ICT_LAB_V1 === 0 || typeof document === "undefined") return;
    injectStyle();
    if (document.getElementById(ROOT_ID)) return;
    var slim = document.documentElement.getAttribute("data-ui-slim") === "1";
    var anchor = slim ? document.getElementById("chartLwc") : (document.getElementById("chartLwc") || document.getElementById("homeOut") || document.getElementById("view"));
    if (!anchor || !anchor.parentNode) return;
    var box = document.createElement("div");
    box.id = ROOT_ID;
    if (anchor.id === "chartLwc") anchor.parentNode.insertBefore(box, anchor.nextSibling);
    else anchor.appendChild(box);
    box.addEventListener("click", function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest("button") : null;
      if (!btn) return;
      var tg = btn.getAttribute("data-ict-toggle");
      var tb = btn.getAttribute("data-ict-tab");
      var qz = btn.getAttribute("data-ict-quiz");
      var pd = btn.getAttribute("data-ict-day");
      var pq = btn.getAttribute("data-ict-plan-quiz");
      if (tg) {
        if (tg === "master") {
          var next = !state.toggles.master;
          TOGGLES.forEach(function (x) { state.toggles[x.key] = next; });
        } else {
          state.toggles[tg] = !state.toggles[tg];
        }
        try { sessionStorage.setItem("invest_ict_toggles_v1", JSON.stringify(state.toggles)); } catch (e) {}
        notifyLwcHook();
        render();
      } else if (tb) {
        state.tab = tb;
        try { sessionStorage.setItem("invest_ict_tab_v1", tb); } catch (e) {}
        render();
      } else if (qz) {
        state.quizAns = qz;
        render();
      } else if (pq) {
        var parts = pq.split(":");
        state.planQuiz[parts[0] + ":" + parts[1]] = Number(parts[2]);
        render();
      } else if (pd) {
        state.planDay = pd;
        render();
      }
    });
    box.addEventListener("change", function (ev) {
      var cb = ev.target && ev.target.getAttribute ? ev.target.getAttribute("data-ict-progress") : null;
      if (!cb) return;
      var prog = loadProgress();
      if (ev.target.checked) prog[String(cb)] = true; else delete prog[String(cb)];
      saveProgress(prog);
      render();
    });
    render();
    syncChartRegistry();
    if (!state.ovl && !state.plan && !state.ext) loadData();
  }

  window.INVEST_ICT_LAB = { mount: mount, render: render, load: function () { loadData(true); }, state: state };
  if (typeof document !== "undefined") {
    window.addEventListener("DOMContentLoaded", mount);
    window.addEventListener("kr:soft-refresh", mount);
    if (typeof MutationObserver !== "undefined") {
      var mo = new MutationObserver(function () { if (!document.getElementById(ROOT_ID)) mount(); });
      window.addEventListener("DOMContentLoaded", function () {
        var v = document.getElementById("view") || document.body;
        if (v) mo.observe(v, { childList: true, subtree: true });
      });
    }
  }
})();
