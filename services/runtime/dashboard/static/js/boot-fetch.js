
    /* 2026-12-12 3단계: 여러 스크립트가 같은 API를 동시에 부를 때 서버는 한 번만 계산한다.
       - 같은 주소 GET /api/* 을 1.5초 안에 다시 부르면 먼저 온 응답을 복사해 준다.
       - refresh=1(강제 새로고침), POST, 다른 사이트 주소는 그대로 통과시킨다. */
    (function () {
        if (window.__hermesFetchDeduped) return;
        window.__hermesFetchDeduped = true;
        const nativeFetch = window.fetch.bind(window);
        const inflight = new Map();
        const WINDOW_MS = 1500;
        function normalize(input, init) {
            const raw = typeof input === 'string' ? input : (input && input.url) || '';
            if (!raw) return null;
            let u;
            try { u = new URL(raw, location.href); } catch (_) { return null; }
            if (u.origin !== location.origin) return null;
            if (!u.pathname.startsWith('/api/')) return null;
            if (u.searchParams.get('refresh') === '1') return null;
            if (/^\/api\/(action|bots\/restart|backup|vault|layout)/.test(u.pathname)) return null;
            if (init && init.method && String(init.method).toUpperCase() !== 'GET') return null;
            if (init && init.body) return null;
            return u.pathname + u.search;
        }
        window.fetch = function (input, init) {
            const key = normalize(input, init);
            if (!key) return nativeFetch(input, init);
            const signal = init && init.signal;
            const now = Date.now();
            let entry = inflight.get(key);
            if (!entry || now - entry.ts >= WINDOW_MS) {
                const cleanInit = Object.assign({}, init || {});
                delete cleanInit.signal;
                const promise = nativeFetch(input, cleanInit).then(async (r) => {
                    const body = await r.arrayBuffer();
                    const headers = new Headers(r.headers);
                    headers.delete('content-encoding');
                    headers.delete('content-length');
                    return { status: r.status, statusText: r.statusText, headers: headers, body: body };
                });
                entry = { ts: now, promise: promise };
                inflight.set(key, entry);
                setTimeout(() => { if (inflight.get(key) === entry) inflight.delete(key); }, WINDOW_MS + 500);
            }
            const make = () => entry.promise.then((env) => new Response(env.body, {
                status: env.status, statusText: env.statusText, headers: env.headers
            }));
            if (!signal) return make();
            return new Promise((resolve, reject) => {
                let settled = false;
                const onAbort = () => {
                    if (settled) return;
                    settled = true;
                    reject(signal.reason || new DOMException('Aborted', 'AbortError'));
                };
                if (signal.aborted) { onAbort(); return; }
                signal.addEventListener('abort', onAbort, { once: true });
                make().then((r) => {
                    if (settled) return;
                    settled = true;
                    signal.removeEventListener('abort', onAbort);
                    resolve(r);
                }, (e) => {
                    if (settled) return;
                    settled = true;
                    signal.removeEventListener('abort', onAbort);
                    reject(e);
                });
            });
        };
    })();
    