/* ===== 36-cockpit-home.js — 261221-INV-COCKPIT-UI 4단계 의사결정 조종석 홈 =====
   기본값 INVEST_COCKPIT_V1=0 (꺼짐): 기존 화면을 전혀 건드리지 않는다.
   켜는 법: 주소에 ?cockpit=1 또는 localStorage INVEST_COCKPIT_V1=1.
   끄는 법: ?cockpit=0 또는 localStorage INVEST_COCKPIT_V1=0 (즉시 기존 탭 복귀).
   READ_ONLY: 주문·매매 실행 없음, 새 API 호출 없음. 기존 탭(go)으로만 이동한다.
   스냅샷(INV-COCKPIT-SNAP) 연결 전이라 수치는 만들지 않고 단계 안내만 보여준다. */
(function () {
  "use strict";
  var STEPS = [
    { n: "1단계", title: "시장 체온", desc: "환율·지수·오늘 일정부터 1분 확인", tab: "news", cta: "뉴스·일정 보기" },
    { n: "2단계", title: "전략·거부권", desc: "종목별 전략 태그와 하드 거부권 먼저", tab: "strategy", cta: "전략·자산 보기" },
    { n: "3단계", title: "차트·합의", desc: "행동 후보 1~2개만 차트와 찬반 확인", tab: "chart", cta: "실전 차트 보기" },
    { n: "4단계", title: "결정·복기", desc: "관망·분할·보류 사유를 기록해 복기", tab: "record", cta: "교재·복기 보기" }
  ];
  var MAIN_TABS = [
    { name: "오늘의 결정", tab: "home" },
    { name: "실전 차트", tab: "chart" },
    { name: "전략·자산", tab: "strategy" },
    { name: "교재·복기", tab: "record" }
  ];
  function cockpitEnabled() {
    try {
      var q = new URLSearchParams(window.location.search || "");
      if (q.get("cockpit") === "1") return true;
      if (q.get("cockpit") === "0") return false;
      return window.localStorage && window.localStorage.getItem("INVEST_COCKPIT_V1") === "1";
    } catch (e) { return false; }
  }
  function esc(s) {
    if (typeof s === "number" && isFinite(s)) s = String(s); if (typeof s !== "string") return "";
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function drawerHtml() {
    var tabs = [];
    try { tabs = (typeof TABS !== "undefined" && Array.isArray(TABS)) ? TABS.slice() : []; } catch (e) { tabs = []; }
    tabs = tabs.filter(function (t) { return t && typeof t === "object" && typeof t.id === "string" && t.id.trim() && typeof t.name === "string" && t.name.trim(); }); /* 261221-2104B 깨진 서랍 항목이 조종석 홈을 죽임 방지, 투자판단 아님 */
    tabs.push({ id: "set", name: "설정", icon: "⚙️" });
    return tabs.map(function (t) {
      return '<button type="button" data-cockpit-tab="' + esc(t.id) + '" style="min-height:44px;padding:8px 10px;border:1px solid var(--line);border-radius:10px;background:var(--ghost-bg);color:var(--tx);font:inherit;font-size:13px;font-weight:700;cursor:pointer">' + esc(t.icon || "") + " " + esc(t.name) + "</button>";
    }).join("");
  }
  function cockpitHtml() {
    var steps = STEPS.map(function (s) {
      return '<section style="min-width:0;border:1px solid var(--line);border-radius:12px;padding:12px;background:var(--card)">'
        + '<div style="font-size:12px;font-weight:800;color:var(--acc)">' + esc(s.n) + " · " + esc(s.title) + "</div>"
        + '<p style="margin:6px 0 10px;font-size:13px;line-height:1.5;color:var(--dim);word-break:keep-all">' + esc(s.desc) + "</p>"
        + '<button type="button" data-cockpit-tab="' + esc(s.tab) + '" style="min-height:44px;width:100%;padding:8px;border:0;border-radius:10px;background:var(--acc);color:#fff;font:inherit;font-size:13px;font-weight:800;cursor:pointer">' + esc(s.cta) + "</button></section>";
    }).join("");
    var main = MAIN_TABS.map(function (t) {
      return '<button type="button" data-cockpit-tab="' + esc(t.tab) + '" style="flex:1 1 0;min-width:0;min-height:44px;padding:8px 2px;border:1px solid var(--line);border-radius:10px;background:var(--ghost-bg);color:var(--tx);font:inherit;font-size:12.5px;font-weight:800;cursor:pointer;word-break:keep-all">' + esc(t.name) + "</button>";
    }).join("");
    return '<div id="cockpitHome" style="box-sizing:border-box;max-width:100%;margin:0 0 14px;padding:14px;border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--tx)">'
      + '<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;justify-content:space-between"><strong style="font-size:16px">🧭 오늘의 결정 조종석</strong><span style="font-size:12px;color:var(--dim)">10분 4단계 · READ_ONLY</span></div>'
      + '<p style="margin:6px 0 10px;font-size:13px;line-height:1.5;color:var(--dim)">시장 체온 → 전략·거부권 → 차트·합의 → 결정·복기 순서로만 봅니다. 수치는 스냅샷 연결 전이라 만들지 않습니다.</p>'
      + '<nav aria-label="주력 4탭" style="display:flex;gap:6px;margin:0 0 10px">' + main + "</nav>"
      + '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(150px,100%),1fr));gap:8px">' + steps + "</div>"
      + '<details style="margin-top:10px"><summary style="min-height:44px;display:flex;align-items:center;font-size:13px;font-weight:800;cursor:pointer">☰ 도구 서랍 (기존 탭 전부)</summary>'
      + '<div style="display:flex;flex-wrap:wrap;gap:6px;padding:8px 0 2px">' + drawerHtml() + "</div></details></div>";
  }
  function mountCockpit() {
    if (!cockpitEnabled()) return false;
    try {
      var view = document.getElementById("view");
      if (!view || document.getElementById("cockpitHome")) return false;
      var tab = (typeof INV !== "undefined" && INV.S) ? INV.S.tab : "home";
      if (tab !== "home") return false;
      var wrap = document.createElement("div");
      wrap.innerHTML = cockpitHtml();
      view.insertBefore(wrap.firstChild, view.firstChild);
      view.querySelectorAll("[data-cockpit-tab]").forEach(function (b) {
        b.onclick = function () { if (typeof go === "function") go(b.getAttribute("data-cockpit-tab")); };
      });
      return true;
    } catch (e) { return false; }
  }
  window.INVEST_COCKPIT_V1 = cockpitEnabled() ? 1 : 0;
  window.cockpitHtml = cockpitHtml;
  window.cockpitEnabled = cockpitEnabled;
  window.mountCockpit = mountCockpit;
  if (cockpitEnabled() && typeof document !== "undefined") {
    document.addEventListener("DOMContentLoaded", function () {
      mountCockpit();
      /* 탭을 오가며 홈으로 돌아올 때 다시 붙인다(기존 render는 건드리지 않음). */
      setInterval(mountCockpit, 800);
    });
  }
})();
