/* study_devzoom.js — 기기별 글자 크기·확대 기억
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
(function(){
  /* 261220-2089: 깨진 확대값이면 기본 크기, 지나친 값은 허용 범위로 제한, 저장소가 막혀도 죽지 않게 */
  var d=null,z=1;
  try{ d=localStorage.getItem('st_dev'); var _zs=localStorage.getItem('st_zoom'); z=(typeof _zs==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(_zs.trim()))?Number(_zs.trim()):1; }catch(e){} /* 261221-S1201A: 뒤에 글자 붙은 확대값은 배율로 보지 않는다 */
  /* 261221-S0007B: 기기값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
  d=(typeof d==='string')?d.trim().toLowerCase():d;
  if(!isFinite(z)||z<=0) z=1;
  z=Math.max(0.75,Math.min(1.5,z));
  try{
    if(d==='ipad'){
      if(document.body&&document.body.style){document.body.style.maxWidth='920px';document.body.style.margin='0 auto';}
      if(document.documentElement&&document.documentElement.style)document.documentElement.style.fontSize=(17*z)+'px';
    }else if(z!==1){
      if(document.documentElement&&document.documentElement.style)document.documentElement.style.fontSize=(16*z)+'px';
    }
  }catch(e){}
})();
