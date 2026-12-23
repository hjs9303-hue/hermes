/* 261218-72: 어디서나 지우님 승인 — 상단 ⚡ 지휘 버튼 + 팝업(모달)
   API: GET/POST /api/jiwoo-command (routes/jiwoo_command.py)
   지우님 UI 지시 #38220: 평상시 화면 점유 0 (작은 아이콘 1개), 클릭 시 모달만. */
(function () {
  "use strict";
  if (window.__jiwooCommandInit) return;
  window.__jiwooCommandInit = true;

  var CSS =
    "#jc-btn{position:fixed;top:10px;right:10px;z-index:9000;width:38px;height:38px;border-radius:999px;" +
    "border:1px solid var(--border,#d8d2c4);background:var(--panel,#fff);color:#c96442;font-size:18px;" +
    "line-height:1;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.12);display:flex;align-items:center;justify-content:center;padding:0}" +
    "#jc-btn .jc-dot{position:absolute;top:2px;right:2px;min-width:15px;height:15px;border-radius:999px;background:#c96442;" +
    "color:#fff;font-size:10px;line-height:15px;text-align:center;padding:0 3px;font-weight:700;display:none}" +
    "#jc-btn .jc-dot.on{display:block}" +
    "#jc-mask{position:fixed;inset:0;z-index:9001;background:rgba(20,18,14,.42);display:none;align-items:flex-start;justify-content:center;padding:56px 14px 20px}" +
    "#jc-mask.on{display:flex}" +
    "#jc-modal{width:100%;max-width:460px;max-height:calc(100vh - 90px);overflow:auto;background:var(--panel,#fff);" +
    "color:var(--ink,#1a1915);border:1px solid var(--border,#e6e2d8);border-radius:16px;padding:16px 14px 14px;font-size:13.5px}" +
    "#jc-modal h3{margin:0 0 4px;font-size:15px;display:flex;align-items:center;justify-content:space-between}" +
    "#jc-modal .jc-close{border:0;background:transparent;font-size:20px;line-height:1;cursor:pointer;color:inherit;padding:0 4px}" +
    "#jc-modal .jc-sub{color:var(--muted,#7a7264);font-size:12px;margin-bottom:10px}" +
    "#jc-modal .jc-targets{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}" +
    "#jc-modal .jc-targets button{flex:1 1 auto;padding:7px 8px;border-radius:10px;border:1px solid var(--border,#ddd6c7);" +
    "background:transparent;color:inherit;font-size:12.5px;cursor:pointer}" +
    "#jc-modal .jc-targets button.on{background:#c96442;color:#fff;border-color:#c96442}" +
    "#jc-modal textarea{width:100%;min-height:64px;box-sizing:border-box;border-radius:10px;border:1px solid var(--border,#ddd6c7);" +
    "padding:8px;font:inherit;background:transparent;color:inherit;resize:vertical}" +
    "#jc-modal .jc-send{margin-top:8px;width:100%;padding:10px;border-radius:10px;border:0;background:#c96442;color:#fff;" +
    "font:inherit;font-weight:600;cursor:pointer}" +
    "#jc-modal .jc-list{margin-top:14px;border-top:1px solid var(--border,#eee9dd);padding-top:10px}" +
    "#jc-modal .jc-item{border:1px solid var(--border,#eee9dd);border-radius:12px;padding:9px 10px;margin-bottom:8px}" +
    "#jc-modal .jc-item .jc-meta{font-size:11.5px;color:var(--muted,#7a7264);display:flex;justify-content:space-between;gap:6px}" +
    "#jc-modal .jc-item .jc-prompt{margin:4px 0 7px;line-height:1.45;white-space:pre-wrap;word-break:break-word}" +
    "#jc-modal .jc-item .jc-acts{display:flex;gap:6px}" +
    "#jc-modal .jc-item .jc-acts button{flex:1;padding:7px;border-radius:9px;border:1px solid var(--border,#ddd6c7);" +
    "background:transparent;color:inherit;font-size:12.5px;cursor:pointer}" +
    "#jc-modal .jc-item .jc-acts .jc-ok{background:#2f6b45;border-color:#2f6b45;color:#fff}" +
    "#jc-modal .jc-item .jc-acts .jc-no{color:#b3261e;border-color:#e3b5b0}" +
    "#jc-modal .jc-empty{color:var(--muted,#7a7264);font-size:12.5px;padding:6px 0}" +
    "#jc-msg{font-size:12px;margin-top:6px;color:var(--muted,#7a7264)}";

  function injectCSS() {
    if (document.getElementById("jc-style")) return;
    var st = document.createElement("style");
    st.id = "jc-style";
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function build() {
    var btn = document.createElement("button");
    btn.id = "jc-btn";
    btn.type = "button";
    btn.title = "지우님 승인";
    btn.setAttribute("aria-label", "지우님 승인");
    btn.innerHTML = "⚡<span class=\"jc-dot\" id=\"jc-dot\"></span>";
    document.body.appendChild(btn);

    var mask = document.createElement("div");
    mask.id = "jc-mask";
    mask.innerHTML =
      '<div id="jc-modal" role="dialog" aria-modal="true" aria-label="지우님 승인">' +
      '<h3>⚡ 지우님 승인 <button type="button" class="jc-close" id="jc-close" aria-label="닫기">×</button></h3>' +
      '<div class="jc-sub">여기서 보내면 승인 대기에 쌓이고, 승인해야 실행됩니다.</div>' +
      '<div class="jc-targets" id="jc-targets"></div>' +
      '<textarea id="jc-prompt" placeholder="지시 내용을 적어 주세요"></textarea>' +
      '<button type="button" class="jc-send" id="jc-send">승인 대기에 올리기</button>' +
      '<div id="jc-msg"></div>' +
      '<div class="jc-list" id="jc-list"></div>' +
      "</div>";
    document.body.appendChild(mask);
  }

  var targets = { coord: "총괄팀", gemini: "제미나이", dev: "실행팀", hermes: "헤르메스" };
  var curTarget = "coord";

  function renderTargets() {
    var el = document.getElementById("jc-targets");
    if (!el) return;
    var html = "";
    Object.keys(targets).forEach(function (k) {
      html += '<button type="button" data-jc-target="' + esc(k) + '" class="' + (k === curTarget ? "on" : "") + '">' + esc(targets[k]) + "</button>";
    });
    el.innerHTML = html;
  }

  function setMsg(t) {
    var m = document.getElementById("jc-msg");
    if (m) m.textContent = t || "";
  }

  function statusWord(s) {
    if (s === "pending") return "승인 대기";
    if (s === "approved") return "승인됨";
    if (s === "rejected") return "반려됨";
    return s || "";
  }

  function renderList(items) {
    var el = document.getElementById("jc-list");
    if (!el) return;
    if (!items || !items.length) {
      el.innerHTML = '<div class="jc-empty">아직 아무것도 없어요.</div>';
      return;
    }
    var html = "";
    items.forEach(function (it) {
      html += '<div class="jc-item" data-jc-id="' + esc(it.id) + '">' +
        '<div class="jc-meta"><span>' + esc(it.target_label || it.target) + " · " + esc(statusWord(it.status)) + "</span><span>" + esc((it.ts || "").slice(5, 16).replace("T", " ")) + "</span></div>" +
        '<div class="jc-prompt">' + esc(it.prompt) + "</div>";
      if (it.status === "pending") {
        html += '<div class="jc-acts"><button type="button" class="jc-no" data-jc-act="reject">반려</button>' +
          '<button type="button" class="jc-ok" data-jc-act="approve">승인</button></div>';
      }
      html += "</div>";
    });
    el.innerHTML = html;
  }

  function refresh() {
    return fetch("/api/jiwoo-command", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) return;
        if (d.targets) targets = d.targets;
        renderTargets();
        renderList(d.items || []);
        var dot = document.getElementById("jc-dot");
        if (dot) {
          var n = d.pending || 0;
          dot.textContent = n ? String(n) : "";
          dot.classList.toggle("on", n > 0);
        }
      })
      .catch(function () {});
  }

  function post(payload) {
    return fetch("/api/jiwoo-command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(function (r) { return r.json(); });
  }

  function openModal() {
    var m = document.getElementById("jc-mask");
    if (m) m.classList.add("on");
    refresh();
  }

  function closeModal() {
    var m = document.getElementById("jc-mask");
    if (m) m.classList.remove("on");
  }

  function bind() {
    document.getElementById("jc-btn").addEventListener("click", function (e) {
      e.preventDefault();
      var m = document.getElementById("jc-mask");
      if (m && m.classList.contains("on")) closeModal(); else openModal();
    });
    document.getElementById("jc-close").addEventListener("click", closeModal);
    document.getElementById("jc-mask").addEventListener("click", function (e) {
      if (e.target && e.target.id === "jc-mask") closeModal();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") closeModal();
    });
    document.getElementById("jc-targets").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-jc-target]");
      if (!b) return;
      curTarget = b.getAttribute("data-jc-target") || "coord";
      renderTargets();
    });
    document.getElementById("jc-send").addEventListener("click", function () {
      var ta = document.getElementById("jc-prompt");
      var v = (ta.value || "").trim();
      if (!v) { setMsg("지시 내용을 적어 주세요."); return; }
      setMsg("보내는 중…");
      post({ action: "submit", target: curTarget, prompt: v }).then(function (d) {
        if (d && d.ok) {
          ta.value = "";
          setMsg("승인 대기에 올렸어요.");
          refresh();
        } else {
          setMsg((d && d.error) || "보내지 못했어요.");
        }
      }).catch(function () { setMsg("보내지 못했어요."); });
    });
    document.getElementById("jc-list").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-jc-act]");
      if (!b) return;
      var item = b.closest(".jc-item");
      var id = item && item.getAttribute("data-jc-id");
      if (!id) return;
      var act = b.getAttribute("data-jc-act");
      b.disabled = true;
      post({ action: act, id: id }).then(function (d) {
        if (d && d.ok) { refresh(); }
        else { setMsg((d && d.error) || "처리하지 못했어요."); b.disabled = false; }
      }).catch(function () { b.disabled = false; });
    });
  }

  function init() {
    injectCSS();
    build();
    renderTargets();
    bind();
    refresh();
    setInterval(refresh, 15000);
    /* 261218-72: 협업관제 SSE(kr:soft-refresh)가 오면 바로 다시 읽는다 — 1초 동기화 */
    window.addEventListener("kr:soft-refresh", function () { refresh(); });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(); });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
