/* mw_player.js — MuseWave 플레이어·오디오 정본 (261221-MW-P1-01)
 * - 기기별 UID 완전 격리: IndexedDB(mw_offline_<uid>) 및 설정(mw:<uid>:*) 분리
 * - 듀얼 덱 2초 크로스페이드, 8초 초과 전주 자동 스킵, 5밴드 EQ, 취침 타이머, 15초 스킵, 배속, 미니플레이어 스와이프, 검색/최근검색어
 * - 백그라운드 재생 안정화: MediaSession 상시 동기화 + visibilitychange/제스처 AudioContext.resume() 자동 복구
 */
(function (root) {
  'use strict';

  var CROSSFADE_MS = 2000;
  var INTRO_SKIP_MIN_SEC = 8;
  var SKIP_STEP_SEC = 15;
  var MIN_RATE = 0.75;
  var MAX_RATE = 2.0;

  var EQ_BANDS = [
    { f: 60, type: 'lowshelf', name: '저음' },
    { f: 230, type: 'peaking', name: '중저음' },
    { f: 1000, type: 'peaking', name: '중음' },
    { f: 4000, type: 'peaking', name: '중고음' },
    { f: 12000, type: 'highshelf', name: '고음' }
  ];

  var EQ_PRESETS = {
    '일반': [0, 0, 0, 0, 0],
    '팝': [-1, 2, 3, 3, 2],
    '록': [4, 2, -1, 2, 4],
    '클래식': [2, 1, 0, 2, 3],
    '재즈': [2, 1, 1, 2, 2],
    '보컬': [-2, 0, 4, 3, 1],
    '저음 강화': [6, 4, 0, -1, -2],
    '고음 강화': [-2, -1, 1, 3, 6]
  };

  function safeStorage(storage) {
    if (storage) return storage;
    try { return root.localStorage || null; } catch (e) { return null; }
  }

  function sanitizeUid(uid) {
    var s = String(uid || '').trim();
    if (/^[A-Za-z0-9_-]{4,64}$/.test(s)) return s;
    return 'anon';
  }

  function ensureUid(storage) {
    var st = safeStorage(storage);
    var uid = '';
    try { uid = st ? (st.getItem('mw_uid') || '') : ''; } catch (e) { uid = ''; }
    if (!/^[A-Za-z0-9_-]{4,64}$/.test(uid)) {
      if (root.crypto && typeof root.crypto.randomUUID === 'function') {
        uid = 'u_' + root.crypto.randomUUID().replace(/-/g, '');
      } else {
        uid = 'u_' + Math.random().toString(36).slice(2, 10) + '_' + Date.now().toString(36);
      }
      try { if (st) st.setItem('mw_uid', uid); } catch (e) {}
    }
    return uid;
  }

  function uidKey(uid, key) {
    return 'mw:' + sanitizeUid(uid) + ':' + String(key || '');
  }

  function offlineDbName(uid) {
    return 'mw_offline_' + sanitizeUid(uid);
  }

  function readItem(uid, key, fallback, storage) {
    var st = safeStorage(storage);
    if (!st) return fallback;
    try {
      var v = st.getItem(uidKey(uid, key));
      return v === null || v === undefined ? fallback : v;
    } catch (e) {
      return fallback;
    }
  }

  function writeItem(uid, key, val, storage) {
    var st = safeStorage(storage);
    if (!st) return false;
    try {
      st.setItem(uidKey(uid, key), String(val));
      return true;
    } catch (e) {
      return false;
    }
  }

  /* ---------------- 1. UID 격리 오프라인 IndexedDB ---------------- */
  function OfflineStore(opts) {
    opts = opts || {};
    this.uid = sanitizeUid(opts.uid || ensureUid(opts.storage));
    this.idb = opts.indexedDB || (typeof indexedDB !== 'undefined' ? indexedDB : null);
    this.db = null;
    this.dbName = offlineDbName(this.uid);
  }

  OfflineStore.prototype.switchUid = function (newUid) {
    var next = sanitizeUid(newUid);
    if (next === this.uid && this.db) return this.dbName;
    if (this.db && typeof this.db.close === 'function') {
      try { this.db.close(); } catch (e) {}
    }
    this.db = null;
    this.uid = next;
    this.dbName = offlineDbName(next);
    return this.dbName;
  };

  OfflineStore.prototype.open = function () {
    var self = this;
    if (self.db) return Promise.resolve(self.db);
    if (!self.idb) return Promise.reject(new Error('indexedDB-unavailable'));
    return new Promise(function (resolve, reject) {
      try {
        var req = self.idb.open(self.dbName, 1);
        req.onupgradeneeded = function () {
          var db = req.result;
          if (!db.objectStoreNames.contains('tracks')) {
            db.createObjectStore('tracks', { keyPath: 'id' });
          }
        };
        req.onsuccess = function () {
          self.db = req.result;
          resolve(self.db);
        };
        req.onerror = function () {
          reject(req.error || new Error('idb-open-failed'));
        };
      } catch (err) {
        reject(err);
      }
    });
  };

  OfflineStore.prototype._req = function (mode, fn) {
    return this.open().then(function (db) {
      return new Promise(function (resolve, reject) {
        try {
          var tx = db.transaction('tracks', mode);
          var store = tx.objectStore('tracks');
          var req = fn(store);
          req.onsuccess = function () { resolve(req.result); };
          req.onerror = function () { reject(req.error || new Error('idb-tx-failed')); };
        } catch (err) {
          reject(err);
        }
      });
    });
  };

  OfflineStore.prototype.putTrack = function (rec) {
    if (!rec || rec.id == null) return Promise.reject(new Error('invalid-track'));
    var item = Object.assign({}, rec, { id: String(rec.id), uid: this.uid });
    return this._req('readwrite', function (s) { return s.put(item); });
  };

  OfflineStore.prototype.getTrack = function (id) {
    return this._req('readonly', function (s) { return s.get(String(id)); });
  };

  OfflineStore.prototype.deleteTrack = function (id) {
    return this._req('readwrite', function (s) { return s.delete(String(id)); });
  };

  OfflineStore.prototype.listTracks = function () {
    return this._req('readonly', function (s) { return s.getAll(); }).then(function (rows) {
      return Array.isArray(rows) ? rows : [];
    });
  };

  /* ---------------- 2. UID 격리 5밴드 EQ ---------------- */
  function clampGain(v) {
    var n = Number(v);
    if (!isFinite(n)) return 0;
    return Math.max(-12, Math.min(12, n));
  }

  function EqManager(opts) {
    opts = opts || {};
    this.uid = sanitizeUid(opts.uid || ensureUid(opts.storage));
    this.storage = safeStorage(opts.storage);
    this.filters = Array.isArray(opts.filters) ? opts.filters : null;
  }

  EqManager.prototype.switchUid = function (newUid) {
    this.uid = sanitizeUid(newUid);
    return this.getState();
  };

  EqManager.prototype.getState = function () {
    var st = {
      uid: this.uid,
      on: readItem(this.uid, 'eq_on', '0', this.storage) === '1',
      auto: readItem(this.uid, 'eq_auto', '1', this.storage) !== '0',
      preset: readItem(this.uid, 'eq_preset', '', this.storage) || '',
      gains: [0, 0, 0, 0, 0]
    };
    try {
      var raw = JSON.parse(readItem(this.uid, 'eq_gains', 'null', this.storage) || 'null');
      if (Array.isArray(raw) && raw.length === 5) {
        st.gains = raw.map(clampGain);
      }
    } catch (e) {}
    if (st.preset && !EQ_PRESETS[st.preset]) st.preset = '';
    return st;
  };

  EqManager.prototype.setEnabled = function (on) {
    writeItem(this.uid, 'eq_on', on ? '1' : '0', this.storage);
    this.applyToFilters();
    return this.getState();
  };

  EqManager.prototype.setPreset = function (name) {
    var g = EQ_PRESETS[name];
    if (!g) return this.getState();
    writeItem(this.uid, 'eq_preset', name, this.storage);
    writeItem(this.uid, 'eq_gains', JSON.stringify(g), this.storage);
    this.applyToFilters();
    return this.getState();
  };

  EqManager.prototype.setGains = function (gains) {
    var clean = Array.isArray(gains) && gains.length === 5 ? gains.map(clampGain) : [0, 0, 0, 0, 0];
    writeItem(this.uid, 'eq_preset', '', this.storage);
    writeItem(this.uid, 'eq_gains', JSON.stringify(clean), this.storage);
    this.applyToFilters();
    return this.getState();
  };

  EqManager.prototype.applyToFilters = function () {
    if (!this.filters || this.filters.length < 5) return false;
    var st = this.getState();
    for (var i = 0; i < 5; i++) {
      if (this.filters[i] && this.filters[i].gain) {
        this.filters[i].gain.value = st.on ? st.gains[i] : 0;
      }
    }
    return true;
  };

  /* ---------------- 3. 8초 초과 전주 자동 스킵 (UID 격리) ---------------- */
  function IntroSkipManager(opts) {
    opts = opts || {};
    this.uid = sanitizeUid(opts.uid || ensureUid(opts.storage));
    this.storage = safeStorage(opts.storage);
    this.skippedKeys = {};
  }

  IntroSkipManager.prototype.switchUid = function (newUid) {
    this.uid = sanitizeUid(newUid);
  };

  IntroSkipManager.prototype.isEnabled = function () {
    return readItem(this.uid, 'intro_skip', '1', this.storage) !== '0';
  };

  IntroSkipManager.prototype.setEnabled = function (on) {
    writeItem(this.uid, 'intro_skip', on ? '1' : '0', this.storage);
    return this.isEnabled();
  };

  IntroSkipManager.prototype.checkAndJump = function (track, currentTimeSec) {
    if (!this.isEnabled() || !track) return null;
    var introEnd = Number(track.intro_end_sec || track.introEndSec || 0);
    if (!isFinite(introEnd) || introEnd <= INTRO_SKIP_MIN_SEC) return null;
    var key = String(track.id || track.videoId || '');
    if (!key || this.skippedKeys[key]) return null;
    var cur = Number(currentTimeSec || 0);
    if (cur >= introEnd - 0.5) return null;
    this.skippedKeys[key] = true;
    return introEnd;
  };

  /* ---------------- 4. 2초 듀얼 덱 크로스페이드 ---------------- */
  function DualDeckCrossfader(opts) {
    opts = opts || {};
    this.uid = sanitizeUid(opts.uid || ensureUid(opts.storage));
    this.storage = safeStorage(opts.storage);
    this.durationMs = Number(opts.durationMs || CROSSFADE_MS);
    this.active = 'A';
  }

  DualDeckCrossfader.prototype.isEnabled = function () {
    return readItem(this.uid, 'xfade', '1', this.storage) !== '0';
  };

  DualDeckCrossfader.prototype.setEnabled = function (on) {
    writeItem(this.uid, 'xfade', on ? '1' : '0', this.storage);
    return this.isEnabled();
  };

  DualDeckCrossfader.prototype.crossfade = function (fromDeck, toDeck, opts) {
    opts = opts || {};
    var durMs = this.isEnabled() ? Number(opts.durationMs || this.durationMs) : 0;
    var durSec = Math.max(0, durMs / 1000);
    var now = Number(opts.nowSec || 0);
    var targetVol = isFinite(Number(opts.volume)) ? Math.max(0, Math.min(1, Number(opts.volume))) : 1;

    if (fromDeck && fromDeck.gain && typeof fromDeck.gain.setValueAtTime === 'function') {
      fromDeck.gain.setValueAtTime(targetVol, now);
      fromDeck.gain.linearRampToValueAtTime(0, now + durSec);
    } else if (fromDeck && fromDeck.audio) {
      fromDeck.audio.volume = durSec === 0 ? 0 : Math.max(0, targetVol * 0.5);
    }

    if (toDeck && toDeck.gain && typeof toDeck.gain.setValueAtTime === 'function') {
      toDeck.gain.setValueAtTime(0, now);
      toDeck.gain.linearRampToValueAtTime(targetVol, now + durSec);
    } else if (toDeck && toDeck.audio) {
      toDeck.audio.volume = targetVol;
    }

    this.active = this.active === 'A' ? 'B' : 'A';
    return { durationMs: durMs, activeDeck: this.active, targetVolume: targetVol };
  };

  /* ---------------- 5. 15초 스킵 · 배속 · 취침 타이머 ---------------- */
  function skipBy(audio, deltaSec) {
    if (!audio) return 0;
    var dur = Number(audio.duration || 0);
    var cur = Number(audio.currentTime || 0);
    var delta = Number(deltaSec || 0);
    if (!isFinite(cur)) cur = 0;
    var next = cur + delta;
    if (isFinite(dur) && dur > 0) next = Math.min(dur, next);
    next = Math.max(0, next);
    audio.currentTime = next;
    return next;
  }

  function skipBack15(audio) { return skipBy(audio, -SKIP_STEP_SEC); }
  function skipForward15(audio) { return skipBy(audio, SKIP_STEP_SEC); }

  function setPlaybackRate(audio, rate, uid, storage) {
    var r = Number(rate);
    if (!isFinite(r)) r = 1;
    r = Math.max(MIN_RATE, Math.min(MAX_RATE, Math.round(r * 100) / 100));
    if (audio) audio.playbackRate = r;
    if (uid) writeItem(uid, 'rate', String(r), storage);
    return r;
  }

  function getPlaybackRate(uid, storage) {
    var raw = Number(readItem(uid, 'rate', '1', storage));
    if (!isFinite(raw) || raw < MIN_RATE || raw > MAX_RATE) return 1;
    return raw;
  }

  function SleepTimer(opts) {
    opts = opts || {};
    this.mode = null;
    this.until = 0;
    this.timer = null;
    this.onExpire = typeof opts.onExpire === 'function' ? opts.onExpire : function () {};
  }

  SleepTimer.prototype.cancel = function () {
    if (this.timer) { clearTimeout(this.timer); this.timer = null; }
    this.mode = null;
    this.until = 0;
  };

  SleepTimer.prototype.startMinutes = function (mins) {
    this.cancel();
    var m = Number(mins);
    if (!isFinite(m) || m <= 0 || m > 1440) return false;
    var self = this;
    this.mode = 'minutes';
    this.until = Date.now() + m * 60000;
    this.timer = setTimeout(function () {
      self.mode = null;
      self.until = 0;
      self.timer = null;
      self.onExpire('minutes');
    }, m * 60000);
    return true;
  };

  SleepTimer.prototype.startEndOfTrack = function () {
    this.cancel();
    this.mode = 'end';
    return true;
  };

  SleepTimer.prototype.remainingMs = function () {
    if (this.mode !== 'minutes' || !this.until) return 0;
    return Math.max(0, this.until - Date.now());
  };

  /* ---------------- 6. 미니플레이어 터치 스와이프 ---------------- */
  function handleMiniSwipe(startX, startY, endX, endY, callbacks) {
    callbacks = callbacks || {};
    var dx = Number(endX) - Number(startX);
    var dy = Number(endY) - Number(startY);
    var threshold = 40;
    if (Math.abs(dx) >= Math.abs(dy) && Math.abs(dx) >= threshold) {
      if (dx < 0) { if (callbacks.onNext) callbacks.onNext(); return 'next'; }
      if (callbacks.onPrev) callbacks.onPrev();
      return 'prev';
    }
    if (dy <= -threshold && Math.abs(dy) > Math.abs(dx)) {
      if (callbacks.onExpand) callbacks.onExpand();
      return 'expand';
    }
    return 'none';
  }

  /* ---------------- 7. 검색/최근검색어 UID 격리 ---------------- */
  function SearchHistory(opts) {
    opts = opts || {};
    this.uid = sanitizeUid(opts.uid || ensureUid(opts.storage));
    this.storage = safeStorage(opts.storage);
    this.max = Number(opts.max || 20);
  }

  SearchHistory.prototype.switchUid = function (newUid) {
    this.uid = sanitizeUid(newUid);
  };

  SearchHistory.prototype.list = function () {
    try {
      var arr = JSON.parse(readItem(this.uid, 'recent_searches', '[]', this.storage) || '[]');
      return Array.isArray(arr) ? arr.filter(function (x) { return typeof x === 'string' && x.trim(); }) : [];
    } catch (e) {
      return [];
    }
  };

  SearchHistory.prototype.add = function (query) {
    var q = String(query || '').trim();
    if (!q) return this.list();
    var next = [q].concat(this.list().filter(function (x) { return x !== q; })).slice(0, this.max);
    writeItem(this.uid, 'recent_searches', JSON.stringify(next), this.storage);
    return next;
  };

  SearchHistory.prototype.clear = function () {
    writeItem(this.uid, 'recent_searches', '[]', this.storage);
    return [];
  };

  /* ---------------- 8. 차트 날짜 전환 상태 보조 ---------------- */
  function switchChartDate(state, provider, dateStr) {
    var p = String(provider || 'melon').toLowerCase();
    var d = String(dateStr || '').trim();
    var allowed = { melon: 1, bugs: 1, genie: 1 };
    if (!allowed[p]) p = 'melon';
    if (!/^\d{8}$/.test(d) && d !== 'today' && d !== 'yesterday') d = 'today';
    var next = Object.assign({}, state || {}, { provider: p, date: d });
    return next;
  }

  /* ---------------- 9. 백그라운드 재생: MediaSession + AudioContext.resume() ---------------- */
  function syncMediaSession(nav, track, state, handlers) {
    if (!nav || !nav.mediaSession) return false;
    var ms = nav.mediaSession;
    state = state || {};
    try {
      if (track && typeof root.MediaMetadata === 'function') {
        ms.metadata = new root.MediaMetadata({
          title: String(track.title || ''),
          artist: String(track.artist || ''),
          album: String(track.album || 'MuseWave'),
          artwork: track.thumb ? [{ src: String(track.thumb), sizes: '512x512', type: 'image/jpeg' }] : []
        });
      }
      ms.playbackState = state.playing ? 'playing' : 'paused';
      if (typeof ms.setPositionState === 'function' && isFinite(state.duration) && state.duration > 0) {
        var pos = Math.max(0, Math.min(state.duration, Number(state.position || 0)));
        ms.setPositionState({
          duration: state.duration,
          playbackRate: Number(state.playbackRate || 1),
          position: pos
        });
      }
      if (handlers && typeof ms.setActionHandler === 'function') {
        ['play', 'pause', 'previoustrack', 'nexttrack', 'seekbackward', 'seekforward', 'seekto'].forEach(function (act) {
          if (typeof handlers[act] === 'function') ms.setActionHandler(act, handlers[act]);
        });
      }
      return true;
    } catch (e) {
      return false;
    }
  }

  function BackgroundAudioGuard(opts) {
    opts = opts || {};
    this.doc = opts.document || (typeof document !== 'undefined' ? document : null);
    this.nav = opts.navigator || (typeof navigator !== 'undefined' ? navigator : null);
    this.getAudioContext = typeof opts.getAudioContext === 'function' ? opts.getAudioContext : function () { return opts.audioContext || null; };
    this.getAudio = typeof opts.getAudio === 'function' ? opts.getAudio : function () { return opts.audio || null; };
    this.getTrack = typeof opts.getTrack === 'function' ? opts.getTrack : function () { return null; };
    this.onBackgroundVideo = typeof opts.onBackgroundVideo === 'function' ? opts.onBackgroundVideo : function () {};
    this.wasPlaying = false;
    this._bound = false;
  }

  BackgroundAudioGuard.prototype.resumeAudioContext = function () {
    var ctx = this.getAudioContext();
    if (!ctx || ctx.state !== 'suspended' || typeof ctx.resume !== 'function') return Promise.resolve(false);
    try {
      return Promise.resolve(ctx.resume()).then(function () { return true; }).catch(function () { return false; });
    } catch (e) {
      return Promise.resolve(false);
    }
  };

  BackgroundAudioGuard.prototype.handleVisibilityChange = function () {
    if (!this.doc) return Promise.resolve(false);
    var aud = this.getAudio();
    var trk = this.getTrack();
    if (this.doc.hidden) {
      this.wasPlaying = !!(aud && !aud.paused);
      try { this.onBackgroundVideo(); } catch (e) {}
      syncMediaSession(this.nav, trk, {
        playing: this.wasPlaying,
        duration: aud ? aud.duration : 0,
        position: aud ? aud.currentTime : 0,
        playbackRate: aud ? aud.playbackRate : 1
      });
      return this.resumeAudioContext();
    }
    var self = this;
    return this.resumeAudioContext().then(function (resumed) {
      if (self.wasPlaying && aud && aud.paused && trk && typeof aud.play === 'function') {
        try { Promise.resolve(aud.play()).catch(function () {}); } catch (e) {}
      }
      syncMediaSession(self.nav, trk, {
        playing: !!(aud && !aud.paused) || self.wasPlaying,
        duration: aud ? aud.duration : 0,
        position: aud ? aud.currentTime : 0,
        playbackRate: aud ? aud.playbackRate : 1
      });
      return resumed;
    });
  };

  BackgroundAudioGuard.prototype.bind = function () {
    if (this._bound || !this.doc || typeof this.doc.addEventListener !== 'function') return false;
    this._bound = true;
    var self = this;
    this._onVis = function () { self.handleVisibilityChange(); };
    this._onGesture = function () { self.resumeAudioContext(); };
    this.doc.addEventListener('visibilitychange', this._onVis);
    ['pointerdown', 'keydown', 'touchstart'].forEach(function (ev) {
      self.doc.addEventListener(ev, self._onGesture, { passive: true });
    });
    return true;
  };

  var api = {
    CROSSFADE_MS: CROSSFADE_MS,
    INTRO_SKIP_MIN_SEC: INTRO_SKIP_MIN_SEC,
    SKIP_STEP_SEC: SKIP_STEP_SEC,
    EQ_BANDS: EQ_BANDS,
    EQ_PRESETS: EQ_PRESETS,
    sanitizeUid: sanitizeUid,
    ensureUid: ensureUid,
    uidKey: uidKey,
    offlineDbName: offlineDbName,
    OfflineStore: OfflineStore,
    EqManager: EqManager,
    IntroSkipManager: IntroSkipManager,
    DualDeckCrossfader: DualDeckCrossfader,
    skipBy: skipBy,
    skipBack15: skipBack15,
    skipForward15: skipForward15,
    setPlaybackRate: setPlaybackRate,
    getPlaybackRate: getPlaybackRate,
    SleepTimer: SleepTimer,
    handleMiniSwipe: handleMiniSwipe,
    SearchHistory: SearchHistory,
    switchChartDate: switchChartDate,
    syncMediaSession: syncMediaSession,
    BackgroundAudioGuard: BackgroundAudioGuard
  };

  root.MwPlayer = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
