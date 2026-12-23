/* ===== app-nav-home.js — 테마·탭 전환·NAS 탐색·브리핑·모닝리포트
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        let currentActiveTab = 'tab-briefing';
        let textbookReaderOriginTab = null;

        function toggleTheme() {
            const current = document.documentElement.dataset.theme || 'dark';
            const next = current === 'light' ? 'dark' : 'light';
            document.documentElement.dataset.theme = next;
            try {
                localStorage.setItem('hermes-dashboard-theme', next);
            } catch (_) {}
            const btn = document.getElementById('theme-toggle-btn');
            if (btn) btn.textContent = next === 'light' ? '라이트' : '다크';
        }

        document.addEventListener('DOMContentLoaded', () => {
            const current = document.documentElement.dataset.theme || 'dark';
            const btn = document.getElementById('theme-toggle-btn');
            if (btn) btn.textContent = current === 'light' ? '라이트' : '다크';
        });

        function switchTab(tabId, el) {
            if (currentActiveTab !== 'tab-textbooks') {
                textbookReaderOriginTab = currentActiveTab;
            }
            currentActiveTab = tabId;
            markMainNav(tabId, el);
            document.querySelectorAll('.view-content').forEach(view => view.classList.remove('active'));

            const targetView = document.getElementById(tabId);
            if (targetView) targetView.classList.add('active');
            window.scrollTo({ top: 0, behavior: 'smooth' });

            if (tabId === 'tab-chat') {
                if (typeof window.openHermesChat === 'function') window.openHermesChat();
                else {
                    const chatOpenBtn = document.getElementById('hermes-chat-open');
                    if (chatOpenBtn) chatOpenBtn.click();
                }
            }
            if (tabId === 'tab-briefing') loadBriefing();
            if (tabId === 'tab-charts') loadStockChartAndStrategy(currentChartTicker('BTC-USD'));
            if (tabId === 'tab-charts' && typeof window.__homeLiveRefreshNow === 'function') window.__homeLiveRefreshNow();
            if (tabId === 'tab-textbooks') loadTextbooks();
            if (tabId === 'tab-nas') loadNasDir();
            if (tabId === 'tab-investment') {
                loadChabunCycles('');
                loadGtenMaterials();
            }
            if (tabId === 'tab-ops') loadOps();
            if (tabId === 'tab-books') {
                loadBooksPipeline();
                // 261213-110: 저장 목록·요청도 탭을 열 때 불러온다(홈에서는 안 부름)
                if (typeof window.loadBookDataOnce === 'function') window.loadBookDataOnce();
            }
            if (tabId === 'tab-account') loadAccountOverview();
            if (tabId === 'tab-settings') {
                let savedSubTab = 'alerts';
                try { savedSubTab = localStorage.getItem('hermes_settings_subtab') || 'alerts'; } catch (_) {}
                if (typeof switchSettingsSubTab === 'function') switchSettingsSubTab(savedSubTab);
                loadPersonalizedSettings();
                loadGatewayConfig();
                loadVault();
                loadAlertConfig();
                loadBackupList();
                loadStockMaster();
                loadLayout();
                loadAppEnvSettings();
            }
            if (tabId === 'tab-fitness') loadFitness();
            if (tabId === 'tab-charts') updateInvestmentShortcut('charts');
            if (tabId === 'tab-investment') updateLearningShortcut('research');
            if (tabId === 'tab-textbooks') updateLearningShortcut('textbooks');
            if (tabId === 'tab-nas') updateLearningShortcut('nas');
            if (window.updateBottomHub) window.updateBottomHub(tabId);
        }

        let currentNasPath = '';
        let currentNasParent = null;
        let allNasEntries = [];

        async function loadNasDir(path = '', skipHistory = false) {
            const listEl = document.getElementById('nas-entry-list');
            const parentBtn = document.getElementById('nas-parent-btn');
            const breadcrumbEl = document.getElementById('nas-breadcrumb');
            const pathBadge = document.getElementById('nas-current-path-badge');
            const searchInput = document.getElementById('nas-search-input');
            if (searchInput) searchInput.value = '';

            listEl.innerHTML = '<div class="muted">폴더를 불러오는 중…</div>';
            try {
                const url = '/api/nas/explore' + (path ? '?path=' + encodeURIComponent(path) : '');
                const res = await fetch(url);
                if (!res.ok) throw new Error('NAS 조회 실패 (' + res.status + ')');
                const data = await res.json();
                if (data.status !== 'success') throw new Error(data.error || '조회 실패');

                currentNasPath = data.current_path;
                currentNasParent = data.parent_path;
                allNasEntries = data.entries || [];

                if (pathBadge) pathBadge.textContent = data.is_root ? '10TB 최상위' : (data.relative_path || '하위 폴더');
                if (breadcrumbEl) breadcrumbEl.textContent = '/' + (data.relative_path || '');
                if (parentBtn) parentBtn.style.display = data.parent_path ? 'inline-block' : 'none';

                if (!skipHistory) {
                    history.pushState({ tabId: 'tab-nas', nasPath: currentNasPath }, '', '#tab-nas');
                }

                renderNasEntries(allNasEntries);
            } catch (err) {
                listEl.innerHTML = `<div style="color: #f87171; font-size: 0.88rem;">${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        function filterNasEntries() {
            const q = (document.getElementById('nas-search-input')?.value || '').trim().toLowerCase();
            if (!q) {
                renderNasEntries(allNasEntries);
                return;
            }
            const filtered = allNasEntries.filter(e => (e.name && e.name.toLowerCase().includes(q)));
            renderNasEntries(filtered);
        }

        function renderNasEntries(entries) {
            const listEl = document.getElementById('nas-entry-list');
            if (!entries || entries.length === 0) {
                listEl.innerHTML = '<div class="muted">내용이 없거나 검색 결과가 없습니다.</div>';
                return;
            }

            listEl.innerHTML = entries.map(entry => {
                if (entry.is_dir) {
                    return `
                        <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-left: 3px solid #60a5fa; border-radius: 8px; padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; cursor: pointer; transition: background 0.15s;" onclick="loadNasDir('${escapeHtml(entry.path)}')">
                            <div style="display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1;">
                                <span style="font-size: 1.3rem;"></span>
                                <span style="font-weight: 700; color: #f8fafc; font-size: 0.95rem; word-break: break-all;">${escapeHtml(entry.name)}</span>
                            </div>
                            <span style="font-size: 0.8rem; color: #93c5fd; font-weight: 600; flex-shrink: 0; margin-left: 12px;">폴더 열기 →</span>
                        </div>
                    `;
                } else {
                    let actionHtml = '';
                    if (entry.can_view) {
                        actionHtml = `<a href="/api/nas/file?path=${encodeURIComponent(entry.path)}" target="_blank" rel="noopener" class="btn-action" style="padding: 6px 12px; font-size: 0.8rem; text-decoration: none; color: #93c5fd; border-color: #3b82f6; font-weight: 600;">열람 / 다운로드 </a>`;
                    } else {
                        actionHtml = `<span style="font-size: 0.78rem; color: #64748b;">${(entry.size / 1024).toFixed(0)} KB</span>`;
                    }
                    return `
                        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; gap: 12px;">
                            <div style="display: flex; align-items: center; gap: 10px; min-width: 0; flex: 1;">
                                <span style="font-size: 1.2rem;"></span>
                                <span style="font-size: 0.9rem; color: #e2e8f0; line-height: 1.5; word-break: keep-all;">${escapeHtml(entry.name)}</span>
                            </div>
                            <div style="flex-shrink: 0;">
                                ${actionHtml}
                            </div>
                        </div>
                    `;
                }
            }).join('');
        }

        function loadNasParent() {
            if (currentNasParent) {
                loadNasDir(currentNasParent);
            }
        }

        async function loadBriefing() {
            try {
                const res = await fetch('/api/briefing/today');
                if(!res.ok) throw new Error('브리핑 조회 실패');
                const data = await res.json();
                
                const bEl = document.getElementById('briefing-content');
                const dEl = document.getElementById('briefing-date');
                if (bEl && data.briefing && data.briefing.summary) {
                    bEl.innerHTML = formatMarkdown(data.briefing.summary.replace(/\\n/g, "\n"));
                    if (dEl) dEl.textContent = new Date(data.briefing.created_at).toLocaleDateString() + ' 정기 브리핑';
                } else if (bEl) {
                    bEl.textContent = '등록된 최신 브리핑이 없습니다.';
                }

                const aEl = document.getElementById('recent-articles-list');
                const newsItems = (data.market_news && data.market_news.length > 0) ? data.market_news : (data.recent_articles || []);
                if (aEl && newsItems.length > 0) {
                    aEl.innerHTML = newsItems.map(a => `
                        <div class="news-item">
                            <div class="news-title">
                                ${a.url ? `<a href="${a.url}" target="_blank" style="color:#ffffff; text-decoration:none;">${escapeHtml(a.title || '시장 동향')}</a>` : escapeHtml(a.title || '시장 동향')}
                            </div>
                            ${a.excerpt ? `<div class="news-excerpt">${escapeHtml(a.excerpt)}</div>` : ''}
                            <div class="news-meta">
                                <span>출처: ${escapeHtml(a.source || 'FactSet')}</span>
                                ${a.published_at ? `<span>발행: ${new Date(a.published_at).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'})}</span>` : `<span>상태: 최신 시황</span>`}
                            </div>
                        </div>
                    `).join('');
                } else if (aEl) {
                    aEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem;">수집된 최신 뉴스가 없습니다.</div>';
                }
            } catch (err) {
                const bEl = document.getElementById('briefing-content');
                const aEl = document.getElementById('recent-articles-list');
                if (bEl) bEl.textContent = '브리핑 조회 실패. 다시 메뉴를 열어 재시도해 주세요.';
                if (aEl) aEl.textContent = '뉴스를 불러오지 못했습니다.';
            }
            loadMorningBriefing();
        }

        let currentMorningMode = 'easy';
        let currentMorningReportRaw = '';

        async function switchMorningMode(mode) {
            currentMorningMode = mode;
            const btnEasy = document.getElementById('morning-tab-easy');
            const btnAlert = document.getElementById('morning-tab-alert');
            const btnEdu = document.getElementById('morning-tab-edu');
            const btnArchive = document.getElementById('morning-tab-archive');
            const wrapArchive = document.getElementById('morning-archive-selector-wrap');

            if (btnEasy) btnEasy.classList.toggle('active', mode === 'easy');
            if (btnAlert) btnAlert.classList.toggle('active', mode === 'alert');
            if (btnEdu) btnEdu.classList.toggle('active', mode === 'education');
            if (btnArchive) btnArchive.classList.toggle('active', mode === 'archive');
            if (wrapArchive) wrapArchive.style.display = mode === 'archive' ? 'inline-flex' : 'none';

            if (mode === 'archive') {
                await loadMorningArchive();
            } else {
                await loadMorningBriefing();
            }
        }

        async function loadMorningArchive(targetFile = '') {
            const reportEl = document.getElementById('morning-report-content');
            const badgeEl = document.getElementById('morning-mode-badge');
            const refreshBtn = document.getElementById('btn-morning-refresh');
            const selectEl = document.getElementById('morning-archive-select');

            if (reportEl) reportEl.textContent = '모닝 브리핑 보관본을 불러오는 중입니다...';
            if (refreshBtn) refreshBtn.disabled = true;

            try {
                const url = '/api/morning/archive' + (targetFile ? '?file=' + encodeURIComponent(targetFile) : '');
                const res = await fetch(url);
                const data = await res.json();
                if (!res.ok || data.error) throw new Error(data.error || '조회 실패');

                if (selectEl && Array.isArray(data.items)) {
                    selectEl.innerHTML = data.items.map(it => 
                        `<option value="${escapeHtml(it.filename)}" ${it.filename === data.selected_file ? 'selected' : ''}>${escapeHtml(it.date)}</option>`
                    ).join('');
                }

                currentMorningReportRaw = data.content || '';
                if (badgeEl) badgeEl.textContent = '일자별 보관본';
                if (reportEl) {
                    reportEl.innerHTML = formatMarkdown(currentMorningReportRaw.replace(/\\n/g, "\n"));
                }
            } catch (err) {
                if (reportEl) reportEl.innerHTML = `<span style="color:var(--red);">보관본 조회 실패: ${escapeHtml(friendlyErrMsg(err))}</span>`;
            } finally {
                if (refreshBtn) refreshBtn.disabled = false;
            }
        }

        async function loadMorningArchiveItem(filename) {
            if (!filename) return;
            await loadMorningArchive(filename);
        }

        function formatEasyMorningCards(rawText) {
            if (!rawText) return '';
            let clean = String(rawText).replace(/\\n/g, '\n');
            let sections = clean.split(/\n(?=[📌💡]\s*\d\.)/);
            if (sections.length < 2) return null;

            let header = sections[0].trim();
            let cards = sections.slice(1);

            let cardStyles = [
                { border: '#3b82f6', bg: 'rgba(59, 130, 246, 0.08)', titleColor: '#93c5fd' },
                { border: '#f59e0b', bg: 'rgba(245, 158, 11, 0.08)', titleColor: '#fcd34d' },
                { border: '#10b981', bg: 'rgba(16, 185, 129, 0.08)', titleColor: '#6ee7b7' },
                { border: '#8b5cf6', bg: 'rgba(139, 92, 246, 0.08)', titleColor: '#c4b5fd' }
            ];

            let html = [];
            if (header) {
                let leadLines = header.split('\n').map(l => l.trim()).filter(Boolean);
                let title = leadLines[0] || '';
                let desc = leadLines.slice(1).join('<br>') || '';
                html.push(`
                    <div style="margin-bottom: 14px; padding: 12px 16px; background: rgba(59, 130, 246, 0.1); border-radius: 10px; border: 1px solid rgba(59, 130, 246, 0.2); border-left: 4px solid #3b82f6;">
                        <div style="font-weight: 700; font-size: 1.02rem; color: #93c5fd; margin-bottom: 4px;">${escapeHtml(title)}</div>
                        ${desc ? `<div style="font-size: 0.9rem; color: #cbd5e1; line-height: 1.6;">${desc}</div>` : ''}
                    </div>
                `);
            }

            html.push('<div style="display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));">');
            cards.forEach((cardText, idx) => {
                let style = cardStyles[idx % cardStyles.length];
                let lines = cardText.trim().split('\n').map(l => l.trim()).filter(Boolean);
                let cardTitle = lines[0] || '';
                let cardBody = lines.slice(1).map(l => {
                    let safeLine = escapeHtml(l);
                    if (l.startsWith('- ')) {
                        safeLine = `<span style="color:${style.titleColor}; font-weight:600;">•</span> ` + safeLine.substring(2);
                    } else if (l.startsWith('└ ')) {
                        safeLine = `<span style="color:#94a3b8; font-size:0.84rem; display:block; padding-left:12px; margin-top:2px;">↳ ${safeLine.substring(2)}</span>`;
                    }
                    return safeLine;
                }).join('<br style="margin-bottom:4px;">');

                html.push(`
                    <div style="padding: 16px; border-radius: 10px; border: 1px solid rgba(255,255,255,0.08); border-left: 4px solid ${style.border}; background: ${style.bg};">
                        <div style="font-weight: 700; font-size: 0.98rem; color: ${style.titleColor}; margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
                            ${escapeHtml(cardTitle)}
                        </div>
                        <div style="font-size: 0.88rem; line-height: 1.68; color: #e2e8f0;">
                            ${cardBody}
                        </div>
                    </div>
                `);
            });
            html.push('</div>');
            return html.join('');
        }

        async function loadMorningBriefing() {
            const reportEl = document.getElementById('morning-report-content');
            const badgeEl = document.getElementById('morning-mode-badge');
            const refreshBtn = document.getElementById('btn-morning-refresh');
            if (reportEl) reportEl.textContent = '모닝 브리핑 실시간 집계 중... (약 5~8초)';
            if (refreshBtn) refreshBtn.disabled = true;
            try {
                const res = await fetch('/api/morning/report?mode=' + encodeURIComponent(currentMorningMode));
                const data = await res.json();
                if (!res.ok || data.error) throw new Error(data.error || '조회 실패');
                currentMorningReportRaw = data.report || '';
                if (badgeEl) badgeEl.textContent = data.as_of ? `기준 ${data.as_of}` : '실시간 집계';
                if (reportEl) {
                    if (currentMorningMode === 'easy') {
                        const cardsHtml = formatEasyMorningCards(currentMorningReportRaw);
                        reportEl.innerHTML = cardsHtml || formatMarkdown(currentMorningReportRaw.replace(/\\n/g, "\n"));
                    } else {
                        reportEl.innerHTML = formatMarkdown(currentMorningReportRaw.replace(/\\n/g, "\n"));
                    }
                }
            } catch (err) {
                if (reportEl) reportEl.innerHTML = `<span style="color:var(--red);">브리핑 조회 실패: ${escapeHtml(friendlyErrMsg(err))}</span>`;
            } finally {
                if (refreshBtn) refreshBtn.disabled = false;
            }
        }

        async function sendMorningToTelegram() {
            if (!currentMorningReportRaw) {
                alert('전송할 모닝 브리핑 내용이 없습니다.');
                return;
            }
            const btn = document.getElementById('btn-morning-tg');
            if (btn) {
                btn.disabled = true;
                btn.textContent = '전송 중…';
            }
            try {
                const res = await fetch('/api/strategy/send_telegram', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        ticker: '모닝 브리핑',
                        text: currentMorningReportRaw,
                        send_pdf: false
                    })
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
                if (btn) {
                    btn.textContent = '전송 완료';
                    setTimeout(() => {
                        btn.textContent = '텔레그램 전송';
                        btn.disabled = false;
                    }, 2500);
                }
            } catch (e) {
                if (btn) {
                    btn.textContent = '전송 실패';
                    setTimeout(() => {
                        btn.textContent = '텔레그램 전송';
                        btn.disabled = false;
                    }, 2000);
                }
                alert('텔레그램 전송 실패: ' + e.message);
            }
        }

        // 261213-110: 독서 탭이 처음 열릴 때 한 번만 저장 목록·요청을 부른다(홈에서는 안 부름).
        var __bookDataLoaded = false;
        window.loadBookDataOnce = function () {
            if (__bookDataLoaded) return;
            __bookDataLoaded = true;
            if (typeof loadBookLibrary === 'function') loadBookLibrary();
            if (typeof loadBookRequests === 'function') loadBookRequests();
        };

        async function loadStockChartAndStrategy(ticker, btn) { return renderChartWorkspace(ticker, btn); }

        let currentStrategyBriefingRaw = '';

        function copyStrategyBriefing() {
            const raw = window.currentStrategyBriefingRaw || currentStrategyBriefingRaw;
            if (!raw) {
                alert('복사할 타점 브리핑 내용이 없습니다.');
                return;
            }
            const btn = document.getElementById('btn-copy-strategy');
            const onSuccess = () => {
                if (btn) {
                    const origText = btn.textContent;
                    btn.textContent = '복사 완료!';
                    setTimeout(() => { btn.textContent = origText; }, 2000);
                }
            };
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(raw).then(onSuccess).catch(() => fallbackCopy(raw, btn, onSuccess));
            } else {
                fallbackCopy(raw, btn, onSuccess);
            }
        }

        function loadCustomTickerChart() { return submitSymbolSearch(); }

        let allTextbooks = [];
        let currentTextbookCategory = '';
        let textbookLoadPromise = null;
/* kr1_hash_landing 261217-139: /index.html#tab-charts 같은 해시 주소로 투자·뉴스 탭에 바로 착지 */
(function(){
  function kr1HashLand(){
    var h=(location.hash||'').replace('#','');
    if(!h) return;
    var el=document.getElementById(h);
    if(!el || !el.classList.contains('view-content')) return;
    if(typeof switchTab==='function') switchTab(h);
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', kr1HashLand);
  else setTimeout(kr1HashLand, 0);
  window.addEventListener('hashchange', kr1HashLand);
})();
