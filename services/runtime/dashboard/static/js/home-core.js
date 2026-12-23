
(function () {
    const byId = (id) => document.getElementById(id);
    const txt = (v, d) => (v === null || v === undefined || v === '') ? (d || '-') : String(v);
    const clip = (s, n) => { s = String(s || ''); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
    async function getJSON(url, timeoutMs) {
        const r = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(timeoutMs || 6000) });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
    }
    function relTime(iso) {
        const t = Date.parse(iso || '');
        if (!Number.isFinite(t)) return '';
        const min = Math.round((Date.now() - t) / 60000);
        if (min < 1) return '방금';
        if (min < 60) return min + '분 전';
        if (min < 60 * 24) return Math.round(min / 60) + '시간 전';
        return Math.round(min / 1440) + '일 전';
    }
    function safeText(s) { return String(s == null ? '' : s).replace(/[<>&]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;' }[c])); }

    function renderCore(s10, temp, bots, fit) {
        const tsEl = byId('core-ts');
        if (tsEl) tsEl.textContent = (s10 && s10.ts) ? s10.ts.slice(11, 16) + ' 기준' : '시각 미확인';

        // 1. 투자 — 시장 온도 + 신호 건수 (종목별 점수는 투자 탭에서)
        const invEl = byId('core-invest'), invSub = byId('core-invest-sub');
        const m = (s10 && s10.market) || {};
        if (invEl) {
            if (temp && temp.status === 'success' && typeof temp.temperature === 'number') {
                invEl.textContent = temp.temperature.toFixed(1) + '°C';
            } else if (m.ok) {
                invEl.textContent = m.signal_count > 0 ? '신호 ' + txt(m.signal_count, '0') + '건' : '신호 없음';
            } else {
                invEl.textContent = '자료 없음';
            }
        }
        if (invSub) {
            const parts = [];
            if (temp && temp.zone_label) parts.push(String(temp.zone_label).replace(/\s*\(.*\)\s*$/, ''));
            if (m.ok) parts.push('신호 ' + txt(m.signal_count, '0') + '건');
            if (m.state_label) parts.push(m.state_label + (m.ts ? ' ' + m.ts.slice(11, 16) : ''));
            invSub.textContent = parts.join(' · ') || '투자 탭에서 확인';
        }

        // 2. 공부 — 부교공 새 자료
        const stEl = byId('core-study'), stSub = byId('core-study-sub');
        const s = (s10 && s10.study) || {};
        const studyReady = s && typeof s.new_count === 'number';
        if (stEl) {
            stEl.textContent = !studyReady ? '확인 중…'
                : (s.mounted === false ? 'NAS 미연결' : '새 자료 ' + s.new_count + '건');
        }
        if (stSub) {
            stSub.textContent = !studyReady ? '잠시 뒤 채워집니다'
                : (s.mounted === false ? '공부방에서 확인'
                    : (s.new_count > 0 ? '부교공 운전직 자료 · 눌러서 열기' : '오늘 새로 만든 자료 없음'));
        }

        // 3. 실행 — 오늘 퀘스트 진행률 + 근무
        const exEl = byId('core-exec'), exSub = byId('core-exec-sub');
        const rpg = (fit && (fit.life_rpg || fit)) || {};
        const qs = rpg.quests_summary || {};
        if (exEl) {
            exEl.textContent = qs.total ? '할 일 ' + txt(qs.completed, '0') + '/' + txt(qs.total, '0') : '기록 확인 중';
        }
        if (exSub) {
            const parts = [];
            if (rpg.shift_today) parts.push(rpg.shift_today + ' 근무');
            if (qs.total) parts.push(Math.round((Number(qs.completed) || 0) / Number(qs.total) * 100) + '% 완료');
            exSub.textContent = parts.join(' · ') || '성장·생활 탭에서 확인';
        }

        // 4. 시스템 — 한 줄 상태 (봇별 건수는 운영 탭에서)
        const sysEl = byId('core-sys'), sysSub = byId('core-sys-sub');
        const okBots = bots && bots.status === 'success';
        if (sysEl) sysEl.textContent = okBots ? (Number(bots.abnormal_count) > 0 ? '확인 필요' : '정상 가동') : '미확인';
        if (sysSub) {
            sysSub.textContent = okBots
                ? '서비스·웹 대시보드 ' + (bots.measured_at ? bots.measured_at.slice(11, 16) : '') + ' 점검'
                : '운영 탭에서 확인';
        }
    }

    // 2026-12-12 3단계: 네 칸 + 소식 3건을 /api/summary/10sec 한 번으로 받는다.
    // 서버가 느린 칸(시장 온도·뉴스)을 뒤에서 채우므로, 준비 중이면 잠깐 뒤 한 번만 더 묻는다.
    let corePendingTimer = null;

    function renderCoreFailed() {
        const set = (id, v) => { const el = byId(id); if (el) el.textContent = v; };
        set('core-invest', '확인 필요'); set('core-invest-sub', '잠시 뒤 다시 시도합니다');
        set('core-study', '확인 필요'); set('core-study-sub', '공부방에서 확인할 수 있습니다');
        set('core-exec', '확인 필요'); set('core-exec-sub', '성장·생활 탭에서 확인할 수 있습니다');
        set('core-sys', '확인 필요'); set('core-sys-sub', '운영 탭에서 확인할 수 있습니다');
        const tsEl = byId('core-ts');
        if (tsEl) {
            tsEl.textContent = '요약 조회 실패 · 다시 시도';
            tsEl.style.cursor = 'pointer';
            tsEl.onclick = () => { tsEl.onclick = null; tsEl.textContent = '다시 불러오는 중…'; loadCore(0); };
        }
    }

    function renderNewsEmpty(message) {
        const box = byId('home-recent-news');
        if (!box) return;
        box.innerHTML = '<div style="font-size:0.84rem;color:var(--text-muted);">' + message + '</div>';
    }

    async function loadCore(attempt) {
        attempt = attempt || 0;
        let bundle = null;
        try { bundle = await getJSON('/api/summary/10sec', 8000); } catch (e) { bundle = null; }
        if (!bundle || bundle.ok === false) {
            renderCoreFailed();
            if (attempt < 1) setTimeout(() => loadCore(attempt + 1), 2500);
            return;
        }
        // 서비스 워커가 남긴 예전 형식 응답(칸 묶음이 없음)이면 예전처럼 따로 받아온다.
        if (!bundle.temperature && !bundle.bots && !bundle.fitness && !bundle.news) {
            const [tempOld, botsOld, fitOld] = await Promise.allSettled([
                getJSON('/api/investment/market-temperature', 7000),
                getJSON('/api/bots/status', 7000),
                getJSON('/api/fitness/dashboard', 7000)
            ]);
            const val = (r) => (r.status === 'fulfilled' ? r.value : null);
            try { renderCore(bundle, val(tempOld), val(botsOld), val(fitOld)); } catch (e) { renderCoreFailed(); }
            loadRecentNews();
            return;
        }
        const sec = (k) => (bundle[k] && bundle[k].data) || null;
        try {
            renderCore(bundle, sec('temperature'), sec('bots'), sec('fitness'));
        } catch (e) {
            renderCoreFailed();
        }
        if (bundle.news && bundle.news.pending) {
            renderNewsEmpty('소식을 불러오는 중입니다…');
        } else if (bundle.news && bundle.news.ok && bundle.news.data) {
            try { renderNews(bundle.news.data); } catch (e) { renderNewsEmpty('소식을 표시하지 못했습니다. 뉴스 탭에서 확인해 주세요.'); }
        } else {
            renderNewsEmpty('지금은 보여 줄 새 소식이 없습니다. 뉴스 탭에서 직접 확인할 수 있습니다.');
        }
        if (Array.isArray(bundle.pending) && bundle.pending.length > 0 && attempt < 3) {
            clearTimeout(corePendingTimer);
            corePendingTimer = setTimeout(() => loadCore(attempt + 1), attempt === 0 ? 1200 : 2200);
        }
    }

    function renderNews(d) {
        const box = byId('home-recent-news');
        if (!box) return;
        const items = Array.isArray(d && d.items) ? d.items.slice(0, 3) : [];
        if (!items.length) {
            box.innerHTML = '<div style="font-size:0.84rem;color:var(--text-muted);">지금은 보여 줄 새 소식이 없습니다. 뉴스 탭에서 직접 확인할 수 있습니다.</div>';
            return;
        }
        box.innerHTML = items.map(it => {
            const title = clip(it.title || it.summary || '제목 없음', 62);
            const when = relTime(it.published_at || it.collected_at);
            const url = it.url ? safeText(it.url) : '';
            return '<a class="rn-item" href="' + url + '" target="_blank" rel="noopener noreferrer">'
                + '<span class="rn-t">' + safeText(title) + '</span>'
                + '<span class="rn-time">' + safeText(when) + '</span></a>';
        }).join('');
    }

    // 번들 응답에 소식이 아예 없을 때만 따로 한 번 묻는다(중복 호출 방지).
    async function loadRecentNews() {
        try {
            renderNews(await getJSON('/api/news/feed?scope=key&sort=importance', 8000));
        } catch (e) {
            renderNewsEmpty('소식을 불러오지 못했습니다. 뉴스 탭에서 확인해 주세요.');
        }
    }

    // 하단 5탭 활성 표시
    window.updateBottomHub = function (tabId) {
        const map = {
            'tab-home': 'home',
            'tab-charts': 'invest', 'tab-investment': 'invest', 'tab-vision': 'invest',
            'tab-briefing': 'news', 'tab-youtube': 'news',
            'tab-fitness': 'growth',
            'tab-ops': 'ops'
        };
        const active = map[tabId] || '';
        document.querySelectorAll('#bottom-hub .hub-tab').forEach(btn => {
            const on = btn.dataset.hub === active;
            btn.classList.toggle('active', on);
            if (on) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
        });
    };

    function tickClock() {
        const el = byId('home-clock');
        if (!el) return;
        const now = new Date();
        el.textContent = String(now.getHours()).padStart(2, '0') + ':' + String(now.getMinutes()).padStart(2, '0');
        el.title = '지금 시각';
    }

    function boot() {
        tickClock();
        setInterval(tickClock, 20000);
        loadCore(0);
        if (window.updateBottomHub) window.updateBottomHub('tab-home');
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot, { once: true });
    } else {
        boot();
    }
    setInterval(() => { if (!document.hidden) loadCore(); }, 60000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) loadCore(0); });
})();
