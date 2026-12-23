/* factory_events.js — 기가팩토리 이벤트 JSONL(state/factory_events.jsonl) 요약 헬퍼 (CORE-001)
 * 대시보드 화면에서 이벤트를 0토큰으로 집계해 보여줄 때 쓰는 순수 함수 모음.
 * 서버 의존 없음: 받은 배열을 그대로 요약한다. (fetch 는 선택)
 */
(function (root) {
  'use strict';

  function summarize(list) {
    var evs = Array.isArray(list) ? list : [];
    var byEv = {}, byCode = {}, byApp = {};
    for (var i = 0; i < evs.length; i++) {
      var e = evs[i] || {};
      var ev = e.ev || '?', code = e.code || '?', app = e.app || '-';
      byEv[ev] = (byEv[ev] || 0) + 1;
      byCode[code] = (byCode[code] || 0) + 1;
      byApp[app] = (byApp[app] || 0) + 1;
    }
    return { total: evs.length, by_ev: byEv, by_code: byCode, by_app: byApp };
  }

  function latestByApp(list) {
    var evs = Array.isArray(list) ? list : [];
    var out = {};
    for (var i = 0; i < evs.length; i++) {
      var e = evs[i] || {};
      var app = e.app || '-';
      if (!out[app] || String(e.ts || '') >= String(out[app].ts || '')) out[app] = e;
    }
    return out;
  }

  function isErrorCode(code) {
    return typeof code === 'string' && code.indexOf('E_') === 0 && code !== 'E_UNKNOWN';
  }

  function parseJsonl(text) {
    var out = [];
    String(text || '').split('\n').forEach(function (line) {
      line = line.trim();
      if (!line) return;
      try { out.push(JSON.parse(line)); } catch (err) { /* skip broken line */ }
    });
    return out;
  }

  var api = { summarize: summarize, latestByApp: latestByApp, isErrorCode: isErrorCode, parseJsonl: parseJsonl };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (root) root.FactoryEvents = api;
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : null));
