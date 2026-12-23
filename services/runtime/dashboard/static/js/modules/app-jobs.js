/* ===== app-jobs.js — 작업 실행·유튜브·작업 이력 모달·스와이프·폴링
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */
        
                                let jobsPollTimer = null;

        async function triggerAction(action, params = {}) {
            const query = new URLSearchParams({ action, ...params });
            try {
                const res = await fetch(`/api/action/trigger?${query.toString()}`);
                const data = await res.json();
                if (res.ok && (data.status === 'success' || data.status === 'started')) {
                    // 상단 알림 배너 즉시 갱신 및 폴링 활성화
                    pollActiveJobs();
                    startJobsPolling();
                    return data;
                } else {
                    alert('실행 오류: ' + (data.error || '알 수 없는 오류'));
                    return null;
                }
            } catch (err) {
                alert('요청 중 통신 장애가 발생했습니다.');
                return null;
            }
        }

        async function triggerChartAction() {
            const badge = document.getElementById('chart-target-badge');
            const input = document.getElementById('chart-ticker-input');
            const ticker = (badge?.textContent || input?.value || 'BTC-USD').trim().toUpperCase();
            if (!ticker) {
                alert('종목 코드를 입력해주세요.');
                return;
            }
            const btn = document.querySelector('button[onclick="triggerChartAction()"]');
            if (btn) {
                const origText = btn.textContent;
                btn.disabled = true;
                btn.textContent = ` [${ticker}] 리포트 생성 시작 중...`;
                const started = await triggerAction('generate_chart', { ticker });
                if (!started) {
                    btn.textContent = '리포트 생성에 실패했습니다';
                }
                setTimeout(() => {
                    btn.disabled = false;
                    btn.textContent = origText;
                }, 3000);
            } else {
                await triggerAction('generate_chart', { ticker });
            }
        }

        function clearYoutubeInput() {
            const input = document.getElementById('youtube-url-input');
            const clearBtn = document.getElementById('btn-clear-youtube-url');
            const previewCard = document.getElementById('youtube-url-preview');
            if (input) {
                input.value = '';
                input.focus();
            }
            if (clearBtn) clearBtn.style.display = 'none';
            if (previewCard) previewCard.style.display = 'none';
        }



        let ytPreviewTimer = null;
        async function onYoutubeUrlInput(input) {
            clearTimeout(ytPreviewTimer);
            const previewCard = document.getElementById('youtube-url-preview');
            const clearBtn = document.getElementById('btn-clear-youtube-url');
            const url = (input.value || '').trim();
            if (clearBtn) clearBtn.style.display = url ? 'inline-flex' : 'none';
            if (!url || (!url.includes('youtube.com/') && !url.includes('youtu.be/'))) {
                if (previewCard) previewCard.style.display = 'none';
                return;
            }
            ytPreviewTimer = setTimeout(async () => {
                try {
                    const oembedUrl = 'https://www.youtube.com/oembed?url=' + encodeURIComponent(url) + '&format=json';
                    const res = await fetch(oembedUrl);
                    if (!res.ok) throw new Error('Not found');
                    const info = await res.json();
                    const thumb = document.getElementById('youtube-preview-thumb');
                    const title = document.getElementById('youtube-preview-title');
                    const chName = document.getElementById('youtube-preview-channel-name');
                    if (thumb) thumb.src = info.thumbnail_url || '';
                    if (title) title.textContent = info.title || '제목 없음';
                    if (chName) chName.textContent = info.author_name || '채널명 없음';
                    if (previewCard) previewCard.style.display = 'block';
                } catch (e) {
                    // 직접 fetch 실패 시 oembed 오류는 조용히 무시하거나 숨김
                    if (previewCard) previewCard.style.display = 'none';
                }
            }, 300);
        }

        async function triggerYoutubeAction() {
            const input = document.getElementById('youtube-url-input');
            const btn = document.getElementById('btn-create-youtube-textbook');
            const url = (input ? input.value : '').trim();
            if (!url) {
                alert('유튜브 영상 링크를 입력해주세요.');
                return;
            }
            if (btn) {
                btn.disabled = true;
                btn.textContent = ' 요청 중...';
            }
            try {
                const started = await triggerAction('youtube_textbook', { url });
                if (!started) {
                    if (btn) {
                        btn.disabled = false;
                        btn.textContent = '교재 만들기';
                    }
                    return;
                }
                if (input) input.value = '';
                const previewCard = document.getElementById('youtube-url-preview');
                if (previewCard) previewCard.style.display = 'none';
                const jobBanner = document.getElementById('youtube-job-status-banner');
                if (jobBanner) {
                    jobBanner.style.display = 'flex';
                }
                if (btn) {
                    btn.textContent = ' 시작됨';
                    setTimeout(() => {
                        btn.disabled = false;
                        btn.textContent = '교재 만들기';
                    }, 2500);
                }
            } catch (err) {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = '교재 만들기';
                }
            }
        }

        // 9섹션 완결형 교재 가이드 모달 토글
        function toggleTextbookGuideModal(force) {
            const modal = document.getElementById('textbook-guide-modal');
            if (!modal) return;
            const willOpen = (typeof force === 'boolean') ? force : (modal.style.display !== 'flex');
            modal.style.display = willOpen ? 'flex' : 'none';
        }

        // 최근 작업 알림판 모달 토글 및 렌더링
        function toggleJobsHistoryModal(force) {
            const modal = document.getElementById('jobs-history-modal');
            if (!modal) return;
            const willOpen = (typeof force === 'boolean') ? force : (modal.style.display !== 'flex');
            modal.style.display = willOpen ? 'flex' : 'none';
            if (willOpen) {
                pollActiveJobs();
            }
        }

        // 삭제(숨김) 처리된 작업 ID 관리 (localStorage 유지)
        function getDismissedJobIds() {
            try {
                return JSON.parse(localStorage.getItem('hermes_dismissed_job_ids') || '[]');
            } catch(e) {
                return [];
            }
        }

        // 최근 작업만 기본 노출하고, 진행 중인 작업은 시작 시각과 무관하게 보존한다.
        const JOB_HISTORY_WINDOW_SECONDS = 24 * 60 * 60;
        function isRecentOrRunningJob(job, nowSec = Date.now() / 1000) {
            return job.status === 'running' || (nowSec - Number(job.start_time || 0) <= JOB_HISTORY_WINDOW_SECONDS);
        }

        // 작업 상태 필터링 상태값 ('all' | 'running' | 'completed' | 'failed')
        let currentJobsFilter = 'all';
        let latestLoadedJobs = [];


        // 261219-1079: 같은 작업 중복 표시와 진행률 undefined 방지
        function dedupeJobsForDisplay(jobs) {
            const seen = new Set();
            return (jobs || []).filter(job => {
                if (!job) return false;
                const key = [job.title || '', job.status || '', job.start_time || '', job.message || ''].join('|');
                if (seen.has(key)) return false;
                seen.add(key);
                return true;
            });
        }
        function jobProgress(job) {
            const n = Number(job && job.progress);
            if (Number.isFinite(n)) return Math.max(0, Math.min(100, Math.round(n)));
            return job && job.status === 'completed' ? 100 : null;
        }
        function jobStatusLabel(job, statusText) {
            const progress = jobProgress(job);
            return progress === null ? statusText : `${statusText} (${progress}%)`;
        }

        function updateJobsFilterCounts() {
            const dismissed = getDismissedJobIds();
            const activeJobs = dedupeJobsForDisplay(latestLoadedJobs).filter(j => !dismissed.includes(j.id) && isRecentOrRunningJob(j));
            
            const totalCount = activeJobs.length;
            const runningCount = activeJobs.filter(j => j.status === 'running').length;
            const completedCount = activeJobs.filter(j => j.status === 'completed').length;
            const failedCount = activeJobs.filter(j => j.status === 'failed' || j.status === 'interrupted').length;

            const btnAll = document.getElementById('jobs-filter-all');
            const btnRunning = document.getElementById('jobs-filter-running');
            const btnCompleted = document.getElementById('jobs-filter-completed');
            const btnFailed = document.getElementById('jobs-filter-failed');

            if (btnAll) btnAll.textContent = `전체 (${totalCount})`;
            if (btnRunning) btnRunning.textContent = `진행 중 (${runningCount})`;
            if (btnCompleted) btnCompleted.textContent = `완료 (${completedCount})`;
            if (btnFailed) btnFailed.textContent = `실패/중단 (${failedCount})`;
        }
        window.updateJobsFilterCounts = updateJobsFilterCounts;

        function renderJobsModalList() {
            updateJobsFilterCounts();
            const historyList = document.getElementById('jobs-history-list');
            if (!historyList) return;

            const dismissed = getDismissedJobIds();
            let visibleJobs = dedupeJobsForDisplay(latestLoadedJobs).filter(j => !dismissed.includes(j.id) && isRecentOrRunningJob(j));

            if (currentJobsFilter === 'running') {
                visibleJobs = visibleJobs.filter(j => j.status === 'running');
            } else if (currentJobsFilter === 'completed') {
                visibleJobs = visibleJobs.filter(j => j.status === 'completed');
            } else if (currentJobsFilter === 'failed') {
                visibleJobs = visibleJobs.filter(j => j.status === 'failed' || j.status === 'interrupted');
            }

            if (visibleJobs.length === 0) {
                historyList.innerHTML = '<div style="text-align: center; color: #94a3b8; padding: 30px 0; font-size: 0.85rem;">해당 조건의 백그라운드 작업이 없습니다.</div>';
                return;
            }

            historyList.innerHTML = visibleJobs.map(job => {
                const isRunning = (job.status === 'running');
                const isCompleted = (job.status === 'completed');
                const statusText = isRunning ? '진행 중' : (isCompleted ? '완료' : (job.status === 'interrupted' ? '중단' : '실패'));
                const statusColor = isRunning ? '#3b82f6' : (isCompleted ? '#10b981' : '#ef4444');
                const btnHtml = renderJobActionBtn(job);
                
                return `
                    <div id="job-card-wrapper-${job.id}" style="position: relative; overflow: hidden; border-radius: 10px; margin-bottom: 2px; flex-shrink: 0;">
                        <!-- 배경 삭제 버튼 (왼쪽으로 밀면 노출) -->
                        <div style="position: absolute; right: 0; top: 0; bottom: 0; width: 75px; background: #dc2626; display: flex; align-items: center; justify-content: center; z-index: 1; border-radius: 0 10px 10px 0;">
                            <button type="button" onclick="dismissJob('${job.id}', event)" style="background: none; border: none; color: #fff; font-size: 0.82rem; font-weight: 700; cursor: pointer; display: flex; flex-direction: row; align-items: center; gap: 4px; width: 100%; height: 100%; justify-content: center; white-space: nowrap;">
                                <span></span>
                                <span>삭제</span>
                            </button>
                        </div>
                        
                        <!-- 전면 카드 본체 (터치 스와이프 지원, 카드 전체 클릭으로도 바로가기 연동) -->
                        <div id="job-card-inner-${job.id}" 
                             ontouchstart="handleJobTouchStart(event, this)" 
                             ontouchmove="handleJobTouchMove(event, this)" 
                             ontouchend="handleJobTouchEnd(event, this)" 
                             onclick="${isCompleted ? `navigateToJobResult('${(job.action || '').replace(/'/g, "\\'")}', '${(job.result_url || '').replace(/'/g, "\\'")}', event)` : ''}"
                             style="position: relative; z-index: 2; background: #1e293b; border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; padding: 12px 14px; transition: transform 0.25s ease, background 0.15s ease, border-color 0.15s ease; ${isCompleted ? 'cursor: pointer;' : ''}">
                            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; margin-bottom: 6px;">
                                <div style="min-width: 0; flex: 1;">
                                    <div style="font-weight: 700; font-size: 0.88rem; color: #f8fafc; line-height: 1.35; word-break: keep-all; letter-spacing: -0.01em;">${escapeHtml(job.title || '작업')}</div>
                                    <div style="font-size: 0.72rem; color: #94a3b8; font-variant-numeric: tabular-nums; margin-top: 2px;">${job.start_time ? new Date(job.start_time * 1000).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : ''}</div>
                                </div>
                                <div style="display: flex; align-items: center; gap: 6px; flex-shrink: 0;">
                                    <span style="font-size: 0.72rem; font-weight: 600; padding: 2px 7px; border-radius: 5px; background: ${isRunning ? 'rgba(59,130,246,0.18)' : (isCompleted ? 'rgba(16,185,129,0.18)' : 'rgba(239,68,68,0.18)')}; color: ${statusColor}; border: 1px solid ${isRunning ? 'rgba(59,130,246,0.3)' : (isCompleted ? 'rgba(16,185,129,0.3)' : 'rgba(239,68,68,0.3)')}; font-variant-numeric: tabular-nums;">
                                        ${jobStatusLabel(job, statusText)}
                                    </span>
                                </div>
                            </div>
                            <div style="font-size: 0.79rem; color: #cbd5e1; line-height: 1.45; word-break: break-word; margin-bottom: 8px; opacity: 0.9; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;" title="${escapeHtml(job.message || '')}">
                                ${escapeHtml(job.message || '')}
                            </div>
                            <div style="display: flex; justify-content: flex-end; align-items: center;">
                                ${btnHtml}
                            </div>
                        </div>
                    </div>
                `;
            }).join('');
        }
        window.renderJobsModalList = renderJobsModalList;

        function setJobsFilter(filter) {
            currentJobsFilter = filter;
            const filters = ['all', 'running', 'completed', 'failed'];
            filters.forEach(f => {
                const btn = document.getElementById(`jobs-filter-${f}`);
                if (!btn) return;
                if (f === filter) {
                    btn.style.background = 'var(--accent)';
                    btn.style.color = '#fff';
                    btn.style.borderColor = 'rgba(255,255,255,0.2)';
                    btn.style.fontWeight = '700';
                } else {
                    btn.style.background = 'rgba(255,255,255,0.05)';
                    btn.style.color = '#94a3b8';
                    btn.style.borderColor = 'rgba(255,255,255,0.1)';
                    btn.style.fontWeight = '600';
                }
            });
            renderJobsModalList();
        }
        window.setJobsFilter = setJobsFilter;

        // 완료 및 실패 작업 일괄 정리 (진행 중인 작업은 유지)
        async function clearCompletedJobs(event) {
            if (event) event.stopPropagation();
            try {
                const res = await fetch('/api/action/jobs');
                const data = await res.json();
                const jobs = data.jobs || [];
                const dismissed = getDismissedJobIds();
                let changed = false;
                for (const j of jobs) {
                    if (j.status !== 'running' && !dismissed.includes(j.id)) {
                        dismissed.push(j.id);
                        changed = true;
                    }
                }
                if (changed) {
                    localStorage.setItem('hermes_dismissed_job_ids', JSON.stringify(dismissed));
                }
                pollActiveJobs();
            } catch(e) {
                pollActiveJobs();
            }
        }
        window.clearCompletedJobs = clearCompletedJobs;

        function dismissJob(jobId, event) {
            if (event) {
                event.stopPropagation();
            }
            try {
                const list = getDismissedJobIds();
                if (!list.includes(jobId)) {
                    list.push(jobId);
                    localStorage.setItem('hermes_dismissed_job_ids', JSON.stringify(list));
                }
            } catch(e) {}
            // DOM에서 부드럽게 제거 애니메이션
            const el = document.getElementById(`job-card-wrapper-${jobId}`);
            if (el) {
                el.style.transition = 'all 0.3s ease';
                el.style.opacity = '0';
                el.style.transform = 'translateX(-100%)';
                el.style.maxHeight = '0';
                el.style.padding = '0';
                el.style.margin = '0';
                setTimeout(() => {
                    pollActiveJobs();
                }, 300);
            } else {
                pollActiveJobs();
            }
        }

        // 스와이프 터치 이벤트 핸들러
        let touchStartX = 0;
        let touchCurrentX = 0;
        let touchStartY = 0;
        let activeSwipeCard = null;
        let isSwiping = false;

        function handleJobTouchStart(e, cardEl) {
            touchStartX = e.touches[0].clientX;
            touchStartY = e.touches[0].clientY;
            touchCurrentX = touchStartX;
            activeSwipeCard = cardEl;
            isSwiping = false;
            cardEl.style.transition = 'none';
        }

        function handleJobTouchMove(e, cardEl) {
            if (!activeSwipeCard || activeSwipeCard !== cardEl) return;
            touchCurrentX = e.touches[0].clientX;
            const diffX = touchCurrentX - touchStartX;
            const diffY = e.touches[0].clientY - touchStartY;
            
            // 수평 이동 의도가 명확할 때만 스와이프 플래그 활성화
            if (Math.abs(diffX) > 10 && Math.abs(diffX) > Math.abs(diffY)) {
                isSwiping = true;
            }

            if (diffX < 0 && diffX > -120) {
                cardEl.style.transform = `translateX(${diffX}px)`;
            } else if (diffX >= 0) {
                cardEl.style.transform = 'translateX(0px)';
            }
        }

        function handleJobTouchEnd(e, cardEl) {
            if (!activeSwipeCard || activeSwipeCard !== cardEl) return;
            const diffX = touchCurrentX - touchStartX;
            cardEl.style.transition = 'transform 0.25s ease';
            if (diffX < -50) {
                // 스와이프 활성화: 왼쪽으로 80px 이동하여 삭제 버튼 노출
                cardEl.style.transform = 'translateX(-80px)';
            } else {
                // 원위치 복귀
                cardEl.style.transform = 'translateX(0px)';
            }
            activeSwipeCard = null;
            setTimeout(() => { isSwiping = false; }, 100);
        }

        function toggleSwipeDelete(jobId, event) {
            if (event) event.stopPropagation();
            const cardEl = document.getElementById(`job-card-inner-${jobId}`);
            if (!cardEl) return;
            cardEl.style.transition = 'transform 0.25s ease';
            if (cardEl.style.transform === 'translateX(-80px)') {
                cardEl.style.transform = 'translateX(0px)';
            } else {
                cardEl.style.transform = 'translateX(-80px)';
            }
        }

        // 작업 완료 후 해당 탭 및 타겟 뷰로 안전하게 원클릭 이동
        function navigateToJobResult(action, targetUrl, event) {
            if (event) {
                event.stopPropagation();
                if (typeof event.preventDefault === 'function') {
                    event.preventDefault();
                }
            }
            if (isSwiping) return;

            try {
                if (typeof toggleJobsHistoryModal === 'function') {
                    toggleJobsHistoryModal(false);
                }
                const url = targetUrl || (action === 'youtube_textbook' ? 'tab-textbooks' : (action === 'generate_chart' ? 'tab-charts' : (action === 'collect_google_news' ? 'tab-briefing:feed' : (action === 'morning_briefing' ? 'tab-briefing' : 'tab-ops'))));
                
                if (url.startsWith('tab-charts')) {
                    const tk = url.includes(':') ? url.split(':')[1] : (window.currentTicker || 'BTC-USD');
                    switchTab('tab-charts');
                    if (typeof loadStockChartAndStrategy === 'function') {
                        loadStockChartAndStrategy(tk);
                    }
                    if (typeof switchStockAnalysisView === 'function') {
                        switchStockAnalysisView('technical');
                    }
                    setTimeout(() => {
                        if (typeof switchStockAnalysisView === 'function') {
                            switchStockAnalysisView('technical');
                        }
                        const targetCard = document.getElementById('judgment-history-card') || document.querySelector('.technical-study-card');
                        if (targetCard) {
                            targetCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
                        }
                    }, 350);
                } else if (url === 'tab-textbooks') {
                    switchTab('tab-textbooks');
                    if (typeof loadTextbooks === 'function') {
                        loadTextbooks().then(() => {
                            if (Array.isArray(allTextbooks) && allTextbooks.length > 0 && typeof openTextbookReader === 'function') {
                                const latest = allTextbooks[0];
                                openTextbookReader(latest.path || latest.id, latest.title);
                            }
                        });
                    }
                } else if (url === 'tab-briefing:feed') {
                    switchTab('tab-briefing');
                    if (typeof showNewsMode === 'function') {
                        showNewsMode('feed');
                    }
                    setTimeout(() => {
                        const el = document.getElementById('news-feed');
                        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }, 200);
                } else if (url === 'tab-briefing') {
                    switchTab('tab-briefing');
                    if (typeof showNewsMode === 'function') {
                        showNewsMode('brief');
                    }
                    setTimeout(() => {
                        const el = document.getElementById('brief-container') || document.getElementById('news-feed');
                        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }, 200);
                } else if (url === 'tab-ops') {
                    switchTab('tab-ops');
                    if (typeof loadOps === 'function') {
                        loadOps();
                    }
                } else {
                    switchTab('tab-home');
                }
            } catch (err) {
                console.error('navigateToJobResult failed:', err);
            }
        }
        window.navigateToJobResult = navigateToJobResult;

        // 실패/중단된 작업 1클릭 재시도 함수
        async function retryJob(action, paramsJson, event) {
            if (event) {
                event.stopPropagation();
                if (typeof event.preventDefault === 'function') event.preventDefault();
            }
            if (!action) return;
            let params = {};
            try {
                if (paramsJson) params = JSON.parse(paramsJson);
            } catch(e) {}
            await triggerAction(action, params);
        }
        window.retryJob = retryJob;

        // 작업별 전용 바로가기 또는 재시도 버튼 생성 헬퍼
        function renderJobActionBtn(job) {
            if (job.status === 'failed' || job.status === 'interrupted') {
                const canRetry = job.retryable === true;
                if (!canRetry) return '';
                const params = job.params || {};
                const needsOriginalInput = (job.action === 'youtube_textbook' && !params.url)
                    || (job.action === 'generate_chart' && !params.ticker);
                if (needsOriginalInput) {
                    const guidance = job.action === 'youtube_textbook'
                        ? '원래 영상 주소를 다시 입력해 주세요'
                        : '원래 종목을 다시 선택해 주세요';
                    return `<span style="font-size:0.76rem;color:#fbbf24;">${guidance}</span>`;
                }
                const safeAction = (job.action || '').replace(/'/g, "\\'");
                const safeParams = JSON.stringify(params).replace(/'/g, "\\'");
                const retryHint = job.action === 'collect_google_news'
                    ? '외부 뉴스 연결 문제일 수 있습니다.'
                    : '같은 입력값으로 다시 시도합니다.';
                return `<span style="font-size:0.72rem;color:#fbbf24;margin-right:8px;">${retryHint}</span><button type="button" class="btn-action" style="padding: 5px 12px; font-size: 0.76rem; font-weight: 600; border-radius: 6px; cursor: pointer; background: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.35); color: #fca5a5; display: inline-flex; align-items: center; gap: 4px; transition: all 0.15s ease;" onclick="retryJob('${safeAction}', '${safeParams}', event)"> 다시 시도</button>`;
            }
            if (job.status !== 'completed') return '';
            const targetUrl = job.result_url || (job.action === 'youtube_textbook' ? 'tab-textbooks' : (job.action === 'generate_chart' ? 'tab-charts' : (job.action === 'collect_google_news' ? 'tab-briefing:feed' : (job.action === 'morning_briefing' ? 'tab-briefing' : 'tab-ops'))));
            
            let btnText = '결과 확인하기 →';
            if (targetUrl.startsWith('tab-charts')) btnText = ' 차트 바로보기 →';
            else if (targetUrl === 'tab-textbooks') btnText = ' 교재 열람하기 →';
            else if (targetUrl === 'tab-briefing:feed') btnText = ' 뉴스 피드 보기 →';
            else if (targetUrl === 'tab-briefing') btnText = ' 모닝 브리핑 보기 →';
            else if (targetUrl === 'tab-ops') btnText = ' 시스템 현황 보기 →';

            const safeAction = (job.action || '').replace(/'/g, "\\'");
            const safeUrl = (targetUrl || '').replace(/'/g, "\\'");

            return `<button type="button" class="btn-primary" style="padding: 6px 14px; font-size: 0.78rem; font-weight: 700; border-radius: 6px; cursor: pointer; box-shadow:0 1px 2px rgba(0,0,0,.06); display: inline-flex; align-items: center; gap: 4px; letter-spacing: -0.01em; transition: all 0.15s ease;" onclick="navigateToJobResult('${safeAction}', '${safeUrl}', event)">${btnText}</button>`;
        }

        async function pollActiveJobs() {
            const banner = document.getElementById('pipeline-jobs-banner');
            const jobsCountBadge = document.getElementById('topbar-jobs-count');
            const topbarJobsBtn = document.getElementById('topbar-jobs-btn');
            
            try {
                const res = await fetch('/api/action/jobs');
                const data = await res.json();
                const jobs = dedupeJobsForDisplay(data.jobs || []);
                latestLoadedJobs = jobs;

                // 삭제/숨김 목록 제외한 실제 유효 작업 목록
                const dismissed = getDismissedJobIds();
                const activeJobs = jobs.filter(j => !dismissed.includes(j.id) && isRecentOrRunningJob(j));

                // 1. 헤더 상단 작업 알림 버튼 배지 업데이트 (삭제되지 않은 전체 유효 작업 수 반영)
                if (jobsCountBadge && topbarJobsBtn) {
                    if (activeJobs.length > 0) {
                        jobsCountBadge.textContent = activeJobs.length;
                        jobsCountBadge.style.display = 'inline-block';
                        const runningCount = activeJobs.filter(j => j.status === 'running').length;
                        if (runningCount > 0) {
                            jobsCountBadge.style.background = '#2563eb';
                            topbarJobsBtn.style.borderColor = '#3b82f6';
                        } else {
                            jobsCountBadge.style.background = '#047857';  /* 261217-114: 흰 글씨 대비 2.54->5.1 */
                            topbarJobsBtn.style.borderColor = 'rgba(255,255,255,0.2)';
                        }
                    } else {
                        jobsCountBadge.style.display = 'none';
                        topbarJobsBtn.style.borderColor = 'rgba(255,255,255,0.15)';
                    }
                }

                // 2. 모달 내 작업 목록 렌더링 (현재 선택된 필터 유지)
                renderJobsModalList();

                // 3. 상단 인라인 진행 알림 배너 및 차트 탭 배너 동시 업데이트
                const nowSec = Date.now() / 1000;
                const activeBannerJobs = jobs.filter(j => {
                    if (j.status === 'running') return true;
                    const isTerminal = j.status === 'completed' || j.status === 'failed' || j.status === 'interrupted';
                    return isTerminal && (nowSec - Number(j.start_time || 0) < 300);
                });
                const chartTabBanner = document.getElementById('chart-tab-job-banner');
                
                const bannerHtml = activeBannerJobs.map(job => {
                    const isRunning = (job.status === 'running');
                    const isCompleted = (job.status === 'completed');
                    const isFailed = (job.status === 'failed' || job.status === 'interrupted');
                    const bg = isRunning ? 'var(--bg-card)' : (isCompleted ? '#064e3b' : '#450a0a');
                    const border = isRunning ? 'var(--accent)' : (isCompleted ? '#10b981' : '#ef4444');
                    const statusText = isRunning ? '진행 중' : (isCompleted ? '완료' : (isFailed ? '실패/중단' : '오류'));
                    const actionBtn = renderJobActionBtn(job);

                    return `
                        <div style="background: ${bg}; border: 1px solid ${border}; border-radius: 12px; padding: 12px 16px; margin-bottom: 8px; box-shadow:0 1px 2px rgba(0,0,0,.06);">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                <span style="font-weight: 700; font-size: 0.92rem; color: #fff;">${escapeHtml(job.title || '작업')}</span>
                                <span class="badge" style="background: rgba(255,255,255,0.15); color: #fff;">${jobStatusLabel(job, statusText)}</span>
                            </div>
                            <div style="width: 100%; background: rgba(255,255,255,0.1); height: 6px; border-radius: 3px; overflow: hidden; margin-bottom: 8px;">
                                <div style="width: ${jobProgress(job) || 0}%; background: ${isCompleted ? '#10b981' : (isFailed ? '#ef4444' : 'var(--accent)')}; height: 100%; transition: width 0.5s ease;"></div>
                            </div>
                            <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.82rem; color: #cbd5e1; flex-wrap: wrap; gap: 8px;">
                                <span>${escapeHtml(job.message || '')}</span>
                                ${actionBtn}
                            </div>
                        </div>
                    `;
                }).join('');

                if (banner) {
                    if (activeBannerJobs.length === 0) {
                        banner.style.display = 'none';
                    } else {
                        banner.style.display = 'block';
                        banner.innerHTML = bannerHtml;
                    }
                }

                if (chartTabBanner) {
                    const currentTicker = (document.getElementById('chart-target-badge')?.textContent || '').trim().toUpperCase();
                    const runningChartJobs = activeBannerJobs.filter(j => j.action === 'generate_chart' && j.status === 'running' && (!currentTicker || (j.params && j.params.ticker === currentTicker) || (j.result_url && j.result_url.includes(currentTicker))));
                    if (runningChartJobs.length === 0) {
                        chartTabBanner.style.display = 'none';
                    } else {
                        chartTabBanner.style.display = 'block';
                        chartTabBanner.innerHTML = runningChartJobs.map(job => {
                            const bg = 'rgba(30, 41, 59, 0.9)';
                            const border = 'var(--accent)';
                            const statusText = '생성 중';

                            return `
                                <div style="background: ${bg}; border: 1px solid ${border}; border-radius: 10px; padding: 10px 14px; box-shadow:0 1px 2px rgba(0,0,0,.06);">
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 5px;">
                                        <span style="font-weight: 700; font-size: 0.88rem; color: #fff;">${escapeHtml(job.title || '작업')}</span>
                                        <span class="badge" style="background: rgba(255,255,255,0.2); color: #fff; font-size: 0.72rem;">${jobStatusLabel(job, statusText)}</span>
                                    </div>
                                    <div style="width: 100%; background: rgba(255,255,255,0.1); height: 5px; border-radius: 2px; overflow: hidden; margin-bottom: 6px;">
                                        <div style="width: ${jobProgress(job) || 0}%; background: var(--accent); height: 100%; transition: width 0.4s ease;"></div>
                                    </div>
                                    <div style="font-size: 0.8rem; color: #cbd5e1;">
                                        <span>${escapeHtml(job.message || '')}</span>
                                    </div>
                                </div>
                            `;
                        }).join('');
                    }
                }

                // 4. 유튜브 교재 탭 내 생성 배너 실시간 연동
                const ytBanner = document.getElementById('youtube-job-status-banner');
                const ytBannerText = document.getElementById('youtube-job-status-text');
                const runningYtJobs = activeBannerJobs.filter(j => j.action === 'youtube_textbook' && j.status === 'running');
                if (ytBanner) {
                    if (runningYtJobs.length > 0) {
                        const currentYtJob = runningYtJobs[0];
                        ytBanner.style.display = 'flex';
                        if (ytBannerText) {
                            ytBannerText.textContent = `${currentYtJob.message} (${currentYtJob.progress}%)`;
                        }
                    } else {
                        ytBanner.style.display = 'none';
                    }
                }

                const hasRunning = jobs.some(j => j.status === 'running');
                if (!hasRunning && jobsPollTimer) {
                    clearInterval(jobsPollTimer);
                    jobsPollTimer = null;
                    // 작업 완료 시 해당 활성 탭 자동 리프레시
                    const lastJob = jobs[0];
                    if (lastJob && lastJob.status === 'completed') {
                        if (lastJob.action === 'generate_chart' && typeof loadStockChartAndStrategy === 'function') {
                            const tk = (lastJob.result_url || '').split(':')[1];
                            if (tk) loadStockChartAndStrategy(tk);
                        } else if (lastJob.action === 'youtube_textbook' && typeof loadTextbooks === 'function') {
                            loadTextbooks();
                        } else if ((lastJob.action === 'system_check' || lastJob.action === 'backup_restore_drill') && typeof loadOps === 'function') {
                            loadOps();
                        }
                    }
                }
            } catch (e) {
                // 백그라운드 폴링 예외 무시
            }
        }

        function startJobsPolling() {
            if (jobsPollTimer) clearInterval(jobsPollTimer);
            jobsPollTimer = setInterval(pollActiveJobs, 2000);
        }