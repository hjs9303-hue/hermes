/* textbook-feedback.js — 교재 원클릭 피드백 카드 (261221-TB-PREF1)
 * hermes-paper-ui .hp-card/.hp-kpi + 웜아이보리 토큰. 칩 1초 디바운스.
 * 사용: <div data-textbook-feedback data-scope="ict_chart" data-doc-id="..."></div>
 *       또는 TextbookFeedback.mount(el, {scope:'study_exam', docId:'...'})
 * 끄기: html[data-paper-ui="0"] 또는 window.PAPER_UI_V1 === 0 이면 렌더하지 않는다.
 */
(function () {
  'use strict';
  if (window.PAPER_UI_V1 === 0 || window.PAPER_UI_V1 === '0') return;
  if (document.documentElement.getAttribute('data-paper-ui') === '0') return;

  var CHIPS = [
    ['too_long', '너무 길어요'], ['more_svg', '도식 더'], ['more_metaphor', '비유 더'],
    ['more_trap', '함정 더'], ['more_checklist', '체크리스트 더'], ['just_right', '딱 좋아요']
  ];
  var STYLE_ID = 'tb-fb-style';

  function ensureStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = [
      '.tb-fb{max-width:100%;box-sizing:border-box}',
      '.tb-fb *{box-sizing:border-box}',
      /* hp 토큰이 없는 화면에서도 웜아이보리로 보이게 폴백을 둔다 */
      '.tb-fb .hp-card{background:var(--hp-card,#fffdf7);color:var(--hp-ink,#1b1913);',
      'border:1px solid var(--hp-line,#d8d2c4);border-top:3px solid var(--hp-accent,#2f5d8c);',
      'border-radius:16px;padding:14px;box-shadow:0 2px 10px rgba(90,70,40,.07)}',
      '.tb-fb .tb-fb-title{font-size:15px;font-weight:800;letter-spacing:-.02em}',
      '.tb-fb .tb-fb-sub{font-size:12px;color:var(--hp-muted,#5c574b);margin-top:2px;word-break:keep-all}',
      '.tb-fb .tb-fb-kpis{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:10px 0}',
      '.tb-fb .hp-kpi{background:var(--hp-soft,#fbf8f1);border:1px solid var(--hp-line,#d8d2c4);',
      'border-radius:12px;padding:9px;min-width:0}',
      '.tb-fb .hp-kpi-k{font-size:12.5px;font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.tb-fb .hp-kpi-v{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums;line-height:1.25}',
      '.tb-fb .tb-fb-chips{display:flex;flex-wrap:wrap;gap:6px}',
      '.tb-fb .tb-fb-chip{appearance:none;border:1px solid var(--hp-line,#d8d2c4);',
      'background:var(--hp-soft,#fbf8f1);color:var(--hp-ink,#1b1913);border-radius:999px;',
      'padding:7px 11px;font-size:13px;font-weight:700;line-height:1.2;cursor:pointer;max-width:100%}',
      '.tb-fb .tb-fb-chip[aria-pressed="true"]{background:var(--hp-accent-bg,#edf2f8);',
      'border-color:var(--hp-accent,#2f5d8c);color:var(--hp-accent,#2f5d8c)}',
      '.tb-fb .tb-fb-chip:disabled{opacity:.55;cursor:default}',
      '.tb-fb .tb-fb-status{font-size:12px;color:var(--hp-muted,#5c574b);min-height:16px;margin-top:8px}'
    ].join('');
    document.head.appendChild(s);
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function mount(root, opts) {
    if (!root) return null;
    opts = opts || {};
    var scope = opts.scope || root.getAttribute('data-scope') || 'ict';
    var docId = opts.docId || root.getAttribute('data-doc-id') || '';
    ensureStyle();
    root.classList.add('tb-fb');
    root.textContent = '';

    var card = el('section', 'hp-card');
    card.appendChild(el('div', 'tb-fb-title', '이 교재, 취향에 맞나요?'));
    card.appendChild(el('div', 'tb-fb-sub', '한 번 눌러 주시면 다음 교재부터 길이가·도식이 조금씩 맞춰져요.'));

    var kpis = el('div', 'tb-fb-kpis hp-kpi-grid');
    var kpiMatch = el('div', 'hp-kpi');
    kpiMatch.appendChild(el('div', 'hp-kpi-k', '선호 일치도'));
    var matchV = el('div', 'hp-kpi-v', '—');
    kpiMatch.appendChild(matchV);
    var kpiN = el('div', 'hp-kpi');
    kpiN.appendChild(el('div', 'hp-kpi-k', '반영된 피드백'));
    var nV = el('div', 'hp-kpi-v', '0건');
    kpiN.appendChild(nV);
    kpis.appendChild(kpiMatch); kpis.appendChild(kpiN);
    card.appendChild(kpis);

    var chips = el('div', 'tb-fb-chips');
    var status = el('div', 'tb-fb-status');
    status.setAttribute('aria-live', 'polite');
    var lastSentAt = 0, sending = false, buttons = [];

    function renderPref(pref) {
      if (!pref) return;
      matchV.textContent = (pref.match_score == null) ? '—' : Math.round(pref.match_score) + '%';
      nV.textContent = (pref.n_events || 0) + '건';
    }

    CHIPS.forEach(function (pair) {
      var b = el('button', 'tb-fb-chip', pair[1]);
      b.type = 'button';
      b.setAttribute('aria-pressed', 'false');
      b.addEventListener('click', function () {
        var now = Date.now();
        if (sending || now - lastSentAt < 1000) return; /* 1초 디바운스 */
        sending = true; lastSentAt = now;
        buttons.forEach(function (x) { x.disabled = true; });
        status.textContent = '반영 중…';
        fetch('/api/textbook/feedback', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ scope: scope, feedback: pair[0], doc_id: docId })
        }).then(function (r) { return r.json(); }).then(function (d) {
          if (d && d.ok) {
            buttons.forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
            renderPref(d.pref);
            status.textContent = d.gate_open ? '고마워요. 다음 교재에 반영할게요.'
              : '고마워요. 몇 번 더 쌓이면 취향이 움직이기 시작해요.';
          } else {
            status.textContent = '지금은 반영이 꺼져 있어요.';
          }
        }).catch(function () {
          status.textContent = '전송에 실패했어요. 잠시 뒤 다시 눌러 주세요.';
        }).then(function () {
          sending = false;
          setTimeout(function () { buttons.forEach(function (x) { x.disabled = false; }); },
            Math.max(0, 1000 - (Date.now() - lastSentAt)));
        });
      });
      buttons.push(b);
      chips.appendChild(b);
    });
    card.appendChild(chips);
    card.appendChild(status);
    root.appendChild(card);

    fetch('/api/textbook/pref?scope=' + encodeURIComponent(scope),
      { credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d && d.ok) renderPref(d.pref); })
      .catch(function () { /* 조회 실패해도 칩은 동작한다 */ });

    return { root: root, renderPref: renderPref };
  }

  function autoInit() {
    document.querySelectorAll('[data-textbook-feedback]').forEach(function (n) { mount(n); });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', autoInit);
  } else { autoInit(); }

  window.TextbookFeedback = { mount: mount, chips: CHIPS };
})();
