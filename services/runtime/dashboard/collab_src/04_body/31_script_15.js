<script id="df-toggle-js">
(function(){
  var wrap = document.getElementById('df-wrap'), btn = document.getElementById('df-toggle');
  if (!wrap || !btn) return;
  var KEY = 'dfNoticeOpenV1';
  function paint(open){
    wrap.setAttribute('data-df-open', open ? '1' : '0');
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.textContent = open ? '접기' : '펴기';
  }
  var saved = '0';
  try { saved = localStorage.getItem(KEY) || '0'; } catch(e) {}
  paint(saved === '1');            /* 기본은 접힘, 펼친 상태를 기억한 경우에만 편다 */
  function toggle(open){
    paint(open);
    try { localStorage.setItem(KEY, open ? '1' : '0'); } catch(e) {}
  }
  btn.addEventListener('click', function(){ toggle(wrap.getAttribute('data-df-open') !== '1'); });
  var el = document.getElementById('data-freshness');
  if (el) el.addEventListener('click', function(){ if (wrap.getAttribute('data-df-open') !== '1') toggle(true); });
})();
</script>