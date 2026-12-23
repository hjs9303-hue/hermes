<script id="keyring-auto-refresh">
/* [keyring-fix 2026-12-14] 예전엔 30초마다 location.reload() 로 화면 전체를 다시 그렸다.
   그래서 제안함·결재함 버튼을 누르면 보던 내용이 사라지고 늦게 다시 떴다.
   이제는 화면을 갈아엎지 않고 '자료만' 다시 읽으라고 알린다(각 화면이 부드럽게 갱신). */
(function () {
  var SEC = 20;
  if (window.__krAutoRefresh) return;
  window.__krAutoRefresh = true;
  setInterval(function () {
    if (document.hidden) return;
    var a = document.activeElement;
    if (a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return;
    try { window.dispatchEvent(new CustomEvent("kr:soft-refresh")); } catch (e) {}
  }, SEC * 1000);
})();
</script>