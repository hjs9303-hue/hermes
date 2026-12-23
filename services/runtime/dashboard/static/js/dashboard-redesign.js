/* muse2 투자·성장·뉴스·설정 탭 그림 도식화 (2026-12-13) */
(function () {
  "use strict";
  var DIAGRAMS = {
    "tab-charts": {
      kicker: "투자 흐름", title: "시장 보기부터 복기까지",
      desc: "그림을 누르면 그 자리로 바로 이동해요. 차트와 타점을 보고, 전략을 고르고, 기록으로 복기하는 흐름이에요.",
      loop: "복기한 내용이 다음 판단으로 돌아와요",
      nodes: [
        ["chart", "시장 보기", "차트와 타점", "차트"],
        ["target", "판단하기", "사진진단과 전략", "사진진단"],
        ["calc", "계획 세우기", "무한매수와 비중", "무한매수"],
        ["note", "기록·복기", "결과를 남기기", "기록"]
      ]
    },
    "tab-investment": {
      kicker: "투자 연구 흐름", title: "공부하고, 계산하고, 기록해요",
      desc: "교재로 배우고, 계산기로 확인하고, 기록을 남겨 다음 투자에 쓰는 흐름이에요.",
      loop: "기록이 쌓이면 공부가 복리가 돼요",
      nodes: [
        ["book", "공부하기", "유튜브 교재", "교재"],
        ["search", "연구하기", "투자연구소", "투자연구소"],
        ["calc", "계산하기", "다시 계산", "다시 계산"],
        ["note", "기록하기", "지금 기록", "지금 기록"]
      ]
    },
    "tab-fitness": {
      kicker: "성장 흐름", title: "목표부터 보상까지 한 바퀴",
      desc: "목표를 정하고, 오늘 할 일을 실행하고, 건강 변화를 보고, 보상으로 이어가는 흐름이에요.",
      loop: "보상이 다음 목표를 부르게 해요",
      nodes: [
        ["target", "목표 정하기", "목표 관리", "목표 관리"],
        ["check", "오늘 실행", "할 일 추가", "추가"],
        ["pulse", "몸 확인", "건강과 변화", "성장"],
        ["award", "보상 받기", "계좌와 성취", "계좌 현황"]
      ]
    },
    "tab-briefing": {
      kicker: "뉴스 흐름", title: "모으고, 줄이고, 아침에 봐요",
      desc: "뉴스를 모으고, 핵심만 줄이고, 모닝 브리핑으로 보고, 교재로 남기는 흐름이에요.",
      loop: "남긴 교재가 투자 판단으로 이어져요",
      nodes: [
        ["news", "뉴스 모으기", "실시간 피드", "실시간 뉴스"],
        ["filter", "핵심 줄이기", "채널별 요약", "채널별 요약"],
        ["sun", "아침에 보기", "모닝 브리핑", "모닝 브리핑"],
        ["book", "교재로 남기기", "아침 투자 교재", "아침 투자 교재"]
      ]
    },
    "tab-settings": {
      kicker: "설정 지도", title: "네 갈래로 나눠 찾으세요",
      desc: "알림, 개인화, 보안, 시스템 네 갈래예요. 그림을 누르면 그 설정 자리로 이동해요.",
      loop: "바꾼 설정은 저장하고 확인해요",
      nodes: [
        ["bell", "알림·백업", "알림과 보관", "알림"],
        ["sliders", "개인화", "내 취향대로", "개인화"],
        ["lock", "보안", "열쇠와 금고", "보안"],
        ["gear", "시스템", "서버와 자동화", "시스템"]
      ]
    }
  };


  var ICONS = {
    chart: '<path d="M4 19V5"/><path d="M4 19h16"/><path d="M7 15l4-5 3 3 5-7"/>',
    target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="1" fill="currentColor"/>',
    calc: '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9 7h6"/><path d="M9 12h.01M12 12h.01M15 12h.01M9 16h.01M12 16h.01M15 16h.01"/>',
    note: '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    book: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M15.5 15.5L20 20"/>',
    check: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.5 2.5L16 9.5"/>',
    pulse: '<path d="M3 12h5l2-6 4 12 2-6h5"/>',
    award: '<circle cx="12" cy="9" r="5"/><path d="M9 13.5L7.5 21l4.5-2.5L16.5 21 15 13.5"/>',
    news: '<rect x="4" y="5" width="14" height="15" rx="2"/><path d="M18 9h1a1 1 0 0 1 1 1v8a2 2 0 0 1-2 2"/><path d="M7 9h8M7 13h8M7 17h5"/>',
    filter: '<path d="M4 5h16l-6 7v6l-4 2v-8z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.5 5.5l1.5 1.5M17 17l1.5 1.5M18.5 5.5L17 7M7 17l-1.5 1.5"/>',
    bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 3h-15z"/><path d="M10 21a2.2 2.2 0 0 0 4 0"/>',
    sliders: '<path d="M5 7h9M18 7h1M5 12h3M12 12h7M5 17h11M20 17h-1"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="17" r="2"/>',
    lock: '<rect x="6" y="11" width="12" height="9" rx="2"/><path d="M9 11V8a3 3 0 0 1 6 0v3"/><path d="M12 15v2"/>',
    gear: '<circle cx="12" cy="12" r="3.2"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>'
  };
  function iconSvg(name) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICONS[name] || ICONS.note) + '</svg>';
  }

  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }

  function jumpTo(panel, keyword) {
    var candidates = panel.querySelectorAll("h1,h2,h3,h4,button,a,.card-header");
    for (var i = 0; i < candidates.length; i++) {
      var el = candidates[i];
      if (el.closest(".diagram-hero")) continue;
      if (clean(el.textContent).indexOf(keyword) >= 0) {
        var card = el.closest(".card,.settings-card,section") || el;
        card.scrollIntoView({ behavior: "smooth", block: "start" });
        card.classList.add("rd-flash");
        setTimeout(function () { card.classList.remove("rd-flash"); }, 1600);
        return;
      }
    }
  }

  function build(panelId, cfg) {
    var panel = document.getElementById(panelId);
    if (!panel || panel.querySelector(":scope > .diagram-hero")) return;
    var hero = document.createElement("section");
    hero.className = "diagram-hero";
    hero.setAttribute("aria-label", cfg.title);
    var kicker = document.createElement("div"); kicker.className = "dh-kicker"; kicker.textContent = cfg.kicker;
    var h2 = document.createElement("h2"); h2.textContent = cfg.title;
    var p = document.createElement("p"); p.textContent = cfg.desc;
    var flow = document.createElement("div"); flow.className = "diagram-flow";
    cfg.nodes.forEach(function (node) {
      var btn = document.createElement("button");
      btn.type = "button"; btn.className = "diagram-node";
      btn.innerHTML = '<span class="dn-icon" aria-hidden="true"></span>' +
        '<span class="dn-title"></span><span class="dn-sub"></span>';
      btn.querySelector(".dn-icon").innerHTML = iconSvg(node[0]);
      btn.querySelector(".dn-title").textContent = node[1];
      btn.querySelector(".dn-sub").textContent = node[2];
      btn.addEventListener("click", function () { jumpTo(panel, node[3]); });
      flow.appendChild(btn);
    });
    var loop = document.createElement("div"); loop.className = "diagram-loop"; loop.textContent = cfg.loop;
    hero.appendChild(kicker); hero.appendChild(h2); hero.appendChild(p);
    hero.appendChild(flow); hero.appendChild(loop);
    panel.insertBefore(hero, panel.firstChild);
  }

  function setup() {
    Object.keys(DIAGRAMS).forEach(function (id) { build(id, DIAGRAMS[id]); });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setup);
  } else { setup(); }
})();

/* muse2 조용한 오류 정직 표시 (2026-12-13)
   - 아직 연결되지 않은 조회가 빈 목록으로 오면, 빈 자료인 척하지 않고 실패로 바꿔
     각 화면의 오류 문구가 뜨게 한다. (서버도 같은 뜻으로 503을 돌려준다)
   - 종목 언급·교차 검증 카드는 조회가 실패하면 불러오는 중 문구에 머물지 않게 하고,
     자료가 오래됐으면 기준 시각을 함께 적는다. */
(function () {
  "use strict";
  if (window.__honestEmpty) return;
  window.__honestEmpty = true;
  var REJECT_PATHS = {
    "/api/investment/chabun": 1,
    "/api/investment/gten": 1,
    "/api/investment/channels": 1,
    "/api/investment/thermometer": 1,
    "/api/investment/infinite-buy": 1,
    "/api/knowledge/search": 1
  };
  var MSG = "아직 연결되지 않은 조회예요. 자료가 없는 것이 아니라 조회 길이 준비되지 않았어요.";
  var nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    var raw = typeof input === "string" ? input : (input && input.url) || "";
    var path = "";
    try { path = new URL(raw, location.href).pathname; } catch (e) { path = ""; }
    var p = nativeFetch(input, init);
    if (path === "/api/stock/news") {
      // 종목 뉴스는 비어 있으면 수집 뉴스에서 골라 보여주는 대체 길이 있다.
      // 연결 안 됨을 빈 목록으로 바꿔 그 대체 길을 막지 않는다.
      return p.then(function (r) {
        if (r.ok) return r;
        return new Response(JSON.stringify({ items: [], not_connected: true }),
          { status: 200, headers: { "Content-Type": "application/json" } });
      });
    }
    if (!REJECT_PATHS[path]) return p;
    return p.then(function (r) {
      return r.clone().json().then(function (d) {
        var stub = d && (d.not_connected === true ||
          (Object.keys(d).length === 1 && Array.isArray(d.items) && d.items.length === 0) ||
          (Object.keys(d).length === 1 && Array.isArray(d.results) && d.results.length === 0));
        if (stub) throw new Error((d && d.error) || MSG);
        return r;
      }, function () { return r; });
    });
  };
  function parseAt(s) {
    if (!s) return null;
    var t = Date.parse(String(s).replace(" KST", "+09:00").replace(" ", "T"));
    return isNaN(t) ? null : t;
  }
  function watchCard(url, bodyId, countId, loadingText) {
    var done = false;
    nativeFetch(url, { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      var tries = 0;
      var timer = setInterval(function () {
        tries += 1;
        var body = document.getElementById(bodyId);
        var cnt = document.getElementById(countId);
        if (!body || done || tries > 20) { clearInterval(timer); return; }
        if (!d || !d.ok) {
          if (body.textContent.indexOf(loadingText) >= 0) {
            body.textContent = "자료를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.";
            done = true; clearInterval(timer);
          }
          return;
        }
        var at = parseAt(d.generated_at);
        if (at && cnt && !cnt.dataset.honestStale) {
          if (cnt.textContent) {
            cnt.dataset.honestStale = "1";
            cnt.textContent += " · 기준 " + String(d.generated_at).slice(5, 16) +
              (Date.now() - at > 36 * 3600 * 1000 ? " (오래된 자료)" : "");
            done = true; clearInterval(timer);
          }
        } else if (at) { done = true; clearInterval(timer); }
      }, 500);
    }).catch(function () {
      var body = document.getElementById(bodyId);
      if (body && body.textContent.indexOf(loadingText) >= 0) {
        body.textContent = "자료를 불러오지 못했어요. 잠시 뒤 다시 열어 주세요.";
      }
    });
  }
  function start() {
    watchCard("/data/holding_matches.json", "hm-body", "hm-count", "불러오는 중");
    watchCard("/data/cross_verify.json", "cv-body", "cv-count", "확인하는 중");
    setTimeout(function () {
      var badge = document.getElementById("thermo-badge");
      if (badge && badge.textContent.indexOf("측정 중") >= 0) {
        badge.textContent = "조회 연결 안 됨";
        badge.style.background = "#b45309";
        var guide = document.getElementById("thermo-guide");
        if (guide && !guide.textContent.trim()) guide.textContent = MSG;
      }
    }, 6000);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
