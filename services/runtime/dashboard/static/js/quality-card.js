/* muse2 내용 품질 숫자 카드 (2026-12-13)
   매일 아침 재어 쌓는 기록을 협업 홈에서 한눈에 보여 준다.
   어제 기록과 비교해 좋아졌는지 나빠졌는지 화살표로 적고,
   기록이 없는 날은 없다고 정직하게 적는다. */
(function () {
  "use strict";
  var KEY = "qualityFoldV1";

  function pct(v) {
    return (v === null || v === undefined || isNaN(v)) ? "기록 없음" : Math.round(v * 100) + "%";
  }
  function dayKst(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return "";
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(d);
  }
  function todayKst() {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(new Date());
  }
  function yesterdayKst() {
    var d = new Date(Date.now() - 86400000);
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul" }).format(d);
  }
  function arrow(now, before, lowerGood, unit) {
    if (now === null || now === undefined || before === null || before === undefined || isNaN(now) || isNaN(before)) {
      return { mark: "·", text: "비교 기록 없음", cls: "same" };
    }
    var diff = now - before;
    if (Math.abs(diff) < 0.0005) return { mark: "→", text: "어제와 같음", cls: "same" };
    var good = lowerGood ? diff < 0 : diff > 0;
    var shown = unit === "%" ? Math.abs(Math.round(diff * 100)) + "%p" : Math.abs(diff) + unit;
    return {
      mark: diff > 0 ? "↑" : "↓",
      text: "어제보다 " + shown + (good ? " 좋아짐" : " 나빠짐"),
      cls: good ? "good" : "bad"
    };
  }

  function metric(label, value, sub, cmp) {
    return '<div class="q-metric"><div class="q-label">' + label + '</div>' +
      '<div class="q-value">' + value + '</div>' +
      '<div class="q-sub">' + sub + '</div>' +
      '<div class="q-cmp ' + cmp.cls + '"><span aria-hidden="true">' + cmp.mark + '</span> ' + cmp.text + '</div></div>';
  }

  function render(sec, records) {
    var body = sec.querySelector(".q-body");
    if (!records.length) {
      body.innerHTML = '<div class="q-empty">아직 품질 기록이 없어요. 매일 아침 7시 50분에 재어 쌓아요.</div>';
      return;
    }
    var latest = records[records.length - 1];
    var latestDay = dayKst(latest["기록시각"]);
    var yday = yesterdayKst();
    var before = null;
    for (var i = records.length - 2; i >= 0; i--) {
      if (dayKst(records[i]["기록시각"]) === yday) { before = records[i]; break; }
    }
    if (!before && records.length > 1) before = records[records.length - 2];

    var note = "";
    if (latestDay !== todayKst()) {
      note = '<div class="q-note">오늘 기록은 아직 없어요. 마지막 기록은 ' + latestDay + '이에요.</div>';
    }
    if (!before) {
      note += '<div class="q-note">어제 기록이 없어 비교할 수 없어요. 내일부터 화살표로 보여 줘요.</div>';
    }

    body.innerHTML = note + '<div class="q-grid">' +
      metric("미분류", pct(latest["미분류비율"]),
        (latest["미분류"] ?? "기록 없음") + "건 / 화면 " + (latest["화면항목"] ?? "기록 없음") + "건",
        arrow(latest["미분류비율"], before && before["미분류비율"], true, "%")) +
      metric("중복으로 접힌 것", pct(latest["중복비율"]),
        (latest["중복으로접힌건수"] ?? "기록 없음") + "건 / 수집 " + (latest["수집"] ?? "기록 없음") + "건",
        arrow(latest["중복비율"], before && before["중복비율"], true, "%")) +
      metric("요약 있는 것", pct(latest["요약비율"]),
        (latest["요약있는항목"] ?? "기록 없음") + "건 / 화면 " + (latest["화면항목"] ?? "기록 없음") + "건",
        arrow(latest["요약비율"], before && before["요약비율"], false, "%")) +
      metric("조회 실패", (latest["조회실패수"] ?? "기록 없음") + "건",
        "주요 후보 " + (latest["주요후보"] ?? "기록 없음") + "건",
        arrow(latest["조회실패수"], before && before["조회실패수"], true, "건")) +
      '</div>' +
      '<div class="q-foot">매일 아침 7시 50분에 같은 방식으로 재어요. 마지막 기록 ' + latestDay + '.</div>';
  }

  function setup() {
    var pane = document.getElementById("pane-home");
    if (!pane || document.getElementById("quality-sec")) return;
    var sec = document.createElement("section");
    sec.id = "quality-sec";
    sec.className = "fold-card quality-card";
    sec.innerHTML = '<h2>내용 품질 <span class="count">뉴스 숫자 네 가지</span><span class="spacer"></span></h2>' +
      '<div class="q-body"><div class="q-empty">품질 기록을 불러오는 중이에요.</div></div>';
    var blocked = document.getElementById("blocked-line");
    if (blocked && blocked.parentNode === pane) blocked.after(sec);
    else pane.insertBefore(sec, pane.firstChild);

    var folded = false;
    try { folded = localStorage.getItem(KEY) === "1"; } catch (e) {}
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fold-btn";
    function paint() {
      sec.classList.toggle("folded", folded);
      btn.textContent = folded ? "펼치기" : "접기";
      btn.setAttribute("aria-expanded", folded ? "false" : "true");
    }
    btn.addEventListener("click", function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      folded = !folded;
      try { localStorage.setItem(KEY, folded ? "1" : "0"); } catch (e) {}
      paint();
    });
    sec.querySelector("h2").appendChild(btn);
    paint();

    fetch("/data/news_quality_log.jsonl", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("no record"); return r.text(); })
      .then(function (text) {
        var records = text.split("\n").filter(function (l) { return l.trim(); })
          .map(function (l) { try { return JSON.parse(l); } catch (e) { return null; } })
          .filter(Boolean);
        render(sec, records);
      })
      .catch(function () { render(sec, []); });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();
})();
