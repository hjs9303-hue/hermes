/* ===== 23-search-theme.js — 문서·앱 통합 검색(Ctrl+K) + 테마 자동/밝게/어둡게 (261217-IB16) ===== */
(function () {
  "use strict";

  const SEARCH_MODAL_ID = "invSearchModal";
  const STYLE_ID = "invSearchThemeStyle";
  const MODE_LABELS = { auto: "자동 (기기 설정)", light: "밝게", dark: "어둡게" };

  let _state = {
    open: false,
    q: "",
    activeIdx: 0,
    lastFocus: null
  };

  function getDesignApi() {
    if (window.AppShared && window.AppShared.design) return window.AppShared.design;
    if (window.DesignTheme) return window.DesignTheme;
    return null;
  }

  // 261221-0635A: 모드·테마 값의 공백·대문자를 정규화해 밝게/어둡게 표시가 어긋나지 않게 한다.
  function _normMode(v) {
    const s = String(v == null ? "" : v).trim().toLowerCase();
    return (s === "light" || s === "dark") ? s : "auto";
  }

  function _normThemeName(v) {
    const s = String(v == null ? "" : v).trim().toLowerCase();
    return s === "toss" ? "toss" : "default";
  }

  function getThemeMode() {
    const api = getDesignApi();
    if (api && typeof api.mode === "function") return _normMode(api.mode());
    try {
      return _normMode(localStorage.getItem("dt_mode"));
    } catch (e) {
      return "auto";
    }
  }

  function getResolvedThemeMode() {
    const m = getThemeMode();
    if (m === "light" || m === "dark") return m;
    try {
      return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
    } catch (e) {
      return "dark";
    }
  }

  function getThemeName() {
    const api = getDesignApi();
    if (api && typeof api.get === "function") return _normThemeName(api.get());
    try {
      return _normThemeName(localStorage.getItem("dt_theme"));
    } catch (e) {
      return "default";
    }
  }

  function applyDefaultMetaColor() {
    const name = getThemeName();
    if (name === "toss") return;
    const resolved = getResolvedThemeMode();
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", resolved === "dark" ? "#0b1220" : "#f4f6f9");
  }

  function setThemeMode(mode) {
    const next = _normMode(mode);
    const api = getDesignApi();
    if (api && typeof api.setMode === "function") {
      api.setMode(next);
    } else {
      try { localStorage.setItem("dt_mode", next); } catch (e) {}
      const resolved = next === "auto" ? getResolvedThemeMode() : next;
      document.documentElement.setAttribute("data-dt", getThemeName());
      document.documentElement.setAttribute("data-dt-mode", resolved);
    }
    applyDefaultMetaColor();
    syncThemeButtons();
    if (typeof toast === "function") toast("테마를 '" + (MODE_LABELS[next] || next) + "'(으)로 바꿨어요");
    return next;
  }

  function syncThemeButtons() {
    const mode = getThemeMode();
    const resolved = getResolvedThemeMode();
    const name = getThemeName();
    document.querySelectorAll("[data-inv-theme-mode]").forEach((btn) => {
      const m = btn.getAttribute("data-inv-theme-mode");
      const on = m === mode;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.classList.toggle("ghost", !on);
    });
    const statusEl = document.getElementById("invThemeStatusText");
    if (statusEl) {
      const themeLabel = name === "toss" ? "토스 스타일" : "기본 스타일";
      const modeLabel = MODE_LABELS[mode] || "자동";
      const resLabel = mode === "auto" ? ` (현재 ${resolved === "dark" ? "어둡게" : "밝게"})` : "";
      statusEl.textContent = `현재: ${themeLabel} · ${modeLabel}${resLabel}`;
    }
  }

  function buildSearchItems() {
    const items = [];

    const navTargets = [
      { id: "nav-home", group: "화면", title: "홈 대시보드", desc: "시장 온도, 주요 지수, 오늘 요약 보기", keys: "홈 대시보드 시장온도 요약", run: () => { if (typeof go === "function") go("home"); } },
      { id: "nav-chart", group: "화면", title: "차트 보기", desc: "TQQQ·SOXL·QLD·개별 종목 가격 차트", keys: "차트 그래프 주가 tqqq soxl qld", run: () => { if (typeof go === "function") go("chart"); } },
      { id: "nav-news", group: "화면", title: "뉴스 · 시장 브리핑", desc: "시장 뉴스와 주요 지표 확인", keys: "뉴스 브리핑 시장", run: () => { if (typeof go === "function") go("news"); } },
      { id: "nav-calc", group: "전략", title: "오늘의 주문 (무한매수 계산기)", desc: "V2.2·V3.0·V4.0 분할 매수·매도 주문표 계산", keys: "오늘의 주문 무한매수 계산기 v2.2 v3.0 v4.0 별지점 큰수", run: () => jumpStrategy("calc") },
      { id: "nav-vr", group: "전략", title: "VR 5.0 (밸류 리밸런싱)", desc: "목표 평가금(V)·밴드·Pool·G값 계산", keys: "vr 5.0 밸류 리밸런싱 pool 밴드 g값", run: () => jumpStrategy("vr") },
      { id: "nav-pct", group: "전략", title: "퍼센트 표 (전 회차표)", desc: "회차별 별%와 목표 매도가 한눈에 보기", keys: "퍼센트 표 전회차표 회차별", run: () => jumpStrategy("pct") },
      { id: "nav-sim", group: "전략", title: "리버스 시뮬레이터", desc: "40회 소진 후 쿼터매수·MOC 매도 흐름 확인", keys: "리버스 시뮬레이터 쿼터매수 moc", run: () => jumpStrategy("sim") },
      { id: "nav-bt", group: "전략", title: "통합 백테스트", desc: "라오어 V4 · VR 5.0 · 차분 스윙 · 코봉 플립 비교", keys: "백테스트 성과 비교 cagr mdd", run: () => jumpStrategy("bt") },
      { id: "nav-guide", group: "문서", title: "무한매수 · VR 가이드", desc: "버전 선택, 자금 설계, 주문 방식 쉬운 안내", keys: "가이드 문서 설명서", run: () => jumpStrategy("guide") },
      { id: "nav-columns", group: "문서", title: "레버리지 기초 칼럼", desc: "변동성 끌림, 조화평균, 20분할 vs 40분할", keys: "칼럼 레버리지 변동성 끌림 조화평균", run: () => jumpStrategy("columns") },
      { id: "nav-record", group: "화면", title: "매매 기록 · 사이클 일지", desc: "체결 일지, 사이클 관리, 백업·복원", keys: "기록 일지 매매 사이클 백업", run: () => { if (typeof go === "function") go("record"); } },
      { id: "nav-set", group: "화면", title: "앱 설정", desc: "운용 방식, 화면 테마(자동/밝게/어둡게), 데이터 백업", keys: "설정 테마 백업 내보내기 가져오기", run: () => { if (typeof go === "function") go("set"); } }
    ];
    navTargets.forEach((x) => items.push(x));

    if (typeof GUIDE_DOCS !== "undefined" && Array.isArray(GUIDE_DOCS)) {
      GUIDE_DOCS.forEach((doc) => { /* 261221-1322A 깨진 문서 항목이 검색을 멈춤 방지, 판단 생성 아님 */
        if (!doc || typeof doc !== "object" || Array.isArray(doc)) return;
        const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : ""));
        const secText = (Array.isArray(doc.sections) ? doc.sections : []).map((s) =>
          (s && typeof s === "object") ? [_txt(s.heading), _txt(s.body), ...(Array.isArray(s.list) ? s.list.map(_txt) : [])].join(" ") : ""
        ).join(" ");
        items.push({
          id: "guide-" + doc.id,
          group: "가이드",
          title: _txt(doc.title),
          desc: _txt(doc.summary) || _txt(doc.cat),
          keys: [_txt(doc.cat), _txt(doc.title), _txt(doc.summary), ...(Array.isArray(doc.tags) ? doc.tags.map(_txt) : []), secText].join(" "),
          run: () => {
            if (typeof _guideState === "object" && _guideState) {
              _guideState.q = "";
              _guideState.cat = "전체";
              _guideState.docId = doc.id;
            }
            jumpStrategy("guide", "guideDocCard");
          }
        });
      });
    }

    if (typeof COL_DOCS !== "undefined" && Array.isArray(COL_DOCS)) {
      COL_DOCS.forEach((doc) => { /* 261221-1322A */
        if (!doc || typeof doc !== "object" || Array.isArray(doc)) return;
        const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : ""));
        const secText = (Array.isArray(doc.sections) ? doc.sections : []).map((s) =>
          (s && typeof s === "object") ? [_txt(s.heading), _txt(s.body), ...(Array.isArray(s.list) ? s.list.map(_txt) : [])].join(" ") : ""
        ).join(" ");
        items.push({
          id: "col-" + doc.id,
          group: "칼럼",
          title: _txt(doc.title),
          desc: _txt(doc.summary) || _txt(doc.cat),
          keys: [_txt(doc.cat), _txt(doc.title), _txt(doc.summary), ...(Array.isArray(doc.terms) ? doc.terms.map(_txt) : []), secText].join(" "),
          run: () => {
            if (typeof _colState === "object" && _colState) {
              _colState.q = "";
              _colState.cat = "전체";
              _colState.docId = doc.id;
            }
            jumpStrategy("columns", "colDocCard");
          }
        });
      });
    }

    if (typeof COL_GLOSSARY === "object" && COL_GLOSSARY) {
      Object.keys(COL_GLOSSARY).forEach((term) => {
        const _m = COL_GLOSSARY[term]; const meaning = (typeof _m === "string" ? _m : (typeof _m === "number" && isFinite(_m) ? String(_m) : "")); /* 261221-1322A 참값·배열 뜻이 true 글자로 둔갑 방지 */
        items.push({
          id: "term-" + term,
          group: "용어",
          title: term,
          desc: meaning,
          keys: term + " " + meaning,
          run: () => {
            if (typeof _colState === "object" && _colState) {
              _colState.q = term;
              _colState.cat = "전체";
              if (typeof _colFiltered === "function") {
                const list = _colFiltered();
                if (list.length > 0) _colState.docId = list[0].id;
              }
            }
            jumpStrategy("columns", "colDocCard");
          }
        });
      });
    }

    items.push(
      { id: "theme-auto", group: "테마", title: "화면 밝기: 자동 (기기 설정)", desc: "기기 낮/밤 설정에 맞춰 자동으로 전환해요", keys: "테마 자동 기기 설정 다크 라이트 auto", run: () => setThemeMode("auto") },
      { id: "theme-light", group: "테마", title: "화면 밝기: 밝게 (라이트)", desc: "항상 밝은 바탕 화면으로 유지해요", keys: "테마 밝게 라이트 화이트 light", run: () => setThemeMode("light") },
      { id: "theme-dark", group: "테마", title: "화면 밝기: 어둡게 (다크)", desc: "항상 어두운 바탕 화면으로 유지해요", keys: "테마 어둡게 다크 블랙 dark", run: () => setThemeMode("dark") },
      {
        id: "theme-sheet",
        group: "테마",
        title: "전 앱 디자인 테마 열기 (기본 / 토스)",
        desc: "모든 대시보드 앱과 함께 쓰는 디자인·밝기 시트 열기",
        keys: "디자인 테마 토스 기본 시트 전앱",
        run: () => {
          const api = getDesignApi();
          if (api && typeof api.openSheet === "function") api.openSheet();
          else if (typeof go === "function") go("set");
        }
      }
    );

    return items;
  }

  function jumpStrategy(stab, scrollTargetId) { /* 261221-2046A 모르는 전략 하위탭값은 현재 화면 유지, 투자판단 아님 */
    const _stab = (typeof stab === "string") ? stab.trim().toLowerCase() : "";
    if (!["calc","vr","pct","sim","bt","guide","columns"].includes(_stab)) return;
    if (typeof INV === "object" && INV && typeof INV.set === "function") {
      INV.set("tab", "strategy");
      INV.set("stab", _stab);
    }
    if (typeof render === "function") render();
    if (scrollTargetId) {
      setTimeout(() => {
        const node = document.getElementById(scrollTargetId);
        if (node && typeof node.scrollIntoView === "function") {
          node.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }, 30);
    }
  }

  function filterSearchItems(query) {
    const all = buildSearchItems();
    const q = (typeof query === "string" ? query : (typeof query === "number" && isFinite(query) ? String(query) : "")).trim().toLowerCase();
    if (!q) {
      const defaults = all.filter((x) => x.group === "화면" || x.group === "전략" || x.group === "테마");
      return defaults.slice(0, 12);
    }
    const tokens = q.split(/\s+/).filter(Boolean);
    const scored = [];
    for (const item of all) {
      const _txt = (v) => (typeof v === "string" ? v : (typeof v === "number" && isFinite(v) ? String(v) : "")); /* 261221-1322A */
      const titleL = _txt(item && item.title).toLowerCase();
      const descL = _txt(item && item.desc).toLowerCase();
      const keysL = _txt(item && item.keys).toLowerCase();
      const hay = titleL + " " + descL + " " + keysL + " " + _txt(item && item.group).toLowerCase();
      let ok = true;
      for (const tk of tokens) {
        if (!hay.includes(tk)) { ok = false; break; }
      }
      if (!ok) continue;
      let score = 0;
      if (titleL.startsWith(q)) score += 100;
      else if (titleL.includes(q)) score += 60;
      else if (descL.includes(q)) score += 30;
      else score += 10;
      scored.push({ item, score });
    }
    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, 20).map((s) => s.item);
  }

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = `
      .inv-search-trigger{display:inline-flex;align-items:center;gap:5px;border:1px solid var(--line,#243149);background:var(--ghost-bg,#1d2b45);color:var(--tx,#e6edf7);border-radius:999px;padding:4px 10px;font-size:11.5px;font-weight:700;cursor:pointer;font-family:inherit;white-space:nowrap}
      .inv-search-trigger kbd{font-family:inherit;font-size:10px;padding:1px 5px;border-radius:5px;border:1px solid var(--line,#243149);color:var(--dim,#93a4bf);background:var(--inp-bg,#0e1728)}
      @media (max-width:480px){.inv-search-trigger kbd{display:none}}
      .inv-k-back{position:fixed;inset:0;z-index:9995;background:rgba(4,8,16,.65);display:flex;align-items:flex-start;justify-content:center;padding:56px 12px 20px;backdrop-filter:blur(2px)}
      .inv-k-box{width:100%;max-width:560px;background:var(--card,#151f33);color:var(--tx,#e6edf7);border:1px solid var(--line,#243149);border-radius:16px;box-shadow:0 20px 52px rgba(0,0,0,.45);overflow:hidden;display:flex;flex-direction:column;max-height:78vh}
      .inv-k-head{display:flex;align-items:center;gap:8px;padding:10px 12px;border-bottom:1px solid var(--line,#243149)}
      .inv-k-head input{flex:1;border:0;background:transparent;color:var(--tx,#e6edf7);font-size:15px;padding:4px 2px;outline:none}
      .inv-k-list{overflow-y:auto;padding:6px;display:flex;flex-direction:column;gap:3px}
      .inv-k-item{width:100%;text-align:left;border:1px solid transparent;background:transparent;color:var(--tx,#e6edf7);border-radius:11px;padding:9px 11px;cursor:pointer;display:flex;align-items:flex-start;gap:10px;font-family:inherit}
      .inv-k-item:hover,.inv-k-item.on{background:var(--ghost-bg,#1d2b45);border-color:var(--acc,#38bdf8)}
      .inv-k-badge{flex:0 0 auto;font-size:10.5px;font-weight:700;padding:2px 7px;border-radius:6px;background:var(--inp-bg,#0e1728);color:var(--acc,#38bdf8);border:1px solid var(--line,#243149);margin-top:2px}
      .inv-k-main{min-width:0;flex:1}
      .inv-k-title{font-size:13.5px;font-weight:700;line-height:1.35}
      .inv-k-desc{font-size:11.5px;color:var(--dim,#93a4bf);margin-top:2px;line-height:1.4;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
      .inv-k-foot{display:flex;justify-content:space-between;align-items:center;padding:8px 12px;border-top:1px solid var(--line,#243149);font-size:11px;color:var(--dim,#93a4bf)}
      .inv-theme-seg{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-top:8px}
      .inv-theme-seg button{min-height:38px}
      .inv-theme-seg button[aria-pressed="true"]{outline:2px solid var(--acc,#38bdf8)}
    `;
    document.head.appendChild(st);
  }

  function escLocal(s) {
    return typeof esc === "function"
      ? esc(s)
      : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function closeSearch() {
    const m = document.getElementById(SEARCH_MODAL_ID);
    if (m) m.remove();
    _state.open = false;
    if (_state.lastFocus && typeof _state.lastFocus.focus === "function") {
      try { _state.lastFocus.focus({ preventScroll: true }); } catch (e) {}
    }
    _state.lastFocus = null;
  }

  function runItem(item) {
    if (!item || typeof item.run !== "function") return;
    closeSearch();
    item.run();
  }

  function renderResults() {
    const listEl = document.getElementById("invSearchResults");
    const countEl = document.getElementById("invSearchCount");
    if (!listEl) return;
    const results = filterSearchItems(_state.q);
    if (_state.activeIdx >= results.length) _state.activeIdx = 0;
    if (_state.activeIdx < 0) _state.activeIdx = Math.max(0, results.length - 1);

    if (countEl) countEl.textContent = results.length ? `${results.length}건` : "결과 없음";
    if (!results.length) {
      listEl.innerHTML = `<div class="empty">찾는 내용이 없어요. 다른 단어(예: 별지점, VR, 테마, 기록)를 입력해 보세요.</div>`;
      return;
    }

    listEl.innerHTML = results.map((item, idx) => `
      <button type="button" class="inv-k-item ${idx === _state.activeIdx ? "on" : ""}" data-k-idx="${idx}">
        <span class="inv-k-badge">${escLocal(item.group)}</span>
        <span class="inv-k-main">
          <div class="inv-k-title">${escLocal(item.title)}</div>
          ${item.desc ? `<div class="inv-k-desc">${escLocal(item.desc)}</div>` : ""}
        </span>
      </button>
    `).join("");

    listEl.querySelectorAll("[data-k-idx]").forEach((btn) => {
      btn.onclick = () => {
        const _kRaw = btn.getAttribute("data-k-idx"); const idx = (typeof _kRaw === "string" && /^\d+$/.test(_kRaw.trim())) ? Number(_kRaw.trim()) : NaN; /* 261221-1740A 검색 위치값 빈값·16진이 엉뚱한 항목 열기 방지, 주문·투자판단 아님 */
        if (results[idx]) runItem(results[idx]);
      };
    });
  }

  function openSearch(initialQuery) {
    injectStyles();
    if (document.getElementById(SEARCH_MODAL_ID)) {
      const inp = document.getElementById("invSearchInput");
      if (inp) inp.focus();
      return;
    }
    _state.lastFocus = document.activeElement;
    _state.open = true;
    _state.activeIdx = 0;
    if (typeof initialQuery === "string") _state.q = initialQuery;

    const wrap = document.createElement("div");
    wrap.id = SEARCH_MODAL_ID;
    wrap.className = "inv-k-back";
    wrap.setAttribute("role", "dialog");
    wrap.setAttribute("aria-modal", "true");
    wrap.setAttribute("aria-label", "문서 및 앱 통합 검색");
    wrap.innerHTML = `
      <div class="inv-k-box">
        <div class="inv-k-head">
          <span aria-hidden="true">🔍</span>
          <input id="invSearchInput" type="search" value="${escLocal(_state.q)}" placeholder="문서, 용어, 화면, 테마 검색 (예: 별지점, 변동성 끌림, 밝게)" autocomplete="off">
          <button type="button" class="btn sm ghost" data-k-close="1">닫기</button>
        </div>
        <div class="inv-k-list" id="invSearchResults"></div>
        <div class="inv-k-foot">
          <span>↑↓ 이동 · Enter 열기 · Esc 닫기</span>
          <span id="invSearchCount"></span>
        </div>
      </div>
    `;

    wrap.addEventListener("click", (e) => {
      if (e.target === wrap || e.target.closest("[data-k-close]")) closeSearch();
    });

    document.body.appendChild(wrap);
    const inp = document.getElementById("invSearchInput");
    if (inp) {
      inp.focus();
      inp.oninput = (e) => {
        _state.q = e.target.value;
        _state.activeIdx = 0;
        renderResults();
      };
      inp.onkeydown = (e) => {
        const results = filterSearchItems(_state.q);
        if (e.key === "ArrowDown") {
          e.preventDefault();
          if (results.length) {
            _state.activeIdx = (_state.activeIdx + 1) % results.length;
            renderResults();
          }
        } else if (e.key === "ArrowUp") {
          e.preventDefault();
          if (results.length) {
            _state.activeIdx = (_state.activeIdx - 1 + results.length) % results.length;
            renderResults();
          }
        } else if (e.key === "Enter") {
          e.preventDefault();
          if (results[_state.activeIdx]) runItem(results[_state.activeIdx]);
        }
      };
    }
    renderResults();
  }

  function renderThemeCardHtml() {
    const mode = getThemeMode();
    const resolved = getResolvedThemeMode();
    const name = getThemeName();
    const themeLabel = name === "toss" ? "토스 스타일" : "기본 스타일";
    const modeLabel = MODE_LABELS[mode] || "자동";
    const resLabel = mode === "auto" ? ` (현재 ${resolved === "dark" ? "어둡게" : "밝게"})` : "";
    return `
      <div class="card">
        <h2>화면 테마 · 밝기 <span class="hint">전 앱 공통 저장</span></h2>
        <div class="note" id="invThemeStatusText" style="margin-top:0">현재: ${escLocal(themeLabel)} · ${escLocal(modeLabel)}${escLocal(resLabel)}</div>
        <div class="inv-theme-seg">
          <button type="button" class="btn sm ${mode === "auto" ? "" : "ghost"}" data-act="setThemeMode:auto" data-inv-theme-mode="auto" aria-pressed="${mode === "auto" ? "true" : "false"}">자동</button>
          <button type="button" class="btn sm ${mode === "light" ? "" : "ghost"}" data-act="setThemeMode:light" data-inv-theme-mode="light" aria-pressed="${mode === "light" ? "true" : "false"}">밝게</button>
          <button type="button" class="btn sm ${mode === "dark" ? "" : "ghost"}" data-act="setThemeMode:dark" data-inv-theme-mode="dark" aria-pressed="${mode === "dark" ? "true" : "false"}">어둡게</button>
        </div>
        <div class="row" style="margin-top:8px">
          <button type="button" class="btn sm ghost" data-act="openDesignSheet">디자인 테마(기본·토스) 고르기</button>
          <button type="button" class="btn sm ghost" data-act="openQuickSearch">🔍 통합 검색 (Ctrl+K)</button>
        </div>
        <div class="note">설정한 밝기와 디자인은 이 기기의 다른 대시보드 앱과도 함께 유지돼요.</div>
      </div>
    `;
  }

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && String(e.key || "").toLowerCase() === "k") {
      e.preventDefault();
      if (_state.open) closeSearch();
      else openSearch("");
    } else if (e.key === "Escape" && _state.open) {
      e.preventDefault();
      closeSearch();
    }
  });

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("#invSearchBtn");
    if (btn) {
      e.preventDefault();
      openSearch("");
    }
  });

  window.addEventListener("dt:change", () => {
    applyDefaultMetaColor();
    syncThemeButtons();
  });

  window.addEventListener("storage", (e) => {
    if (!e.key || e.key === "dt_theme" || e.key === "dt_mode") {
      applyDefaultMetaColor();
      syncThemeButtons();
    }
  });

  if (typeof ACT === "object" && ACT) {
    ACT.setThemeMode = (b) => {
      const _a=(b && b.dataset && typeof b.dataset.act==="string") ? b.dataset.act : ""; const m=_a.startsWith("setThemeMode:")?_a.slice(13).trim().toLowerCase():""; /* 261221-1807D 정해진 테마 버튼만 인정 */
      if (!["auto","light","dark"].includes(m)) return;
      setThemeMode(m);
    };
    ACT.openDesignSheet = () => {
      const api = getDesignApi();
      if (api && typeof api.openSheet === "function") api.openSheet();
      else if (typeof toast === "function") toast("공통 디자인 시트를 불러오지 못했어요");
    };
    ACT.openQuickSearch = () => openSearch("");
  }

  window.openInvestSearch = openSearch;
  window.closeInvestSearch = closeSearch;
  window.filterInvestSearch = filterSearchItems;
  window.setInvestThemeMode = setThemeMode;
  window.getInvestThemeMode = getThemeMode;
  window.renderInvestThemeCard = renderThemeCardHtml;

  function _initSearchTheme() {
    injectStyles();
    applyDefaultMetaColor();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", _initSearchTheme);
  } else {
    _initSearchTheme();
  }
})();
