/* 2026-12-15 뮤즈2 (261215-16): 인수인계 쪽지 [확인] 버튼.
   협업 화면 본 파일은 고치지 않고 이 파일 하나로 붙인다.
   되돌리기: 화면 문서에서 이 파일을 부르는 한 줄만 지우면 된다.
   확인 표시는 서버 파일에 쪽지 번호 기준으로 남아 새로고침해도 보인다.
   버튼은 인수인계 쪽지([인수인계] 표시 또는 종류가 '일')에만 보인다.
   참고·질문 쪽지에는 붙지 않고, 확인해도 티켓은 만들어지지 않는다. */
(function () {
  "use strict";
  var acks = {};
  var notes = {};      /* 쪽지 번호 -> {to, source, kind, task, summary} */
  var fetchedAt = 0;
  var decorating = false;

  var style = document.createElement("style");
  style.textContent =
    ".note-ack{margin-top:6px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}" +
    ".note-ack-btn{border:1px solid var(--line,#ddd6c8);background:transparent;" +
    "color:var(--text,#333);border-radius:999px;padding:3px 12px;font-size:.74rem;" +
    "cursor:pointer;font-family:inherit;line-height:1.5}" +
    ".note-ack-btn:hover{border-color:var(--accent,#b4482e);color:var(--accent,#b4482e)}" +
    ".note-ack-btn:disabled{opacity:.55;cursor:default}" +
    ".note-ack-done{font-size:.74rem;color:var(--muted,#777)}" +
    ".note-ack-done b{color:#1d6b3a}" +
    "html[data-ds-theme='dark'] .note-ack-done b{color:#7fd6a0}";
  document.head.appendChild(style);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function fmtAt(iso) {
    var d = new Date(iso || "");
    if (isNaN(d)) return String(iso || "");
    function p(n) { return (n < 10 ? "0" : "") + n; }
    return (d.getMonth() + 1) + "월 " + d.getDate() + "일 " + p(d.getHours()) + ":" + p(d.getMinutes());
  }
  function isHandover(id, el) {
    var n = notes[id] || {};
    var kind = String(n.kind || n.note_kind || "").trim();
    if (kind === "일" || kind === "work" || kind === "handover" || kind === "인수인계") return true;
    if (kind === "참고" || kind === "질문" || kind === "note" || kind === "question") return false;
    var text = String(n.task || "") + " " + String(n.summary || "") + " " +
               (el ? el.textContent || "" : "");
    return text.indexOf("[인수인계]") >= 0 || /^\s*인수인계:/.test(String(n.task || "")) ||
           /^\s*인수인계:/.test(String(n.summary || ""));
  }

  function refresh(force) {
    var now = Date.now();
    if (!force && now - fetchedAt < 15000) return Promise.resolve();
    fetchedAt = now;
    return Promise.all([
      fetch("/api/note-acks", {cache: "no-store"}).then(function (r) { return r.json(); })
        .catch(function () { return {}; }),
      fetch("/api/agent-chat?limit=300&all=1", {cache: "no-store"})
        .then(function (r) { return r.json(); }).catch(function () { return {}; })
    ]).then(function (res) {
      acks = (res[0] && res[0].acks) || {};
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
        if (!id) return;
        var ack = acks[id];
        var state = ack ? "done:" + ack.at : (isHandover(id, el) ? "open" : "none");
        if (el.dataset.noteAckState === state) return;
        el.dataset.noteAckState = state;
        var old = el.querySelector(".note-ack");
        if (old) old.remove();
        if (state === "none") return;
        var box = document.createElement("div");
        box.className = "note-ack";
        if (ack) {
          box.innerHTML = "<span class='note-ack-done'><b>확인함</b> · " +
            esc(ack.by) + " · " + esc(fmtAt(ack.at)) + "</span>";
        } else {
          box.innerHTML = "<button type='button' class='note-ack-btn' data-note-ack='" +
            esc(id) + "'>확인</button>" +
            "<span class='note-ack-done'>받으신 분이 눌러 주세요</span>";
        }
        el.appendChild(box);
      });
    } finally {
      decorating = false;
    }
  }

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("[data-note-ack]");
    if (!btn) return;
    var id = btn.getAttribute("data-note-ack");
    var n = notes[id] || {};
    var to = Array.isArray(n.to_list) ? n.to_list.join(",") : String(n.to || "");
    var who = window.prompt("확인한 분 이름을 적어 주세요", to || "");
    if (!who || !who.trim()) return;
    btn.disabled = true;
    btn.textContent = "남기는 중…";
    fetch("/api/note-ack", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({id: id, by: who.trim(), to: to, from: String(n.source || "")})
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.ok && d.ack) {
        acks[id] = d.ack;
        var el = btn.closest(".cmsg");
        if (el) delete el.dataset.noteAckState;
        decorate();
      } else {
        btn.disabled = false;
        btn.textContent = "확인";
        window.alert("확인 표시를 남기지 못했어요. 잠시 뒤 다시 눌러 주세요.");
      }
    }).catch(function () {
      btn.disabled = false;
      btn.textContent = "확인";
      window.alert("확인 표시를 남기지 못했어요. 잠시 뒤 다시 눌러 주세요.");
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
