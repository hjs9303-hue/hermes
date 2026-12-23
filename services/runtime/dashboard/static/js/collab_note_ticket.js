/* 2026-12-15 뮤즈2 (261215-15): 쪽지에서 바로 티켓 발주 버튼.
   협업 화면 본 파일은 고치지 않고 이 파일 하나로 붙인다.
   되돌리기: 화면 문서에서 이 파일을 부르는 한 줄만 지우면 된다.
   종류가 '일'인 쪽지에만 버튼이 보인다. 참고·질문은 쪽지 안에서 끝난다.
   이미 티켓 번호가 붙은 쪽지는 버튼 대신 번호 한 줄만 남는다.
   하루 다섯 건을 넘으면 서버가 대기 대신 제안함으로 보낸다. */
(function () {
  "use strict";
  var tickets = {};
  var notes = {};
  var fetchedAt = 0;
  var decorating = false;

  var style = document.createElement("style");
  style.textContent =
    ".note-ticket{margin-top:6px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}" +
    ".note-ticket-btn{border:1px solid var(--line,#ddd6c8);background:transparent;" +
    "color:var(--text,#333);border-radius:999px;padding:3px 12px;font-size:.74rem;" +
    "cursor:pointer;font-family:inherit;line-height:1.5}" +
    ".note-ticket-btn:hover{border-color:var(--accent,#b4482e);color:var(--accent,#b4482e)}" +
    ".note-ticket-btn:disabled{opacity:.55;cursor:default}" +
    ".note-ticket-done{font-size:.74rem;color:var(--muted,#777)}" +
    ".note-ticket-done b{color:#1d6b3a}" +
    "html[data-ds-theme='dark'] .note-ticket-done b{color:#7fd6a0}" +
    ".note-kind{font-size:.68rem;color:var(--muted,#777);border:1px solid var(--line,#ddd6c8);" +
    "border-radius:999px;padding:1px 7px;line-height:1.5}";
  document.head.appendChild(style);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function kindOf(n) {
    var kind = String((n && n.kind) || "").trim().toLowerCase();
    if (["일", "work", "request", "urgent", "handover", "인수인계"].indexOf(kind) >= 0) return "일";
    if (["질문", "question"].indexOf(kind) >= 0) return "질문";
    if (["참고", "note", "notice", "info"].indexOf(kind) >= 0) return "참고";
    var text = String((n && n.task) || "") + " " + String((n && n.summary) || "");
    if (/\[일\]|^\s*일\s*:|\[인수인계\]|^\s*인수인계\s*:/.test(text)) return "일";
    if (/\[질문\]|^\s*질문\s*:/.test(text)) return "질문";
    return "참고";
  }

  function refresh(force) {
    var now = Date.now();
    if (!force && now - fetchedAt < 15000) return Promise.resolve();
    fetchedAt = now;
    return Promise.all([
      fetch("/api/note-tickets", {cache: "no-store"}).then(function (r) { return r.json(); })
        .catch(function () { return {}; }),
      fetch("/api/agent-chat?limit=300&all=1", {cache: "no-store"})
        .then(function (r) { return r.json(); }).catch(function () { return {}; })
    ]).then(function (res) {
      tickets = (res[0] && res[0].tickets) || {};
      notes = {};
      ((res[1] && res[1].messages) || []).forEach(function (m) {
        if (m && m.id) notes[m.id] = m;
      });
      decorate();
    });
  }

  function decorate() {
    if (decorating) return;
    var list = document.getElementById("ch-list");
    if (!list) return;
    decorating = true;
    try {
      list.querySelectorAll(".cmsg").forEach(function (el) {
        var replyBtn = el.querySelector(".ch-reply-open");
        var id = replyBtn ? replyBtn.getAttribute("data-rid") : "";
        if (!id || !notes[id]) return;
        var kind = kindOf(notes[id]);
        var row = tickets[id];
        var state = row ? "done:" + (row.ticket || row.place || "") : kind;
        if (el.dataset.noteTicketState === state) return;
        el.dataset.noteTicketState = state;
        var old = el.querySelector(".note-ticket");
        if (old) old.remove();
        if (!row && kind !== "일") return;
        var box = document.createElement("div");
        box.className = "note-ticket";
        if (row) {
          var label = row.place === "제안함"
            ? "제안함으로 보냈어요 (하루 다섯 건 상한)"
            : "티켓 " + esc(row.ticket || "") + " 발주됨";
          box.innerHTML = "<span class='note-kind'>일</span>" +
            "<span class='note-ticket-done'><b>" + label + "</b></span>";
        } else {
          box.innerHTML = "<span class='note-kind'>일</span>" +
            "<button type='button' class='note-ticket-btn' data-note-ticket='" +
            esc(id) + "'>티켓으로</button>" +
            "<span class='note-ticket-done'>10분을 넘길 일만 눌러 주세요</span>";
        }
        el.appendChild(box);
      });
    } finally {
      decorating = false;
    }
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-note-ticket]");
    if (!btn || btn.disabled) return;
    if (!window.confirm("10분 안에 끝나는 일은 쪽지 답으로 끝내 주세요.\n이 쪽지를 티켓으로 만들까요?")) return;
    var id = btn.getAttribute("data-note-ticket");
    btn.disabled = true;
    btn.textContent = "만드는 중…";
    fetch("/api/note-ticket", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: id})
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.ok && d.row) {
        tickets[id] = d.row;
        (d.row.bundled || []).forEach(function (bid) { tickets[bid] = d.row; });
        var el = btn.closest(".cmsg");
        if (el) delete el.dataset.noteTicketState;
        fetchedAt = 0;
        refresh(true);
      } else {
        btn.disabled = false;
        btn.textContent = "티켓으로";
        window.alert((d && d.error) || "티켓을 만들지 못했어요. 잠시 뒤 다시 눌러 주세요.");
      }
    }).catch(function () {
      btn.disabled = false;
      btn.textContent = "티켓으로";
      window.alert("티켓을 만들지 못했어요. 잠시 뒤 다시 눌러 주세요.");
    });
  });

  function start() {
    var list = document.getElementById("ch-list");
    if (!list) return;
    new MutationObserver(function () {
      if (!decorating) { decorate(); refresh(false); }
    }).observe(list, {childList: true, subtree: false});
    refresh(true);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
