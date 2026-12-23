/* 261218-41: 제미나이·헤르메스 직통 지시 창 + 모바일 2줄 배치 (/api/direct-instruct) */
(function () {
  "use strict";

  var box = document.getElementById("direct-instruct-box");
  if (!box) return;

  var targetsEl = document.getElementById("di-targets");
  var promptEl = document.getElementById("di-prompt");
  var sendBtn = document.getElementById("di-send");
  var statusEl = document.getElementById("di-status");
  var jobsEl = document.getElementById("di-jobs");
  var curTarget = "gemini";
  var curOwner = "any";
  var pollTimer = null;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }

  function targetLabel(t) {
    if (t === "gemini") return "제미나이";
    if (t === "hermes") return "헤르메스";
    if (t === "ticket") return "대기 티켓";
    return t || "기타";
  }

  function statusLabel(st) {
    if (st === "running") return "진행 중";
    if (st === "done") return "완료";
    if (st === "failed") return "실패";
    if (st === "timeout") return "시간 초과";
    return st || "미확인";
  }

  function setStatus(msg, isErr) {
    if (!statusEl) return;
    statusEl.textContent = msg || "";
    statusEl.style.color = isErr ? "#b3261e" : "";
  }

  if (targetsEl) {
    targetsEl.addEventListener("click", function (e) {
      var btn = e.target.closest("button[data-di-target]");
      if (!btn) return;
      curTarget = btn.getAttribute("data-di-target") || "gemini";
      curOwner = btn.getAttribute("data-di-owner") || "any";
      var all = targetsEl.querySelectorAll("button[data-di-target]");
      for (var i = 0; i < all.length; i++) {
        all[i].classList.toggle("on", all[i] === btn);
        all[i].setAttribute("aria-pressed", all[i] === btn ? "true" : "false");
      }
    });
  }

  function renderJobs(jobs) {
    if (!jobsEl) return;
    if (!jobs || !jobs.length) {
      jobsEl.innerHTML = '<div class="di-empty">최근 직통 지시 기록이 없어요.</div>';
      return false;
    }
    var hasRunning = false;
    var html = "";
    for (var i = 0; i < jobs.length; i++) {
      var j = jobs[i] || {};
      if (j.status === "running") hasRunning = true;
      var out = String(j.out || "").trim();
      var err = String(j.err || "").trim();
      var preview = out ? out.split("\n").slice(-3).join(" / ") : (err ? err.split("\n").slice(-2).join(" / ") : "");
      if (preview.length > 140) preview = preview.slice(0, 140) + "…";
      html += '<div class="di-job">'
        + '<div class="di-job-top">'
        + '<span class="di-badge">' + esc(targetLabel(j.target)) + '</span>'
        + '<span class="di-st di-st-' + esc(j.status || "") + '">' + esc(statusLabel(j.status)) + '</span>'
        + '<span class="di-ts">' + esc((j.ts || "").replace("T", " ").slice(5, 16)) + '</span>'
        + '</div>'
        + '<div class="di-job-p">' + esc(j.prompt || "") + '</div>'
        + (preview ? '<div class="di-job-out">' + esc(preview) + '</div>' : '')
        + '</div>';
    }
    jobsEl.innerHTML = html;
    return hasRunning;
  }

  function loadJobs() {
    fetch("/api/direct-instruct?limit=5&_t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.ok) return;
        var running = renderJobs(d.jobs || []);
        if (running && !pollTimer) {
          pollTimer = setInterval(loadJobs, 3000);
        } else if (!running && pollTimer) {
          clearInterval(pollTimer);
          pollTimer = null;
        }
      })
      .catch(function () {});
  }

  function submitInstruct() {
    var prompt = (promptEl && promptEl.value || "").trim();
    if (!prompt) {
      setStatus("지시 내용을 입력해 주세요.", true);
      if (promptEl) promptEl.focus();
      return;
    }
    if (sendBtn) sendBtn.disabled = true;
    setStatus("보내는 중…", false);
    var payload = { target: curTarget, prompt: prompt };
    if (curTarget === "ticket") payload.owner = curOwner;

    fetch("/api/direct-instruct", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json().then(function (d) { return { status: r.status, data: d }; }); })
      .then(function (res) {
        var d = res.data || {};
        if (!d.ok) {
          setStatus(d.error || ("전송 실패 (" + res.status + ")"), true);
          return;
        }
        if (promptEl) promptEl.value = "";
        setStatus(d.message || (targetLabel(curTarget) + "에게 지시를 보냈어요 (" + (d.id || "접수") + ")."), false);
        loadJobs();
      })
      .catch(function (err) {
        setStatus("전송 오류: " + ((err && err.message) || "연결 실패"), true);
      })
      .finally(function () {
        if (sendBtn) sendBtn.disabled = false;
      });
  }

  if (sendBtn) sendBtn.addEventListener("click", submitInstruct);
  if (promptEl) {
    promptEl.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        submitInstruct();
      }
    });
  }
  window.addEventListener("kr:soft-refresh", loadJobs);
  loadJobs();
})();
