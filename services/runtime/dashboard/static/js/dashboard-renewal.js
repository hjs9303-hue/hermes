/* 대시보드 새 디자인 (2026-12-13)
   접기 토글 통일 · 오늘 흐름 기본 접힘 · 홈은 중요한 것만 · 이름 한글 표기.
   기능과 자료는 건드리지 않고 모양과 접힘만 바꾼다. */
(function () {
  "use strict";
  var KEY = "dashboardRenewalFoldV1";
  var state = {};
  try { state = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { state = {}; }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }
  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }

  /* 처음부터 접어 둘 긴 묶음 (사용자가 펼치면 그 선택을 기억한다) */
  var DEFAULT_FOLDED = /오늘 흐름|자산 개요|자산 설명|저장된 차트|관련 뉴스|관련 교재|복기|전략 도구|시장 온도|관심 종목|기업 공부|차트 · 리포트|운영 상세|시스템 상태|작업 통계/;
  /* 홈에서 펼친 채 둘 중요한 것 */
  var HOME_KEEP_OPEN = /바로가기|아침 한 장|오늘 핵심|오늘 배운|막힌 일|확인할 일/;

  function cardName(card, i) {
    var head = card.querySelector(":scope > .card-header, :scope > h2, :scope > h3");
    var name = head ? clean(head.textContent).replace(/접기|펼치기/g, "").slice(0, 40) : "";
    var panel = card.closest("[id^='tab-']");
    return (panel ? panel.id : "main") + ":" + (name || ("카드" + i));
  }

  function applyFold(card, head, folded) {
    Array.prototype.forEach.call(card.children, function (child) {
      if (child === head) return;
      if (child.classList && child.classList.contains("rn-flowline")) return;
      child.style.display = folded ? "none" : "";
    });
    card.classList.toggle("rn-folded", folded);
    card.classList.toggle("folded", folded);
    var btn = head.querySelector(".fold-btn, .rn-fold");
    if (btn) {
      btn.textContent = folded ? "펼치기" : "접기";
      btn.setAttribute("aria-expanded", String(!folded));
    }
  }

  /* 모든 카드에 접기 토글 통일 */
  function setupCards() {
    document.querySelectorAll(".card").forEach(function (card, i) {
      if (card.dataset.rnReady) return;
      var head = card.querySelector(":scope > .card-header");
      if (!head) return;
      card.dataset.rnReady = "1";
      var key = cardName(card, i);
      var btn = head.querySelector(".fold-btn");
      if (!btn) {
        btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fold-btn rn-fold";
        head.appendChild(btn);
      }
      var name = clean(head.textContent);
      var inHome = !!card.closest("#tab-home");
      var folded;
      if (Object.prototype.hasOwnProperty.call(state, key)) folded = !!state[key];
      else if (inHome && !HOME_KEEP_OPEN.test(name)) folded = true;
      else folded = DEFAULT_FOLDED.test(name);
      applyFold(card, head, folded);
      btn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        var now = !card.classList.contains("rn-folded");
        state[key] = now; save();
        applyFold(card, head, now);
      }, true);
    });
  }

  /* 오늘 흐름: 기본 접힘 + 점이 흐르는 미니 도식 한 줄 */
  function setupFlow() {
    document.querySelectorAll(".structure-flow").forEach(function (box) {
      if (box.dataset.rnFlow) return;
      box.dataset.rnFlow = "1";
      var key = "flow:오늘흐름";
      var folded = Object.prototype.hasOwnProperty.call(state, key) ? !!state[key] : true;
      var line = document.createElement("div");
      line.className = "rn-flowline";
      line.setAttribute("aria-hidden", "true");
      ["수집", "정제", "판정", "저장", "화면", "복기"].forEach(function (n, idx, arr) {
        var node = document.createElement("span");
        node.className = "rn-node"; node.textContent = n;
        line.appendChild(node);
        if (idx < arr.length - 1) {
          var link = document.createElement("span");
          link.className = "rn-link";
          link.style.animationDelay = (idx * 0.3) + "s";
          line.appendChild(link);
        }
      });
      box.appendChild(line);
      function paint() {
        box.classList.toggle("rn-folded", folded);
        var btn = box.querySelector(".sf-fold, .fold-btn, button");
        if (btn) btn.textContent = folded ? "펼치기" : "접기";
        line.style.display = folded ? "" : "none";
      }
      paint();
      var btn = box.querySelector(".sf-fold, .fold-btn, button");
      if (btn) btn.addEventListener("click", function () {
        setTimeout(function () {
          folded = box.classList.contains("folded") || btn.textContent.indexOf("펼치기") >= 0;
          state[key] = folded; save(); paint();
        }, 30);
      });
    });
  }

  /* 투자 종목 칩: 한 줄 가로 넘기기 + 중복 목록은 더 보기 뒤로 */
  function setupChips() {
    var panel = document.getElementById("tab-charts");
    if (!panel) return;
    var fav = document.getElementById("chart-favorites-container");
    if (!fav) return;
    var card = fav.closest(".card") || fav;
    if (card.dataset.rnChips) return;
    card.dataset.rnChips = "1";
    /* 칩이 여럿 든 줄을 찾아 가로 넘김 줄로 바꾼다 */
    var rows = [];
    card.querySelectorAll("div").forEach(function (div) {
      var btns = div.querySelectorAll(":scope > button, :scope > a");
      if (btns.length >= 3 && clean(div.textContent).length < 220) rows.push(div);
    });
    rows.forEach(function (row, idx) {
      row.classList.add("rn-chiprow");
      /* 두 번째 이후 종목 목록은 중복이라 더 보기 뒤에 숨긴다 */
      if (idx >= 2 && !row.dataset.rnMore) {
        row.dataset.rnMore = "1";
        row.classList.add("rn-hidden");
        var more = document.createElement("button");
        more.type = "button";
        more.className = "rn-more-btn";
        more.setAttribute("aria-expanded", "false");
        more.innerHTML = "종목 더 보기<span class='rn-arrow'>▾</span>";
        more.addEventListener("click", function () {
          var show = row.classList.contains("rn-hidden");
          row.classList.toggle("rn-hidden", !show);
          more.setAttribute("aria-expanded", String(show));
          more.firstChild.textContent = show ? "종목 접기" : "종목 더 보기";
        });
        row.parentNode.insertBefore(more, row);
      }
    });
    /* 기간 버튼 줄 */
    panel.querySelectorAll("div").forEach(function (div) {
      var btns = div.querySelectorAll(":scope > button");
      var texts = Array.prototype.map.call(btns, function (b) { return clean(b.textContent); });
      if (btns.length === 5 && texts.join(",").indexOf("일봉") >= 0 && texts.join(",").indexOf("월봉") >= 0) {
        div.classList.add("rn-periods");
      }
    });
  }

  /* 이름 한글 표기 */
  var NAME_MAP = [
    [/^AI$/, "물어보기"],
    [/BTC-USD/g, "비트코인"],
    [/ETH-USD/g, "이더리움"],
    [/TQQQ \(나스닥 3배\)/g, "나스닥 3배"],
    [/기업 공부/g, "자산 공부"]
  ];
  function koreanNames() {
    document.querySelectorAll("#hermes-chat-open,.hermes-chat-fab,#ai-fab,.ai-fab,.chat-fab,#chat-fab,.floating-ai,#hermes-chat-panel,.hermes-chat-panel").forEach(function (el) { el.style.display = "none"; });
    var panel = document.getElementById("tab-charts");
    if (!panel || panel.dataset.rnNames) return;
    panel.dataset.rnNames = "1";
    var walker = document.createTreeWalker(panel, NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function (n) {
      /* 티커 표시 배지(#chart-target-badge)는 화면 글자이자 조회 키다.
         한글 이름으로 바꾸면 조회 주소가 '비트코인'이 되어 API가 실패한다. 건드리지 않는다. */
      var host = n.parentElement;
      if (host && host.closest && host.closest('#chart-target-badge,[data-ticker]')) return;
      var t = n.textContent;
      NAME_MAP.forEach(function (pair) { t = t.replace(pair[0], pair[1]); });
      if (t !== n.textContent) n.textContent = t;
    });
  }

  /* 카드 등장 애니메이션 (처음 보이는 것만) */
  function rise() {
    document.querySelectorAll("#tab-home .card, #tab-charts .card").forEach(function (card, i) {
      if (card.dataset.rnRise) return;
      card.dataset.rnRise = "1";
      card.classList.add("rn-rise");
      card.style.animationDelay = Math.min(i, 8) * 40 + "ms";
    });
  }

  function run() { setupCards(); setupFlow(); setupChips(); koreanNames(); rise(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();
  var timer = null;
  new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; run(); }, 250);
  }).observe(document.body, { childList: true, subtree: true });
})();
