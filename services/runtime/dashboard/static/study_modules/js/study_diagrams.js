/* 261219-GM10: 도식 30종 우선 표시 + 2027 마스터 로드맵 / 261219-ST1: 공부앱 도식화(study-app/diagrams/) 단원·허브·문제 자동 매칭 & 탭-확대 뷰어 */
"use strict";
(function () {
  var CACHE = null;
  var LOADING = null;
  var OBS = null;

  function ensureCss() { /* 261220-S2131B */
    try {
    if (!document.head || document.getElementById("sd-style")) return;
    var st = document.createElement("style");
    st.id = "sd-style";
    st.textContent = [
      ".sd-box{margin:10px 0 14px;padding:12px;border-radius:14px;background:var(--card,#f8fafc);border:1px solid rgba(15,23,42,.08)}",
      ".sd-hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;font-size:.9rem;font-weight:700;color:var(--ink,#0f172a)}",
      ".sd-hd span.sd-cnt{font-size:.76rem;font-weight:600;color:#475569}",
      ".sd-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:8px}",
      ".sd-card{display:flex;flex-direction:column;gap:6px;padding:6px;border-radius:10px;background:var(--card,#fff);border:1px solid rgba(15,23,42,.1);cursor:pointer;text-align:left}",
      ".sd-card img{width:100%;height:88px;object-fit:contain;background:#fff;border-radius:6px}",
      ".sd-card .sd-t{font-size:.78rem;line-height:1.25;font-weight:600;color:var(--ink,#0f172a);word-break:keep-all}",
      ".sd-qrow{margin:8px 0 4px;display:flex;flex-wrap:wrap;gap:6px}",
      ".sd-qbtn{padding:6px 10px;border-radius:999px;border:1px solid #2563eb;background:#eff6ff;color:#1d4ed8;font-size:.78rem;font-weight:600;cursor:pointer}",
      "#sd-zoom{position:fixed;inset:0;z-index:9999;background:rgba(15,23,42,.82);display:none;align-items:center;justify-content:center;padding:14px}",
      "#sd-zoom.on{display:flex}",
      "#sd-zoom-in{width:100%;max-width:960px;max-height:92vh;background:#fff;border-radius:16px;padding:12px;display:flex;flex-direction:column;gap:8px;box-shadow:0 20px 50px rgba(0,0,0,.35)}",
      "#sd-zoom-bar{display:flex;align-items:center;justify-content:space-between;gap:8px}",
      "#sd-zoom-t{font-size:.96rem;font-weight:700;color:#0f172a}",
      "#sd-zoom-close{border:0;background:#e2e8f0;color:#0f172a;border-radius:10px;padding:6px 12px;font-weight:700;cursor:pointer}",
      "#sd-zoom-view{overflow:auto;-webkit-overflow-scrolling:touch;text-align:center;background:#fff;border-radius:10px}",
      "#sd-zoom-img{max-width:100%;max-height:78vh;width:auto;height:auto;object-fit:contain;cursor:zoom-in}",
      "#sd-zoom-img.big{max-width:none;max-height:none;width:160%;cursor:zoom-out}",
      ".sd-master{margin:14px 0 6px;padding:12px;border-radius:14px;background:var(--card,#f8fafc);border:1px solid rgba(37,99,235,.18);color:var(--ink,#0f172a)}",
      ".sd-master h3{margin:0 0 6px;font-size:.95rem}",
      ".sd-master .sd-meta{font-size:.82rem;line-height:1.55;color:#475569}",
      ".sd-master details{margin-top:8px;font-size:.84rem;line-height:1.65}",
      ".sd-master summary{cursor:pointer;font-weight:700;color:#1d4ed8}",
      "#rdBody{padding-bottom:calc(104px + env(safe-area-inset-bottom,0px))}",
      "#sd-zoom-nav{display:flex;align-items:center;justify-content:space-between;gap:8px}",
      "#sd-zoom-prev,#sd-zoom-next{border:1px solid #cbd5e1;background:#f1f5f9;color:#0f172a;border-radius:10px;padding:6px 14px;font-weight:700;cursor:pointer;min-height:34px}",
      "#sd-zoom-prev:disabled{opacity:.4}",
      "#sd-zoom-cnt{font-size:.85rem;font-weight:700;color:#334155}",
      "#sd-zoom-end{display:none;text-align:center;padding:18px 10px;color:#0f172a}",
      "#sd-zoom-end.on{display:block}",
      "#sd-zoom-end p{margin:0 0 12px;font-size:.95rem;font-weight:700;word-break:keep-all}",
      "#sd-zoom-go{border:0;background:#2563eb;color:#fff;border-radius:10px;padding:9px 18px;font-weight:700;cursor:pointer;min-height:38px}",
      "#sd-zoom-view{touch-action:pan-y}",
      ".sd-card img{object-fit:contain}",
      /* 261220-SDIAG1: 허브 도식 목록은 보조 — 접힌 요약으로 둔다 */
      ".sd-hublist{margin:10px 0 6px;border:1px solid rgba(37,99,235,.18);border-radius:14px;background:var(--card,#f8fafc);padding:4px 12px}",
      ".sd-hublist>summary{cursor:pointer;font-weight:700;font-size:.88rem;color:#1d4ed8;padding:8px 0;list-style:none}",
      ".sd-hublist>summary::-webkit-details-marker{display:none}",
      ".sd-hublist[open]>summary{border-bottom:1px solid rgba(15,23,42,.08);margin-bottom:8px}",
      ".sd-inline{box-shadow:0 1px 0 rgba(15,23,42,.04)}"
    ].join("\n");
    document.head.appendChild(st);
    } catch (e) {}
  }

  function ensureModal() {
    ensureCss();
    var m = document.getElementById("sd-zoom");
    if (m && document.getElementById("sd-zoom-img") && document.getElementById("sd-zoom-t")) return m;
    if (!document.body) return m || null;
    if (!m) m = document.createElement("div");
    m.id = "sd-zoom";
    m.setAttribute("role", "dialog");
    m.setAttribute("aria-label", "도식화 확대 보기");
    m.innerHTML =
      '<div id="sd-zoom-in">' +
        '<div id="sd-zoom-bar"><div id="sd-zoom-t"></div><button type="button" id="sd-zoom-close">닫기</button></div>' +
        '<div id="sd-zoom-view"><img id="sd-zoom-img" alt="">' +
          '<div id="sd-zoom-end"><p id="sd-zoom-end-t">사진을 다 봤어요</p>' +
          '<button type="button" id="sd-zoom-go">다음으로 연결</button></div></div>' +
        '<div id="sd-zoom-nav"><button type="button" id="sd-zoom-prev">이전</button>' +
        '<span id="sd-zoom-cnt"></span>' +
        '<button type="button" id="sd-zoom-next">다음</button></div>' +
      '</div>';
    if (!m.parentNode) document.body.appendChild(m);
    m.addEventListener("click", function (e) { if (e.target === m) closeZoom(); });
    var _zc = document.getElementById("sd-zoom-close"); if (_zc) _zc.addEventListener("click", closeZoom);
    var _zi = document.getElementById("sd-zoom-img"); if (_zi) _zi.addEventListener("click", function () {
      this.classList.toggle("big");
    });
    document.addEventListener("keydown", function (e) {
      if (!m.classList.contains("on")) return;
      if (e.key === "Escape") closeZoom();
      else if (e.key === "ArrowRight") zoomNext();
      else if (e.key === "ArrowLeft") zoomPrev();
    });
    var _zp = document.getElementById("sd-zoom-prev"); if (_zp) _zp.addEventListener("click", zoomPrev);
    var _zn = document.getElementById("sd-zoom-next"); if (_zn) _zn.addEventListener("click", zoomNext);
    var _zg = document.getElementById("sd-zoom-go"); if (_zg) _zg.addEventListener("click", function () {
      var fn = G.onNext; closeZoom(); if (typeof fn === "function") fn();
    });
    /* 261222-SWIPE1: 사진 좌우 밀기. 확대(big) 상태에서는 밀기를 막아 그림 이동과 겹치지 않게 */
    var _zv = document.getElementById("sd-zoom-view");
    if (_zv) {
      var _sx = 0, _sy = 0;
      _zv.addEventListener("touchstart", function (e) {
        if (e.touches.length !== 1) return;
        _sx = e.touches[0].clientX; _sy = e.touches[0].clientY;
      }, { passive: true });
      _zv.addEventListener("touchend", function (e) {
        var img = document.getElementById("sd-zoom-img");
        if (img && img.classList.contains("big")) return;
        var dx = e.changedTouches[0].clientX - _sx;
        var dy = e.changedTouches[0].clientY - _sy;
        if (Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(dy) * 1.8) return;
        if (dx < 0) zoomNext(); else zoomPrev();
      }, { passive: true });
    }
    return m;
  }

  /* 261222-SWIPE1: 사진 순서·위치·마지막 다음 연결 */
  var G = { items: [], idx: 0, onNext: null, nextLabel: "" };
  function showIdx(i) {
    if (!G.items.length) return;
    G.idx = Math.max(0, Math.min(i, G.items.length - 1));
    var it = G.items[G.idx];
    var img = document.getElementById("sd-zoom-img");
    if (img) { img.classList.remove("big"); img.style.display = ""; img.src = it.url; img.alt = it.title || "도식화"; }
    var end = document.getElementById("sd-zoom-end"); if (end) end.classList.remove("on");
    var _zt = document.getElementById("sd-zoom-t");
    if (_zt) _zt.textContent = (it.title || "도식화") + " (그림 누르면 확대, 밀면 다음)";
    var cnt = document.getElementById("sd-zoom-cnt");
    if (cnt) cnt.textContent = (G.idx + 1) + " / " + G.items.length;
    var pv = document.getElementById("sd-zoom-prev"); if (pv) pv.disabled = G.idx <= 0;
    var nx = document.getElementById("sd-zoom-next");
    if (nx) nx.textContent = G.idx >= G.items.length - 1 ? "다음 연결" : "다음";
    var view = document.getElementById("sd-zoom-view"); if (view) { view.scrollTop = 0; view.scrollLeft = 0; }
  }
  function zoomNext() {
    if (G.idx < G.items.length - 1) { showIdx(G.idx + 1); return; }
    var img = document.getElementById("sd-zoom-img"); if (img) img.style.display = "none";
    var end = document.getElementById("sd-zoom-end"); if (end) end.classList.add("on");
    var go = document.getElementById("sd-zoom-go");
    if (go) go.textContent = G.nextLabel || "관련 개념으로 돌아가기";
    var cnt = document.getElementById("sd-zoom-cnt");
    if (cnt) cnt.textContent = G.items.length + " / " + G.items.length + " · 끝";
  }
  function zoomPrev() {
    var end = document.getElementById("sd-zoom-end");
    if (end && end.classList.contains("on")) { showIdx(G.idx); return; }
    if (G.idx > 0) showIdx(G.idx - 1);
  }
  function openZoom(url, title, opts) {
    var m = ensureModal();
    if (!m) return;
    opts = opts || {};
    G.items = (Array.isArray(opts.items) && opts.items.length)
      ? opts.items : [{ url: url, title: title }];
    G.onNext = typeof opts.onNext === "function" ? opts.onNext : null;
    G.nextLabel = opts.nextLabel || "";
    showIdx(typeof opts.idx === "number" ? opts.idx : 0);
    m.classList.add("on");
  }
  function galleryOf(items) {
    return items.map(function (it) {
      return { url: typeof api === "function" ? api(it.url) : it.url, title: it.title };
    });
  }

  function closeZoom() {
    var m = document.getElementById("sd-zoom");
    if (m) m.classList.remove("on");
  }

  function loadDiagrams() {
    if (CACHE) return Promise.resolve(CACHE);
    if (LOADING) return LOADING;
    LOADING = Promise.resolve().then(function () { return fetch(typeof api === "function" ? api("/api/study/diagrams") : "/api/study/diagrams"); })
      .then(function (r) { return r.json(); })
      .then(function (d) { var seen = {}; CACHE = (Array.isArray(d && d.items) ? d.items.filter(function (it) { return it && typeof it === "object"; }) : []).sort(function(a,b){return (a.ext==="jpg"?0:1)-(b.ext==="jpg"?0:1);}).filter(function (it) { var stem = String(it.file || "").replace(/\.(svg|jpg|jpeg|png|webp)$/i, ""); if (seen[stem]) return false; seen[stem] = 1; return true; }); return CACHE; })
      .catch(function () { CACHE = []; return CACHE; });
    return LOADING;
  }

  function escH(s) { /* 261221-S1210A: 참값·배열·덩어리는 제목 글자로 보지 않는다 */
    s = (typeof s === "string") ? s : (typeof s === "number" && isFinite(s) ? String(s) : "");
    return s.replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function matchForText(items, subject, vol, text) {
    var hay = String(text || "");
    var out = [];
    (Array.isArray(items) ? items : []).forEach(function (it) {
      if (!it || typeof it !== "object") return;
      if (subject && it.subject !== subject) return;
      var score = 0;
      var _volN = (typeof vol === "number") ? vol : (typeof vol === "string" && /^-?(?:\d+\.?\d*|\.\d+)$/.test(vol.trim()) ? Number(vol.trim()) : NaN); /* 261221-S1200A: 참값·배열·16진수 문자열은 권번호로 보지 않는다 */
      if (isFinite(_volN) && _volN > 0 && Array.isArray(it.vols) && it.vols.indexOf(Math.floor(_volN)) >= 0) score += 2;
      (Array.isArray(it.keywords) ? it.keywords : []).forEach(function (kw) {
        if (typeof kw === "string" && kw.length >= 2 && hay.indexOf(kw) >= 0) score += 3;
      });
      [it.domain, it.unit_target, it.title].forEach(function (kw) {
        if (typeof kw === "string" && kw && hay.indexOf(kw) >= 0) score += 5;
      });
      if (score > 0) out.push({ it: it, score: score });
    });
    out.sort(function (a, b) { return b.score - a.score; });
    return out.map(function (x) { return x.it; });
  }

  function buildStrip(title, items, opts) {
    items = (Array.isArray(items) ? items : []).filter(function (it) { return it && typeof it === "object"; });
    var box = document.createElement("div");
    box.className = "sd-box";
    box.setAttribute("data-sd", "1");
    var html = '<div class="sd-hd"><span>' + escH(title) + '</span><span class="sd-cnt">' + items.length + '장 · 제미나이 생성 도식 · 눌러서 확대</span></div><div class="sd-grid">';
    items.forEach(function (it, idx) {
      html += '<button type="button" class="sd-card" data-sd-idx="' + idx + '">' +
        '<img src="' + escH(typeof api === "function" ? api(it.url) : it.url) + '" alt="' + escH(it.title) + '" loading="lazy">' +
        '<div class="sd-t">' + escH(it.title) + '</div></button>'; /* 261221-STUDY-UI-CLEAN1: 미확인 주황 라벨 기본 목록에서 제거 */
    });
    html += '</div>';
    box.innerHTML = html;
    /* 261221-STUDY-UI-CLEAN1: 도식 로드 실패 시 깨진 아이콘·alt 넘침 대신 카드 숨김 */
    box.querySelectorAll(".sd-card img").forEach(function (img) {
      img.addEventListener("error", function () { var c = img.closest(".sd-card"); if (c) c.style.display = "none"; });
      if (img.complete && img.naturalWidth === 0 && img.src) { var c2 = img.closest(".sd-card"); if (c2) c2.style.display = "none"; }
    });
    box.querySelectorAll("[data-sd-idx]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var _sdIdxRaw = btn.getAttribute("data-sd-idx");
        var _sdIdx = (typeof _sdIdxRaw === "string" && /^(0|[1-9]\d*)$/.test(_sdIdxRaw)) ? Number(_sdIdxRaw) : -1; /* 261221-1948C 빈값·지수·16진 버튼값은 첫 도식으로 열지 않는다 */
        var it = _sdIdx >= 0 ? items[_sdIdx] : null;
        if (it) openZoom(typeof api === "function" ? api(it.url) : it.url, it.title,
          Object.assign({}, opts || {}, { items: galleryOf(items), idx: _sdIdx }));
      });
    });
    return box;
  }


  function decorateMaster(hb) {
    if (!hb || hb.querySelector("[data-sd-master]")) return;
    var box = document.createElement("div");
    box.className = "sd-master";
    box.setAttribute("data-sd-master", "1");
    box.innerHTML = '<h3>2027 전과목 마스터</h3><div class="sd-meta">로드맵 21주 · NCS 100제 · 기계·법령 보충 100제 · 빠른 함정 60개를 연결했어요.</div>';
    hb.appendChild(box);
    fetch(typeof api === "function" ? api("/static/study_modules/data/study_2027_master_curriculum.json") : "/static/study_modules/data/study_2027_master_curriculum.json")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var weeks = (Array.isArray(d && d.weeks) ? d.weeks : []).filter(function (w) { return w && typeof w === "object"; });
        if (!weeks.length) return;
        var rows = weeks.map(function (w) {
          return '<div>' + escH(w.week) + '주 · ' + escH(w.start) + '~' + escH(w.end) + ' · ' + escH(w.track) + ' · ' + escH(w.focus_unit) + '</div>';
        }).join("");
        box.innerHTML += '<details><summary>21주 로드맵 보기</summary>' + rows + '</details>';
      }).catch(function () {});
  }

  function decorateUnit() {
    var fc = document.getElementById("fcBody");
    if (!fc || !window.S || !S.curUnit) return;
    var _figs = Array.prototype.slice.call(fc.querySelectorAll("figure.diagram img"));
    _figs.forEach(function (img, fi) {
      if (img.dataset.sdBind) return;
      img.dataset.sdBind = "1";
      img.style.cursor = "zoom-in";
      img.addEventListener("click", function () {
        openZoom(img.src, img.alt || "단원 도식", {
          items: _figs.map(function (x) { return { url: x.src, title: x.alt || "단원 도식" }; }),
          idx: fi, nextLabel: "개념 본문으로 돌아가기",
          onNext: function () { var w = fc.querySelector(".fc-wrap"); if (w) w.scrollIntoView(); }
        });
      });
    });
    if (fc.querySelector("[data-sd]")) return;
    var wrap = fc.querySelector(".fc-wrap");
    if (!wrap) return;
    loadDiagrams().then(function (items) {
      if (!fc.querySelector(".fc-wrap") || fc.querySelector("[data-sd]")) return;
      var u = S.curUnit || {};
      var txt = [u.title || ""].concat(u.kw || []).join(" ");
      var matched = matchForText(items, S.subject || "machine", u.vol, txt).slice(0, 6);
      if (!matched.length) matched = items.filter(function (it) { return it.subject === (S.subject || "machine"); }).slice(0, 4);
      if (!matched.length) return;
      wrap.insertBefore(buildStrip("이 단원 도식", matched, {
        nextLabel: "개념 본문으로 돌아가기",
        onNext: function () { wrap.scrollIntoView(); }
      }), wrap.firstChild);
    });
  }

  function decorateHub() {
    var hb = document.getElementById("hubBody");
    if (!hb || !window.S || S.seg !== "study") return;
    if (hb.querySelector("[data-sd]") || !hb.children.length) return;
    var subj = S.subject || "machine";
    if (["machine", "ncs", "law", "corp", "interview"].indexOf(subj) < 0) return;
    loadDiagrams().then(function (items) {
      if (hb.querySelector("[data-sd]") || !hb.children.length) return;
      var matched = items.filter(function (it) { return it.subject === subj; });
      matched.sort(function (a, b) {
        var an = String(a.file || "").indexOf("study_diag_") === 0 ? 0 : 1;
        var bn = String(b.file || "").indexOf("study_diag_") === 0 ? 0 : 1;
        return an - bn || String(a.file).localeCompare(String(b.file));
      });
      if (subj !== "interview") decorateMaster(hb); /* 261221-STUDY-UI-CLEAN1: 면접 탭 21주 로드맵 줄글 제거 */
      if (!matched.length) return;
      var label = subj === "machine" ? "기계 도식화 모음" : (subj === "ncs" ? "NCS 도식화 모음" : (subj === "law" ? "법령 도식화 모음" : (subj === "corp" ? "부교공 도식화 모음" : "면접 도식화 모음")));
      /* 261220-SDIAG1: 허브의 별도 목록은 '보조' — 접어 두고 필요할 때만 편다 */
      var _list = buildStrip(label, matched, {
        nextLabel: "도식 목록으로 돌아가기",
        onNext: function () { hb.scrollIntoView(); }
      });
      _list.setAttribute("data-sd-hub", "1");
      var _det = document.createElement("details");
      _det.className = "sd-hublist";
      _det.setAttribute("data-sd", "1");
      _det.innerHTML = '<summary>' + escH(label) + ' · ' + matched.length + '장 (보조 목록)</summary>';
      _det.appendChild(_list);
      hb.appendChild(_det);
    });
  }

  function decorateRun() {
    var runEl = document.getElementById("run");
    var rb = document.getElementById("runBody");
    if (!runEl || !rb || !runEl.classList.contains("on") || !window.R || !R.q || !R.q.length) return;
    if (rb.querySelector(".sd-qrow")) return;
    var q = R.q[R.i];
    if (!q) return;
    loadDiagrams().then(function (items) {
      if (rb.querySelector(".sd-qrow")) return;
      var subj = q.subject || R.subject || "machine";
      /* 261222-SWIPE1: 그림 보기 문항은 자료를 지우지 않고 도식 밀어 보기로 연결 */
      var isPic = ["q610-3회-39", "q610-4회-16"].indexOf(String(q.id || "")) >= 0
        || String(q.answer_note || q.explain || "").indexOf("그림 문항") >= 0
        || !(q.choices && q.choices.length);
      var matched = matchForText(items, subj === "field" ? "law" : subj, null,
        (q.section || q.unit || "") + " " + (q.q || "")).slice(0, isPic ? 6 : 2);
      if (!matched.length && isPic)
        matched = items.filter(function (it) { return it.subject === "machine"; }).slice(0, 4);
      if (!matched.length) return;
      var row = document.createElement("div");
      row.className = "sd-qrow";
      var hasNextQ = R.i < R.q.length - 1;
      matched.forEach(function (it, mi) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "sd-qbtn";
        b.textContent = (isPic ? "그림 밀어 보기: " : "참고 도식: ") + it.title;
        b.addEventListener("click", function () {
          openZoom(typeof api === "function" ? api(it.url) : it.url, it.title, {
            items: galleryOf(matched), idx: mi,
            nextLabel: hasNextQ ? "다음 문제로 넘어가기" : "문제로 돌아가기",
            onNext: function () {
              if (hasNextQ && typeof confirmQ === "function") confirmQ();
            }
          });
        });
        row.appendChild(b);
      });
      rb.insertBefore(row, rb.firstChild);
    });
  }


  function decorateReader() {
    var rb = document.getElementById("rdBody");
    if (!rb || rb.querySelector("[data-sd-reader]")) return;
    var wrap = rb.querySelector(".rd-wrap");
    if (!wrap) return;
    var txt = rb.textContent || "";
    if (txt.indexOf("불러오는 중") >= 0 || txt.indexOf("여는 중") >= 0 || txt.indexOf("찾는 중") >= 0) return;
    // 목록 화면(단원 버튼만 있는 곳)은 건너뛰고 개념/단원 본문에만 붙인다
    var hasBody = !!wrap.querySelector(".md, .corp-body, .exm-card, details, table");
    if (!hasBody && wrap.querySelectorAll("button.uitem").length) return;
    var titleEl = document.getElementById("rdTitle");
    var title = titleEl ? titleEl.textContent : "";
    var subj = (window.S && S.subject) || "";
    if (title.indexOf("NCS") >= 0) subj = "ncs";
    else if (title.indexOf("면접") >= 0) subj = "interview";
    else if (title.indexOf("부교공") >= 0 || title.indexOf("부산교통공사") >= 0) subj = "corp";
    else if (/법령|철도안전법|도시철도법|지방공기업법/.test(title)) subj = "law";
    else if (title.indexOf("기계") >= 0) subj = "machine";
    if (["machine", "ncs", "law", "corp", "interview"].indexOf(subj) < 0) subj = null;
    var hay = title + " " + txt.slice(0, 3000);
    loadDiagrams().then(function (items) {
      var wrap2 = rb.querySelector(".rd-wrap");
      if (!wrap2 || rb.querySelector("[data-sd-reader]")) return;
      /* 261220-SDIAG1: 본문 흐름 안에 인라인 배치. 같은 도식(stem)은 한 번만, 깨진 그림은 buildStrip 이 카드 숨김 */
      var _seenStem = {};
      var matched = matchForText(items, subj, null, hay).filter(function (it) {
        var st = String(it.file || "").replace(/\.(svg|jpe?g|png|webp)$/i, "");
        if (!st || _seenStem[st]) return false;
        _seenStem[st] = 1;
        return true;
      }).slice(0, 4);
      if (!matched.length && subj) {
        _seenStem = {};
        matched = items.filter(function (it) { return it.subject === subj; }).filter(function (it) {
          var st = String(it.file || "").replace(/\.(svg|jpe?g|png|webp)$/i, "");
          if (!st || _seenStem[st]) return false;
          _seenStem[st] = 1;
          return true;
        }).slice(0, 4);
      }
      if (!matched.length) return;
      var strip = buildStrip("이 개념 도식", matched, {
        nextLabel: "개념 본문으로 돌아가기",
        onNext: function () { wrap2.scrollIntoView(); }
      });
      strip.setAttribute("data-sd-reader", "1");
      strip.classList.add("sd-inline");
      /* 261220-SDIAG1: 제목 다음 첫 본문 덩어리 뒤에 끼워 넣어 글 흐름을 끊지 않는다 */
      var _anchor = null;
      var _kids = wrap2.children;
      for (var _i = 0; _i < _kids.length; _i++) {
        var _b = _kids[_i];
        if (!_b || _b.nodeType !== 1) continue;
        if (/^H[1-6]$/.test(_b.tagName)) { _anchor = _b; continue; }
        if (_b.textContent && _b.textContent.replace(/\s/g, "").length >= 40) { _anchor = _b; break; }
      }
      if (_anchor && _anchor.parentNode === wrap2) wrap2.insertBefore(strip, _anchor.nextSibling);
      else wrap2.insertBefore(strip, wrap2.firstChild);
    });
  }
  /* 261222-SWIPE1: 문제은행 그림 보기 문항 2건 연결 */
  var PIC_Q = {
    "q610-3회-39": "방향밸브 체크밸브 축압기 밸브",
    "q610-4회-16": "훅의법칙 탄성계수 응력 변형률"
  };
  function decorateQbank() {
    var ov = document.getElementById("qbankOverlay");
    if (!ov) return;
    if (OBS && !ov.dataset.sdObs) {
      ov.dataset.sdObs = "1";
      try { OBS.observe(ov, { childList: true, subtree: true }); } catch (e) {}
    }
    ov.querySelectorAll(".qb-item").forEach(function (box) {
      var qid = box.getAttribute("data-qid") || "";
      if (!PIC_Q[qid] || box.querySelector(".sd-picbtn")) return;
      var b = document.createElement("button");
      b.type = "button";
      b.className = "sd-qbtn sd-picbtn";
      b.style.marginTop = "8px";
      b.textContent = "그림 밀어 보기";
      b.addEventListener("click", function () {
        loadDiagrams().then(function (items) {
          var matched = matchForText(items, "machine", null, PIC_Q[qid]).slice(0, 6);
          if (!matched.length)
            matched = items.filter(function (it) { return it.subject === "machine"; }).slice(0, 4);
          if (!matched.length) return;
          openZoom(typeof api === "function" ? api(matched[0].url) : matched[0].url,
            matched[0].title, {
              items: galleryOf(matched), idx: 0,
              nextLabel: "문제로 돌아가기",
              onNext: function () { box.scrollIntoView(); }
            });
        });
      });
      box.appendChild(b);
    });
  }
  function boot() {
    ensureCss();
    var obs = null;
    try { obs = OBS = new MutationObserver(function () {
      decorateUnit();
      decorateHub();
      decorateRun();
      decorateReader();
      decorateQbank();
    }); } catch (e) { obs = null; }
    if (obs) ["fcBody", "hubBody", "runBody", "rdBody", "qbankOverlay"].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) { try { obs.observe(el, { childList: true, subtree: true }); } catch (e) {} }
    });
    /* 261222-SWIPE1: 문제은행 창은 나중에 생기므로 몸통도 지켜본다 */
    if (obs && document.body) {
      try { obs.observe(document.body, { childList: true }); } catch (e) {}
    }
    try { decorateHub(); } catch (e) {}
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
  window.openStudyDiagramZoom = openZoom;
})();

/* 261219-GM1 함정·면접 카드: 기계 허브=함정50, 법령 허브=법령면접30+면접30 */
(function () {
  var cache = {};
  function esc(s) { s = (typeof s === "string") ? s : (typeof s === "number" && isFinite(s) ? String(s) : ""); return s.replace(/[&<>"]/g, function (c) {
    return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]; }); }
  function load(name) {
    if (!cache[name]) cache[name] = Promise.resolve().then(function () { return fetch(api("/static/study_modules/data/" + name)); })
      .then(function (r) { return r.json(); }).then(function (d) { return (Array.isArray(d) ? d : []).filter(function (it) { return it && typeof it === "object"; }); }).catch(function () { return []; });
    return cache[name];
  }
  function box(id, title, items, render) {
    items = (Array.isArray(items) ? items : []).filter(function (it) { return it && typeof it === "object"; });
    var d = document.createElement("details"); d.className = "sd-box study-card"; d.id = id;
    d.innerHTML = '<summary><span class="sc-title">' + esc(title) + '</span>' +
      '<span class="sd-cnt">' + items.length + '개</span>' +
      /* 261220-SCARD1: 1문제씩 카드로 넘겨 풀기 */
      '<button type="button" class="btn sm primary sd-cardplay" style="margin-left:8px;min-height:32px;padding:4px 10px;border-radius:8px;border:1px solid var(--line);cursor:pointer">카드로 풀기</button>' +
      '<span class="sc-chev">▾</span></summary><div class="sc-body">' +
      items.map(render).join("") + "</div>";
    d.querySelectorAll("details").forEach(function (el) { el.style.margin = "6px 0"; });
    var _cp = d.querySelector(".sd-cardplay");
    if (_cp) _cp.onclick = function (e) { e.preventDefault(); e.stopPropagation();
      if (typeof studyCardPlay === "function") studyCardPlay(items, { label: title }); };
    return d;
  }
  function trap(it) {
    return '<details><summary><b>' + esc(it.title) + '</b> <small>' + esc(it.unit) + (it.severity ? ' · 중요도 ' + esc(it.severity) : '') +
      ' · ' + esc(it.source_type || "창작 연습문제") + '</small></summary>' +
      '<p>함정: ' + esc(it.trap_wrong) + '<br>정답: <b>' + esc(it.truth_right) +
      '</b><br>외우기: ' + esc(it.mnemonic) + '</p></details>';
  }
  function lawQ(it) {
    var _ch = Array.isArray(it.choices) ? it.choices : []; var ans = _ch[it.answer_index] || "";
    return '<details><summary><b>' + esc(it.question) + '</b> <small>' + esc(it.unit) +
      ' · 난이도 ' + esc(it.difficulty) + ' · 창작 연습문제</small></summary><p>' +
      _ch.map(esc).join("<br>") + '<br>정답: <b>' + esc(ans) +
      '</b></p></details>';
  }
  function interview(it) {
    var a = (it.answer_3step && typeof it.answer_3step === "object") ? it.answer_3step : {};
    return '<details><summary><b>' + esc(it.question) + '</b> <small>' +
      esc(it.category) + ' · 난이도 ' + esc(it.difficulty) + ' · 창작 연습문제</small></summary><p>' +
      esc(a.conclusion || "") + '<br>' + esc(a.evidence || a.reason || "") +
      '<br>꼬리질문: ' + esc(it.follow_up_1 || "") + '</p></details>';
  }
  function decorate() {
    var hb = document.getElementById("hubBody");
    if (!hb || !window.S || S.seg !== "study" || !hb.children.length) return;
    if (S.subject === "machine" && !document.getElementById("gm1-traps"))
      load("study_machine_traps_50.json").then(function (items) {
        if (items.length && !document.getElementById("gm1-traps"))
          hb.appendChild(box("gm1-traps", "기계 함정카드 50선", items, trap));
      });
    if (S.subject === "law" && !document.getElementById("gm1-law")) {
      load("busan_metro_law_interview_30q.json").then(function (items) {
        if (items.length && !document.getElementById("gm1-law"))
          hb.appendChild(box("gm1-law", "법령·면접 30제", items, lawQ));
      });
      load("busan_metro_interview_30q.json").then(function (items) {
        if (items.length && !document.getElementById("gm1-interview"))
          hb.appendChild(box("gm1-interview", "면접 질문 30제", items, interview));
      });
    }
  }
  var hb0 = document.getElementById("hubBody");
  if (hb0) { try { new MutationObserver(decorate).observe(hb0, { childList: true }); } catch (e) {} }
  try { decorate(); } catch (e) {}
})();

/* 261219-GM6 OX·면접·7과목·치트·배지: 기계 허브=OX100+7과목140+치트7, 법령 허브=면접40, 공통 배지 없음(261219-1070) */
(function () {
  var cache = {};
  function esc(s) { s = (typeof s === "string") ? s : (typeof s === "number" && isFinite(s) ? String(s) : ""); return s.replace(/[&<>"]/g, function (c) {
    return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]; }); }
  function load(name) {
    if (!cache[name]) cache[name] = Promise.resolve().then(function () { return fetch(api("/static/study_modules/data/" + name)); })
      .then(function (r) { return r.json(); }).then(function (d) { return (Array.isArray(d) ? d : []).filter(function (it) { return it && typeof it === "object"; }); }).catch(function () { return []; });
    return cache[name];
  }
  function box(id, title, items, render) {
    items = (Array.isArray(items) ? items : []).filter(function (it) { return it && typeof it === "object"; });
    var d = document.createElement("details"); d.className = "sd-box study-card"; d.id = id;
    d.innerHTML = '<summary><span class="sc-title">' + esc(title) + '</span>' +
      '<span class="sd-cnt">' + items.length + '개</span>' +
      /* 261220-SCARD1: 1문제씩 카드로 넘겨 풀기 */
      '<button type="button" class="btn sm primary sd-cardplay" style="margin-left:8px;min-height:32px;padding:4px 10px;border-radius:8px;border:1px solid var(--line);cursor:pointer">카드로 풀기</button>' +
      '<span class="sc-chev">▾</span></summary><div class="sc-body">' +
      items.map(render).join("") + "</div>";
    d.querySelectorAll("details").forEach(function (el) { el.style.margin = "6px 0"; });
    var _cp = d.querySelector(".sd-cardplay");
    if (_cp) _cp.onclick = function (e) { e.preventDefault(); e.stopPropagation();
      if (typeof studyCardPlay === "function") studyCardPlay(items, { label: title }); };
    return d;
  }
  function ox(it) {
    return '<details><summary><b>' + esc(it.statement) + '</b> <small>' + esc(it.subject) +
      ' · ' + esc(it.source_type || "창작 연습문제") + '</small></summary><p>정답: <b>' +
      esc(it.answer) + '</b><br>' + esc(it.explanation) + '<br>함정: ' + esc(it.trap_note) + '</p></details>';
  }
  function q140(it) {
    var _ch = Array.isArray(it.choices) ? it.choices : []; var ans = _ch[it.answer_index] || "";
    return '<details><summary><b>' + esc(it.question) + '</b> <small>' + esc(it.unit) +
      ' · 난이도 ' + esc(it.difficulty) + ' · ' + esc(it.source_type || "창작 연습문제") +
      '</small></summary><p>' + _ch.map(esc).join("<br>") +
      '<br>정답: <b>' + esc(ans) + '</b><br>' + esc(it.explanation) + '</p></details>';
  }
  function iv40(it) {
    var a = (it.answer_3step && typeof it.answer_3step === "object") ? it.answer_3step : {};
    return '<details><summary><b>' + esc(it.question) + '</b> <small>' + esc(it.category) + ' · ' + esc(it.source_type || "창작 연습문제") +
      '</small></summary><p>' + esc(a.conclusion || "") + '<br>' + esc(a.evidence || "") +
      '<br>' + esc(a.application || "") + '<br>꼬리질문: ' + esc(it.follow_up || "") + '</p></details>';
  }
  function imgs(id, title, names) {
    var d = document.createElement("details"); d.className = "sd-box study-card"; d.id = id;
    d.innerHTML = '<summary><span class="sc-title">' + esc(title) + '</span><span class="sc-chev">▾</span></summary><div class="sc-body">' + names.map(function (n) {
      return '<img loading="lazy" style="max-width:100%;height:auto;display:block;margin:6px 0" src="' + api("/static/study_modules/data/" + n) + '" alt="' + esc(title) + '">';
    }).join("") + "</div>";
    return d;
  }
  function decorate() {
    var hb = document.getElementById("hubBody");
    if (!hb || !window.S || S.seg !== "study" || !hb.children.length) return;
    if (S.subject === "machine") {
      if (!document.getElementById("gm6-ox"))
        load("study_ox_100.json").then(function (items) {
          if (items.length && !document.getElementById("gm6-ox"))
            hb.appendChild(box("gm6-ox", "O/X 100제", items, ox)); });
      if (!document.getElementById("gm6-140"))
        load("study_7subjects_140q.json").then(function (items) {
          if (items.length && !document.getElementById("gm6-140"))
            hb.appendChild(box("gm6-140", "7과목 140제", items, q140)); });
      if (!document.getElementById("gm6-cheat"))
        hb.appendChild(imgs("gm6-cheat", "치트시트 7종",
          [1,2,3,4,5,6,7].map(function (i) { return "study_cheat_" + i + ".svg"; })));
    }
    if (S.subject === "law" && !document.getElementById("gm6-iv40"))
      load("study_interview_40.json").then(function (items) {
        if (items.length && !document.getElementById("gm6-iv40"))
          hb.appendChild(box("gm6-iv40", "면접 40제", items, iv40)); });
  }
  var hb0 = document.getElementById("hubBody");
  if (hb0) { try { new MutationObserver(decorate).observe(hb0, { childList: true }); } catch (e) {} }
  try { decorate(); } catch (e) {}
})();


/* 261219-GM9: 오디오 대본 30선 (공부앱) — 허브에 열어 보는 카드 */
(function () {
  var URL = api("/static/study_modules/data/study_audio_scripts_30.json");
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]; }); }
  function card(it) {
    var diag = it.linked_diagram
      ? '<div style="margin:6px 0"><a href="' + api("/api/study/diagrams/" + encodeURIComponent(it.linked_diagram)) + '" target="_blank" rel="noopener">연결 도식 보기</a></div>'
      : "";
    var kw = (Array.isArray(it.key_keywords) ? it.key_keywords : []).map(function (k) { return "<span class=\"sd-kw\">" + esc(k) + "</span>"; }).join(" ");
    return '<details class="sd-audio-it"><summary><b>' + esc(it.title) + '</b> <small>' + esc(it.subject) +
      ' · ' + esc(it.duration_min) + '분 · ' + esc(it.id) + '</small></summary>' +
      '<p class="sd-audio-script">' + esc(it.spoken_script) + '</p>' +
      '<div class="sd-audio-kw">' + kw + '</div>' +
      '<p><b>한 줄 확인</b>: ' + esc(it.quick_recall_q) + '<br><b>답</b>: ' + esc(it.quick_recall_a) + '</p>' +
      diag + '</details>';
  }
  function decorate() {
    var hb = document.getElementById("hubBody");
    if (!hb || !window.S || S.seg !== "study" || !hb.children.length) return;
    if (document.getElementById("gm9-audio")) return;
    Promise.resolve().then(function () { return fetch(URL); }).then(function (r) { return r.json(); }).then(function (items) {
      if (!Array.isArray(items) || !items.length || document.getElementById("gm9-audio")) return;
      var d = document.createElement("details");
      d.className = "sd-box study-card";
      d.id = "gm9-audio";
      d.innerHTML = '<summary><span class="sc-title">오디오 대본 30선</span>' +
        '<span class="sd-cnt">' + items.length + '개</span><span class="sc-chev">▾</span></summary>' +
        '<div class="sc-body">' + items.filter(function (it) { return it && typeof it === "object"; }).map(card).join("") + '</div>';
      hb.appendChild(d);
    }).catch(function () {});
  }
  var hb0 = document.getElementById("hubBody");
  if (hb0) { try { new MutationObserver(decorate).observe(hb0, { childList: true }); } catch (e) {} }
  try { decorate(); } catch (e) {}
})();
/* 261220-1847D */
