<script>
/* 261213-69: 인라인 onclick → 이벤트 위임 (상단/하단 주요 탭·모드 버튼) */
(function(){
  if (window.__delegActBound) return;
  window.__delegActBound = 1;
  document.addEventListener('click', function(ev){
    var el = ev.target && ev.target.closest ? ev.target.closest('[data-act]') : null;
    if (!el) return;
    var fn = el.getAttribute('data-act');
    if (!fn || typeof window[fn] !== 'function') return;
    var arg = el.getAttribute('data-arg');
    var pass = el.getAttribute('data-pass');
    try {
      if (pass === 'this') window[fn](arg, el);
      else window[fn](arg);
    } catch (e) { console.error('[delegAct]', fn, e); }
  }, false);
})();
</script>