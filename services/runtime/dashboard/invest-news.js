/* 261218-03 내 종목 뉴스 + 타점 시그널 모듈.
   본 파일(invest2.html)은 이 스크립트를 불러오는 한 줄만 늘린다.
   데이터: /invest_news.json (~/invest/invest_news.py 가 읽기 전용으로 생성) */
(function () {
  "use strict";
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>\"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function ensureHost() {
    var host = document.getElementById("investNews");
    if (host) return host;
    host = document.createElement("div");
    host.id = "investNews";
    var wrap = document.querySelector(".wrap") || document.body;
    wrap.appendChild(host);
    return host;
  }
  function chip(txt, accent) {
    return '<span style="display:inline-block;padding:1px 7px;margin:0 4px 2px 0;border-radius:999px;'
      + 'font-size:11px;font-weight:700;white-space:nowrap;'
      + (accent
        ? 'background:var(--accent-bg,#e8f2ec);color:var(--accent,#2f6b4f)'
        : 'background:var(--soft,#f1ece1);color:var(--muted,#5f5b53)')
      + '">' + esc(txt) + "</span>";
  }
  function render(d) {
    var host = ensureHost();
    var c = d.counts || {};
    var news = d.my_news || [];
    var sigs = d.signals || [];
    var h = "";
    /* 내 종목 뉴스 */
    h += '<div class="card"><h2>내 종목 뉴스 <span class="hint">오늘 '
      + esc(c.matched_today != null ? c.matched_today : news.length) + "건 · 보유 "
      + esc(c.held_unique || 0) + "종목+관심</span></h2>";
    if (news.length) {
      h += news.slice(0, 15).map(function (n) {
        var chips = (n.symbols || []).map(function (s) { return chip(s.name, true); }).join("");
        if (n.tap) chips += chip("타점", false);
        var title = esc(n.title);
        var inner = n.url
          ? '<a href="' + esc(n.url) + '" target="_blank" rel="noopener" style="color:var(--ink,#1a1a1d);text-decoration:none;overflow-wrap:anywhere">' + title + "</a>"
          : '<span style="overflow-wrap:anywhere">' + title + "</span>";
        return '<div style="padding:8px 0;border-bottom:1px solid var(--line,#e9e4d9);font-size:13px;line-height:1.5">'
          + chips + "<br>" + inner
          + '<div class="muted" style="margin-top:2px">' + esc(n.when) + " KST</div></div>";
      }).join("");
    } else {
      h += '<div class="muted" style="padding:10px 0">오늘 피드에서 보유·관심 종목과 닿은 뉴스가 없어요.</div>';
    }
    h += '<div class="muted" style="margin-top:8px">오늘 판정 '
      + esc(c.judge_today_total || 0) + "건(피드 보냄 " + esc(c.feed_today_send != null ? c.feed_today_send : c.judge_today_send || 0)
      + "건) 중 내 종목이 걸린 것만 골랐어요. 기준 " + esc(String(d.updated || "").replace("T", " ").slice(0, 16)) + "</div></div>";
    /* 타점 시그널 */
    h += '<div class="card"><h2>타점 시그널 <span class="hint">최근 48시간 '
      + esc(sigs.length) + "종목 · 오늘 타점 " + esc(c.tap_today || 0) + "건</span></h2>";
    if (sigs.length) {
      h += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:9px">'
        + sigs.map(function (s) {
          function kv(label, v) {
            return '<div style="background:var(--soft,#f1ece1);border-radius:9px;padding:6px 8px;min-width:0">'
              + '<small style="display:block;font-size:10.5px;color:var(--muted,#5f5b53);font-weight:700">' + label + "</small>"
              + '<b style="font-size:13px;overflow-wrap:anywhere">' + esc(v || "원문에 없음") + "</b></div>";
          }
          return '<div style="border:1px solid var(--line,#e9e4d9);border-radius:12px;padding:10px;min-width:0">'
            + '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap">'
            + "<b>" + esc(s.name) + "</b>" + chip(s.related_only ? "관련 종목" : "직접 언급", s.related_only)
            + "</div>"
            + '<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:8px">'
            + kv("방향", s.direction) + kv("진입가", s.entry) + kv("목표가(TP)", s.tp) + kv("손절가(SL)", s.sl)
            + "</div>"
            + '<div style="font-size:12.5px;margin-top:8px;overflow-wrap:anywhere">' + esc(s.title) + "</div>"
            + '<div class="muted" style="margin-top:3px">' + esc(s.when) + " KST · " + esc(s.why || "") + "</div>"
            + "</div>";
        }).join("") + "</div>";
    } else {
      h += '<div class="muted" style="padding:10px 0">최근 48시간 안에 내 종목과 닿은 타점 신호가 없어요. 없는 신호는 만들지 않아요.</div>';
    }
    h += '<div class="muted" style="margin-top:8px">' + esc(d.note || "")
      + " 참고용이지 매수·매도 지시가 아니에요.</div></div>";
    host.innerHTML = h;
  }
  function load() {
    fetch("/invest_news.json?t=" + Date.now(), { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(function () {
        ensureHost().innerHTML = '<div class="card"><h2>내 종목 뉴스</h2>'
          + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>'
          + '<div class="card"><h2>타점 시그널</h2>'
          + '<div class="muted">불러오기 실패 — 자료를 읽지 못했어요.</div></div>';
      });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", load);
  else load();
})();
