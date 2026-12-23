/* 투자 탭 '내 타점 알림' — 2026-12-13 키링4
   탭 버튼은 있는데 뷰도 스크립트도 없어서 누르면
   "loadInvestmentAlertSettings is not defined" 로 조용히 죽던 것을 살린다.
   뷰를 여기서 만들어 넣어 index.html 을 키우지 않는다. */
(function () {
  'use strict';

  var VIEW_ID = 'invest-subview-alerts';

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function ensureView() {
    var view = document.getElementById(VIEW_ID);
    if (view) return view;
    var host = document.getElementById('tab-investment') || document.body;
    view = document.createElement('div');
    view.id = VIEW_ID;
    view.className = 'card';
    view.style.cssText = 'display:none;border:1px solid rgba(56,189,248,0.2);background:rgba(15,23,42,0.4);';
    view.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">' +
      '<div style="font-weight:700;color:#93c5fd;">내 타점 알림</div>' +
      '<span id="invest-alert-state" class="badge" style="background:rgba(148,163,184,0.15);color:#cbd5e1;">불러오는 중</span>' +
      '</div>' +
      '<div id="invest-alert-body" style="font-size:0.88rem;line-height:1.7;color:#cbd5e1;">알림 설정을 읽는 중입니다...</div>';
    host.appendChild(view);
    return view;
  }

  window.loadInvestmentAlertSettings = function () {
    var view = ensureView();
    // 다른 하위 뷰를 모두 감춘다(이 뷰만 보이게).
    ['chabun', 'channels', 'gten', 'jasan', 'search', 'infinite', 'vr', 'backtest',
      'portfolio', 'tools', 'compound', 'knowledge', 'validation', 'workflow'].forEach(function (s) {
      var el = document.getElementById('invest-subview-' + s);
      if (el) el.style.display = 'none';
    });
    view.style.display = 'block';

    var stateEl = document.getElementById('invest-alert-state');
    var bodyEl = document.getElementById('invest-alert-body');

    fetch('/api/investment/alert-settings')
      .then(function (res) { return res.json(); })
      .then(function (data) {
        var s = (data && data.settings) || null;
        if (!s) {
          if (stateEl) stateEl.textContent = '자료 없음';
          if (bodyEl) bodyEl.textContent = '알림 설정을 읽지 못했어요.';
          return;
        }
        var on = s.enabled === true;
        if (stateEl) {
          stateEl.textContent = on ? '켜짐' : '꺼짐';
          stateEl.style.background = on ? 'rgba(52,211,153,0.15)' : 'rgba(148,163,184,0.15)';
          stateEl.style.color = on ? '#34d399' : '#cbd5e1';
        }
        var tickers = (s.tickers || []).join(', ') || '-';
        var times = (s.times || []).join(', ') || '-';
        var strategies = (s.strategies || []).join(', ') || '-';
        var via = (s.notify_via || []).join(', ') || '-';
        if (bodyEl) {
          bodyEl.innerHTML =
            '<div><strong style="color:#93c5fd;">감시 종목</strong> ' + esc(tickers) + '</div>' +
            '<div><strong style="color:#93c5fd;">알림 시각</strong> ' + esc(times) + '</div>' +
            '<div><strong style="color:#93c5fd;">전략</strong> ' + esc(strategies) + '</div>' +
            '<div><strong style="color:#93c5fd;">받는 곳</strong> ' + esc(via) + '</div>' +
            '<div style="margin-top:8px;font-size:0.8rem;color:#94a3b8;">설정을 바꾸려면 알림 봇 설정에서 수정하세요.</div>';
        }
      })
      .catch(function () {
        if (stateEl) stateEl.textContent = '오류';
        if (bodyEl) bodyEl.textContent = '알림 설정을 불러오지 못했어요.';
      });
  };
})();
