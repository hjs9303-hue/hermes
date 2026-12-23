/* 2026-12-17 261215-199 keyring_2_2: 에이전트 카드에서 바로 말 걸기·일 맡기기.
   카드를 누르면 지금 하는 일·최근 끝낸 일·막힌 일을 한 화면에 띄우고,
   그 자리에서 말(버튼)과 일(티켓)을 맡긴다. 지우님 결정(제안 101)에 따라 자유 입력칸은 두지 않는다.
   되돌리기: collab.html 에서 이 스크립트 한 줄만 지우면 된다. */
(function () {
  "use strict";
  if (window.__aaAgentCard) return;
  window.__aaAgentCard = true;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function back() { try { return (typeof S !== "undefined" && S && S.backlog) ? S.backlog : null; } catch (e) { return null; } }
  function agentRec(who) {
    var b = back() || {};
    return (b.agents || []).find(function (a) { return a && a.who === who; }) || null;
  }
  function agentName(who) {
    var a = agentRec(who);
    if (a && a.name) return a.name;
    try { if (typeof ownerKr === "function") return ownerKr(who); } catch (e) {}
    return who;
  }
  function cols() { var b = back() || {}; return b.columns || []; }
  function col(key) {
    var c = cols().find(function (x) { return x && x.key === key; }) || {};
    return c.items || [];
  }
  function blockedFor(who) {
    var out = [];
    col("진행중").concat(col("대기")).forEach(function (it) {
      if (!it) return;
      var mine = (it.owner === who) || (it.claimed_by === who);
      if (!mine) return;
      var bk = (it.block_kinds || []).length > 0;
      var held = it.lifecycle === "보류" || it.lifecycle === "검증대기" || it.hold_reason;
      if (bk || held) out.push(it);
    });
    return out;
  }
  function recentFor(who) {
    try { if (typeof recentWork === "function") return recentWork(who, 5) || []; } catch (e) {}
    return [];
  }

  var PANEL_TALK = [
    ["지금 상황 알려 주세요", "지금 하고 있는 일이 어디까지 됐는지 한 줄로 알려 주세요. 막힌 게 있으면 함께 적어 주세요."],
    ["진행 중인 일 이어서", "진행 중인 일을 이어서 마무리해 주세요. 다 되면 결과를 이 대화에 남겨 주세요."],
    ["막힌 일 보고", "막힌 일이 있으면 무엇이 왜 막혔는지와 풀 방법을 알려 주세요."]
  ];
  var PANEL_TASK = [
    ["상태 보고 티켓", "진행 중인 일의 현황을 정리해 보고"],
    ["막힌 일 풀기 티켓", "막힌 일의 원인을 확인하고 풀 방법을 찾아 처리"],
    ["진행 중 일 마무리 티켓", "진행 중인 일을 증거와 함께 마무리"]
  ];

  var cur = null;   // 지금 열린 카드의 who
  var detail = {};  // who -> {active, recent, blocked}

  function ensureStyle() {
    if (document.getElementById("aa-style")) return;
    var st = document.createElement("style");
    st.id = "aa-style";
    st.textContent =
      "#aa-modal{position:fixed;inset:0;z-index:9999;background:rgba(20,18,14,.45);display:none;align-items:flex-start;justify-content:center;padding:18px 10px;overflow:auto}" +
      "#aa-modal.on{display:flex}" +
      "#aa-box{background:#fffdf6;border:1px solid #ded6c4;border-radius:16px;max-width:520px;width:100%;padding:14px 16px 16px;font-size:13px;line-height:1.5;color:#2b271f;box-shadow:0 12px 40px rgba(0,0,0,.25)}" +
      "html[data-ds-theme='dark'] #aa-box,html[data-theme='dark'] #aa-box{background:#20201d;border-color:#3a3833;color:#e6e0d2}" +
      "#aa-box h3{margin:0;font-size:16px}" +
      "#aa-box .aa-x{float:right;border:1px solid #d8d2c4;background:transparent;border-radius:999px;padding:2px 10px;font-size:12px;cursor:pointer;font-family:inherit;color:inherit}" +
      "#aa-box h4{margin:12px 0 4px;font-size:12.5px;color:#8a6d3b;letter-spacing:.2px}" +
      "html[data-ds-theme='dark'] #aa-box h4,html[data-theme='dark'] #aa-box h4{color:#c9a86a}" +
      "#aa-box .aa-li{border-top:1px solid #eee7d8;padding:4px 0;font-size:12.5px;word-break:keep-all}" +
      "html[data-ds-theme='dark'] #aa-box .aa-li,html[data-theme='dark'] #aa-box .aa-li{border-color:#34322c}" +
      "#aa-box .aa-id{color:#9a8f7a;font-size:11px;margin-right:5px}" +
      "#aa-box .aa-none{color:#9a8f7a;font-size:12px}" +
      "#aa-box .aa-row{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}" +
      "#aa-box .aa-btn{border:1px solid #d8d2c4;background:#fffaf0;border-radius:999px;padding:5px 12px;font-size:12.5px;cursor:pointer;font-family:inherit;color:inherit;line-height:1.4}" +
      "#aa-box .aa-btn:hover{border-color:#b4482e;color:#b4482e}" +
      "#aa-box .aa-btn:disabled{opacity:.5;cursor:default}" +
      "#aa-box .aa-btn.aa-task{border-color:#b8c9b0;background:#f3f8ef}" +
      "#aa-box .aa-out{margin-top:8px;font-size:12px;color:#4a5a3a;word-break:keep-all}" +
      "html[data-ds-theme='dark'] #aa-box .aa-out,html[data-theme='dark'] #aa-box .aa-out{color:#a9d39a}" +
      "#aa-box .aa-out.err{color:#b4482e}" +
      "#aa-box .aa-st{font-size:11.5px;color:#7b7160;margin-top:2px}" +
      "html[data-ds-theme='dark'] #aa-box .aa-st,html[data-theme='dark'] #aa-box .aa-st{color:#b3ab9a}";
    document.head.appendChild(st);
  }

  function liHtml(rows, opt) {
    if (!rows || !rows.length) return '<div class="aa-none">' + esc(opt.empty || "없음") + "</div>";
    return rows.map(function (r) {
      return '<div class="aa-li">' + (r.id ? '<span class="aa-id">' + esc(r.id) + "</span>" : "") +
        esc(r.title || r.name || "") +
        (opt.why && r.why ? ' <span class="aa-st">· ' + esc(r.why) + "</span>" : "") + "</div>";
    }).join("");
  }

  function renderPanel(who) {
    var a = agentRec(who) || {};
    var now = (a.active && a.active[0]) ? {id: a.active[0].id, title: a.active[0].title} :
      (a.working_what ? {title: a.working_what} : null);
    var rec = recentFor(who);
    var blk = blockedFor(who).map(function (it) {
      return {id: it.id, title: it.title || it.display_name, why: (it.block_kinds || []).join("·") || it.lifecycle_kr || "보류"};
    });
    detail[who] = {now: now, recent: rec, blocked: blk};
    return '<button type="button" class="aa-x" data-aa-close>닫기</button>' +
      "<h3>" + esc(agentName(who)) + " <span class=\"aa-st\">" + esc(a.state || "") + "</span></h3>" +
      '<h4>지금 하는 일</h4>' + (now ? '<div class="aa-li">' + (now.id ? '<span class="aa-id">' + esc(now.id) + "</span>" : "") + esc(now.title) + "</div>" : '<div class="aa-none">지금 들고 있는 일이 없어요</div>') +
      "<h4>최근 끝낸 일</h4>" + liHtml(rec, {empty: "최근 기록 없음"}) +
      "<h4>막힌 일</h4>" + liHtml(blk, {why: true, empty: "막힌 일 없음"}) +
      "<h4>말 보내기</h4>" +
      '<div class="aa-row">' + PANEL_TALK.map(function (t, i) {
        return '<button type="button" class="aa-btn" data-aa-talk="' + i + '">' + esc(t[0]) + "</button>";
      }).join("") + "</div>" +
      "<h4>일 맡기기 (작업판 티켓으로 남김)</h4>" +
      '<div class="aa-row">' + PANEL_TASK.map(function (t, i) {
        return '<button type="button" class="aa-btn aa-task" data-aa-task="' + i + '">' + esc(t[0]) + "</button>";
      }).join("") + "</div>" +
      '<div class="aa-out" id="aa-out" role="status" aria-live="polite"></div>';
  }

  function openPanel(who) {
    if (!who) return;
    ensureStyle();
    var m = document.getElementById("aa-modal");
    if (!m) {
      m = document.createElement("div");
      m.id = "aa-modal";
      m.innerHTML = '<div id="aa-box" role="dialog" aria-modal="true" aria-label="에이전트 카드"></div>';
      document.body.appendChild(m);
      m.addEventListener("click", function (e) {
        if (e.target === m) closePanel();
        var x = e.target.closest && e.target.closest("[data-aa-close]");
        if (x) closePanel();
        var t = e.target.closest && e.target.closest("[data-aa-talk]");
        if (t) sendTalk(Number(t.dataset.aaTalk));
        var k = e.target.closest && e.target.closest("[data-aa-task]");
        if (k) sendTask(Number(k.dataset.aaTask));
      });
    }
    cur = who;
    document.getElementById("aa-box").innerHTML = renderPanel(who);
    m.classList.add("on");
  }
  function closePanel() {
    var m = document.getElementById("aa-modal");
    if (m) m.classList.remove("on");
    cur = null;
  }
  function outSet(text, isErr) {
    var o = document.getElementById("aa-out");
    if (!o) return;
    o.className = "aa-out" + (isErr ? " err" : "");
    o.textContent = text;
  }

  function sendTalk(i) {
    if (!cur) return;
    var t = PANEL_TALK[i];
    if (!t) return;
    outSet("보내는 중…");
    fetch("/api/agent-chat", {
      method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({text: t[1], to: cur, level: "now"})
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.ok) throw new Error((d && d.error) || "실패");
      var ev = d.event || {};
      var id = ev.id || "";
      outSet("보냈어요" + (d.delivered === false ? " (다리 전달 실패 — 기록만 남음)" : " — 다리를 거쳐 쪽지함·깨우기까지") + ". 도착·읽음 확인 중…", d.delivered === false);
      waitRead(id, 0);
    }).catch(function (e) { outSet("보내지 못했어요: " + (e.message || e), true); });
  }

  function waitRead(evId, n) {
    if (!evId) { outSet("보냈어요. (이벤트 번호를 받지 못해 읽음 확인은 생략)"); return; }
    if (n > 5) { outSet("보냈어요. 아직 읽음 기록이 없어요(받는 쪽이 나중에 읽으면 표시됩니다)."); return; }
    fetch("/api/agent-chat?limit=120", {cache: "no-store"}).then(function (r) { return r.json(); }).then(function (d) {
      var msgs = (d && d.messages) || [];
      var me = null;
      msgs.forEach(function (m) { if (m && m.id === evId) me = m; });
      if (!me) { setTimeout(function () { waitRead(evId, n + 1); }, 2000); return; }
      var rb = (me.read_by || []);
      var rc = me.reply_count || 0;
      outSet("보냈어요. 도착: 쪽지함까지 갔음 · 읽음: " + (rb.length ? rb.join(", ") + " (" + rb.length + "명)" : "아직 안 읽음") + " · 답장: " + rc + "건");
      if (!rb.length || !rc) setTimeout(function () { waitRead(evId, n + 1); }, 4000);
    }).catch(function () { setTimeout(function () { waitRead(evId, n + 1); }, 3000); });
  }

  function sendTask(i) {
    if (!cur) return;
    var t = PANEL_TASK[i];
    if (!t) return;
    var who = cur, name = agentName(who);
    var d = detail[who] || {};
    var lines = ["협업관제 에이전트 카드에서 " + name + "(" + who + ")에게 직접 맡긴 일입니다."];
    if (d.now && d.now.title) lines.push("지금 하는 일: " + (d.now.id ? "[" + d.now.id + "] " : "") + d.now.title);
    if (d.blocked && d.blocked.length) lines.push("막힌 일: " + d.blocked.map(function (b) { return (b.id ? "[" + b.id + "] " : "") + b.title; }).join(" / "));
    lines.push("", "요청: " + t[1]);
    var title = ("[에이전트카드] " + name + " · " + t[0]).slice(0, 100);
    outSet("티켓 만드는 중…");
    fetch("/api/agent-task", {
      method: "POST", cache: "no-store",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({who: who, title: title, content: lines.join("\n")})
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.ok) throw new Error((d && d.error) || "실패");
      outSet("일 맡겼어요 — 작업판 티켓 [" + d.ticket + "] 이(가) 대기에 생겼어요.");
      if (typeof loadBacklog === "function") { try { loadBacklog(false); } catch (e) {} }
    }).catch(function (e) { outSet("맡기지 못했어요: " + (e.message || e), true); });
  }

  /* 카드 클릭을 가로채 필터 대신 이 패널을 연다 (기존 문서 클릭 위임보다 먼저 잡는다). */
  document.addEventListener("click", function (e) {
    var card = e.target.closest && e.target.closest("#agents-full .acard, #agents-full .agent-card");
    if (!card) return;
    if (e.target.closest("button, a, input, select, textarea")) return;
    var who = card.getAttribute("data-filter") || "";
    if (!who) return;
    e.stopPropagation();
    if (e.stopImmediatePropagation) e.stopImmediatePropagation();
    openPanel(who);
  }, true);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") closePanel();
  });
  window.aaAgentCard = openPanel;   /* 확인용 */
})();
