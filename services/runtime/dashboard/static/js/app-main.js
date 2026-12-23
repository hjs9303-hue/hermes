/* ===== app-main.js — 호환 로더 (261212-74, 2026-12-13)
   원래 9,832줄 단일 파일이던 메인 로직을 static/js/modules/app-*.js 15개로 나눴습니다.
   index.html 은 이제 모듈 15개를 직접 순서대로 불러옵니다.
   이 파일은 예전 index.html(app-main.js 를 부르는 판)을 캐시해 둔 브라우저를 위한 호환 로더입니다.
   - 이미 모듈이 페이지에 실려 있으면 아무 것도 하지 않습니다(두 번 정의 금지).
   - 파싱 중이면 document.write 로 동기 로드해 원래의 실행 순서를 그대로 지킵니다. ===== */
(function () {
    var files = [
        '/static/js/modules/app-chat.js',
        '/static/js/modules/app-invest-portfolio.js',
        '/static/js/modules/app-invest-vr.js',
        '/static/js/modules/app-nav-home.js',
        '/static/js/modules/app-books.js',
        '/static/js/modules/app-invest-search.js',
        '/static/js/modules/app-ops.js',
        '/static/js/modules/app-ops-status.js',
        '/static/js/modules/app-ops-admin.js',
        '/static/js/modules/app-common.js',
        '/static/js/modules/app-settings.js',
        '/static/js/modules/app-backup-layout.js',
        '/static/js/modules/app-jobs.js',
        '/static/js/modules/app-bootstrap.js',
        '/static/js/modules/app-knowledge.js'
    ];
    var v = '261213_74';
    // 이미 모듈이 실려 있으면(새 index.html) 아무 것도 하지 않는다.
    if (window.__HERMES_APP_MAIN_SPLIT__) return;
    if (document.querySelectorAll('script[src*="/modules/app-"]').length >= files.length) return;
    window.__HERMES_APP_MAIN_SPLIT__ = true;
    if (document.readyState === 'loading') {
        for (var i = 0; i < files.length; i++) {
            document.write('<script src="' + files[i] + '?v=' + v + '"><\/script>');
        }
        return;
    }
    (function next(i) {
        if (i >= files.length) return;
        var s = document.createElement('script');
        s.src = files[i] + '?v=' + v;
        s.onload = s.onerror = function () { next(i + 1); };
        document.head.appendChild(s);
    })(0);
})();
