/* muse2 투자 탭 다시 짜기 (2026-12-13)
   핵심 판단 한 카드로 합치고, 중복을 숨기고, 문구를 바로잡는다. 기능은 건드리지 않는다. */
(function () {
  "use strict";
  var panel = document.getElementById("tab-charts");
  if (!panel) return;
  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }
  function cardOf(id) { var el = document.getElementById(id); return el ? el.closest(".card") : null; }
  function headerOf(card) { return card ? card.querySelector(":scope > .card-header") : null; }

  /* 순서와 묶음 이름 붙이기 */
  function tag() {
    var map = [
      ["technical-judgment-box", "inv-core"],
      ["home-investment-action-card", "inv-market"],
      ["home-watchlist-cards", "inv-watch"],
      ["chart-favorites-container", "inv-search"],
      ["company-profile-box", "inv-asset"],
      ["daily-candlestick-chart", "inv-candle"],
      ["chart-images-grid", "inv-saved"],
      ["strategy-briefing-box", "inv-dup"],
      ["stock-news-box", "inv-news"],
      ["stock-textbook-box", "inv-book"],
      ["judgment-history-box", "inv-review"],
      ["home-judgment-review-card", "inv-review2"]
    ];
    map.forEach(function (pair) {
      var card = pair[0] === "home-investment-action-card" || pair[0] === "home-judgment-review-card"
        ? document.getElementById(pair[0]) : cardOf(pair[0]);
      if (card) card.classList.add(pair[1]);
    });
    /* 전략 도구 카드: 무한매수 글자가 든 카드 */
    panel.querySelectorAll(":scope > .card").forEach(function (card) {
      if (/무한매수 & VR|전략 도구/.test(clean(card.textContent).slice(0, 120))) {
        card.classList.add("inv-tools");
      }
    });
    /* 핵심 판단 제목 바꾸고 복사 버튼 옮기기 */
    var core = panel.querySelector(".inv-core");
    var head = headerOf(core);
    if (head && !head.dataset.invReady) {
      head.dataset.invReady = "1";
      var first = head.childNodes[0];
      if (first && first.nodeType === 3) first.textContent = "핵심 판단 ";
      var dup = panel.querySelector(".inv-dup");
      var copyBtn = dup ? Array.prototype.find.call(dup.querySelectorAll("button"), function (b) {
        return clean(b.textContent) === "복사";
      }) : null;
      if (copyBtn) { copyBtn.classList.add("inv-copy"); head.appendChild(copyBtn); }
    }
  }

  /* 긴 묶음은 처음 한 번만 접어 둔다. 그다음은 사용자 선택을 따른다. */
  function foldLong() {
    var KEY = "investFoldSeedV1";
    try { if (localStorage.getItem(KEY)) return; } catch (e) { return; }
    var done = 0;
    [".inv-asset", ".inv-saved", ".inv-news", ".inv-book", ".inv-review", ".inv-tools"].forEach(function (sel) {
      var card = panel.querySelector(sel);
      var btn = card ? card.querySelector(".card-header .fold-btn") : null;
      if (btn && clean(btn.textContent) === "접기") { btn.click(); done++; }
    });
    if (done >= 4) { try { localStorage.setItem(KEY, "1"); } catch (e) {} }
  }

  var EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F]/gu;
  function stripEmoji(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function (n) {
      if (EMOJI.test(n.textContent)) n.textContent = n.textContent.replace(EMOJI, "").replace(/\s{2,}/g, " ");
      EMOJI.lastIndex = 0;
    });
  }

  function fixTexts() {
    /* 단기 저항 0원 -> 없음 */
    var core = document.getElementById("technical-judgment-box");
    if (core) {
      var walker = document.createTreeWalker(core, NodeFilter.SHOW_TEXT);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (n) {
        if (/^\s*\$?0\s*$/.test(n.textContent)) {
          var prev = n.parentElement && n.parentElement.previousElementSibling;
          var around = clean((prev ? prev.textContent : "") + " " + (n.parentElement ? n.parentElement.parentElement.textContent.slice(0, 60) : ""));
          if (/저항/.test(around)) n.textContent = "없음";
        }
      });
      /* 판단 배지 */
      var head = headerOf(panel.querySelector(".inv-core"));
      if (head && !head.querySelector(".inv-verdict")) {
        var m = clean(core.textContent).match(/매수 차단|관망|매수 가능|진입 가능/);
        if (m) {
          var badge = document.createElement("span");
          badge.className = "inv-verdict" + (/가능/.test(m[0]) ? " ok" : "");
          badge.textContent = m[0];
          head.insertBefore(badge, head.querySelector(".fold-btn"));
        }
      }
    }
    /* 자산 설명: 이모티콘 제거, 가상자산이면 회사 문구 교체 */
    var asset = document.getElementById("company-profile-box");
    if (asset) {
      stripEmoji(asset);
      var card = panel.querySelector(".inv-asset");
      var head2 = headerOf(card);
      if (head2 && /가상자산/.test(clean(asset.textContent))) {
        var first = head2.childNodes[0];
        if (first && first.nodeType === 3 && /기업|회사/.test(first.textContent)) {
          first.textContent = "이 자산은 무엇일까요? ";
        }
      }
      var walker2 = document.createTreeWalker(asset, NodeFilter.SHOW_TEXT);
      var nodes2 = [];
      while (walker2.nextNode()) nodes2.push(walker2.currentNode);
      var assetCard = /가상자산/.test(clean(asset.textContent));
      nodes2.forEach(function (n) {
        if (!assetCard) return;
        n.textContent = n.textContent
          .replace(/이 회사를 공부할 때/g, "이 자산을 공부할 때")
          .replace(/기업 공부 자료/g, "자산 공부 자료")
          .replace(/사업 설명 자료를 확인할 수 없습니다/g, "자산 설명 자료가 아직 없습니다");
      });
    }
    /* 저장 차트 경고 중복과 이모티콘 */
    var saved = panel.querySelector(".inv-saved");
    if (saved) {
      stripEmoji(saved);
      var walker3 = document.createTreeWalker(saved, NodeFilter.SHOW_TEXT);
      var nodes3 = [];
      while (walker3.nextNode()) nodes3.push(walker3.currentNode);
      nodes3.forEach(function (n) {
        n.textContent = n.textContent.replace(/(\d+일 전)\s*\(\1\)/g, "$1");
      });
    }
    /* 관련 뉴스 채널명 영문 괄호와 이모티콘 */
    var news = document.getElementById("stock-news-box");
    if (news) {
      stripEmoji(news);
      var walker4 = document.createTreeWalker(news, NodeFilter.SHOW_TEXT);
      var nodes4 = [];
      while (walker4.nextNode()) nodes4.push(walker4.currentNode);
      nodes4.forEach(function (n) {
        n.textContent = n.textContent.replace(/\s*\([A-Za-z][A-Za-z0-9_ ]*\)/g, "");
      });
    }
    /* 복기 판단 미기록 묶기 */
    var review = document.getElementById("judgment-history-box");
    if (review && !review.querySelector(".inv-norecord")) {
      var rows = Array.prototype.filter.call(review.querySelectorAll("div,tr,li"), function (el) {
        return /판단 미기록/.test(clean(el.textContent)) &&
          clean(el.textContent).length < 60 && !el.querySelector("div,tr,li");
      });
      if (rows.length >= 3) {
        rows.forEach(function (r) { r.classList.add("inv-hidden-row"); });
        var btn = document.createElement("button");
        btn.type = "button"; btn.className = "inv-norecord";
        btn.textContent = "판단 미기록 " + rows.length + "건 · 눌러서 보기";
        btn.addEventListener("click", function () {
          var show = rows[0].classList.contains("inv-hidden-row");
          rows.forEach(function (r) { r.classList.toggle("inv-hidden-row", !show); });
          btn.textContent = "판단 미기록 " + rows.length + "건 · " + (show ? "접기" : "눌러서 보기");
        });
        rows[0].parentNode.insertBefore(btn, rows[0]);
      }
    }
  }

  var timer = null;
  function run() { tag(); fixTexts(); foldLong(); }
  function schedule() {
    if (timer) return;
    timer = setTimeout(function () { timer = null; run(); }, 200);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", run);
  } else { run(); }
  new MutationObserver(schedule).observe(panel, { childList: true, subtree: true });
})();
