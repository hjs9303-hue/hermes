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
<script src="/static/js/collab-home.js?v=ac989c6d"></script>
<script src="/static/js/dashboard-redesign.js?v=439d9ab5"></script>
<script src="/static/js/dashboard-mobile.js?v=a1a33d72"></script>
<script src="/static/js/invest-redesign.js?v=e8cad0f4"></script>
<script src="/static/js/invest-clean.js?v=ecbfbd55"></script>
<script src="/invest_src/modules/12-macro.js?v=56e26479"></script>
<script src="/invest_src/modules/13-kr-drawdown.js?v=261217ax14"></script>
<script src="/invest_src/modules/14-vr-cycle-report.js?v=261217ax25"></script>
<script src="/static/js/news-core.js?v=b4bf7333"></script>
<script src="/static/js/youtube-link.js?v=e14e8e07"></script>
<script src="/static/js/card-collapse.js?v=3d5ae99b"></script>
<script src="/static/js/dashboard-features.js?v=fb014e71"></script>
<script src="/static/js/dashboard-renewal.js?v=d976caee"></script>
<script src="/static/js/tab-roles.js?v=f2f8c345"></script>
