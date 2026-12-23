/* muse2 홈 디자인 개선 · 접기 버튼 (2026-12-13)
   제미나이만이 아니라 모든 묶음을 접을 수 있게 하고, 접은 상태를 기억한다. */
(function () {
  "use strict";
  var KEY = "collabFoldV1";
  var state = {};
  try { state = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { state = {}; }

  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {}
  }
  function isFolded(id, fallback) {
    return Object.prototype.hasOwnProperty.call(state, id) ? !!state[id] : !!fallback;
  }
  function setFolded(id, folded) { state[id] = !!folded; save(); }
  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }

  /* 2026-12-14 지우님: 카드마다 붙던 "접기" 버튼이 너무 많았다.
     버튼을 만들지 않고 제목줄(h2) 자체를 눌러 접는다. 접힌 표시는 ▾/▸ 로만. */
  function makeButton(id, fallback, apply) {
    var holder = document.createElement("span");
    holder.className = "fold-caret";
    holder.setAttribute("role", "button");
    holder.tabIndex = 0;
    function paint() {
      var folded = isFolded(id, fallback);
      holder.textContent = folded ? "▸" : "▾";
      holder.title = folded ? "펼치기" : "접기";
      holder.setAttribute("aria-expanded", folded ? "false" : "true");
      apply(folded);
    }
    function toggle(ev) {
      if (ev) { ev.preventDefault(); ev.stopPropagation(); }
      setFolded(id, !isFolded(id, fallback));
      paint();
    }
    holder.toggleFold = toggle;
    holder.addEventListener("click", toggle);
    holder.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") toggle(ev);
    });
    paint();
    return holder;
  }

  /* 화면 묶음마다 접기 버튼 */
  var defaultFolded = ["시스템 상태", "작업 통계", "최근 작업 활동", "최근 실행 기록", "운영 지표 상세", "지표 기준"];
  function setupSections() {
    document.querySelectorAll("main .pane > section").forEach(function (sec, i) {
      if (sec.dataset.foldReady) return;
      var pane = sec.closest(".pane");
      var h2 = sec.querySelector(":scope > h2");
      var title = h2 ? clean(h2.childNodes[0] && h2.childNodes[0].textContent) : "숫자 요약";
      if (!title) title = "숫자 요약";
      var id = "sec:" + (pane ? pane.id : "pane") + ":" + title + ":" + i;
      sec.dataset.foldReady = "1";
      sec.classList.add("fold-card");
      var fallback = defaultFolded.indexOf(title) >= 0;
      var btn = makeButton(id, fallback, function (folded) {
        sec.classList.toggle("folded", folded);
      });
      if (h2) {
        h2.classList.add("foldable");
        h2.appendChild(btn);
        h2.addEventListener("click", function (ev) {
          if (ev.target.closest(".fold-caret")) return;
          if (ev.target.closest("a,button,input,textarea")) return;
          ev.preventDefault();
          btn.toggleFold();
        });
      } else {
        var head = document.createElement("div");
        head.className = "fold-head";
        var b = document.createElement("b"); b.textContent = title;
        head.appendChild(b); head.appendChild(btn);
        sec.insertBefore(head, sec.firstChild);
      }
    });
  }

  /* 홈 사람 묶음: 제미나이만이 아니라 모두 접기 */
  function setupFamilies() {
    var list = document.getElementById("gl-list");
    if (!list) return;
    list.querySelectorAll(".glfam-dorm summary").forEach(function (sum) {
      if (sum.dataset.foldReady) return;
      sum.dataset.foldReady = "1";
      sum.textContent = sum.textContent.replace("· 펼치기 ▼", "").trim();
      var stateEl = document.createElement("span");
      stateEl.className = "fold-state";
      sum.appendChild(stateEl);
      var details = sum.closest("details");
      function paint() { stateEl.textContent = details.open ? "접기" : "펼치기"; }
      details.addEventListener("toggle", paint);
      paint();
    });
    list.querySelectorAll(".glfam").forEach(function (head) {
      if (head.dataset.foldReady) return;
      head.dataset.foldReady = "1";
      var name = clean(head.textContent);
      var rows = [];
      var el = head.nextElementSibling;
      while (el && !el.classList.contains("glfam") && !el.classList.contains("glfam-dorm")) {
        if (el.classList.contains("glr")) rows.push(el);
        el = el.nextElementSibling;
      }
      var btn = makeButton("fam:" + name, false, function (folded) {
        rows.forEach(function (r) { r.style.display = folded ? "none" : ""; });
      });
      head.appendChild(btn);
    });
  }

  /* 에이전트 팀 묶음 접기 */
  function setupTeams() {
    document.querySelectorAll(".team").forEach(function (team) {
      var head = team.querySelector(".team-h");
      if (!head || head.dataset.foldReady) return;
      head.dataset.foldReady = "1";
      var name = clean(head.textContent);
      var btn = makeButton("team:" + name, /제미나이|휴면/.test(name), function (folded) {
        Array.prototype.forEach.call(team.children, function (child) {
          if (child !== head) child.style.display = folded ? "none" : "";
        });
      });
      head.appendChild(btn);
    });
  }

  /* 작업관리 묶음 접기 */
  function setupGroups() {
    document.querySelectorAll(".grp").forEach(function (grp) {
      var head = grp.querySelector("h3");
      if (!head || head.dataset.foldReady) return;
      head.dataset.foldReady = "1";
      var name = clean(head.textContent);
      var btn = makeButton("grp:" + name, /완료/.test(name), function (folded) {
        Array.prototype.forEach.call(grp.children, function (child) {
          if (child !== head) child.style.display = folded ? "none" : "";
        });
      });
      head.appendChild(btn);
    });
  }

  /* 대화 그림 카드 접기 */
  function setupChatCards() {
    document.querySelectorAll(".chcard").forEach(function (card, i) {
      var head = card.querySelector("h4");
      if (!head || head.dataset.foldReady) return;
      head.dataset.foldReady = "1";
      var name = clean(head.textContent) || ("그림" + i);
      var btn = makeButton("chcard:" + name, true, function (folded) {
        card.classList.toggle("folded", folded);
      });
      head.appendChild(btn);
    });
  }

  /* 머리말 상태 한 줄로 줄이기 */
  function setupHeader() {
    var clock = document.querySelector("header .clock");
    var load = document.querySelector("header .loadbar");
    var hrow = document.querySelector("header .hrow");
    if (!clock || !load || !hrow || clock.dataset.foldReady) return;
    clock.dataset.foldReady = "1";
    var summary = document.createElement("div");
    summary.className = "head-summary";
    summary.id = "head-summary";
    load.parentNode.insertBefore(summary, load.nextSibling);
    var btn = makeButton("head:status", true, function (folded) {
      clock.style.display = folded ? "none" : "";
      load.style.display = folded ? "none" : "";
      summary.style.display = folded ? "" : "none";
    });
    btn.classList.add("head-fold-btn");
    hrow.appendChild(btn);
    function paintSummary() {
      var bridge = document.getElementById("clk-bridge");
      var loadEl = document.getElementById("lb-load");
      var cpu = document.getElementById("lb-cpu");
      var ram = document.getElementById("lb-ram");
      var parts = [];
      if (bridge && clean(bridge.textContent) && clean(bridge.textContent) !== "—") parts.push("연결 " + clean(bridge.textContent));
      if (loadEl && clean(loadEl.textContent) !== "–") parts.push("부하 " + clean(loadEl.textContent));
      if (cpu && clean(cpu.textContent) !== "–") parts.push("처리 " + clean(cpu.textContent));
      if (ram && clean(ram.textContent) !== "–") parts.push("램 " + clean(ram.textContent));
      summary.textContent = parts.length ? parts.join(" · ") : "서버 상태를 불러오는 중이에요";
    }
    paintSummary();
    setInterval(paintSummary, 5000);
  }

  /* 홈 순서: 막힌 일과 처리할 일을 먼저 */
  function reorderHome() {
    var pane = document.getElementById("pane-home");
    if (!pane || pane.dataset.reordered) return;
    var blocked = document.getElementById("blocked-line");
    var alert = document.getElementById("home-alert-sec");
    var sections = Array.prototype.slice.call(pane.querySelectorAll(":scope > section"));
    function byTitle(title) {
      return sections.find(function (sec) {
        var h2 = sec.querySelector(":scope > h2");
        return h2 && clean(h2.childNodes[0] && h2.childNodes[0].textContent) === title;
      });
    }
    var order = [alert, byTitle("한눈에"), byTitle("지금 처리할 일"),
      sections.find(function (sec) { return sec.querySelector("#home-kpi"); }),
      byTitle("지금 오가는 말"), byTitle("최근 작업 활동"),
      byTitle("시스템 상태"), byTitle("작업 통계")].filter(Boolean);
    if (!blocked || order.length < 4) return;
    pane.dataset.reordered = "1";
    order.forEach(function (sec) { pane.appendChild(sec); });
  }

  /* 대화: 최신 말을 맨 위에, 찾기·보내기는 작게 맨 밑에 */
  var CHAT_NAMES = {
    muse_2: "뮤즈2", muse: "뮤즈1", pickle_4: "피클2", pickle_3: "피클3",
    pickle_2: "피클4", pickle: "피클1", keyring_5: "키링5", keyring_4: "키링4",
    keyring_3: "키링3", keyring_2: "키링2", keyring: "키링1",
    hermes_2: "헤르메스2", hermes: "헤르메스",
    queing_2: "큐잉2", queing: "큐잉", cue: "큐잉",     coord_duty: "총괄팀 당번", queue_board: "작업판", queue_watcher: "대기열 감시",
    queue_renotify: "다시 알림", proposal_nag: "제안 알림",
    jiwoo: "지우님", all: "전체", any: "공용"
  };
  function koreanizeChatNames() {
    var pane = document.getElementById("pane-chat");
    if (!pane) return;
    pane.querySelectorAll(".cmsg .from,.cmsg .to,.chrow,#ch-to option").forEach(function (el) {
      var t = clean(el.textContent);
      if (CHAT_NAMES[t]) el.textContent = CHAT_NAMES[t];
    });
    pane.querySelectorAll(".cmsg .body,.cmsg .tk").forEach(function (el) {
      if (!/[a-z]+_[0-9]/.test(el.textContent)) return;
      var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (node) {
        var next = node.nodeValue;
        Object.keys(CHAT_NAMES).forEach(function (id) {
          next = next.split(id).join(CHAT_NAMES[id]);
        });
        if (next !== node.nodeValue) node.nodeValue = next;
      });
    });
  }
  function reorderChat() {
    var wrap = document.querySelector(".chatwrap");
    if (!wrap) return;
    var form = document.getElementById("ch-form");
    var list = document.getElementById("ch-list");
    var rows = document.getElementById("ch-agents");
    var back = document.getElementById("ch-back");
    var viz = document.getElementById("ch-viz");
    if (!form || !list || !viz) return;
    /* 표시 방식 줄은 목록 맨 아래로 (눌러도 그대로 동작하게 목록 안에 둔다) */
    var mode = list.querySelector(":scope > div .chmode");
    if (mode && mode.parentElement) mode.parentElement.classList.add("ch-mode-bar");
    koreanizeChatNames();
    if (wrap.dataset.reordered) return;
    wrap.dataset.reordered = "1";
    var input = document.getElementById("ch-input");
    if (input) input.placeholder = "한마디 보내기";
    var dock = document.createElement("div");
    dock.className = "ch-bottom-tools";
    dock.id = "ch-bottom-tools";
    var head = document.createElement("div");
    head.className = "ch-bottom-head";
    head.innerHTML = "<b>대화 찾기 · 보내기</b><span>이름을 누르면 그 사람 말만 보여요</span>";
    dock.appendChild(head);
    [rows, back, form].filter(Boolean).forEach(function (el) { dock.appendChild(el); });
    [list, viz, dock].forEach(function (el) { wrap.appendChild(el); });
  }

  /* 에이전트: 일하는 사람 카드 먼저 */
  function sortAgentCards() {
    document.querySelectorAll(".acards").forEach(function (box) {
      var cards = Array.prototype.slice.call(box.querySelectorAll(":scope > .acard"));
      if (cards.length < 2) return;
      var sorted = cards.slice().sort(function (a, b) {
        return (b.classList.contains("on") ? 1 : 0) - (a.classList.contains("on") ? 1 : 0);
      });
      var same = cards.every(function (card, i) { return card === sorted[i]; });
      if (!same) sorted.forEach(function (card) { box.appendChild(card); });
    });
  }

  /* 작업관리: 급한 묶음 먼저 */
  function sortTaskGroups() {
    var box = document.getElementById("tasks-groups");
    if (!box) return;
    var groups = Array.prototype.slice.call(box.querySelectorAll(":scope > .grp"));
    if (groups.length < 2) return;
    function rank(grp) {
      var t = clean(grp.querySelector("h3") && grp.querySelector("h3").textContent);
      if (/실패|긴급|안 됨|멈춤/.test(t)) return 0;
      if (/진행|하는 중/.test(t)) return 1;
      if (/검증|검사/.test(t)) return 2;
      if (/대기|시작 전/.test(t)) return 3;
      if (/보류/.test(t)) return 4;
      if (/완료/.test(t)) return 5;
      return 3;
    }
    var sorted = groups.slice().sort(function (a, b) { return rank(a) - rank(b); });
    var same = groups.every(function (grp, i) { return grp === sorted[i]; });
    if (!same) sorted.forEach(function (grp) { box.appendChild(grp); });
  }

  /* 메인 대시보드 카드 접기 */
  function setupMainCards() {
    document.querySelectorAll(".card > .card-header").forEach(function (head, i) {
      if (head.dataset.foldReady) return;
      var card = head.parentElement;
      var name = clean(head.textContent).slice(0, 60) || ("카드" + i);
      head.dataset.foldReady = "1";
      var btn = makeButton("maincard:" + name + ":" + i, false, function (folded) {
        Array.prototype.forEach.call(card.children, function (child) {
          if (child !== head) child.style.display = folded ? "none" : "";
        });
        card.classList.toggle("folded", folded);
      });
      head.appendChild(btn);
    });
  }

  function setupAll() {
    setupHeader(); reorderHome(); reorderChat();
    setupSections(); setupFamilies(); setupTeams(); setupGroups(); setupChatCards();
    sortAgentCards(); sortTaskGroups(); setupMainCards();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupAll);
  } else { setupAll(); }

  var timer = null;
  var observer = new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; setupAll(); }, 120);
  });
  observer.observe(document.body, { childList: true, subtree: true });
})();
