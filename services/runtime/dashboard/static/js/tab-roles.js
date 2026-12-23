/* 투자·운영 탭 역할 나누기 (2026-12-13)
   투자 = 돈과 판단, 운영 = 설정과 시스템. 탭은 그대로 두고
   겹친 묶음만 기본으로 숨기며, 펼치기 단추로 다시 볼 수 있다. */
(function () {
  "use strict";
  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }
  function go(tab) { if (typeof switchTab === "function") switchTab(tab); }

  function banner(panel, kind, title, desc, chips, linkText, linkTab) {
    if (!panel || panel.querySelector(":scope > .tr-banner")) return;
    var box = document.createElement("section");
    box.className = "tr-banner tr-" + kind;
    box.setAttribute("aria-label", title);
    var head = document.createElement("div"); head.className = "tr-head";
    var h = document.createElement("strong"); h.textContent = title; head.appendChild(h);
    var p = document.createElement("span"); p.textContent = desc; head.appendChild(p);
    box.appendChild(head);
    var row = document.createElement("div"); row.className = "tr-row";
    chips.forEach(function (c) {
      var s = document.createElement("span"); s.className = "tr-chip"; s.textContent = c; row.appendChild(s);
    });
    var link = document.createElement("button");
    link.type = "button"; link.className = "tr-link"; link.textContent = linkText;
    link.addEventListener("click", function () { go(linkTab); });
    row.appendChild(link);
    var dup = document.createElement("button");
    dup.type = "button"; dup.className = "tr-dup"; dup.textContent = "겹친 묶음 보기";
    dup.setAttribute("aria-expanded", "false");
    dup.addEventListener("click", function () {
      var show = !document.body.classList.contains("tr-show-dup");
      document.body.classList.toggle("tr-show-dup", show);
      dup.textContent = show ? "겹친 묶음 접기" : "겹친 묶음 보기";
      dup.setAttribute("aria-expanded", String(show));
    });
    row.appendChild(dup);
    box.appendChild(row);
    panel.insertBefore(box, panel.firstChild);
  }

  function cardByTitle(panelId, title, occurrence) {
    var panel = document.getElementById(panelId);
    if (!panel) return null;
    var found = [];
    panel.querySelectorAll(".card-title").forEach(function (t) {
      if (clean(t.textContent) === title) found.push(t.closest(".card") || t);
    });
    return found[occurrence || 0] || null;
  }
  function hide(el, why) {
    if (!el || el.dataset.trDup) return 0;
    el.dataset.trDup = why;
    el.classList.add("tr-duplicate");
    return 1;
  }

  function run() {
    banner(document.getElementById("tab-charts"), "invest",
      "투자", "돈과 판단만 모아 뒀어요",
      ["시장 온도", "종목 분석", "타점", "복기"],
      "설정·시스템은 운영 탭 →", "tab-ops");
    banner(document.getElementById("tab-ops"), "ops",
      "운영", "설정과 시스템만 모아 뒀어요",
      ["시스템 상태", "자동화", "백업", "설정"],
      "돈·판단은 투자 탭 →", "tab-charts");

    var n = 0;
    /* 투자 안 중복: 복기 두 묶음 중 하나만 기본 표시 */
    n += hide(cardByTitle("tab-charts", "최근 판단 복기"), "복기 중복");
    /* 운영 안 중복: 브리핑 설정은 설정 화면의 알림 규칙이 정본 */
    n += hide(cardByTitle("tab-ops", "브리핑 설정"), "설정 중복");
    /* 설정 안 중복: 같은 제목의 서버 상태 묶음이 두 번 */
    n += hide(cardByTitle("tab-settings", "서버 인프라 상태", 1), "서버 상태 중복");
    /* 설정에 섞인 투자 자료 관리는 기본 숨김 (겹친 묶음 보기로 열림) */
    n += hide(cardByTitle("tab-settings", "종목 마스터 관리"), "투자 자료가 운영에 섞임");
    /* 투자연구소에 섞인 공부·자료실 바로가기 숨김 */
    var inv = document.getElementById("tab-investment");
    if (inv) inv.querySelectorAll("button.pill-btn").forEach(function (b) {
      var t = clean(b.textContent);
      if (t === "유튜브 공부 교재" || t === "NAS 자료실") n += hide(b, "공부·자료실 바로가기");
    });
    document.body.dataset.trDupCount = String(
      document.querySelectorAll(".tr-duplicate").length);
    return n;
  }

  /* 설정·자료실 화면에서도 운영 탭이 켜진 것으로, 계좌는 투자 탭으로 표시 */
  if (typeof window.updateBottomHub === "function" && !window.updateBottomHub.trWrapped) {
    var orig = window.updateBottomHub;
    var wrapped = function (tabId) {
      orig(tabId);
      var map = { "tab-settings": "ops", "tab-nas": "ops", "tab-more": "ops",
                  "tab-account": "invest" };
      var hub = map[tabId];
      if (!hub) return;
      document.querySelectorAll("#bottom-hub .hub-tab").forEach(function (btn) {
        var on = btn.dataset.hub === hub;
        btn.classList.toggle("active", on);
        if (on) btn.setAttribute("aria-current", "page");
        else btn.removeAttribute("aria-current");
      });
    };
    wrapped.trWrapped = true;
    window.updateBottomHub = wrapped;
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();
  var timer = null;
  new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; run(); }, 300);
  }).observe(document.body, { childList: true, subtree: true });
})();
