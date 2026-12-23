/* study_install.js — 홈 화면 설치 배너(iOS)
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
(function(){
  /* 261220-S2105A: 요소·환경 읽기가 던져도 배너 스크립트 전체가 죽지 않게 한다 */
  var b=null; try{ b=document.getElementById("installBanner"); }catch(e){}
  if(!b || !b.classList) return;
  var standalone=false;
  try{ standalone = !!(window.navigator && window.navigator.standalone === true); }catch(e){}
  try{ if(!standalone && typeof window.matchMedia==="function") standalone = !!window.matchMedia("(display-mode: standalone)").matches; }catch(e){}
  var dismissed = false; try{ dismissed = String(localStorage.getItem("study.installBanner")||"").trim().toLowerCase()==="no"; }catch(e){} /* 261221-416: 닫음값 공백·대문자 정규화 */
  var isiOS = false; try{ isiOS = /iphone|ipad|ipod/i.test(String((navigator&&navigator.userAgent)||"")); }catch(e){}
  if(!standalone && !dismissed && isiOS){ try{ b.classList.add("show"); }catch(e){} }
  function hide(){ try{ b.classList.remove("show"); }catch(e){} try{ localStorage.setItem("study.installBanner","no"); }catch(e){} }
  /* 261220-1482: 버튼이 없어도 스크립트가 죽지 않게 있는 버튼에만 붙인다 */
  ["installBannerGo","installBannerNo"].forEach(function(id){
    var btn=null; try{ btn=document.getElementById(id); }catch(e){}
    if(btn && btn.addEventListener) try{ btn.addEventListener("click", hide); }catch(e){}
  });
})();
