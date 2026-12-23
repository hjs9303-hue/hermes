(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  var FONT_SCALES = { s: 0.88, m: 1, l: 1.14 };

  function clampZoom(v){
    var n = Math.round(Number(v));
    if (!isFinite(n)) return 100;
    return Math.max(80, Math.min(120, n));
  }

  function applyFontSize(prefix, size){
    var key = FONT_SCALES[size] ? size : 'm';
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'fsize', key);
    document.documentElement.style.setProperty('--app-font-scale', String(FONT_SCALES[key]));
    return key;
  }

  function applyZoom(prefix, pct){
    var z = clampZoom(pct);
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'zoom', String(z));
    document.documentElement.style.zoom = z === 100 ? '' : String(z / 100);
    return z;
  }

  function applyTheme(prefix, mode){
    var m = (mode === 'light' || mode === 'dark' || mode === 'auto') ? mode : 'auto';
    if (AppShared.lsSet) AppShared.lsSet(prefix + 'theme', m);
    var isLight = m === 'light' || (m === 'auto' && global.matchMedia && !global.matchMedia('(prefers-color-scheme: dark)').matches);
    document.body && document.body.classList.toggle('light', !!isLight);
    return m;
  }

  function applySwipe(on){
    var v = on === false || on === '0' || on === 0 ? false : true;
    if (AppShared.lsSet) AppShared.lsSet('app_swipe', v ? '1' : '0');
    if (AppShared.gesture && AppShared.gesture.setSwipe) AppShared.gesture.setSwipe(v);
    return v;
  }

  AppShared.settings = {
    FONT_SCALES: FONT_SCALES,
    clampZoom: clampZoom,
    applyFontSize: applyFontSize,
    applyZoom: applyZoom,
    applyTheme: applyTheme,
    applySwipe: applySwipe,
    init: function(opts){
      var prefix = (opts && opts.prefix) ? String(opts.prefix) : 'app_';
      var fsize = AppShared.lsGet ? AppShared.lsGet(prefix + 'fsize', 'm') : 'm';
      var zoom = AppShared.lsGet ? AppShared.lsGet(prefix + 'zoom', '100') : '100';
      applyFontSize(prefix, fsize);
      applyZoom(prefix, zoom);
      return { fsize: fsize, zoom: clampZoom(zoom) };
    }
  };
})(window);
