/* 인라인 onclick 1차 정리: data-action 위임 (뮤즈2, 2026-12-14) */
document.addEventListener('click', function (e) {
  var el = e.target.closest ? e.target.closest('[data-action]') : null;
  if (!el) return;
  var fn = window[el.getAttribute('data-action')];
  if (typeof fn !== 'function') return;
  var special = el.getAttribute('data-arg-special');
  if (special === 'this') fn(el);
  else if (special === 'true') fn(true);
  else if (special === 'false') fn(false);
  else if (el.hasAttribute('data-arg')) fn(el.getAttribute('data-arg'));
  else fn();
});
