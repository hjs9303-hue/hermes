/* --- 원문 0-0행: 지연 로딩 로더 (261222-SHIFT-P2) --- */
(function(global){
  'use strict';
  const _loaded = Object.create(null);
  const _inflight = Object.create(null);

  function _urls(){
    return (global.__SHIFT_CHUNKS__ && typeof global.__SHIFT_CHUNKS__ === 'object')
      ? global.__SHIFT_CHUNKS__
      : {
          line2: '/shift-app/assets/shift-lazy-line2.js',
          stat: '/shift-app/assets/shift-lazy-stat.js',
          emg: '/shift-app/assets/shift-lazy-emg.js',
          caltools: '/shift-app/assets/shift-lazy-caltools.js'
        };
  }

  function loadChunk(name){
    if(_loaded[name]) return Promise.resolve(true);
    if(_inflight[name]) return _inflight[name];
    const url = _urls()[name];
    if(!url) return Promise.resolve(false);
    _inflight[name] = new Promise(function(resolve, reject){
      const s = document.createElement('script');
      s.src = url;
      s.async = false;
      s.onload = function(){
        _loaded[name] = true;
        delete _inflight[name];
        resolve(true);
      };
      s.onerror = function(){
        delete _inflight[name];
        if(typeof global.toast === 'function'){
          try{ global.toast('화면을 불러오지 못했어요. 다시 눌러 주세요'); }catch(e){}
        }
        reject(new Error('chunk_load_failed:' + name));
      };
      document.head.appendChild(s);
    });
    return _inflight[name];
  }

  function ensure(names){
    const list = Array.isArray(names) ? names : [names];
    return Promise.all(list.map(loadChunk));
  }

  const PANE_CHUNKS = {
    line2: ['line2'],
    stat: ['stat'],
    mate: ['stat'],
    change: ['caltools'],
    team: ['caltools'],
    emg: ['emg'],
    set: ['caltools', 'stat', 'emg']
  };

  function ensureForPane(pane){
    const req = PANE_CHUNKS[pane];
    if(!req || !req.length) return Promise.resolve([]);
    return ensure(req);
  }

  global.ShiftLazy = {
    load: loadChunk,
    ensure: ensure,
    ensureForPane: ensureForPane,
    isLoaded: function(name){ return !!_loaded[name]; }
  };
})(window);
/* @@SH-SLICE-END@@ */
