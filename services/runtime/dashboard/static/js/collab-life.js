/* 생활앱 탭 카드 (티켓 261217-9932)
   - 서버가 내려주는 모듈 목록(/api/life-modules)만 그린다. 모듈 파일을 더 넣으면 카드도 같이 늘어난다.
   - 값은 모두 textContent 로 넣는다(자료에 섞인 글자를 화면 코드로 읽지 않게).
   - 대비는 라이트/다크 모두 WCAG AA(4.5:1) 이상으로 맞췄다. */
(function () {
  "use strict";
  var API = "/api/life-modules";
  var wrap = document.getElementById("life-mods");
  if (!wrap) return;

  var sumEl = document.getElementById("life-sum");
  var btn = document.getElementById("life-refresh");
  var loading = false;
  var loadedAt = 0;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null && text !== "") n.textContent = String(text);
    return n;
  }

  function stateClass(s) {
    s = String(s || "");
    if (s === "ok" || s === "warn" || s === "unknown" || s === "error") return "st-" + s;
    return "st-";
  }

  function stateWord(s) {
    return ({ ok: "정상", warn: "확인", unknown: "자료 없음", error: "오류" })[String(s || "")] || "";
  }

  function linkBtn(l) {
    var a = el("a", "life-link");
    a.href = String(l.href || "#");
    a.textContent = String(l.label || "열기");
    if (l.hint) a.title = String(l.hint);
    return a;
  }

  function card(m) {
    var box = el("article", "life-card ");
    box.className = "life-card " + stateClass(m.state);
    box.setAttribute("data-mod", String(m.id || ""));

    var head = el("div", "life-card-head");
    head.appendChild(el("span", "life-ico", m.icon || "•"));
    head.appendChild(el("b", "life-title", m.title || m.id || "이름 없음"));
    var st = el("span", "life-state " + stateClass(m.state), stateWord(m.state));
    if (!stateWord(m.state)) st.textContent = "—";
    head.appendChild(st);
    box.appendChild(head);

    if (m.headline) box.appendChild(el("p", "life-headline", m.headline));

    if (m.facts && m.facts.length) {
      var fg = el("div", "life-facts");
      m.facts.slice(0, 6).forEach(function (f) {
        var cell = el("div", "life-fact " + stateClass(f.state));
        cell.appendChild(el("span", "lf-label", f.label));
        cell.appendChild(el("b", "lf-value", f.value));
        if (f.hint) cell.appendChild(el("span", "lf-hint", f.hint));
        fg.appendChild(cell);
      });
      box.appendChild(fg);
    }

    if (m.items && m.items.length) {
      var ul = el("ul", "life-items");
      m.items.slice(0, 7).forEach(function (it) {
        var li = el("li", "life-item " + stateClass(it.state));
        li.appendChild(el("span", "li-dot"));
        var txt = el("span", "li-text");
        txt.appendChild(document.createTextNode(String(it.text || "")));
        if (it.meta) txt.appendChild(el("em", "li-meta", it.meta));
        li.appendChild(txt);
        if (it.href) {
          var a = el("a", "li-go", "열기");
          a.href = String(it.href);
          li.appendChild(a);
        }
        ul.appendChild(li);
      });
      box.appendChild(ul);
    }

    if (m.links && m.links.length) {
      var row = el("div", "life-links");
      m.links.slice(0, 4).forEach(function (l) { row.appendChild(linkBtn(l)); });
      box.appendChild(row);
    }

    if (m.note || m.data_at || m.source) {
      var foot = el("p", "life-note");
      if (m.note) foot.appendChild(document.createTextNode(String(m.note)));
      if (m.data_at) {
        var tail = "자료 " + String(m.data_at).replace("T", " ").slice(5, 16);
        foot.appendChild(document.createTextNode((m.note ? " · " : "") + tail));
      }
      if (m.source) foot.title = String(m.source);
      box.appendChild(foot);
    }
    return box;
  }

  function setSum(txt) {
    if (sumEl) sumEl.textContent = txt;
  }

  function render(data) {
    wrap.textContent = "";
    var list = (data && data.modules) || [];
    if (!list.length) {
      wrap.appendChild(el("p", "life-empty", "아직 붙은 생활앱 모듈이 없어요. life_modules 폴더에 파일 하나를 넣으면 여기에 카드가 떠요."));
      return;
    }
    list.forEach(function (m) { wrap.appendChild(card(m)); });
  }

  function load(fresh) {
    if (loading) return;
    loading = true;
    setSum(fresh ? "새로 읽는 중…" : "불러오는 중…");
    var url = API + (fresh ? "?fresh=1" : "");
    fetch(url, { headers: { Accept: "application/json" }, cache: "no-store", credentials: "same-origin" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (d) {
        if (!d || d.ok !== true) throw new Error((d && d.error) || "응답 형식이 달라요");
        render(d);
        loadedAt = Date.now();
        var at = String(d.generated_at || "");
        var hhmm = at.length >= 16 ? at.slice(11, 16) : "";
        setSum((d.count || 0) + "개 모듈" + (hhmm ? " · " + hhmm + " 기준" : ""));
      })
      .catch(function (e) {
        wrap.textContent = "";
        wrap.appendChild(el("p", "life-empty", "생활앱 정보를 불러오지 못했어요. (" + e.message + ")"));
        setSum("불러오기 실패");
      })
      .then(function () { loading = false; });
  }

  window.renderLife = function () { load(false); };

  if (btn) btn.addEventListener("click", function () { load(true); });

  var tabs = document.getElementById("tabs");
  if (tabs) {
    tabs.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest(".tab") : null;
      if (b && b.getAttribute("data-tab") === "life") load(false);
    });
  }

  function paneOn() {
    var p = document.getElementById("pane-life");
    return !!(p && p.classList.contains("on"));
  }

  // 탭을 열 때마다 새로 읽는다(20초 캐시는 서버가 처리). 화면이 보이는 동안만 60초마다 갱신.
  setInterval(function () { if (paneOn() && Date.now() - loadedAt > 60000) load(false); }, 60000);

  if (location.hash === "#life" || paneOn()) load(false);
})();
