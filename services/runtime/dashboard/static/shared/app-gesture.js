/* app-gesture.js — 공용 손짓 부품: 이미지 확대(라이트박스) + 좌우 스와이프 넘김
 * 261216-88: 공부앱(study-swipe-zoom.js) 한 곳에만 있던 부품을 공용으로 뽑았다.
 * 세 화면(study·music·대시보드)이 이 한 파일을 불러 쓴다 — 복사본 0개.
 * 끄기: AppShared.settings.applySwipe(false)  (저장 키 app_swipe='0')
 */
(function (global) {
  'use strict';
  if (global.__appGestureLoaded) return;
  global.__appGestureLoaded = true;
  var AppShared = global.AppShared = global.AppShared || {};
  var G = AppShared.gesture = AppShared.gesture || {};

  function swipeOn() {
    try { return localStorage.getItem('app_swipe') !== '0'; } catch (e) { return true; }
  }
  function setSwipe(on) {
    try { localStorage.setItem('app_swipe', on ? '1' : '0'); } catch (e) {}
    G.swipe = !!on;
    return G.swipe;
  }
  G.swipe = swipeOn();
  G.setSwipe = setSwipe;
  G.swipeOn = swipeOn;

  /* ---- 이미지 확대 (라이트박스) ---- */
  var lb = null, lbImg = null, lbClose = null;
  function ensureLb() {
    if (lb && document.body && document.body.contains(lb)) return;
    var st = document.getElementById('asg-style');
    if (!st) {
      st = document.createElement('style');
      st.id = 'asg-style';
      st.textContent = [
        '#asg-lb{position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.86);display:none;align-items:center;justify-content:center;padding:16px;touch-action:pinch-zoom}',
        '#asg-lb.open{display:flex}',
        '#asg-lb img{max-width:96vw;max-height:88vh;width:auto;height:auto;object-fit:contain;border-radius:8px;box-shadow:0 10px 30px rgba(0,0,0,.5);background:#fff}',
        '#asg-lb-close{position:fixed;top:14px;right:14px;z-index:100000;border:0;border-radius:999px;background:rgba(255,255,255,.92);color:#111;font-size:16px;font-weight:700;padding:8px 14px;cursor:pointer}',
        '@media (prefers-color-scheme: dark){#asg-lb img{background:#1e1e1e}}'
      ].join('\n');
      document.head.appendChild(st);
    }
    lb = document.createElement('div');
    lb.id = 'asg-lb';
    lb.setAttribute('role', 'dialog');
    lb.setAttribute('aria-modal', 'true');
    lb.setAttribute('aria-label', '이미지 확대 보기');
    lbImg = document.createElement('img');
    lbImg.alt = '확대 이미지';
    lbClose = document.createElement('button');
    lbClose.id = 'asg-lb-close';
    lbClose.type = 'button';
    lbClose.textContent = '닫기 ✕';
    lb.appendChild(lbImg); lb.appendChild(lbClose);
    if (document.body) document.body.appendChild(lb);
    lbClose.addEventListener('click', closeLb);
    lb.addEventListener('click', function (e) { if (e.target === lb) closeLb(); });
  }
  function openLb(src, alt) {
    ensureLb();
    lbImg.src = src; lbImg.alt = alt || '확대 이미지';
    lb.classList.add('open');
  }
  function closeLb() {
    if (!lb) return;
    lb.classList.remove('open');
    if (lbImg) lbImg.removeAttribute('src');
  }
  G.openImage = openLb;
  G.closeImage = closeLb;

  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeLb(); });

  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || t.tagName !== 'IMG') return;
    if (t.closest && t.closest('#asg-lb')) return;
    if (t.width < 60 && t.height < 60) return;
    if (t.getAttribute && t.getAttribute('data-nozoom') != null) return;
    openLb(t.currentSrc || t.src, t.alt);
  });

  /* ---- 좌우 스와이프 넘김 ---- */
  function findNavBtn(dir) {
    var sels = dir < 0
      ? ['#btn-prev', '#q-prev', '#prev-btn', "#prevBtn", "button[data-action='prev']", "button[aria-label*='이전']"]
      : ['#btn-next', '#q-next', '#next-btn', "#nextBtn", "button[data-action='next']", "button[aria-label*='다음']"];
    for (var i = 0; i < sels.length; i++) {
      var el = document.querySelector(sels[i]);
      if (el && !el.disabled && el.offsetParent !== null) return el;
    }
    return null;
  }
  G.findNavButton = findNavBtn;

  var sx = 0, sy = 0, st = 0, tracking = false;
  document.addEventListener('touchstart', function (e) {
    if (!swipeOn()) { tracking = false; return; }
    if (!e.touches || e.touches.length !== 1) { tracking = false; return; }
    var tg = e.target;
    if (tg && tg.closest && tg.closest("input,textarea,select,table,.ssz-table-wrap,#asg-lb,[data-noswipe]")) { tracking = false; return; }
    if (lb && lb.classList.contains('open')) { tracking = false; return; }
    sx = e.touches[0].clientX; sy = e.touches[0].clientY; st = Date.now(); tracking = true;
  }, { passive: true });
  document.addEventListener('touchend', function (e) {
    if (!tracking || !e.changedTouches || e.changedTouches.length !== 1) return;
    tracking = false;
    var dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy, dt = Date.now() - st;
    if (dt > 700 || Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.6) return;
    var btn = findNavBtn(dx < 0 ? 1 : -1);
    if (btn) btn.click();
  }, { passive: true });
})(window);
