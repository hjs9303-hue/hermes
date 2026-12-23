/* ===== app-bootstrap.js — 부팅 시 즉시 실행(폴링 시작·초기 로드)
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        // 자비스식 우선순위 핵심 뉴스 로딩 (관심종목 맞춤형 연동)
        async function loadJarvisPriorityNews() {
            const container = document.getElementById('jarvis-priority-news');
            if (!container) return;
            try {
                // 1. 사용자 관심 종목 설정 조회
                let watchlist = ['NVDA', 'SPY', 'QQQ', 'BTC'];
                try {
                    const setRes = await fetch('/api/settings');
                    const setData = await setRes.json();
                    if (setData.settings && Array.isArray(setData.settings.watchlist) && setData.settings.watchlist.length > 0) {
                        watchlist = setData.settings.watchlist.map(w => w.trim().toUpperCase());
                    }
                } catch (_) {}

                // 2. 주요 뉴스 후보 조회
                const res = await fetch('/api/news/feed?scope=key&sort=importance&limit=30');
                const data = await res.json();
                const allItems = data.items || [];

                // 3. 관심종목 관련 뉴스 우선 정렬, 없으면 일반 주요 실적 뉴스
                let matchedItems = allItems.filter(item => {
                    const tickers = (item.tickers || []).map(t => t.toUpperCase());
                    return tickers.some(t => watchlist.includes(t) || (t === '000660' && watchlist.includes('SK하이닉스')) || (t === '005930' && watchlist.includes('삼성전자')));
                });

                let displayItems = [];
                if (matchedItems.length > 0) {
                    displayItems = matchedItems.slice(0, 3);
                } else {
                    displayItems = allItems.slice(0, 3);
                }

                if (displayItems.length === 0) {
                    container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.88rem;">현재 주요 핵심 알림이 없습니다.</div>';
                    return;
                }

                container.innerHTML = displayItems.map(item => {
                    const cleanTitle = escapeHtml(item.title.split('\n')[0].substring(0, 75));
                    const ticker = (item.tickers && item.tickers.length > 0) ? item.tickers[0] : '';
                    const isWatchlist = watchlist.includes(ticker);
                    let actionHtml = '';
                    if (ticker) {
                        actionHtml = `<button class="btn-action" style="padding: 3px 8px; font-size: 0.75rem; ${isWatchlist ? 'border-color: #3b82f6; color: #60a5fa;' : ''}" onclick="event.stopPropagation(); loadStockChartAndStrategy('${ticker}'); switchTab('tab-charts');">${ticker} 차트</button>`;
                    }
                    const url = item.url ? item.url : '';
                    return `
                        <div style="background: rgba(255,255,255,0.04); border-left: 3px solid ${isWatchlist ? '#3b82f6' : '#64748b'}; border-radius: 6px; padding: 10px 12px;">
                            <div style="font-weight: 600; font-size: 0.88rem; color: #f8fafc; margin-bottom: 4px; line-height: 1.4;">
                                ${isWatchlist ? '<span class="badge" style="background:#1e3a8a; color:#93c5fd; padding:1px 6px; font-size:0.7rem; margin-right:4px;">관심</span>' : ''}
                                ${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" style="color: inherit; text-decoration: none;">${cleanTitle} </a>` : cleanTitle}
                            </div>
                            <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.78rem; color: #94a3b8;">
                                <span>${escapeHtml(item.source || '시장 뉴스')} · ${escapeHtml(item.sector_label || '주요')}</span>
                                ${actionHtml}
                            </div>
                        </div>
                    `;
                }).join('');
            } catch (err) {
                container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.85rem;">핵심 뉴스 로딩 실패</div>';
            }
        }

        // 초기 로드 시 실행 중인 작업 확인 및 상시 폴링 활성화 (실행 중인 작업이 있으면 자동 추적)
        pollActiveJobs();
        startJobsPolling();
        loadJarvisPriorityNews();
        loadBotsStatus();
        initWebSocket();

        document.getElementById('server-time').textContent = '조회 중…';