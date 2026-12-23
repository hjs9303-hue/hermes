/* 협업 관제 표시 정리 층 (muse2)
   카드 이모티콘을 선 그림으로 바꾸고, 내부 번호와 영문 파일 이름을 지우고,
   겹치는 상태와 숫자를 핵심만 남긴다. 기존 기능은 건드리지 않는다. */
(function () {
  "use strict";

  var ICONS = {
    "avt-ms": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',          /* 조율: 시계 */
    "avt-pk": '<path d="M12 3v18M5 8c2 2 12 2 14 0M5 16c2-2 12-2 14 0"/>',      /* 피클: 물결 */
    "avt-kr": '<circle cx="8" cy="14" r="4"/><path d="M11 11l8-8M16 6l3 3M13 9l2 2"/>', /* 키링: 열쇠 */
    "avt-hm": '<path d="M13 3L5 13h5l-1 8 8-10h-5z"/>',                          /* 헤르메스: 번개 */
    "avt-cu": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',  /* 큐잉: 과녁 */
    "avt-gm": '<path d="M12 4l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',                  /* 제미나이: 별 */
    "avt-jw": '<circle cx="12" cy="8" r="4"/><path d="M5 20c1-4 13-4 14 0"/>',   /* 사람 */
    "avt-sy": '<rect x="5" y="5" width="14" height="14" rx="3"/><path d="M9 12h6"/>' /* 시스템 */
  };

  function iconFor(el) {
    for (var k in ICONS) if (el.classList.contains(k)) return ICONS[k];
    return ICONS["avt-sy"];
  }

  function cleanTitleText(s) {
    s = String(s || "");
    s = s.replace(/^\s*\d{6}-\d+\s*[·:：—-]*\s*/, "");            /* 앞 내부 번호 */
    s = s.replace(/^\s*#\d+\s*/, "");                              /* 앞 글 번호 */
    s = s.replace(/\bauto_\d{6}-\d+_?/g, "");                      /* 자동 일감 이름 */
    s = s.replace(/\b\d{6}-\d+\b/g, "");                           /* 남은 내부 번호 */
    s = s.replace(/[\w./-]+\.(py|js|html|css|md|json)\b/g, "");   /* 영문 파일 이름 */
    s = s.replace(/_/g, " ");
    s = s.replace(/^[a-z]+ [a-z]+ (?=[가-힣])/, "");               /* 앞 영문 이름표 */
    s = s.replace(/\s*[·:：—-]\s*$/, "");
    s = s.replace(/\s{2,}/g, " ").trim();
    return s || "제목 없음";
  }

  function cleanCard(card) {
    /* 이모티콘 그림 -> 선 그림 */
    card.querySelectorAll(".avt").forEach(function (el) {
      if (el.dataset.lineIcon) return;
      el.dataset.lineIcon = "1";
      el.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
        'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        iconFor(el) + "</svg>";
    });

    /* 상태 두 번 표시 없애기: 일감 줄이 배지와 같으면 숨긴다 */
    var badge = card.querySelector(".ah .st");
    var task = card.querySelector(".atask");
    if (task) {
      var t = task.textContent.trim();
      t = cleanTitleText(t.replace(/^\s*\d{6}-\d+\s*·\s*/, ""));
      if (badge && t === badge.textContent.trim()) {
        task.style.display = "none";
      } else if (t && t !== task.textContent.trim()) {
        task.textContent = t;
      }
    }

    /* 숫자 핵심만: 활동, 오늘, 완료만 남기고 겹치거나 비는 것은 정리 */
    card.querySelectorAll(".astats span").forEach(function (sp) {
      var txt = sp.textContent.replace(/\s+/g, " ").trim();
      if (/^보류 0$/.test(txt)) { sp.remove(); return; }
      if (/^(24h|평균)/.test(txt)) { sp.remove(); return; }
      if (/^성공률 (100%|미확인)$/.test(txt)) { sp.remove(); return; }
      if (/^통신 정상$/.test(txt)) { sp.remove(); return; }
      if (/^통신 미확인$/.test(txt)) { sp.innerHTML = "통신 <b>기록 없음</b>"; return; }
      if (/미확인/.test(txt)) { sp.remove(); }
    });

    /* 최근 한 일: 내부 번호 칸 지우고 제목 정리 */
    card.querySelectorAll(".ri").forEach(function (ri) {
      var id = ri.querySelector(".id");
      if (id) id.remove();
      var tt = ri.querySelector(".tt");
      if (tt) {
        var cleaned = cleanTitleText(tt.textContent);
        if (cleaned !== tt.textContent.trim()) tt.textContent = cleaned;
      }
    });

    /* 일 종류 영문 괄호 빼기 */
    card.querySelectorAll(".alane").forEach(function (el) {
      var t = el.textContent.replace(/\s*\([a-z_]+\)/gi, "").trim();
      if (t !== el.textContent.trim()) el.textContent = t;
    });
  }

  function cleanFooter() {
    document.querySelectorAll("code").forEach(function (el) {
      if (!/\/api\//.test(el.textContent)) return;
      var box = el.closest("div,footer,p,section") || el.parentElement;
      if (!box || box.dataset.apiCleaned) return;
      box.dataset.apiCleaned = "1";
      var keep = box.textContent.replace(/API:.*$/, "").trim();
      box.textContent = (keep ? keep + " · " : "") +
        "자료는 작업판, 일꾼 상태, 협업 상태, 운영 상태에서 가져와요";
    });
  }

  function run() {
    document.querySelectorAll(".acard").forEach(cleanCard);
    cleanFooter();
  }

  var scheduled = false;
  function schedule() {
    if (scheduled) return;
    scheduled = true;
    setTimeout(function () { scheduled = false; run(); }, 60);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", run);
  } else {
    run();
  }
  new MutationObserver(schedule).observe(document.documentElement, {
    childList: true, subtree: true
  });
})();
