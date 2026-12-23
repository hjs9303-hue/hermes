/* 261212-306 앱 설치 안내 (pickle_2) */
(function () {
  var KEY = 'mw_install_hint_closed';
  var promptEvent = null, installed = false, _tries = 0, _boundGo = null, _boundClose = null, _boundBanner = null, _boundHint = null; // 261220-MD2320A 갈린 상자·글자 기억 // 261220-MD2126C 갈린 버튼은 다시 붙여요 // 261220-MD2059B 신호를 먼저 듣고 배너·버튼은 늦어도 붙어요
  function isStandalone() {
    try {
      if (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) return true;
      if (window.matchMedia && window.matchMedia('(display-mode: fullscreen)').matches) return true;
    } catch (e) {}
    return !!(window.navigator && window.navigator.standalone);
  }
  function closedBefore() {
    try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; }
  }
  function show() {
    var banner = document.getElementById('ibBanner');
    if (!banner || installed || isStandalone() || closedBefore()) return;
    banner.classList.add('on');
    if (document.body) document.body.classList.add('ib-on');
  }
  function hide(remember) {
    var banner = document.getElementById('ibBanner');
    if (banner) banner.classList.remove('on');
    if (document.body) document.body.classList.remove('ib-on');
    if (remember) { try { localStorage.setItem(KEY, '1'); } catch (e) {} }
  }
  window.addEventListener('beforeinstallprompt', function (e) { // 261220-MD2059B 배너보다 먼저 온 신호도 잡아요
    e.preventDefault();
    promptEvent = e;
    init();
    var hint = document.getElementById('ibHint'), goBtn = document.getElementById('ibGo');
    if (hint) hint.textContent = '홈 화면에 추가하면 앱처럼 바로 열려요';
    if (goBtn) goBtn.style.display = '';
    show();
  });
  window.addEventListener('appinstalled', function () { installed = true; promptEvent = null; hide(true); });
  function init() {
    var banner = document.getElementById('ibBanner');
    var hint = document.getElementById('ibHint');
    var goBtn = document.getElementById('ibGo');
    var closeBtn = document.getElementById('ibClose');
    if (!banner || !goBtn || !closeBtn) { if (_tries++ < 20) setTimeout(init, 500); return; } // 261220-MD2059B 늦은 버튼 재시도
    var _newGo = _boundGo !== goBtn, _newClose = _boundClose !== closeBtn; // 261220-MD2146F 버튼마다 따로 봐서 한쪽만 갈려도 겹치지 않아요
    var _newBanner = _boundBanner !== banner, _newHint = !!hint && _boundHint !== hint; // 261220-MD2320A
    if (!_newGo && !_newClose) { // 261220-MD2320A 버튼이 그대로여도 갈린 상자·글자는 다시 입혀요
      if (_newBanner || _newHint) {
        if (_boundBanner && _boundBanner.classList.contains('on') && !installed && !isStandalone() && !closedBefore()) { banner.classList.add('on'); if (document.body) document.body.classList.add('ib-on'); }
        if (promptEvent && hint) { hint.textContent = '홈 화면에 추가하면 앱처럼 바로 열려요'; goBtn.style.display = ''; show(); }
        _boundBanner = banner; if (hint) _boundHint = hint;
      }
      return;
    }
    _boundGo = goBtn; _boundClose = closeBtn; _boundBanner = banner; if (hint) _boundHint = hint; _tries = 0; // 261220-MD2126C 같은 버튼만 중복 방지
    if (isStandalone()) return;
    if (_newGo) goBtn.addEventListener('click', function () { // 261220-MD2146F
      if (!promptEvent || typeof promptEvent.prompt !== 'function') { hide(false); return; }
      var ev = promptEvent;
      promptEvent = null;
      var _pr = null;
      try { _pr = ev.prompt(); } catch (e) { hide(false); return; }
      if (_pr && typeof _pr.catch === 'function') _pr.catch(function () { hide(false); });
      if (ev.userChoice && typeof ev.userChoice.then === 'function') {
        ev.userChoice.then(function (choice) { hide(!!choice && choice.outcome === 'accepted'); }, function () { hide(false); });
      } else { hide(false); }
    });
    if (_newClose) closeBtn.addEventListener('click', function () { hide(true); }); // 261220-MD2146F
    if (promptEvent) {
      if (hint) hint.textContent = '홈 화면에 추가하면 앱처럼 바로 열려요';
      goBtn.style.display = '';
      show();
      return;
    }
    if (!window.isSecureContext) {
      if (hint) hint.textContent = '지금 주소는 보안 연결이 아니라 설치가 안 돼요. 메뉴에서 바로가기 만들기를 쓰면 앱처럼 열려요';
      goBtn.style.display = 'none';
      show();
    }
    var ua = navigator.userAgent || '';
    var isIOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (isIOS) {
      if (hint) hint.textContent = "Safari 아래 공유 버튼을 누르고 '홈 화면에 추가'를 고르면 앱처럼 열려요";
      goBtn.style.display = 'none';
      show();
    }
  }
  init();
  try { var _rebT = null; new MutationObserver(function(){ clearTimeout(_rebT); _rebT = setTimeout(init, 500); }).observe(document.documentElement, {childList:true, subtree:true}); } catch(e) {} // 261220-MD2146F 갈린 설치·닫기 버튼 다시 붙여요
})();
/* 261220-MD2059B */
