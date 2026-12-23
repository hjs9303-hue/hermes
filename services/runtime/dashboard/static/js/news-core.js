/* 핵심 뉴스 맨 위 정리 층.
   핵심 뉴스를 분야별로 맨 위에 보여 주고, 나머지는 아래 목록에서 접어 본다. */
(function () {
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function mount() {
    var host = document.getElementById("news-feed");
    if (!host || document.getElementById("news-core")) return;
    var box = document.createElement("section");
    box.id = "news-core";
    box.className = "card";
    box.style.cssText = "margin:12px 0;padding:14px;border-radius:16px";
    box.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px">' +
      "<strong>핵심 뉴스</strong>" +
      '<button type="button" class="btn-action" id="news-core-fold">접기</button></div>' +
      '<p style="margin:6px 0;color:var(--muted,#666);font-size:14px">중요도 기준을 통과한 뉴스만 분야별로 모았어요. 중복과 미분류와 요약 없는 항목은 아래 전체 목록에서 접어 봐요.</p>' +
      '<div id="news-core-body">핵심 뉴스를 불러오는 중…</div>';
    var list = document.getElementById("news-feed-list");
    if (list && list.parentNode) list.parentNode.insertBefore(box, list);
    else host.appendChild(box);

    var folded = localStorage.getItem("newsCoreFold") === "1";
    var body = box.querySelector("#news-core-body");
    var btn = box.querySelector("#news-core-fold");
    function applyFold() {
      body.style.display = folded ? "none" : "";
      btn.textContent = folded ? "펼치기" : "접기";
    }
    btn.addEventListener("click", function () {
      folded = !folded;
      localStorage.setItem("newsCoreFold", folded ? "1" : "0");
      applyFold();
    });
    applyFold();

    fetch("/api/news/feed?scope=key&sort=importance")
      .then(function (r) { if (!r.ok) throw new Error("조회 실패"); return r.json(); })
      .then(function (data) {
        var items = (data.items || []).filter(function (i) {
          return i.summary && i.sector_label !== "미분류·기타";
        });
        if (!items.length) {
          body.innerHTML = "<p>지금은 기준을 통과한 핵심 뉴스가 없어요. 아래 전체 목록을 봐 주세요.</p>";
          return;
        }
        var groups = {};
        items.forEach(function (i) {
          (groups[i.sector_label] = groups[i.sector_label] || []).push(i);
        });
        var html = "";
        Object.keys(groups).forEach(function (sector) {
          html += '<h3 style="margin:12px 0 6px;font-size:15px">' + esc(sector) +
            " " + groups[sector].length + "건</h3>";
          groups[sector].slice(0, 5).forEach(function (i) {
            var trust = i.channel_trust != null ? " · 믿을정도 " + esc(i.channel_trust) : "";
            html += '<article style="padding:8px 0;border-top:1px solid var(--border,#ddd)">' +
              "<strong>" + esc(i.title) + "</strong>" +
              '<div style="font-size:12.5px;color:var(--muted,#666)">' + esc(i.channel_name) + trust + "</div>" +
              '<p style="margin:4px 0;font-size:14px">' + esc(i.summary) + "</p></article>";
          });
        });
        body.innerHTML = html;
      })
      .catch(function () {
        body.innerHTML = "<p>핵심 뉴스를 불러오지 못했어요. 아래 전체 목록은 그대로 볼 수 있어요.</p>";
      });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
