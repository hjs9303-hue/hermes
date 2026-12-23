(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};
  AppShared.version = '1.0.0';

  AppShared.esc = function(s){
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  };

  AppShared.clamp = function(v, min, max){
    var n = Number(v);
    if (!isFinite(n)) return min;
    return Math.max(min, Math.min(max, n));
  };

  AppShared.fmtNum = function(n){
    var v = Number(n);
    return isFinite(v) ? v.toLocaleString('ko-KR') : '0';
  };

  AppShared.fmtKRW = function(n){
    return AppShared.fmtNum(Math.round(Number(n) || 0)) + '원';
  };

  AppShared.lsGet = function(key, fallback){
    try {
      var v = localStorage.getItem(key);
      return v == null ? fallback : v;
    } catch(e){ return fallback; }
  };

  AppShared.lsSet = function(key, val){
    try { localStorage.setItem(key, String(val)); return true; }
    catch(e){ return false; }
  };

  AppShared.fetchJSON = function(url, opts){
    return fetch(url, opts || {}).then(function(r){
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  };

  AppShared.toast = function(msg, elId){
    var el = document.getElementById(elId || 'toast');
    if (!el) return;
    el.textContent = String(msg || '');
    el.classList.add('on');
    clearTimeout(el._sharedToastT);
    el._sharedToastT = setTimeout(function(){ el.classList.remove('on'); }, 2200);
  };
})(window);
