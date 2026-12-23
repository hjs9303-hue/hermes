/* 카드 접기·펼치기 (2026-12-13)
   제목줄이 없는 카드, 투자·공부·적립 화면 카드, 구역 제목에 접기 버튼을 붙인다.
   접은 상태는 이 기기에 기억해 다시 열어도 그대로 유지한다.
   이미 접기 버튼이 있는 곳(협업 화면·제목줄 카드 등)은 건드리지 않는다. */
(function () {
  "use strict";
  var KEY = "cardFoldV1";
  var state = {};
  try { state = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { state = {}; }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }
  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }
  /* 제목에서 숫자·날짜를 빼야 내용이 바뀌어도 같은 카드로 기억한다 */
  function titleKey(s) {
    return clean(s).replace(/[0-9][0-9,.\-/%:]*\s*(건|개|원|일|명|%|년|월)?/g, "")
      .replace(/[^\w가-힣]+/g, "").slice(0, 40);
  }
  var hasCollabHome = !!document.querySelector('script[src*="collab-home.js"]');

  /* 제목줄이나 바로 아래에 이미 접기 단추가 있을 때만 있는 것으로 본다
     (본문 속 다른 카드의 접기 단추 때문에 건너뛰지 않게) */
  function existingFold(el, head) {
    if (el.classList.contains("fold-card")) return true;
    var btns = el.querySelectorAll("button, summary");
    for (var i = 0; i < btns.length; i++) {
      if (!/^(접기|펼치기)/.test(clean(btns[i].textContent))) continue;
      if (btns[i].parentElement === el || (head && head.contains(btns[i]))) return true;
    }
    return false;
  }
  function findHead(el) {
    var kids = el.children;
    for (var i = 0; i < kids.length; i++) {
      if (/^(H1|H2|H3|H4)$/.test(kids[i].tagName) ||
          kids[i].classList.contains("card-title") ||
          kids[i].classList.contains("sec-t") ||
          kids[i].classList.contains("card-header")) return kids[i];
    }
    var first = kids[0];
    if (!first || first.tagName === "P" || first.tagName === "TABLE" ||
        first.tagName === "FORM" || first.tagName === "UL" || first.tagName === "DETAILS") return null;
    if (first.querySelector("canvas, table, iframe")) return null;
    var disp = "";
    try { disp = getComputedStyle(first).display; } catch (e) {}
    var text = clean(first.textContent);
    if (!text) return null;
    /* 제목줄 안에 입력칸이 같이 있어도 제목줄로 본다 (접어도 입력칸은 남는다) */
    if (disp === "flex" || disp === "grid") return first;
    if (first.querySelector("input, select, textarea")) return null;
    if (text.length <= 45) return first;
    return null;
  }
  function headTitle(head) {
    var h = head.querySelector("h1, h2, h3, h4, .card-title, .t");
    if (h && clean(h.textContent)) return clean(h.textContent);
    if (/^(H1|H2|H3|H4)$/.test(head.tagName)) return clean(head.textContent);
    var lines = String(head.innerText || head.textContent || "").split("\n")
      .map(clean).filter(Boolean);
    return lines[0] || clean(head.textContent).slice(0, 40);
  }
  function makeKey(el, title) {
    var zone = el.closest('[id^="tab-"], [id^="pane-"], [id^="view-"], .pane, .view');
    var base = location.pathname + "|" + (zone ? zone.id : "") + "|" + titleKey(title);
    var same = 0;
    document.querySelectorAll("[data-fold-key]").forEach(function (other) {
      if (other !== el && other.dataset.foldKey.indexOf(base + "#") === 0) same++;
    });
    return base + "#" + same;
  }
  function hideKids(kids, head, folded) {
    kids.forEach(function (child) {
      if (child === head) return;
      if (folded) {
        if (child.dataset.foldPrev === undefined) child.dataset.foldPrev = child.style.display || "";
        if (child.style.display !== "none") child.style.display = "none";
      } else if (child.dataset.foldPrev !== undefined) {
        child.style.display = child.dataset.foldPrev;
        delete child.dataset.foldPrev;
      }
    });
  }
  function attach(el, head, title, getKids) {
    var key = el.dataset.foldKey || makeKey(el, title);
    el.dataset.foldKey = key;
    el.dataset.foldReady = "1";
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fold-btn card-fold-btn";
    function paint() {
      var folded = !!state[key];
      var label = folded ? "펼치기" : "접기";
      if (btn.textContent !== label) btn.textContent = label;
      btn.setAttribute("aria-expanded", folded ? "false" : "true");
      btn.setAttribute("aria-label", title + (folded ? " 펼치기" : " 접기"));
      el.classList.toggle("card-folded", folded);
      hideKids(getKids(), head, folded);
    }
    btn.addEventListener("click", function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      state[key] = !state[key]; save(); paint();
    });
    el._foldPaint = paint;
    var disp = "";
    try { disp = getComputedStyle(head).display; } catch (e) {}
    if (disp !== "flex" && disp !== "grid") head.classList.add("fold-head-row");
    head.appendChild(btn);
    paint();
  }

  function setupCards() {
    document.querySelectorAll(".card, .panel").forEach(function (el) {
      if (el.tagName === "BUTTON" || el.tagName === "A") return; /* 눌러 이동하는 카드 */
      if (el.closest(".modal, nav, header, footer")) return;
      if (el.children.length < 2) return;
      if (el.dataset.foldReady) { /* 내용이 다시 그려져 버튼이 사라졌으면 다시 붙인다 */
        if (!el.querySelector(":scope > * > .card-fold-btn")) {
          var newHead = findHead(el);
          if (newHead && !existingFold(el, newHead)) {
            el._foldHead = newHead;
            attach(el, newHead, el._foldTitle, function () {
              return Array.prototype.slice.call(el.children);
            });
          }
        } else if (el._foldPaint) el._foldPaint();
        return;
      }
      /* 제목줄 카드는 협업 화면 도구가 이미 맡고 있다 */
      if (hasCollabHome && el.querySelector(":scope > .card-header")) return;
      var head = findHead(el);
      if (!head || existingFold(el, head)) return;
      el._foldHead = head;
      el._foldTitle = headTitle(head);
      attach(el, head, el._foldTitle, function () {
        return Array.prototype.slice.call(el.children);
      });
    });
  }

  function setupSections() {
    document.querySelectorAll("section").forEach(function (el) {
      if (el.classList.contains("view") || el.classList.contains("diagram-hero") ||
          el.classList.contains("hermes-chat") || el.classList.contains("card")) return;
      if (!el.closest('[id^="tab-"], .pane, .view-content')) return; /* 화면 자체는 접지 않는다 */
      if (el.closest(".modal, nav, header, footer")) return;
      if (el.children.length < 2) return;
      if (el.dataset.foldReady) {
        if (!el.querySelector(":scope > * > .card-fold-btn")) {
          var newHead = findHead(el);
          if (newHead && !existingFold(el, newHead)) {
            el._foldHead = newHead;
            attach(el, newHead, el._foldTitle, function () {
              return Array.prototype.slice.call(el.children);
            });
          }
        } else if (el._foldPaint) el._foldPaint();
        return;
      }
      var head = findHead(el);
      if (!head || existingFold(el, head)) return;
      el._foldHead = head;
      el._foldTitle = headTitle(head);
      attach(el, head, el._foldTitle, function () {
        return Array.prototype.slice.call(el.children);
      });
    });
  }

  /* 공부 화면 구역 제목: 제목 줄 다음 내용들을 접는다 */
  function sectKids(sect) {
    var kids = [], el = sect.nextElementSibling;
    while (el && !el.classList.contains("sect")) { kids.push(el); el = el.nextElementSibling; }
    return kids;
  }
  function setupSects() {
    document.querySelectorAll(".sect").forEach(function (sect) {
      if (!sectKids(sect).length) return;
      if (sect.dataset.foldReady) {
        if (!sect.querySelector(".card-fold-btn")) {
          attach(sect, sect, sect._foldTitle, function () { return sectKids(sect); });
        } else if (sect._foldPaint) sect._foldPaint();
        return;
      }
      if (existingFold(sect, sect)) return;
      var titleEl = sect.querySelector(".t");
      var title = titleEl ? clean(titleEl.textContent) : headTitle(sect);
      sect._foldHead = sect;
      sect._foldTitle = title;
      attach(sect, sect, title, function () { return sectKids(sect); });
    });
  }

  function setupAll() { setupCards(); setupSections(); setupSects(); }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupAll);
  } else { setupAll(); }

  var timer = null;
  new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; setupAll(); }, 250);
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
