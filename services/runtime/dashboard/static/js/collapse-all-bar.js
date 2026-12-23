/* collapse-all-bar.js (261217-9934) - card accordion + expand/collapse all toolbar */
(function () {
  if (window.__collapseAllBarInit) return;
  window.__collapseAllBarInit = true;
  function getCards() {
    return Array.prototype.slice.call(document.querySelectorAll("section.card, article.card, div.card")).filter(function (c) {
      return c.querySelector("h2, h3, .ver, .sec-t");
    });
  }
  function setCard(card, collapsed) {
    Array.prototype.slice.call(card.children).slice(1).forEach(function (ch) { ch.style.display = collapsed ? "none" : ""; });
    card.setAttribute("data-collapsed", collapsed ? "1" : "0");
    var t = card.querySelector(".cab-toggle");
    if (t) t.textContent = collapsed ? "펼치기 ▸" : "접기 ▾";
  }
  function enhanceCard(card) {
    if (card.__cabEnhanced) return;
    var hdr = card.querySelector("h2, h3, .ver, .sec-t");
    if (!hdr) return;
    card.__cabEnhanced = true;
    var btn = document.createElement("button"); btn.type = "button"; btn.className = "cab-toggle"; btn.textContent = "접기 ▾";
    btn.style.cssText = "float:right;margin-left:8px;font-size:11.5px;padding:2px 8px;border-radius:6px;border:1px solid rgba(128,128,128,.4);background:transparent;color:inherit;cursor:pointer;opacity:.8;";
    btn.addEventListener("click", function (e) { e.stopPropagation(); setCard(card, card.getAttribute("data-collapsed") !== "1"); });
    hdr.appendChild(btn);
  }
  function mountBar() {
    var cards = getCards(); if (cards.length < 2) return;
    cards.forEach(enhanceCard);
    if (document.getElementById("cab-toolbar")) return;
    var bar = document.createElement("div"); bar.id = "cab-toolbar";
    bar.style.cssText = "display:flex;gap:6px;justify-content:flex-end;margin:6px 12px;font-size:12px;";
    var bCol = document.createElement("button"); bCol.type = "button"; bCol.textContent = "모두 접기";
    var bExp = document.createElement("button"); bExp.type = "button"; bExp.textContent = "모두 펼치기";
    [bCol, bExp].forEach(function (b) { b.style.cssText = "padding:4px 10px;border-radius:7px;border:1px solid rgba(128,128,128,.4);background:rgba(128,128,128,.08);color:inherit;cursor:pointer;"; });
    bCol.addEventListener("click", function () { getCards().forEach(function (c) { enhanceCard(c); setCard(c, true); }); });
    bExp.addEventListener("click", function () { getCards().forEach(function (c) { enhanceCard(c); setCard(c, false); }); });
    bar.appendChild(bCol); bar.appendChild(bExp);
    var host = document.querySelector("main") || document.body;
    host.insertBefore(bar, host.firstChild);
  }
  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", function () { mountBar(); setTimeout(mountBar, 700); }); }
  else { mountBar(); setTimeout(mountBar, 700); }
})();
