/* 2026-12-15 keyring_2 (261214-19 ④): 폰(390px)에서 손가락 닿는 높이가 34px 아래로
   내려가던 버튼을 올린다. 앱이 zoom 0.9 를 걸어서 CSS 38px = 실제 34.2px.
   페이지가 도중에 head 에 스타일을 덧붙이므로, 여기서 맨 끝에 한 번 더 붙인다. */
(function(){
  var _tries=0; // 261220-MD2038A
  function apply(){
    if (!document.head) { if (_tries++<20) setTimeout(apply,500); return; } // 261220-MD2038A head 늦어도 붙어요
    var _old=document.getElementById('kr2-touch-final');
    if (_old && (_old.textContent||'').indexOf('min-height:38px')<0) { _old.remove(); _old=null; } // 261220-MD2320B 비워진 스타일은 새로 채워요
    if (_old) { document.head.appendChild(_old); _watch(); return; } // 261220-MD2038A 뒤 스타일에 밀리지 않게 맨 끝으로 다시
    var st = document.createElement('style');
    st.id = 'kr2-touch-final';
    st.textContent = [
      '@media (max-width:680px){',
      'html body .hdr .icon-btn,html body .mini-btn,html body .tool,html body .txt-btn,',
      'html body .search-box button,html body .big-btn,html body .hero-btns .big-btn,',
      'html body .chip,html body .chips .chip,html body .ai-chips .chip,',
      'html body .eq-presets button,html body .set-prow .chip,html body .vid-chips button,',
      'html body .vid-seg button,html body .vid-kind button,html body .seg button,',
      'html body .row .pbtn,html body .mini .pbtn,html body .rail-nav,',
      'html body .search-box .mic-btn,html body .q-head .mini-btn{',
      'min-height:38px!important;height:auto!important;padding-top:0!important;padding-bottom:0!important;',
      'line-height:1.1!important;align-items:center!important;display:inline-flex!important}',
      'html body .row .pbtn,html body .mini .pbtn,html body .rail-nav,html body .search-box .mic-btn{',
      'min-width:38px!important;width:38px!important;justify-content:center!important;display:grid!important}',
      'html body .mini .pbtn.play{min-width:42px!important;width:42px!important;min-height:42px!important}',
      'html body .row .pbtn.play{min-width:38px!important;width:38px!important;min-height:38px!important;height:38px!important}',
      'html body .row .pbtn{height:38px!important}',
      'html body .hero-btns .big-btn,html body .hero-btns .big-btn.hot,html body .hero-btns .big-btn.ghost{',
      'min-height:38px!important;height:38px!important}',
      'html body .chips .chip,html body .ai-chips .chip,html body .vid-chips button{min-height:38px!important;height:38px!important}',
      'html body .row{padding-top:4px!important;padding-bottom:4px!important}',
      '}'
    ].join('\n');
    document.head.appendChild(st);
    _watch(); // 261220-MD2119B
  }
  var _boundHead=null,_watchT=null,_rootWatching=false; // 261220-MD2119B // 261220-MD2211B 갈린 머리 기억
  function _check(){
    var s=document.getElementById('kr2-touch-final');
    if(!document.head||(s&&document.head.lastElementChild===s&&(s.textContent||'').indexOf('min-height:38px')>=0))return; // 261220-MD2320B 내용 비워진 스타일도 다시 채워요
    clearTimeout(_watchT); _watchT=setTimeout(apply,50);
  }
  function _watch(){
    if(typeof MutationObserver==="undefined")return;
    if(document.head&&document.head!==_boundHead){_boundHead=document.head; // 261220-MD2211B 갈린 머리에 다시 붙여요
      new MutationObserver(_check).observe(document.head,{childList:true});}
    if(!_rootWatching&&document.documentElement){_rootWatching=true; // 261220-MD2211B 머리가 갈리는 것도 봐요
      new MutationObserver(function(){_watch();_check();}).observe(document.documentElement,{childList:true});}
  }
  _watch(); // 261220-MD2320B 머리가 늦게 생겨도 지켜봐요
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function(){ setTimeout(apply, 0); });
  } else {
    setTimeout(apply, 0);
  }
  window.addEventListener('load', function(){ setTimeout(apply, 0); });
})();