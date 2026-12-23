/* study_boot.js — 부팅: 보기 불러오기 → 탭·홈·자료실 첫 렌더
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
(function boot() {
  function _step(fn) { try { if (typeof fn === "function") fn(); } catch (e) {} }
  /* 261220-S2201B: 첫 칸 제거가 던져도 탭·홈 첫 렌더까지 멈추지 않게 한다 */
  _step(function () { var sk=document.getElementById("studySkeleton"); if(sk && sk.remove) sk.remove(); });
  _step(function () { loadView(); });
  _step(function () {
    if (typeof RD === "undefined" || !RD || typeof RD !== "object") return;
    RD.theme = (typeof store === "function" && store("study.mdtheme")) || "white";
    RD.fontSize = (typeof store === "function" && store("study.mdfont")) || "normal";
    if (typeof applyTheme === "function") applyTheme(RD.theme);
  });
  _step(function () { renderTabs(); });
  _step(function () { renderHome(); });
  /* AA027: 자료실 목록(333KB)은 첫 화면이 그려진 뒤로 미룹니다.
     첫 진입·탭 전환이 이 요청과 대역폭을 다투지 않게 하고, 화면을 놀리는 시간에 받습니다. */
  var _libLater = function () { try { if (typeof loadLibrary === "function") loadLibrary(false); } catch (e) {} };
  var _libStart = function () {
    try {
      if (window.requestIdleCallback) requestIdleCallback(_libLater, { timeout: 3000 });
      else _libLater();
    } catch (e) { _libLater(); }
  };
  setTimeout(_libStart, 500);
  setInterval(function () { if (!document.hidden) _step(function () { loadLibrary(false); }); }, 300000);
  _step(function () { window.addEventListener("resize", function () {
    _step(function () {
      if (typeof RD !== "undefined" && RD && RD.type === "pdf" && RD.doc && typeof renderPdfPage === "function") renderPdfPage();
    });
  }); });
})();
(function(){try{var cur="";var ss=document.querySelectorAll("script[src]")||[];for(var i=0;i<ss.length;i++){var m=String((ss[i]&&ss[i].src)||"").match(/study_handle\.js\?v=([a-z0-9]+)/);if(m)cur=m[1];}if(!cur)return;function check(){try{if(document.hidden||typeof fetch!=="function")return;var r=fetch("/study-app/",{cache:"no-store",credentials:"same-origin"});if(!r||typeof r.then!=="function")return;r.then(function(r2){return r2.text();}).then(function(t){var m=String(t||"").match(/study_handle\.js\?v=([a-z0-9]+)/);if(m&&m[1]!==cur){try{if(sessionStorage.getItem("study.ver")===m[1])return;sessionStorage.setItem("study.ver",m[1]);}catch(e){}try{location.reload();}catch(e){}}}).catch(function(){});}catch(e){}}document.addEventListener("visibilitychange",check);setInterval(check,600000);}catch(e){}})();
/* 261220-1854D */
