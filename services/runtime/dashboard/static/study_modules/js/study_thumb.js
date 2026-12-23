/* study_thumb.js — PDF 썸네일 뒤로가기 버튼
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
(function(){
  /* 261220-S2105B: 요소·스타일·위치 읽기가 던져도 뒤로가기 동기화가 죽지 않게 한다 */
  function _try(fn,fb){try{var v=fn();return v===undefined?fb:v;}catch(e){return fb;}}
  var btn=_try(function(){return document.getElementById("thumbBackBtn");},null);
  if(!btn || !btn.style || !btn.addEventListener) return;
  function topVisible(){
    var found=null,bestZ=-1;
    var _els=_try(function(){return document.querySelectorAll("#reader.on, #focus.on, #run.on, #settings.on");},null);
    if(_els && _els.forEach) _els.forEach(function(el){
      if(!el) return;
      var st=_try(function(){return getComputedStyle(el);},null);
      if(st && st.display!=="none" && st.visibility!=="hidden"){
        var z=parseInt(st.zIndex||"0",10)||0;
        if(isFinite(z) && z>=bestZ){bestZ=z;found=el;}
      }
    });
    return found;
  }
  function bottomLift(){
    var lift=0;
    ["#fcBottom", ".run-bottom", ".pdf-nav", "#installBanner.show"].forEach(function(sel){
      var bar=null;
      try{ bar=document.querySelector(sel); }catch(e){ return; }
      if(!bar) return;
      var host=bar.closest?_try(function(){return bar.closest("#focus,#run,#reader");},null):null;
      if(host && !(host.classList && host.classList.contains("on"))) return;
      var st=_try(function(){return getComputedStyle(bar);},null);
      if(!st || st.display==="none"||st.visibility==="hidden"||st.opacity==="0") return;
      var r=bar.getBoundingClientRect?_try(function(){return bar.getBoundingClientRect();},null):null;
      var ih=(typeof innerHeight==="number" && isFinite(innerHeight))?innerHeight:0;
      if(r && isFinite(r.height) && isFinite(r.bottom) && isFinite(r.top) && r.height>0 && ih>0 && r.bottom>ih-8) lift=Math.max(lift, ih-r.top+10);
    });
    return lift;
  }
  function sync(){
    var on=!!_try(topVisible,null);
    _try(function(){btn.style.display=on?"inline-flex":"none";});
    var lift=on?(_try(bottomLift,0)||0):0;
    if(!isFinite(lift) || lift<0) lift=0;
    _try(function(){btn.style.bottom=lift?(lift+"px"):"";});
  }
  _try(function(){btn.addEventListener("click",function(){
    var top=_try(topVisible,null);
    if(!top || !top.querySelector) return;
    var lawSec=_try(function(){return top.querySelector("[data-law-toc-key]");},null);
    if(lawSec){
      var tocBtn=_try(function(){return top.querySelector('[data-act="law-unit-toc"]');},null);
      if(tocBtn && tocBtn.click){ _try(function(){tocBtn.click();}); return; }
    }
    var backBtn=_try(function(){return top.querySelector('[data-act="settings-close"], [data-act="rd-close"], [data-act="focus-close"], [data-act="run-close"], .ibtn[aria-label="닫기"], .close');},null);
    if(backBtn && backBtn.click){ _try(function(){backBtn.click();}); return; }
    /* 261220-1496: 화면은 on 클래스로 열리므로 open이 아니라 on을 지워야 닫힌다 */
    if(top.classList && top.classList.remove){ _try(function(){top.classList.remove("on");}); _try(function(){top.classList.remove("open");}); }
    sync();
  });});
  setInterval(sync, 250);
})();
