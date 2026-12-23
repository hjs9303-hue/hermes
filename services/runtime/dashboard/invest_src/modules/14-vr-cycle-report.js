/* ============================================================
   261217-AX25 · VR 2주 사이클 리포트 자동 생성 · 지표 변화 요약 · NAS 저장
   - #tab-charts 안의 #invest-vr-cycle-report-root 에 직접 그린다.
   - 데이터: GET/POST /api/investment/vr-cycle-report
   - 정보 복기 전용(사라·팔라·목표가 판단 문구 금지).
   ============================================================ */
(function () {
  'use strict';
  try { if (typeof window === 'undefined' || !window || window.__investVrCycleReportLoaded) return; window.__investVrCycleReportLoaded = true; } catch (e) { return; } /* 261220-2041A */

  var API = '/api/investment/vr-cycle-report';
  var ROOT_ID = 'invest-vr-cycle-report-root';
  var STYLE_ID = 'invest-vr-cycle-report-style';
  var _busy = false;
  var _msg = '';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function fmtBytes(n) {
    if (typeof n !== 'number' || !isFinite(n)) return '미확인';
    if (n >= 1024) return (n / 1024).toFixed(1) + ' KB (' + n + ' B)';
    return n + ' B';
  }

  function injectStyle() {
    try { if (typeof document === 'undefined' || !document || document.getElementById(STYLE_ID)) return; } catch (e) { return; } /* 261220-2041A */
    var s = null; try { s = document.createElement('style'); } catch (e) { return; } if (!s) return;
    s.id = STYLE_ID;
    s.textContent = ''
      + '#invest-vr-cycle-report-root{margin:12px 0 14px}'
      + '.vcr-card{background:linear-gradient(180deg,rgba(15,23,42,.92),rgba(17,24,39,.94));border:1px solid rgba(148,163,184,.18);border-radius:14px;padding:14px;color:#e2e8f0;font-size:13px}'
      + '.vcr-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px}'
      + '.vcr-head-l{display:flex;align-items:center;gap:8px;flex-wrap:wrap}'
      + '.vcr-dot{width:8px;height:8px;border-radius:999px;background:#a78bfa}'
      + '.vcr-title{font-weight:800;font-size:15px;color:#f8fafc}'
      + '.vcr-badge{font-size:11px;padding:2px 8px;border-radius:999px;font-weight:700}'
      + '.vcr-ok{background:rgba(16,185,129,.14);color:#6ee7b7;border:1px solid rgba(16,185,129,.3)}'
      + '.vcr-warn{background:rgba(245,158,11,.16);color:#fcd34d;border:1px solid rgba(245,158,11,.35)}'
      + '.vcr-bad{background:rgba(244,63,94,.16);color:#fda4af;border:1px solid rgba(244,63,94,.35)}'
      + '.vcr-ctrl{display:flex;align-items:flex-end;gap:8px;flex-wrap:wrap;margin-bottom:10px;background:rgba(30,41,59,.55);border:1px solid rgba(148,163,184,.14);border-radius:10px;padding:10px}'
      + '.vcr-field{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:#cbd5e1}'
      + '.vcr-field input,.vcr-field select{width:105px;padding:5px 8px;border-radius:8px;border:1px solid rgba(148,163,184,.3);background:#0f172a;color:#f8fafc;font-weight:700;font-size:12.5px}'
      + '.vcr-btn{background:rgba(56,189,248,.18);border:1px solid rgba(56,189,248,.4);color:#e0f2fe;border-radius:8px;padding:6px 12px;font-size:12px;font-weight:700;cursor:pointer}'
      + '.vcr-btn:disabled{opacity:.5;cursor:not-allowed}'
      + '.vcr-btn-sub{background:rgba(148,163,184,.12);border:1px solid rgba(148,163,184,.25);color:#cbd5e1;border-radius:8px;padding:5px 10px;font-size:12px;cursor:pointer}'
      + '.vcr-meta{font-size:12px;color:#94a3b8;margin-bottom:8px;line-height:1.5}'
      + '.vcr-list{display:flex;flex-direction:column;gap:6px;margin-bottom:10px}'
      + '.vcr-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;background:rgba(30,41,59,.45);border:1px solid rgba(148,163,184,.12);border-radius:8px;padding:7px 10px;font-size:12px}'
      + '.vcr-pre{white-space:pre-wrap;word-break:break-word;background:#0b1220;border:1px solid rgba(148,163,184,.16);border-radius:10px;padding:10px 12px;font-size:12px;line-height:1.55;color:#cbd5e1;max-height:280px;overflow:auto;margin:0}';
    try { if (document.head) document.head.appendChild(s); } catch (e) {} /* 261220-2041A */
  }

  function render(root, data) { /* 261220-1929A 목록·검출 모양 방어 */
    if (!root) return;
    if (!data || !data.ok) {
      try { root.innerHTML = '<div class="vcr-card"><div class="vcr-head"><div class="vcr-head-l"><span class="vcr-dot"></span><span class="vcr-title">VR 2주 사이클 리포트</span><span class="vcr-badge vcr-bad">불러오기 실패</span></div><button type="button" class="vcr-btn-sub" id="vcr-reload-btn">다시 확인</button></div><div class="vcr-meta">' + esc((data && data.error) || '리포트 상태를 확인하지 못했어요.') + '</div></div>';
      } catch (e) {} var rb = null; try { rb = document.getElementById('vcr-reload-btn'); } catch (e) {} /* 261220-2041A */
      try { if (rb) rb.addEventListener('click', function () { load(root, false); }); } catch (e) {}
      return;
    }

    var latest = data.latest;
    var lint = (data.latest_lint && typeof data.latest_lint === 'object') ? data.latest_lint : { ok: true, violations: [] };
    var violations = Array.isArray(lint.violations) ? lint.violations.filter(function (x) { return typeof x === 'string'; }) : [];
    var lintBadge = lint.ok
      ? '<span class="vcr-badge vcr-ok">판단 문구 0건 통과</span>'
      : '<span class="vcr-badge vcr-bad">금지어 검출: ' + esc(violations.join(', ')) + '</span>';

    var reports = Array.isArray(data.reports) ? data.reports.filter(function (r) { return r && typeof r === 'object'; }) : [];
    var listHtml = reports.length
      ? reports.slice(0, 5).map(function (r) {
          return '<div class="vcr-row"><span><strong>' + esc(r.name) + '</strong></span><span>' + esc(fmtBytes(r.bytes)) + ' · ' + esc(String(r.mtime || '').slice(0, 16).replace('T', ' ')) + '</span></div>';
        }).join('')
      : '<div class="vcr-meta">아직 저장된 2주 사이클 리포트가 없어요. 아래 버튼으로 첫 리포트를 만들 수 있어요.</div>';

    try { root.innerHTML = ''
      + '<div class="vcr-card">'
      + '  <div class="vcr-head">'
      + '    <div class="vcr-head-l">'
      + '      <span class="vcr-dot"></span>'
      + '      <span class="vcr-title">VR 2주 사이클 리포트 (NAS 자동 저장)</span>'
      + '      ' + lintBadge
      + '    </div>'
      + '    <button type="button" class="vcr-btn-sub" id="vcr-reload-btn">새로고침</button>'
      + '  </div>'
      + '  <div class="vcr-meta">저장 위치: <code>' + esc(data.nas_dir || '미확인') + '</code> · 주기: ' + esc(data.cycle_days || 14) + '일 · 누적 스냅샷: ' + esc(data.snapshots_count || 0) + '건</div>'
      + '  <div class="vcr-ctrl">'
      + '    <label class="vcr-field">종목<select id="vcr-in-sym"><option value="TQQQ">TQQQ</option><option value="SOXL">SOXL</option></select></label>'
      + '    <label class="vcr-field">방식<select id="vcr-in-mode"><option value="거치식">거치식</option><option value="적립식">적립식</option><option value="인출식">인출식</option></select></label>'
      + '    <label class="vcr-field">V ($)<input id="vcr-in-v" type="number" step="100" value="10000"></label>'
      + '    <label class="vcr-field">Pool ($)<input id="vcr-in-pool" type="number" step="50" value="5000"></label>'
      + '    <label class="vcr-field">G (완충)<input id="vcr-in-g" type="number" step="1" value="10"></label>'
      + '    <label class="vcr-field">적립/인출 ($)<input id="vcr-in-dep" type="number" step="50" value="500"></label>'
      + '    <button type="button" class="vcr-btn" id="vcr-gen-btn"' + (_busy ? ' disabled' : '') + '>' + (_busy ? '생성 중…' : '리포트 생성·NAS 저장') + '</button>'
      + '  </div>'
      + (_msg ? '<div class="vcr-meta" style="color:#7dd3fc">' + esc(_msg) + '</div>' : '')
      + '  <div class="vcr-list">' + listHtml + '</div>'
      + (latest && data.latest_markdown
          ? '<pre class="vcr-pre">' + esc(data.latest_markdown) + '</pre>'
          : '')
      + '</div>'; } catch (e) { return; } /* 261220-2041A */

    var rbtn = null; try { rbtn = document.getElementById('vcr-reload-btn'); } catch (e) {}
    try { if (rbtn) rbtn.addEventListener('click', function () { load(root, false); }); } catch (e) {}
    var gbtn = null; try { gbtn = document.getElementById('vcr-gen-btn'); } catch (e) {}
    try { if (gbtn) gbtn.addEventListener('click', function () { generate(root); }); } catch (e) {}
  }

  function load(root, autoCheck) {
    if (typeof fetch !== 'function') { render(root, { ok: false, error: '조회 기능을 쓸 수 없어요.' }); return; }
    var url = API + (autoCheck ? '?auto=1&_=' : '?_=' ) + Date.now();
    var _p; try { _p = fetch(url, { headers: { Accept: 'application/json' }, cache: 'no-store' }); } catch (e) { render(root, { ok: false, error: '조회 기능을 쓸 수 없어요.' }); return; } /* 261220-2041A */
    Promise.resolve(_p)
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) { render(root, data); })
      .catch(function (err) { render(root, { ok: false, error: err && err.message }); });
  }

  function generate(root) {
    if (_busy) return;
    if (typeof fetch !== 'function') { _msg = '요청 오류: 조회 기능을 쓸 수 없어요.'; render(root, { ok: false, error: _msg }); return; }
    _busy = true;
    _msg = '';
    var _val = function (id, fb) { try { var e = document.getElementById(id); return (e && e.value) || fb; } catch (e) { return fb; } }; /* 261220-2041A */
    var _num = function (id, fb) { var t = String(_val(id, fb)).trim(); return /^-?(0|[1-9]\d*)(\.\d+)?$/.test(t) ? Number(t) : fb; }; /* 261221-1941B 빈값·16진·지수 표기는 기본값으로 */
    var payload = { symbol: _val('vcr-in-sym', 'TQQQ'), mode: _val('vcr-in-mode', '거치식'), v: _num('vcr-in-v', 10000), pool: _num('vcr-in-pool', 5000), g: _num('vcr-in-g', 10), deposit: _num('vcr-in-dep', 500) };
    var gbtn = null; try { gbtn = document.getElementById('vcr-gen-btn'); } catch (e) {}
    try { if (gbtn) { gbtn.disabled = true; gbtn.textContent = '생성 중…'; } } catch (e) {}
    var _pg; try { _pg = fetch(API, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(payload)
    }); } catch (e) { _busy = false; _msg = '요청 오류: 조회 기능을 쓸 수 없어요.'; render(root, { ok: false, error: _msg }); return; } /* 261220-2041A 잠금 해제 */
    Promise.resolve(_pg)
      .then(function (r) { return r.json(); })
      .then(function (res) {
        _busy = false;
        if (res && res.ok) {
          _msg = '저장 완료: ' + res.report_path + ' (' + fmtBytes(res.bytes) + ')';
        } else {
          _msg = '생성 실패: ' + ((res && res.error) || '알 수 없는 오류');
        }
        load(root, false);
      })
      .catch(function (err) {
        _busy = false;
        _msg = '요청 오류: ' + (err && err.message);
        load(root, false);
      });
  }

  function ensureRoot() {
    var r = null; try { r = document.getElementById(ROOT_ID); } catch (e) { return null; } /* 261220-2041A */
    if (r) return r;
    var anchor = null; try { anchor = document.getElementById('invest-kr-drawdown-root') || document.getElementById('invest-macro-card-root'); } catch (e) { return null; }
    try { if (anchor && anchor.parentNode) { r = document.createElement('div'); if (!r) return null; r.id = ROOT_ID; anchor.parentNode.insertBefore(r, anchor.nextSibling); return r; } } catch (e) { return null; }
    return null;
  }

  function init() {
    injectStyle();
    var root = ensureRoot();
    if (!root) return;
    load(root, true);
  }

  try { if (typeof document !== 'undefined' && document && document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', function () { try { init(); } catch (e) {} }); } else { init(); } } catch (e) {} /* 261220-2041A */
  try { window.InvestVrCycleReport = { reload: function () { var r = ensureRoot(); if (r) load(r, false); } }; } catch (e) {}
})();
