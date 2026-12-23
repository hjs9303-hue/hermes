/* muse2 숫자 중복 합치기 (2026-12-13)
   숫자 요약과 작업 통계를 한 카드로 합치고, 자세한 통계는 접어 둔다.
   작업관리 맨 위에 오래 기다리는 일, 주인 없는 일, 결정이 필요한 일을 먼저 보여 준다.
   기존 화면 기능은 건드리지 않고 얹는 층으로만 붙인다. */
(function () {
  "use strict";

  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function waitMin(item, now) {
    var t = item && item.created ? Date.parse(item.created) : NaN;
    if (isNaN(t)) return -1;
    return Math.floor(((now || Date.now()) - t) / 60000);
  }
  function waitLabel(min) {
    if (min < 0) return "시각 기록 없음";
    if (min < 60) return min + "분째 기다림";
    var h = Math.floor(min / 60);
    if (h < 24) return h + "시간째 기다림";
    return Math.floor(h / 24) + "일째 기다림";
  }
  function ownerLabel(item) {
    var name = clean(item.owner_kr || item.owner || "");
    name = name.replace(/\s*\([^)]*\)\s*$/, "");
    return name || "주인 없음";
  }

  /* 먼저 볼 일 나누기
     오래 기다리는 일: 아직 시작 전인데 두 시간 넘게 기다린 일
     주인 없는 일: 아직 아무도 가져가지 않은, 시작 전인 일
     결정이 필요한 일: 보류로 멈춘 일과 제목에 승인·결정이 적힌 일 */
  function categorize(items, now) {
    var open = (items || []).filter(function (x) {
      return x && (x.lifecycle === "대기" || x.lifecycle === "보류");
    });
    function byOldest(a, b) { return waitMin(b, now) - waitMin(a, now); }
    var old = open.filter(function (x) {
      return x.lifecycle === "대기" && waitMin(x, now) >= 120;
    }).sort(byOldest);
    /* 261222-BOARD-FIX1: 같은 일이 두 칸에 겹쳐 보이지 않게 앞 칸에 나온 일은 뺀다 */
    var seen = {};
    old.forEach(function (x) { seen[x.rel || x.uid || x.title] = 1; });
    var unclaimed = open.filter(function (x) {
      return x.lifecycle === "대기" && !clean(x.claimed_by) && !seen[x.rel || x.uid || x.title];
    }).sort(byOldest);
    unclaimed.forEach(function (x) { seen[x.rel || x.uid || x.title] = 1; });
    var decision = open.filter(function (x) {
      return (x.lifecycle === "보류" || /승인|결정/.test(String(x.title || ""))) && !seen[x.rel || x.uid || x.title];
    }).sort(byOldest);
    return { old: old, unclaimed: unclaimed, decision: decision };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { categorize: categorize, waitMin: waitMin, waitLabel: waitLabel };
    return;
  }

  /* ---- 숫자 요약과 작업 통계 합치기 ---- */
  function hideDuplicateStats() {
    var stats = document.getElementById("home-stats");
    if (!stats) return;
    stats.querySelectorAll(".sc").forEach(function (card) {
      var h4 = card.querySelector("h4");
      /* 오늘의 처리는 핵심 숫자와 같은 대기·진행 수를 다시 보여 주므로 숨긴다 */
      if (h4 && clean(h4.textContent) === "오늘의 처리") card.style.display = "none";
    });
  }

  function mergeNumbers() {
    var kpi = document.getElementById("home-kpi");
    var stats = document.getElementById("home-stats");
    if (!kpi || !stats) return;
    var kpiSec = kpi.closest("section");
    var statsSec = stats.closest("section");
    if (!kpiSec || !statsSec || kpiSec === statsSec) { hideDuplicateStats(); return; }
    if (kpiSec.dataset.numbersMerged) { hideDuplicateStats(); return; }
    kpiSec.dataset.numbersMerged = "1";

    var detail = document.createElement("details");
    detail.className = "num-detail";
    var summary = document.createElement("summary");
    summary.innerHTML = "<span>자세한 통계 보기</span><span class=\"num-detail-state\">펼치기</span>";
    detail.appendChild(summary);
    detail.appendChild(stats); /* 기존 집계가 그대로 이 자리로 들어온다 */
    detail.addEventListener("toggle", function () {
      var state = summary.querySelector(".num-detail-state");
      if (state) state.textContent = detail.open ? "접기" : "펼치기";
    });
    kpiSec.appendChild(detail);

    var note = document.createElement("div");
    note.className = "num-note";
    note.textContent = "핵심 숫자만 먼저 보여요. 자세한 통계는 아래를 눌러 접어 봐요.";
    kpiSec.insertBefore(note, detail);

    /* 빈 작업 통계 카드는 숨긴다. 지우지 않아 되돌리기 쉽다. */
    statsSec.style.display = "none";
    statsSec.dataset.numbersMergedInto = "숫자 요약";
    hideDuplicateStats();
  }

  /* ---- 261215-202: 오늘의 변화 한 줄 ---- */
  function ensureDailyCss() {
    if (document.getElementById("home-change-css")) return;
    var st = document.createElement("style");
    st.id = "home-change-css";
    st.textContent = [
      "#home-change{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin:8px 0 0;padding:9px 12px;",
      "border:1px solid var(--border,#e6e2d8);border-left:3px solid #8a8578;border-radius:12px;",
      "background:var(--panel,#fff);font-size:12.5px;line-height:1.5;color:#4c473c;word-break:keep-all}",
      "#home-change b{font-size:13px;color:#332f28}",
      "#home-change.is-good{border-left-color:#2d7a4f;background:#f4faf5;color:#245c3d}",
      "#home-change.is-bad{border-left-color:#b3261e;background:#fdf5f3;color:#7a2e20}",
      "#home-change.is-stale{border-left-color:#b7791f;background:#fffaf0;color:#7a5410}",
      'html[data-ds-theme="dark"] #home-change,html[data-theme="dark"] #home-change{background:#20201d;border-color:#3a3833;color:#cfc9bb}',
      'html[data-ds-theme="dark"] #home-change b,html[data-theme="dark"] #home-change b{color:#e6e0d2}',
      "@media (max-width:560px){#home-change{font-size:12px;padding:8px 10px}}"
    ].join("");
    document.head.appendChild(st);
  }

  /* ---- 작업관리 맨 위 먼저 볼 일 ---- */
  /* 261222-BOARD-FIX1: 내부 표기(exec·파일명·uid)는 화면 제목에서 쉬운 말로 바꾼다 */
  function cleanTitle(s) {
    return clean(s)
      .replace(/queue_board\.py/gi, "작업판").replace(/queue\.db/gi, "작업 기록")
      .replace(/\bexec\b/gi, "자동 실행").replace(/\buid\b/gi, "고유 이름")
      .replace(/[\w.-]+\.(py|js|html|json|md|css|sh)\b/gi, "관련 파일");
  }
  function reasonLabel(item) {
    if (Number(item.retry_count) >= 3) return "반납 " + item.retry_count + "회로 자동 배정 멈춤";
    var r = cleanTitle(item.hold_reason || "");
    if (r) return r.slice(0, 40);
    if (item.resume_after) return "다시 볼 날 " + String(item.resume_after).slice(0, 10);
    return "";
  }
  function itemRow(item, now) {
    var reason = reasonLabel(item);
    return "<button type=\"button\" class=\"first-item\" data-rel=\"" + esc(item.rel || "") + "\">" +
      "<span class=\"first-title\">" + esc(cleanTitle(item.title) || "제목 없음") + "</span>" +
      "<span class=\"first-meta\">" + esc(ownerLabel(item)) + " · " + esc(waitLabel(waitMin(item, now))) + (reason ? " · " + esc(reason) : "") + "</span>" +
      "</button>";
  }
  function groupHtml(title, desc, list, now, tone) {
    var shown = list.slice(0, 3);
    var body = shown.length
      ? shown.map(function (x) { return itemRow(x, now); }).join("") +
        (list.length > shown.length
          ? "<div class=\"first-more\">아래 목록에 " + (list.length - shown.length) + "건 더 있어요</div>" : "")
      : "<div class=\"first-empty\">지금은 없어요</div>";
    return "<div class=\"first-group " + tone + "\">" +
      "<div class=\"first-head\"><b>" + esc(title) + "</b><span class=\"first-count\">" + list.length + "건</span></div>" +
      "<div class=\"first-desc\">" + esc(desc) + "</div>" + body + "</div>";
  }

  function renderFirst(box, data) {
    var items = [];
    ((data && data.columns) || []).forEach(function (col) {
      (col.items || []).forEach(function (x) { items.push(x); });
    });
    var now = Date.now();
    var groups = categorize(items, now);
    box.innerHTML =
      "<div class=\"first-top\"><b>먼저 볼 일</b><span>오래 기다리는 일, 주인 없는 일, 결정이 필요한 일을 맨 위에 모았어요</span></div>" +
      "<div class=\"first-grid\">" +
      groupHtml("오래 기다리는 일", "두 시간 넘게 시작을 기다린 일", groups.old, now, "is-old") +
      groupHtml("주인 없는 일", "아직 아무도 가져가지 않은 일", groups.unclaimed, now, "is-unclaimed") +
      groupHtml("결정이 필요한 일", "멈춰 있거나 승인·결정을 기다리는 일", groups.decision, now, "is-decision") +
      "</div>";
    box.querySelectorAll(".first-item").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var rel = btn.getAttribute("data-rel");
        var rows = document.querySelectorAll("#tasks-groups .tr[data-rel]");
        var target = null;
        rows.forEach(function (row) { if (row.getAttribute("data-rel") === rel) target = row; });
        if (target) {
          target.scrollIntoView({ behavior: "smooth", block: "center" });
          target.classList.add("first-flash");
          setTimeout(function () { target.classList.remove("first-flash"); }, 1600);
        }
      });
    });
  }

  var loading = false;
  function loadFirst(box) {
    if (loading) return;
    loading = true;
    fetch("/api/backlog", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("bad"); return r.json(); })
      .then(function (data) { renderFirst(box, data); })
      .catch(function () {
        box.innerHTML = "<div class=\"first-top\"><b>먼저 볼 일</b>" +
          "<span>지금은 불러오지 못했어요. 아래 목록을 봐 주세요.</span></div>";
      })
      .then(function () { loading = false; });
  }

  function setupFirst() {
    var groups = document.getElementById("tasks-groups");
    if (!groups || document.getElementById("tasks-first")) return;
    var box = document.createElement("div");
    box.id = "tasks-first";
    box.className = "tasks-first";
    box.innerHTML = "<div class=\"first-top\"><b>먼저 볼 일</b><span>불러오는 중이에요</span></div>";
    groups.parentNode.insertBefore(box, groups);
    loadFirst(box);
    setInterval(function () { loadFirst(box); }, 60000);
  }

  /* ---- 261215-202: 어제와 견줘 오늘 좋아졌는지 한 줄 ---- */
  function sign(n) { return (n > 0 ? "+" : "") + n; }
  function dayText(d) {
    var diff = Math.round((new Date(d.done_today ? d.date : d.date) - new Date(d.yesterday)) / 86400000);
    return diff === 1 ? "어제" : "직전 기록(" + d.yesterday + ")";
  }
  function dailyLine(d) {
    if (!d) return "오늘의 변화를 아직 계산하지 못했어요. 작업 자료를 다시 읽는 중이에요.";
    var parts = [];
    var cmp = dayText(d);
    if (d.has_yesterday) {
      parts.push("오늘 완료 " + d.done_today + "건 (" + cmp + " " + d.done_yesterday + "건, " + sign(d.done_delta) + ")");
      if (d.blocked_delta === null) parts.push("막힌 일 " + d.blocked_now + "건");
      else parts.push("막힌 일 " + d.blocked_now + "건 (" + sign(d.blocked_delta) + ")");
      if (d.decision_delta === null) parts.push("결정할 일 " + d.decision_now + "건");
      else parts.push("결정할 일 " + d.decision_now + "건 (" + sign(d.decision_delta) + ")");
      return parts.join(" · ");
    }
    parts.push("오늘 완료 " + d.done_today + "건");
    parts.push("막힌 일 " + d.blocked_now + "건");
    parts.push("결정할 일 " + d.decision_now + "건");
    return parts.join(" · ") + " — 어제 기록이 없어 변화는 내일부터 보여 드려요.";
  }
  function paintDaily(box, d, stale) {
    var tone = "";
    if (d && d.has_yesterday) {
      var good = (d.done_delta > 0 ? 1 : 0) + (d.blocked_delta < 0 ? 1 : 0) + (d.decision_delta < 0 ? 1 : 0);
      var bad = (d.done_delta < 0 ? 1 : 0) + (d.blocked_delta > 0 ? 1 : 0) + (d.decision_delta > 0 ? 1 : 0);
      tone = good > bad ? " is-good" : (bad > good ? " is-bad" : "");
    }
    box.className = "home-change" + tone + (stale ? " is-stale" : "");
    box.innerHTML = '<b>오늘의 변화</b><span>' + esc(dailyLine(d)) + '</span>';
    if (d && d.basis) box.title = d.basis;
  }
  function setupDailyChange() {
    ensureDailyCss();
    var pane = document.getElementById("pane-home");
    if (!pane) return;
    var box = document.getElementById("home-change");
    if (!box) {
      box = document.createElement("div");
      box.id = "home-change";
      box.className = "home-change";
      box.setAttribute("role", "status");
      box.setAttribute("aria-live", "polite");
      box.innerHTML = "<b>오늘의 변화</b><span>어제와 견줘 오늘 얼마나 나아졌는지 불러오는 중이에요.</span>";
      var blocked = document.getElementById("blocked-line");
      if (blocked && blocked.parentNode === pane) blocked.after(box);
      else pane.insertBefore(box, pane.firstChild);
    }
    if (box.dataset.dailyReady) return;
    box.dataset.dailyReady = "1";
    function load() {
      fetch("/api/backlog?compact=1", { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("bad"); return r.json(); })
        .then(function (data) {
          if (!data || data.loading || !data.daily) { paintDaily(box, data && data.daily, true); return; }
          paintDaily(box, data.daily, false);
        })
        .catch(function () { paintDaily(box, null, true); });
    }
    load();
    setInterval(load, 60000);
  }

  /* ---- 261216-52: 결정 패턴(지우님 승인/기각 낱말 빈도) + 자주 누르는 버튼 자동 정렬 ---- */
  function ensurePatternCss() {
    if (document.getElementById("home-pattern-css")) return;
    var st = document.createElement("style");
    st.id = "home-pattern-css";
    st.textContent = ".home-pattern{margin:8px 0 10px;padding:9px 11px;border:1px solid var(--border,#e6e2d8);border-radius:10px;font-size:12.5px;line-height:1.5}"
      + ".home-pattern>.pt{display:block;font-weight:700;font-size:12px;color:var(--muted,#6f6a60);margin-bottom:3px}"
      + ".home-pattern .pill{display:inline-block;margin:2px 5px 2px 0;padding:1px 7px;border-radius:9px;background:var(--panel2,#f4f1e9);font-size:11.5px}"
      + ".home-pattern .rc{display:block;color:var(--muted,#7a7468);font-size:11.5px;margin-top:3px}";
    document.head.appendChild(st);
  }
  function paintPattern(box, data) {
    if (!data || !data.ok) {
      box.innerHTML = '<b class="pt">결정 패턴</b><span>결정 기록을 아직 읽지 못했어요.</span>';
      return;
    }
    var pats = (data.patterns || []).map(function (p) {
      return '<span class="pill">' + esc(p.word) + " " + p.count + "</span>";
    }).join(" ");
    var rec = (data.recent || []).map(function (r) {
      return esc(r.date || "") + " " + esc(r.label || "") + " · " + esc(r.title || "");
    }).join(" / ");
    var head = '<b class="pt">결정 패턴</b>';
    var body = "승인 <b>" + (data.decided || 0) + "</b>건 · 기각 <b>" + (data.rejected || 0) + "</b>건"
      + (pats ? "<div style=\"margin:4px 0 0\">" + pats + "</div>" : "");
    box.innerHTML = head + "<span>" + body + "</span>"
      + (rec ? '<span class="rc">최근: ' + rec + "</span>" : "");
    if (data.act_counts) sortHomeActions(data.act_counts);
  }
  function sortHomeActions(counts) {
    var box = document.getElementById("home-actions");
    if (!box || box.dataset.sorted === "1") return;
    var btns = Array.prototype.slice.call(box.querySelectorAll("[data-home-act]"));
    if (btns.length < 2) return;
    var max = 0;
    btns.forEach(function (b) { var c = parseInt(counts[b.dataset.homeAct] || 0, 10) || 0; if (c > max) max = c; });
    if (!max) return;   /* 한 번도 안 눌렀으면 원래 순서 그대로 */
    btns.sort(function (a, b) {
      return (parseInt(counts[b.dataset.homeAct] || 0, 10) || 0) - (parseInt(counts[a.dataset.homeAct] || 0, 10) || 0);
    });
    btns.forEach(function (b) { box.appendChild(b); });
    box.dataset.sorted = "1";
    box.title = "자주 누른 버튼부터 보여 드려요";
  }
  function setupPattern() {
    var pane = document.getElementById("pane-home");
    if (!pane) return;
    var box = document.getElementById("home-pattern");
    if (!box) {
      box = document.createElement("div");
      box.id = "home-pattern";
      box.className = "home-pattern";
      box.setAttribute("role", "status");
      box.innerHTML = '<b class="pt">결정 패턴</b><span>불러오는 중이에요.</span>';
      var stats = document.getElementById("home-stats");
      if (stats && stats.parentNode === pane && stats.nextSibling) pane.insertBefore(box, stats.nextSibling);
      else pane.appendChild(box);
    }
    if (box.dataset.ready) return;
    box.dataset.ready = "1";
    ensurePatternCss();
    function load() {
      fetch("/api/decision-pattern", { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("bad"); return r.json(); })
        .then(function (d) { paintPattern(box, d); })
        .catch(function () { paintPattern(box, null); });
    }
    load();
    setInterval(load, 120000);
  }

  function setupAll() { mergeNumbers(); setupFirst(); setupDailyChange(); setupPattern(); }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setupAll);
  } else { setupAll(); }

  /* 집계가 다시 그려져도 중복 카드가 되살아나지 않게, 합치기도 놓치지 않게 본다 */
  var timer = null;
  var observer = new MutationObserver(function () {
    if (timer) return;
    timer = setTimeout(function () { timer = null; setupAll(); }, 150);
  });
  observer.observe(document.body, { childList: true, subtree: true });
})();
