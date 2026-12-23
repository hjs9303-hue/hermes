/* mw_cover_lyrics.js — MuseWave 가사·커버 프론트 정본 (261221-MW-P0-02)
 * 단일 정규화 문지기: 문자열 아닌 값이 DOM/LRC 파서에 닿는 경로를 끊는다.
 * [object Object] 박멸 · syncEpoch+AbortController 구세대 차단 · 커버 폴백 1회.
 */
(function (root) {
  'use strict';

  var SAFE_FIELDS = ['text', 'lyric', 'line', 'plain', 'synced', 'lyrics'];

  function extractSafeText(v, depth) {
    depth = depth || 0;
    if (typeof v === 'string') return v;
    if (depth > 4 || v == null) return '';
    if (Array.isArray(v)) {
      return v.map(function (x) { return extractSafeText(x, depth + 1); })
              .filter(Boolean).join('\n');
    }
    if (typeof v === 'object') {
      for (var i = 0; i < SAFE_FIELDS.length; i++) {
        var f = v[SAFE_FIELDS[i]];
        if (typeof f === 'string' && f) return f;
        if (f && typeof f === 'object') {
          var got = extractSafeText(f, depth + 1);
          if (got) return got;
        }
      }
      return '';
    }
    return '';
  }

  var LRC_RE = /\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]/g;

  function parseLrc(text) {
    var lines = [], plainParts = [];
    String(text || '').split(/\r?\n/).forEach(function (raw) {
      var stamps = [], m;
      LRC_RE.lastIndex = 0;
      while ((m = LRC_RE.exec(raw)) !== null) {
        var frac = m[3] ? Number((m[3] + '00').slice(0, 3)) : 0;
        stamps.push((Number(m[1]) * 60 + Number(m[2])) * 1000 + frac);
      }
      var clean = raw.replace(LRC_RE, '').trim();
      if (!clean) return;
      plainParts.push(clean);
      if (stamps.length) {
        stamps.forEach(function (t) { lines.push({ t: t, text: clean }); });
      }
    });
    lines.sort(function (a, b) { return a.t - b.t; });
    return { lines: lines, plain: plainParts.join('\n') };
  }

  function normalizeLine(entry) {
    if (typeof entry === 'string') {
      var p = parseLrc(entry);
      if (p.lines.length) return p.lines;
      return entry.trim() ? [{ t: null, text: entry.trim() }] : [];
    }
    if (entry && typeof entry === 'object') {
      var text = extractSafeText(entry);
      if (!text) return [];
      var p2 = parseLrc(text);
      if (p2.lines.length) return p2.lines;
      var t = null;
      ['t', 'time', 'ms', 'timeMs', 'start'].forEach(function (k) {
        if (t === null && typeof entry[k] === 'number' && isFinite(entry[k])) t = entry[k];
      });
      return [{ t: t, text: text.trim() }];
    }
    return [];
  }

  function normalizeLyricsPayload(payload) {
    var lines = [], plain = '';
    if (typeof payload === 'string') {
      var p = parseLrc(payload);
      lines = p.lines; plain = p.plain;
      if (!lines.length && payload.trim()) {
        lines = payload.split(/\r?\n/).map(function (s) { return s.trim(); })
          .filter(Boolean).map(function (s) { return { t: null, text: s }; });
        plain = lines.map(function (l) { return l.text; }).join('\n');
      }
    } else if (Array.isArray(payload)) {
      payload.forEach(function (e) { lines = lines.concat(normalizeLine(e)); });
    } else if (payload && typeof payload === 'object') {
      var rawLines = Array.isArray(payload.lines) ? payload.lines : null;
      if (rawLines) {
        rawLines.forEach(function (e) { lines = lines.concat(normalizeLine(e)); });
      }
      if (!lines.length) {
        var text = extractSafeText(payload);
        if (text) return normalizeLyricsPayload(text);
      }
      plain = extractSafeText(payload.plain) || '';
    }
    lines = lines.filter(function (l) { return l && typeof l.text === 'string' && l.text; });
    lines.sort(function (a, b) {
      if (a.t === null && b.t === null) return 0;
      if (a.t === null) return 1;
      if (b.t === null) return -1;
      return a.t - b.t;
    });
    if (!plain) plain = lines.map(function (l) { return l.text; }).join('\n');
    var synced = lines.some(function (l) { return typeof l.t === 'number'; });
    return {
      lines: lines,
      plain: plain,
      synced: synced,
      state: !lines.length ? 'MISSING' : (synced ? 'SYNCED' : 'PLAIN')
    };
  }

  function createSyncGate() {
    var epoch = 0, controller = null;
    return {
      begin: function () {
        epoch += 1;
        if (controller) { try { controller.abort(); } catch (e) {} }
        controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
        var my = epoch;
        return {
          epoch: my,
          signal: controller ? controller.signal : undefined,
          isCurrent: function () { return my === epoch; }
        };
      },
      current: function () { return epoch; },
      invalidate: function () {
        epoch += 1;
        if (controller) { try { controller.abort(); } catch (e) {} }
        controller = null;
        return epoch;
      }
    };
  }

  var STATES = ['IDLE', 'LOADING', 'SYNCED', 'PLAIN', 'MISSING', 'ERROR'];

  function LyricsSync(opts) {
    opts = opts || {};
    this.gate = createSyncGate();
    this.state = 'IDLE';
    this.result = normalizeLyricsPayload(null);
    this.onChange = typeof opts.onChange === 'function' ? opts.onChange : function () {};
    this.bannerEl = opts.bannerEl || null;
  }
  LyricsSync.prototype.setState = function (s, result) {
    if (STATES.indexOf(s) < 0) s = 'ERROR';
    this.state = s;
    if (result) this.result = result;
    if (this.bannerEl) {
      if (s === 'ERROR' || s === 'MISSING') showRecoveryBanner(this.bannerEl, s);
      else hideRecoveryBanner(this.bannerEl);
    }
    this.onChange(s, this.result);
  };
  LyricsSync.prototype.load = function (fetchFn) {
    var self = this, ticket = this.gate.begin();
    this.setState('LOADING');
    return Promise.resolve()
      .then(function () { return fetchFn(ticket.signal); })
      .then(function (payload) {
        if (!ticket.isCurrent()) return { stale: true, state: self.state, result: self.result };
        var norm = normalizeLyricsPayload(payload);
        self.setState(norm.state, norm);
        return { stale: false, state: self.state, result: norm };
      })
      .catch(function (err) {
        if (!ticket.isCurrent() || (err && err.name === 'AbortError')) {
          return { stale: true, state: self.state, result: self.result };
        }
        self.setState('ERROR', normalizeLyricsPayload(null));
        return { stale: false, state: self.state, result: self.result, error: err };
      });
  };

  function showRecoveryBanner(el, state) {
    if (!el) return;
    el.textContent = state === 'MISSING'
      ? '가사를 찾지 못했어요. 잠시 뒤 다시 시도해 주세요.'
      : '가사 연결이 끊겼어요. 다시 시도해 주세요.';
    el.setAttribute('role', 'status');
    el.style.cssText = 'display:block;background:rgba(20,20,28,.82);color:#fff;'
      + 'backdrop-filter:blur(12px);border-radius:12px;padding:10px 14px;'
      + 'font-size:13px;line-height:1.45;';
  }
  function hideRecoveryBanner(el) {
    if (el) el.style.display = 'none';
  }

  function clampOffset(ms) {
    var n = Number(ms);
    if (!isFinite(n)) return 0;
    n = Math.round(n / 500) * 500;
    return Math.max(-10000, Math.min(10000, n));
  }
  function offsetKey(uid, trackId) {
    return 'mw:' + String(uid || 'anon') + ':lrc_offset:' + String(trackId || '');
  }
  function getOffset(uid, trackId, storage) {
    try {
      var s = storage || root.localStorage;
      return clampOffset(s ? s.getItem(offsetKey(uid, trackId)) : 0);
    } catch (e) { return 0; }
  }
  function setOffset(uid, trackId, ms, storage) {
    var v = clampOffset(ms);
    try {
      var s = storage || root.localStorage;
      if (s) s.setItem(offsetKey(uid, trackId), String(v));
    } catch (e) {}
    return v;
  }
  function adjustOffset(uid, trackId, deltaMs, storage) {
    return setOffset(uid, trackId, getOffset(uid, trackId, storage) + Number(deltaMs || 0), storage);
  }

  function bindCoverFallback(img, fallback) {
    if (!img || img.dataset && img.dataset.mwCoverBound) return img;
    if (img.dataset) img.dataset.mwCoverBound = '1';
    var triedRefresh = false;
    img.onerror = function () {
      if (!triedRefresh && img.src && img.src.indexOf('refresh=1') < 0) {
        triedRefresh = true;
        img.src = img.src + (img.src.indexOf('?') < 0 ? '?refresh=1' : '&refresh=1');
        return;
      }
      img.onerror = null;
      img.src = fallback || '/static/music/default_cover.svg';
    };
    return img;
  }

  var api = {
    extractSafeText: extractSafeText,
    parseLrc: parseLrc,
    normalizeLyricsPayload: normalizeLyricsPayload,
    createSyncGate: createSyncGate,
    LyricsSync: LyricsSync,
    STATES: STATES,
    showRecoveryBanner: showRecoveryBanner,
    hideRecoveryBanner: hideRecoveryBanner,
    clampOffset: clampOffset,
    offsetKey: offsetKey,
    getOffset: getOffset,
    setOffset: setOffset,
    adjustOffset: adjustOffset,
    bindCoverFallback: bindCoverFallback
  };
  root.MwCoverLyrics = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);

