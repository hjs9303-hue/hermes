/* ===== app-invest-search.js — 투자 채널·GTEN·자산제곱·투자 검색·결과카드
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        let currentChannelsCategory = '';
        function getChannelFavorites() {
            try {
                return JSON.parse(localStorage.getItem('hermes_fav_channels') || '[]');
            } catch (e) {
                return [];
            }
        }
        function toggleChannelFavorite(chName, e) {
            if (e) e.stopPropagation();
            let favs = getChannelFavorites();
            if (favs.includes(chName)) {
                favs = favs.filter(x => x !== chName);
            } else {
                favs.push(chName);
            }
            localStorage.setItem('hermes_fav_channels', JSON.stringify(favs));
            loadInvestmentChannels();
        }

        async function loadInvestmentChannels() {
            const listEl = document.getElementById('channels-archive-list');
            const searchInput = document.getElementById('channels-search-input');
            const kw = searchInput ? searchInput.value.trim() : '';

            let url = '/api/investment/channels';
            const params = new URLSearchParams();
            if (currentChannelsCategory) params.set('category', currentChannelsCategory);
            if (kw) params.set('q', kw);
            if (params.toString()) url += '?' + params.toString();

            try {
                const res = await fetch(url);
                const data = await res.json();
                if (data.status !== 'success') {
                    listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">채널 로드 실패: ${escapeHtml(data.error || '오류')}</div>`;
                    return;
                }

                const totalBadge = document.getElementById('channels-total-badge');
                if (totalBadge) totalBadge.textContent = `${data.total_channels}개 채널`;

                // 카테고리 필터 버튼 렌더링 (전체 카테고리 목록 항상 유지 및 수량 배지 표시)
                const pillsEl = document.getElementById('channels-cat-pills');
                if (pillsEl && data.categories && data.categories.length > 0) {
                    const catCounts = data.category_counts || {};
                    let pillsHtml = `<button class="pill-btn ${!currentChannelsCategory ? 'active' : ''}" onclick="filterChannelsCategory('', this)">전체 (37)</button>`;
                    data.categories.forEach(cat => {
                        const active = currentChannelsCategory === cat ? 'active' : '';
                        const cnt = catCounts[cat] !== undefined ? ` (${catCounts[cat]})` : '';
                        pillsHtml += `<button class="pill-btn ${active}" onclick="filterChannelsCategory('${escapeHtml(cat)}', this)">${escapeHtml(cat)}${cnt}</button>`;
                    });
                    pillsEl.innerHTML = pillsHtml;
                }

                if (!data.channels || data.channels.length === 0) {
                    listEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; padding: 20px 0; text-align: center;">조건에 맞는 텔레그램 채널이 없습니다.</div>';
                    return;
                }

                const favs = getChannelFavorites();
                const sortedChannels = [...data.channels].sort((a, b) => {
                    const aFav = favs.includes(a.channel_name) ? 1 : 0;
                    const bFav = favs.includes(b.channel_name) ? 1 : 0;
                    if (aFav !== bFav) return bFav - aFav;
                    return a.channel_name.localeCompare(b.channel_name, 'ko');
                });

                listEl.innerHTML = `
                    <div style="display: flex; flex-direction: column; gap: 12px;">
                        ${sortedChannels.map(ch => {
                            const isFav = favs.includes(ch.channel_name);
                            const catColor = ch.category.includes('기술적') ? '#38bdf8' : (ch.category.includes('암호') ? '#f59e0b' : '#a78bfa');
                            return `
                            <div class="result-item" style="padding: 14px; margin-bottom: 0; background: rgba(30, 41, 59, 0.4); border: 1px solid ${isFav ? 'rgba(234, 179, 8, 0.4)' : 'rgba(255, 255, 255, 0.08)'}; border-radius: 8px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 6px;">
                                    <div style="font-weight: 700; font-size: 0.95rem; color: #f8fafc; display: flex; align-items: center; gap: 6px;">
                                        <button onclick="toggleChannelFavorite('${escapeHtml(ch.channel_name)}', event)" style="background: none; border: none; cursor: pointer; font-size: 1rem; padding: 0 2px;" title="${isFav ? '즐겨찾기 해제' : '즐겨찾기 추가'}">
                                            ${isFav ? '★' : '☆'}
                                        </button>
                                         ${escapeHtml(ch.channel_name)}
                                    </div>
                                    <div style="display: flex; gap: 6px; align-items: center;">
                                        <span class="badge" style="background: rgba(255,255,255,0.06); color: ${catColor}; font-size: 0.72rem;">${escapeHtml(ch.category || '기타')}</span>
                                        ${ch.insights_count ? `<span class="badge" style="background: rgba(56, 189, 248, 0.15); color: #38bdf8; font-size: 0.72rem;">관점 ${ch.insights_count}개</span>` : ''}
                                        ${ch.html_file_count ? `<span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #34d499; font-size: 0.72rem;">파일 ${ch.html_file_count}개</span>` : ''}
                                    </div>
                                </div>
                                <div style="font-size: 0.84rem; color: #cbd5e1; line-height: 1.5; background: rgba(0,0,0,0.25); padding: 10px; border-radius: 6px; border-left: 3px solid ${catColor}; word-break: break-all; margin-bottom: 10px;">
                                     <strong>대표 관점:</strong> ${escapeHtml(ch.key_sample || '내용 없음')}
                                </div>
                                <div id="channel-insights-${encodeURIComponent(ch.channel_name)}" style="display: none; margin-bottom: 10px;"></div>
                                <div style="display: flex; justify-content: flex-end; gap: 8px;">
                                    ${ch.insights_count ? `
                                    <button class="btn-action" style="padding: 4px 12px; font-size: 0.76rem; border-radius: 6px; cursor: pointer;" onclick="toggleChannelInsights('${escapeHtml(ch.channel_name)}', this)">
                                         핵심 관점 ${ch.insights_count}선 보기
                                    </button>` : ''}
                                    <a href="/api/media?path=${encodeURIComponent('/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료/' + ch.channel_name + '/messages.html')}" target="_blank" class="btn-action" style="padding: 4px 12px; font-size: 0.76rem; border-radius: 6px; text-decoration: none; display: inline-flex; align-items: center; gap: 4px;">
                                         원문 메시지 보기 →
                                    </a>
                                </div>
                            </div>
                            `;
                        }).join('')}
                    </div>
                `;
            } catch (err) {
                listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">채널 로딩 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        function filterChannelsCategory(cat, btn) {
            currentChannelsCategory = cat;
            if (btn) {
                document.querySelectorAll('#channels-cat-pills .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            loadInvestmentChannels();
        }

        function extractTickersFromText(text) {
            const tickerMap = [
                { pattern: /(?:비트코인|김비트|BTC|Bitcoin)/i, ticker: 'BTC-USD', label: 'BTC' },
                { pattern: /(?:이더리움|ETH|Ethereum)/i, ticker: 'ETH-USD', label: 'ETH' },
                { pattern: /(?:엔비디아|NVDA|Nvidia)/i, ticker: 'NVDA', label: 'NVDA' },
                { pattern: /(?:테슬라|TSLA|Tesla)/i, ticker: 'TSLA', label: 'TSLA' },
                { pattern: /(?:애플|AAPL|Apple)/i, ticker: 'AAPL', label: 'AAPL' },
                { pattern: /(?:팔란티어|PLTR|Palantir)/i, ticker: 'PLTR', label: 'PLTR' },
                { pattern: /(?:TQQQ)/i, ticker: 'TQQQ', label: 'TQQQ' },
                { pattern: /(?:SOXL)/i, ticker: 'SOXL', label: 'SOXL' },
                { pattern: /(?:QLD)/i, ticker: 'QLD', label: 'QLD' },
                { pattern: /(?:나스닥|QQQ)/i, ticker: 'QQQ', label: 'QQQ' },
                { pattern: /(?:마이크론|MU|Micron)/i, ticker: 'MU', label: 'MU' },
                { pattern: /(?:브로드컴|AVGO|Broadcom)/i, ticker: 'AVGO', label: 'AVGO' },
                { pattern: /(?:월마트|WMT|Walmart)/i, ticker: 'WMT', label: 'WMT' },
                { pattern: /(?:아마존|AMZN|Amazon)/i, ticker: 'AMZN', label: 'AMZN' }
            ];
            const found = [];
            tickerMap.forEach(item => {
                if (item.pattern.test(text) && !found.some(x => x.ticker === item.ticker)) {
                    found.push(item);
                }
            });
            return found;
        }

        function openTickerChartFromInsight(ticker) {
            switchTab('tab-charts');
            if (typeof loadStockChartAndStrategy === 'function') {
                loadStockChartAndStrategy(ticker);
            }
        }

        async function toggleChannelInsights(chName, btn) {
            const containerId = 'channel-insights-' + encodeURIComponent(chName);
            const container = document.getElementById(containerId);
            if (!container) return;

            if (container.style.display === 'block') {
                container.style.display = 'none';
                if (btn) btn.textContent = ' 핵심 관점 15선 보기';
                return;
            }

            container.style.display = 'block';
            if (btn) btn.textContent = '▲ 관점 접기';
            container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.8rem; padding: 8px;">관점 노트를 불러오는 중...</div>';

            try {
                const res = await fetch(`/api/investment/channels?channel=${encodeURIComponent(chName)}`);
                const data = await res.json();
                if (data.status !== 'success' || !data.insights || data.insights.length === 0) {
                    container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.8rem; padding: 8px;">추출된 관점 노트가 없습니다.</div>';
                    return;
                }

                container.innerHTML = `
                    <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 6px; padding: 10px; margin-top: 8px; display: flex; flex-direction: column; gap: 8px;">
                        <div style="font-size: 0.78rem; font-weight: 700; color: #38bdf8; display: flex; align-items: center; gap: 4px;">
                             ${escapeHtml(chName)} 핵심 실전 관점 (${data.total_insights}개)
                        </div>
                        <div style="max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 4px;">
                            ${data.insights.map(ins => {
                                const detected = extractTickersFromText(ins.text);
                                const tickerBadges = detected.map(d => `
                                    <button onclick="openTickerChartFromInsight('${d.ticker}')" class="badge" style="cursor: pointer; background: rgba(56, 189, 248, 0.2); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.4); font-size: 0.7rem; padding: 2px 6px; border-radius: 4px;" title="${d.ticker} 차트 & 타점 바로보기">
                                         ${d.label} 차트보기
                                    </button>
                                `).join('');
                                const searchInput = document.getElementById('channels-search-input');
                                const kw = searchInput ? searchInput.value.trim() : '';
                                let escapedText = escapeHtml(ins.text);
                                if (kw && kw.length >= 2) {
                                    const regex = new RegExp(`(${kw.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\$&')})`, 'gi');
                                    escapedText = escapedText.replace(regex, '<mark style="background: rgba(234, 179, 8, 0.35); color: #fef08a; padding: 1px 3px; border-radius: 3px;">$1</mark>');
                                }
                                return `
                                <div style="font-size: 0.8rem; color: #e2e8f0; line-height: 1.45; background: rgba(0, 0, 0, 0.25); padding: 8px; border-radius: 4px; border-left: 2px solid #38bdf8;">
                                    <div style="margin-bottom: ${detected.length ? '6px' : '0'};">${escapedText}</div>
                                    ${detected.length ? `<div style="display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end;">${tickerBadges}</div>` : ''}
                                </div>
                                `;
                            }).join('')}
                        </div>
                    </div>
                `;
            } catch (err) {
                container.innerHTML = `<div style="color: var(--red); font-size: 0.8rem; padding: 8px;">로드 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        let rawGtenData = null;
        let gtenViewMode = 'all';
        let gtenConceptCategoryFilter = '';

        function switchGtenViewMode(mode, btn) {
            gtenViewMode = mode;
            if (btn) {
                document.querySelectorAll('#invest-subview-gten .pills .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            renderGtenMaterials();
        }

        function filterGtenConceptCategory(cat, btn) {
            gtenConceptCategoryFilter = cat;
            if (btn) {
                document.querySelectorAll('#gten-concept-cat-pills .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            renderGtenMaterials();
        }

        function filterGtenMaterials() {
            renderGtenMaterials();
        }

        function renderGtenMaterials() {
            const listEl = document.getElementById('gten-materials-list');
            if (!rawGtenData) return;

            const kw = (document.getElementById('gten-search-input')?.value || '').trim().toLowerCase();
            let pdfs = rawGtenData.materials || [];
            let concepts = rawGtenData.concepts || [];

            if (kw) {
                pdfs = pdfs.filter(m => m.title.toLowerCase().includes(kw));
                concepts = concepts.filter(c => {
                    const cName = typeof c === 'string' ? c : (c.name || '');
                    const cDef = typeof c === 'string' ? '' : (c.definition || '');
                    return cName.toLowerCase().includes(kw) || cDef.toLowerCase().includes(kw);
                });
            }

            if (gtenConceptCategoryFilter) {
                concepts = concepts.filter(c => (typeof c === 'object' && c.category === gtenConceptCategoryFilter));
            }

            const showPdfs = (gtenViewMode === 'all' || gtenViewMode === 'pdf');
            const showConcepts = (gtenViewMode === 'all' || gtenViewMode === 'concept');

            let html = '';

            if (showConcepts && concepts.length > 0) {
                const catLabelMap = {
                    'finance': '재무/기업', 'macro': '거시경제', 'risk': '리스크관리',
                    'indicator': '보조지표', 'chart': '차트기술', 'bitcoin': '비트코인',
                    'asset': '자산배분', 'strategy': '매매전략', 'economy': '기초경제',
                    'psychology': '심리'
                };
                const uniqueCats = ['finance', 'macro', 'risk', 'indicator', 'chart', 'bitcoin', 'asset', 'strategy'];

                html += `
                    <div style="margin-bottom: 20px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; flex-wrap: wrap; gap: 6px;">
                            <div style="font-size: 0.86rem; font-weight: 700; color: #34d399; display: flex; align-items: center; gap: 6px;">
                                 87대 핵심 투자 개념 (${concepts.length})
                            </div>
                            <div id="gten-concept-cat-pills" style="display: flex; flex-wrap: wrap; gap: 4px;">
                                <button class="pill-btn ${!gtenConceptCategoryFilter ? 'active' : ''}" style="padding: 2px 8px; font-size: 0.72rem;" onclick="filterGtenConceptCategory('', this)">전체</button>
                                ${uniqueCats.map(cat => `
                                    <button class="pill-btn ${gtenConceptCategoryFilter === cat ? 'active' : ''}" style="padding: 2px 8px; font-size: 0.72rem;" onclick="filterGtenConceptCategory('${cat}', this)">${catLabelMap[cat] || cat}</button>
                                `).join('')}
                            </div>
                        </div>
                        <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 8px;">
                            ${concepts.map(c => {
                                const cName = typeof c === 'string' ? c : c.name;
                                const cDef = typeof c === 'string' ? '' : c.definition;
                                const cCat = typeof c === 'string' ? '' : (c.category || '');
                                const catLabel = catLabelMap[cCat] || cCat || '개념';
                                return `
                                <div class="result-item" style="padding: 10px 12px; margin-bottom: 0; background: rgba(30, 41, 59, 0.4); border: 1px solid rgba(52, 211, 153, 0.2); border-radius: 8px; display: flex; flex-direction: column; justify-content: space-between; gap: 6px;">
                                    <div style="display: flex; justify-content: space-between; align-items: center; gap: 4px;">
                                        <div style="font-weight: 700; font-size: 0.9rem; color: #34d399; display: flex; align-items: center; gap: 5px;">
                                            <span> ${escapeHtml(cName)}</span>
                                            <span class="badge" style="background: rgba(52,211,153,0.1); color: #6ee7b7; font-size: 0.68rem; padding: 1px 5px;">${escapeHtml(catLabel)}</span>
                                        </div>
                                        <button class="badge" style="cursor: pointer; background: rgba(59, 130, 246, 0.15); color: #60a5fa; border: none; font-size: 0.72rem; padding: 2px 8px; flex-shrink: 0;" onclick="quickInvestSearch('${escapeHtml(cName)}')">
                                            연관 지식 검색 →
                                        </button>
                                    </div>
                                    ${cDef ? `<div style="font-size: 0.82rem; color: #cbd5e1; line-height: 1.45; word-break: break-all;">${escapeHtml(cDef)}</div>` : ''}
                                </div>
                                `;
                            }).join('')}
                        </div>
                    </div>
                `;
            }

            if (showPdfs) {
                if (pdfs.length > 0) {
                    html += `
                        <div style="font-size: 0.86rem; font-weight: 700; color: #60a5fa; margin-bottom: 8px; display: flex; align-items: center; gap: 6px;">
                             정본 리포트 (${pdfs.length})
                        </div>
                        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px;">
                            ${pdfs.map(m => `
                                <div class="result-item" style="padding: 12px; margin-bottom: 0;">
                                    <div style="font-weight: 700; font-size: 0.9rem; color: #ffffff; margin-bottom: 6px;">
                                         ${escapeHtml(m.title)}
                                    </div>
                                    <div style="font-size: 0.78rem; color: var(--text-muted); margin-bottom: 8px;">
                                        정본 PDF (${m.size_kb} KB)
                                    </div>
                                    <a href="/api/media?path=${encodeURIComponent(m.path)}" target="_blank" class="btn-action" style="display: inline-block; text-align: center; width: 100%;">
                                         리포트 열기
                                    </a>
                                </div>
                            `).join('')}
                        </div>
                    `;
                } else if (gtenViewMode === 'pdf') {
                    html += '<div style="color: var(--text-muted); font-size: 0.9rem; padding: 16px 0;">일치하는 리포트가 없습니다.</div>';
                }
            }

            if (!html) {
                html = '<div style="color: var(--text-muted); font-size: 0.9rem; padding: 20px 0; text-align: center;">조건에 맞는 지텐 자료가 없습니다.</div>';
            }

            listEl.innerHTML = html;
        }

        async function loadGtenMaterials() {
            const listEl = document.getElementById('gten-materials-list');
            try {
                const res = await fetch('/api/investment/gten');
                const data = await res.json();
                rawGtenData = data;
                renderGtenMaterials();
            } catch (err) {
                listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">지텐 로딩 오류: ${friendlyErrMsg(err)}</div>`;
            }
        }

        let currentJasanCategory = '';
        async function loadJasanjegopMaterials() {
            const listEl = document.getElementById('jasan-materials-list');
            const searchInput = document.getElementById('jasan-search-input');
            const kw = searchInput ? searchInput.value.trim() : '';

            let url = '/api/investment/jasanjegop';
            const params = new URLSearchParams();
            if (currentJasanCategory && currentJasanCategory !== '전체') params.set('category', currentJasanCategory);
            if (kw) params.set('q', kw);
            if (params.toString()) url += '?' + params.toString();

            try {
                const res = await fetch(url);
                const data = await res.json();
                if (data.status !== 'success') {
                    listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">자산제곱 로드 실패: ${escapeHtml(data.error || '오류')}</div>`;
                    return;
                }

                const badge = document.getElementById('jasan-badge-count');
                if (badge) badge.textContent = `${data.count}종 리포트`;

                // 카테고리 필터 버튼 렌더링
                const pillsEl = document.getElementById('jasan-cat-pills');
                if (pillsEl && data.categories && pillsEl.children.length <= 1) {
                    let pillsHtml = '';
                    data.categories.forEach(cat => {
                        const isAll = (cat === '전체');
                        const active = (!currentJasanCategory && isAll) || (currentJasanCategory === cat) ? 'active' : '';
                        pillsHtml += `<button class="pill-btn ${active}" onclick="filterJasanCategory('${isAll ? '' : escapeHtml(cat)}', this)">${escapeHtml(cat)}</button>`;
                    });
                    pillsEl.innerHTML = pillsHtml;
                }

                if (!data.materials || data.materials.length === 0) {
                    listEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; padding: 20px 0; text-align: center;">조건에 맞는 자산제곱 리포트가 없습니다.</div>';
                    return;
                }

                listEl.innerHTML = `
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 10px;">
                        ${data.materials.map(m => {
                            const isCurriculum = m.category.endsWith('주차');
                            const catBg = isCurriculum ? 'rgba(234, 88, 12, 0.15)' : 'rgba(168, 85, 247, 0.15)';
                            const catColor = isCurriculum ? '#fb923c' : '#c084fc';
                            let diffBadge = '';
                            if (m.category === '1주차') {
                                diffBadge = '<span class="badge" style="background: rgba(34, 197, 94, 0.15); color: #4ade80; font-size: 0.7rem; padding: 2px 6px;">입문·필수</span>';
                            } else if (m.category === '2주차' || m.category === '3주차') {
                                diffBadge = '<span class="badge" style="background: rgba(59, 130, 246, 0.15); color: #60a5fa; font-size: 0.7rem; padding: 2px 6px;">기본·분석</span>';
                            } else {
                                diffBadge = '<span class="badge" style="background: rgba(245, 158, 11, 0.15); color: #fbbf24; font-size: 0.7rem; padding: 2px 6px;">심화·실전</span>';
                            }
                            return `
                            <div class="result-item" style="padding: 12px; margin-bottom: 0; background: rgba(30, 41, 59, 0.4); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 8px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;">
                                <div>
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                        <div style="display: flex; gap: 4px; align-items: center;">
                                            <span class="badge" style="background: ${catBg}; color: ${catColor}; font-size: 0.72rem; padding: 2px 6px;">${escapeHtml(m.category)}</span>
                                            ${diffBadge}
                                        </div>
                                        <span style="font-size: 0.74rem; color: var(--text-muted);">${m.size_kb} KB</span>
                                    </div>
                                    <div style="font-weight: 700; font-size: 0.88rem; color: #f8fafc; line-height: 1.4;">
                                         ${escapeHtml(m.title)}
                                    </div>
                                </div>
                                <a href="/api/media?path=${encodeURIComponent(m.path)}" target="_blank" class="btn-action" style="display: block; text-align: center; width: 100%; padding: 5px 0; font-size: 0.78rem; text-decoration: none; border-radius: 6px;">
                                     리포트 열기 →
                                </a>
                            </div>
                            `;
                        }).join('')}
                    </div>
                `;
            } catch (err) {
                listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">자산제곱 로딩 오류: ${friendlyErrMsg(err)}</div>`;
            }
        }

        function filterJasanCategory(cat, btn) {
            currentJasanCategory = cat;
            if (btn) {
                document.querySelectorAll('#jasan-cat-pills .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            loadJasanjegopMaterials();
        }

        function quickJasanSearch(kw, btn) {
            const searchInput = document.getElementById('jasan-search-input');
            if (searchInput) {
                searchInput.value = kw;
            }
            if (btn) {
                const parent = btn.parentElement;
                if (parent) {
                    parent.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                    btn.classList.add('active');
                }
            }
            loadJasanjegopMaterials();
        }

        function selectJasanRoadmap(step, btn) {
            if (btn) {
                const parent = btn.parentElement;
                if (parent) {
                    parent.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                    btn.classList.add('active');
                }
            }
            const searchInput = document.getElementById('jasan-search-input');
            if (step === 1) {
                filterJasanCategory('1주차');
                if (searchInput) searchInput.value = '';
            } else if (step === 2) {
                filterJasanCategory('');
                if (searchInput) searchInput.value = '종목 선정';
            } else if (step === 3) {
                filterJasanCategory('2주차');
                if (searchInput) searchInput.value = '';
            } else if (step === 4) {
                filterJasanCategory('');
                if (searchInput) searchInput.value = '알트 코인';
            }
        }

        async function quickInvestSearch(q, btn) {
            if (btn) {
                document.querySelectorAll('#tab-investment .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            document.getElementById('invest-search-input').value = q;
            doInvestSearch();
        }

        async function doInvestSearch() {
            const q = document.getElementById('invest-search-input').value.trim();
            const resEl = document.getElementById('invest-results');
            resEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem;">분석 자료를 검색 중입니다...</div>';

            try {
                const res = await fetch(`/api/knowledge/search?domain=investment&q=${encodeURIComponent(q)}&limit=25`);
                const data = await res.json();

                if (!data.results || data.results.length === 0) {
                    resEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem;">검색 결과가 없습니다.</div>';
                    return;
                }

                resEl.innerHTML = data.results.map(r => renderResultCard(r)).join('');
            } catch (err) {
                resEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">검색 오류: ${friendlyErrMsg(err)}</div>`;
            }
        }

        function renderResultCard(r) {
            let actionButtons = '';
            let sourcePath = '';
            let fileName = '';

            if (r.source_chunks && Array.isArray(r.source_chunks) && r.source_chunks.length > 0) {
                const chunk = r.source_chunks[0];
                sourcePath = chunk.source_path || chunk.source_file || chunk.document_id || '';
                if (sourcePath) {
                    const slashIdx = sourcePath.lastIndexOf('/');
                    fileName = slashIdx !== -1 ? sourcePath.slice(slashIdx + 1) : sourcePath;
                }
                if (sourcePath.startsWith('/mnt/nas_10tb')) {
                    const isImg = sourcePath.endsWith('.jpg') || sourcePath.endsWith('.png');
                    const isPdf = sourcePath.endsWith('.pdf');
                    if (isImg) {
                        actionButtons = `<button class="btn-action" onclick="openMedia('${encodeURIComponent(sourcePath)}')"> 원본 차트 보기</button>`;
                    } else if (isPdf) {
                        actionButtons = `<a href="/api/media?path=${encodeURIComponent(sourcePath)}" target="_blank" class="btn-action"> 원본 PDF 열기</a>`;
                    }
                } else if (sourcePath.includes('/knowledge/trading_study_notion/')) {
                    actionButtons = `<button class="btn-action" onclick="switchTab('tab-textbooks'); openTextbookReader('${encodeURIComponent(sourcePath)}', '${escapeHtml(displayName)}')"> 노션 교재 열람</button>`;
                }
            }

            let displayName = r.name || '무제';
            let signalBadge = '';
            let reasoningText = r.definition || '';

            if (r.definition) {
                const def = r.definition;
                const mSignal = def.match(/signal:\s*([A-Za-z]+)/i);
                const mAsset = def.match(/asset:\s*([A-Za-z0-9_-]+)/i);
                const mTimeframe = def.match(/timeframe:\s*([A-Za-z0-9_-]+)/i);
                const mReason = def.match(/reasoning:\s*([\s\S]*?)(?:$|\n[a-z_]+:)/i);
                const mMethod = def.match(/methodology:\s*\[(.*?)\]/i);

                const signal = mSignal ? mSignal[1].toUpperCase() : '';
                const asset = mAsset ? mAsset[1] : '';
                const timeframe = mTimeframe ? mTimeframe[1] : '';
                let methods = [];
                if (mMethod) {
                    methods = mMethod[1].split(',').map(s => s.replace(/['"]/g, '').trim()).filter(Boolean);
                }

                if (displayName.startsWith('NAS 24 |') || displayName.startsWith('photo_')) {
                    let parts = [];
                    if (asset) parts.push(`[${asset}]`);
                    if (timeframe) parts.push(`(${timeframe})`);
                    if (methods.length > 0) parts.push(methods.join(' · '));
                    else if (signal) parts.push(`${signal} 관점`);
                    else parts.push('차트 분석');
                    displayName = parts.join(' ');
                }

                if (signal) {
                    const sigClass = signal === 'BUY' ? 'status-ok' : (signal === 'SELL' ? 'status-warn' : 'badge');
                    signalBadge = `<span class="status-pill ${sigClass}" style="margin-left: 6px;">${signal}</span>`;
                }

                if (mReason && mReason[1].trim()) {
                    reasoningText = mReason[1].trim();
                }
            }

            return `
                <div class="result-item">
                    <div class="result-header">
                        <div>
                            <span class="result-name">${escapeHtml(displayName)}</span>
                            ${signalBadge}
                        </div>
                        <span class="badge">${escapeHtml(r.source_type || 'unknown')}</span>
                    </div>
                    ${reasoningText ? `<div class="result-def">${escapeHtml(reasoningText)}</div>` : ''}
                    ${fileName ? `
                        <div class="result-source">
                            출처 파일: ${escapeHtml(fileName)}
                        </div>
                    ` : ''}
                    ${actionButtons ? `<div class="action-btn-row">${actionButtons}</div>` : ''}
                </div>
            `;
        }