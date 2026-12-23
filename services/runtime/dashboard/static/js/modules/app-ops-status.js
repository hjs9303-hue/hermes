/* ===== app-ops-status.js — 웹소켓·봇 표시·승인 알림·사용자 설정·운영 하위탭
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        // WebSocket 연결 및 실시간 업데이트
        let ws = null;
        let wsReconnectTimer = null;

        async function loadPriceSourceStatus() {
            // 261221 muse4: 표시 자리(badge/list)가 없는 화면에서는 비싼 조회를 하지 않는다.
            // (요소가 없어 결과를 버리면서 콘솔 오류만 남기던 것 방지)
            if (!document.getElementById('price-source-badge') &&
                !document.getElementById('price-source-list')) return;
            try {
                const res = await fetch('/api/investment/price-sources');
                const data = await res.json();
                if (data.status === 'success') {
                    const badge = document.getElementById('price-source-badge');
                    const list = document.getElementById('price-source-list');
                    if (badge) {
                        badge.textContent = data.active_source || '알 수 없음';
                        badge.className = 'badge ' + (data.all_healthy ? 'status-ok' : 'status-warn');
                    }
                    if (list && data.sources) {
                        list.innerHTML = data.sources.map(s => `
                            <span class="badge" style="background: ${s.healthy ? 'rgba(34,197,94,0.3)' : 'rgba(239,68,68,0.3)'}; color: ${s.healthy ? '#4ade80' : '#f87171'};">
                                ${s.name} ${s.healthy ? '' : ''}
                            </span>
                        `).join('');
                    }
                }
            } catch (e) {
                console.error('loadPriceSourceStatus error:', e);
                const badge = document.getElementById('price-source-badge');
                if (badge) badge.textContent = '조회 실패';
            }
        }

        // WebSocket 연결 및 실시간 업데이트 — 2026-12-11 폐기(:8083 소켓 죽음). HTTP 폴링 사용.

        function initWebSocket() {
            return;
        }

        function handleWebSocketMessage(data) {
            if (data.type === 'bot_status_update') {
                updateBotsDisplay(data.bots, data.process_active_count, data.total_count, data.all_healthy, data.news_activity);
            } else if (data.type === 'approval_request') {
                showApprovalNotification(data.approval);
            }
        }

        function updateBotsDisplay(bots, activeCount, totalCount, allHealthy, newsActivity) {
            const badge = document.getElementById('bots-overall-badge');
            const topbarBadge = document.getElementById('topbar-bots-badge');
            const newsSuffix = newsActivity?.last_1h_count !== undefined ? ` · 1h ${newsActivity.last_1h_count}건 수집` : '';
            
            const liveStates = (Array.isArray(bots) ? bots : []).map(b => b.measure_state || '');
            const liveSummary = liveStates.length
                ? `정상 ${liveStates.filter(s => s === '정상').length} · 비정상 ${liveStates.filter(s => s === '비정상').length} · 미확인 ${liveStates.filter(s => s === '미확인').length}`
                : `${activeCount}/${totalCount} 가동`;
            if (badge) {
                badge.textContent = liveSummary + newsSuffix;
                badge.className = 'badge ' + (allHealthy ? 'status-ok' : 'status-warn');
            }
            if (topbarBadge) {
                topbarBadge.textContent = allHealthy ? '시스템 정상' : '확인 필요';
                topbarBadge.className = 'badge ' + (allHealthy ? 'status-ok' : 'status-warn');
            }

            // 홈 화면 최상단 긴급 장애 경보 노출 제어 (0/12 등 심각 장애 시 즉시 노출)
            const homeEmergency = document.getElementById('home-emergency-alert');
            const homeEmergencyMsg = document.getElementById('home-emergency-msg');
            if (homeEmergency) {
                if (activeCount === 0 && totalCount > 0) {
                    homeEmergency.style.display = 'block';
                    if (homeEmergencyMsg) homeEmergencyMsg.textContent = `봇 ${activeCount}/${totalCount} 가동 중 · 연결 상태 확인 필요`;
                } else if (!allHealthy && activeCount < totalCount / 2) {
                    homeEmergency.style.display = 'block';
                    if (homeEmergencyMsg) homeEmergencyMsg.textContent = `다수 봇 비정상 (${activeCount}/${totalCount} 가동) · 점검 필요`;
                } else {
                    homeEmergency.style.display = 'none';
                }
            }
            
            const grid = document.getElementById('bots-grid');
            if (grid) {
                grid.innerHTML = bots.map(b => {
                    const badgeClass = b.active ? 'status-ok' : 'status-danger';
                    const modelDisplay = b.configured_model || '-';
                    const dt = b.dialogue_test || {};
                    let dtBadge = '';
                    if (dt.status === 'PASS') {
                        dtBadge = `<span style="color:#4ade80; font-weight:600;" title="응답: ${escapeHtml(dt.reply)} (${dt.latency_ms}ms)">정상 (${escapeHtml(dt.reply)})</span>`;
                    } else if (dt.status === 'FAIL') {
                        dtBadge = `<span style="color:#f87171; font-weight:600;" title="${escapeHtml(dt.reason)}">실패 (${escapeHtml(dt.reason)})</span>`;
                    } else {
                        dtBadge = `<span style="color:#94a3b8;">미검사</span>`;
                    }

                    return `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px; display: flex; flex-direction: column; gap: 6px;">
                            <div style="display: flex; justify-content: space-between; align-items: center;">
                                <span style="font-weight: 700; font-size: 0.92rem; color: #fff;">${escapeHtml(b.name)}</span>
                                <span class="badge ${badgeClass}" style="font-size: 0.72rem; padding: 2px 6px;" title="${escapeHtml((b.measure_state || '') + (b.measure_detail ? ' · ' + b.measure_detail : '') + (b.measure_basis ? ' · ' + b.measure_basis : ''))}">${escapeHtml(b.measure_state ? b.measure_state + (b.measure_detail ? ' · ' + b.measure_detail : '') : (b.status || (b.active ? '가동 중' : '중지됨')))}</span>
                            </div>
                            <div style="font-size: 0.8rem; color: var(--text-sub);">${escapeHtml(b.role)}</div>
                            <div style="display: flex; justify-content: space-between; font-size: 0.74rem; color: var(--text-muted); margin-top: 2px;">
                                <span>프로세스: <strong style="color: ${b.active ? '#4ade80' : '#f87171'}">${escapeHtml(b.process_status || (b.active ? '가동 중' : '중지'))}</strong></span>
                                <span>연결: <strong style="color: ${b.connection_status === '연결됨' ? '#4ade80' : '#f87171'}">${escapeHtml(b.connection_status || '-')}</strong></span>
                            </div>
                            <div class="bot-model-row">
                                <span class="bot-model-value">배정 모델: <strong>${escapeHtml(modelDisplay)}</strong></span>
                                ${b.session_info && b.session_info.conv_id_short ? `<span class="bot-session-value" title="활성 세션: ${escapeHtml(b.session_info.conv_id_short)}">세션 #${escapeHtml(b.session_info.conv_id_short)}</span>` : ''}
                            </div>
                            <div style="font-size: 0.72rem; color: var(--text-sub); display: flex; justify-content: space-between; padding: 2px 0;">
                                <span>모델명 응답:</span>
                                <div class="bot-dialogue-result" style="text-align: right; max-width: 65%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${dtBadge}</div>
                            </div>
                            <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: var(--text-muted); margin-top: 4px; border-top: 1px solid rgba(255,255,255,0.05); padding-top: 4px;">
                                <span>최근활동: ${escapeHtml(b.last_active || '-')}</span>
                                <span style="font-family: monospace;">${escapeHtml(b.type)}</span>
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }

        async function loadBotHistory() {
            try {
                const res = await fetch('/api/bots/history');
                const data = await res.json();
                if (data.status === 'success') {
                    renderBotHistory(data.history);
                }
            } catch (e) {
                console.error('loadBotHistory error:', e);
            }
        }

        function renderBotHistory(history) {
            // 히스토리 모달 또는 패널에 표시
            const modal = document.getElementById('history-modal') || createHistoryModal();
            const container = document.getElementById('history-content');
            if (!container) return;
            
            container.innerHTML = Object.entries(history).map(([botId, points]) => {
                if (!points.length) return '';
                const latest = points[points.length - 1];
                const first = points[0];
                const uptime = points.filter(p => p.active).length;
                const total = points.length;
                const uptimePct = total > 0 ? Math.round((uptime / total) * 100) : 0;
                
                return `
                    <div style="margin-bottom: 16px;">
                        <div style="font-weight: 600; color: #fff; margin-bottom: 8px; display: flex; justify-content: space-between;">
                            <span>${escapeHtml(latest.name)}</span>
                            <span style="color: ${uptimePct >= 90 ? '#4ade80' : uptimePct >= 50 ? '#fbbf24' : '#f87171'}">${uptimePct}% 가동</span>
                        </div>
                        <div style="height: 60px; background: var(--bg-subcard); border-radius: 4px; position: relative;">
                            ${points.slice(-50).map((p, i) => `
                                <div style="position: absolute; left: ${i * 2}%; bottom: 0; width: 1.5px; height: ${p.active ? '100%' : '20%'}; background: ${p.active ? '#4ade80' : '#f87171'};"></div>
                            `).join('')}
                        </div>
                        <div style="font-size: 0.7rem; color: var(--text-muted); margin-top: 4px; display: flex; justify-content: space-between;">
                            <span>시작: ${new Date(first.ts).toLocaleString('ko-KR')}</span>
                            <span>최신: ${new Date(latest.ts).toLocaleString('ko-KR')}</span>
                            <span>데이터 포인트: ${total}</span>
                        </div>
                    </div>
                `;
            }).join('');
            
            modal.style.display = 'flex';
        }

        function createHistoryModal() {
            const modal = document.createElement('div');
            modal.id = 'history-modal';
            modal.style.cssText = `
                position: fixed; top: 0; left: 0; right: 0; bottom: 0;
                background: rgba(0,0,0,0.8); display: none; align-items: center; justify-content: center;
                z-index: 1000; padding: 20px; overflow-y: auto;
            `;
            modal.innerHTML = `
                <div style="background: var(--bg-card); border: 1px solid var(--border); border-radius: 12px; max-width: 800px; width: 100%; max-height: 90vh; overflow: auto;">
                    <div style="padding: 16px 20px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center;">
                        <h3 style="margin: 0; color: #fff;">봇 상태 히스토리 (최근 1000 포인트)</h3>
                        <button onclick="this.closest('#history-modal').style.display='none'" style="background: none; border: none; color: var(--text-muted); font-size: 1.5rem; cursor: pointer;">×</button>
                    </div>
                    <div id="history-content" style="padding: 20px;"></div>
                </div>
            `;
            document.body.appendChild(modal);
            return modal;
        }

        async function loadPendingApprovals() {
            try {
                const res = await fetch('/api/approvals/pending');
                const data = await res.json();
                if (data.status === 'success' && data.approvals.length > 0) {
                    showApprovalNotifications(data.approvals);
                }
            } catch (e) {
                console.error('loadPendingApprovals error:', e);
            }
        }

        function showApprovalNotifications(approvals) {
            // 알림 배너 또는 모달 표시
            approvals.forEach(a => showApprovalNotification(a));
        }

        function showApprovalNotification(approval) {
            // 이미 표시된 알림인지 확인
            if (document.getElementById(`approval-${approval.id}`)) return;
            
            const banner = document.createElement('div');
            banner.id = `approval-${approval.id}`;
            banner.style.cssText = `
                position: fixed; bottom: 20px; right: 20px; z-index: 2000;
                background: var(--bg-card); border: 1px solid var(--border); border-radius: 12px;
                padding: 16px; min-width: 300px; max-width: 400px; box-shadow:0 1px 2px rgba(0,0,0,.06);
            `;
            banner.innerHTML = `
                <div style="font-weight: 600; color: #fff; margin-bottom: 8px;">${escapeHtml(approval.title)}</div>
                <div style="font-size: 0.85rem; color: var(--text-sub); margin-bottom: 12px;">${escapeHtml(approval.detail)}</div>
                <div style="display: flex; gap: 8px; justify-content: flex-end;">
                    <button onclick="approveAction('${approval.id}', true); this.parentElement.parentElement.remove()" 
                            style="background: #22c55e; color: white; border: none; padding: 6px 12px; border-radius: 6px; cursor: pointer;">승인</button>
                    <button onclick="approveAction('${approval.id}', false); this.parentElement.parentElement.remove()" 
                            style="background: #ef4444; color: white; border: none; padding: 6px 12px; border-radius: 6px; cursor: pointer;">거절</button>
                </div>
            `;
            document.body.appendChild(banner);
            
            // 5분 후 자동 제거
            setTimeout(() => {
                if (banner.parentElement) banner.remove();
            }, 300000);
        }

        async function approveAction(approvalId, approved) {
            try {
                await fetch('/api/approvals/action', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ approval_id: approvalId, action: approved ? 'approve' : 'reject' })
                });
            } catch (e) {
                console.error('approveAction error:', e);
            }
        }

        async function loadUserSettings() {
            try {
                const res = await fetch('/api/settings');
                const data = await res.json();
                if (data.settings) {
                    const s = data.settings;
                    const wlInput = document.getElementById('setting-watchlist');
                    if (wlInput && Array.isArray(s.watchlist)) {
                        wlInput.value = s.watchlist.join(', ');
                    }
                    const timeInput = document.getElementById('setting-briefing-time');
                    if (timeInput && s.briefing_time) {
                        timeInput.value = s.briefing_time;
                    }
                    const langInput = document.getElementById('setting-language');
                    if (langInput && s.language) {
                        langInput.value = s.language;
                    }
                    const riskCb = document.getElementById('setting-risk-alert');
                    if (riskCb) riskCb.checked = Boolean(s.risk_alert);
                    const pdfCb = document.getElementById('setting-pdf-enabled');
                    if (pdfCb) pdfCb.checked = Boolean(s.pdf_enabled);
                    const voiceCb = document.getElementById('setting-voice-enabled');
                    if (voiceCb) voiceCb.checked = Boolean(s.voice_enabled);
                }
            } catch (e) {
                console.error('loadUserSettings error:', e);
            }
        }

        async function saveUserSettings() {
            const btn = document.getElementById('btn-save-settings');
            const badge = document.getElementById('settings-status-badge');
            if (btn) {
                btn.disabled = true;
                btn.textContent = '저장 중…';
            }
            try {
                const wl = document.getElementById('setting-watchlist')?.value || '';
                const bt = document.getElementById('setting-briefing-time')?.value || '';
                const languageInput = document.getElementById('setting-language');
                const risk = document.getElementById('setting-risk-alert')?.checked ? 'true' : 'false';
                const pdf = document.getElementById('setting-pdf-enabled')?.checked ? 'true' : 'false';
                const voiceInput = document.getElementById('setting-voice-enabled');

                const payload = {
                    watchlist: wl,
                    briefing_time: bt,
                    risk_alert: risk === 'true',
                    pdf_enabled: pdf === 'true'
                };
                if (languageInput) payload.language = languageInput.value || 'ko';
                if (voiceInput) payload.voice_enabled = voiceInput.checked;

                const res = await fetch('/api/settings', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (!res.ok || data.error) throw new Error(data.error || '저장 실패');

                if (badge) {
                    badge.textContent = '저장 완료 ';
                    setTimeout(() => badge.textContent = '동기화 완료', 2000);
                }
                const scheduleNote = document.getElementById('settings-schedule-note');
                if (scheduleNote) {
                    const nextRun = data.schedule?.next_run_at ? new Date(data.schedule.next_run_at).toLocaleString('ko-KR', { dateStyle: 'short', timeStyle: 'short' }) : '';
                    scheduleNote.textContent = nextRun
                        ? `발송 시간이 적용되었습니다. 다음 자동 브리핑: ${nextRun}`
                        : '설정값이 저장되었습니다. 다음 자동 브리핑부터 적용됩니다.';
                }
            } catch (err) {
                alert('설정 저장 실패: ' + friendlyErrMsg(err));
            } finally {
                if (btn) {
                    btn.disabled = false;
                    btn.textContent = ' 설정 저장하기';
                }
            }
        }

        function openMedia(encodedPath) {
            const modal = document.getElementById('media-modal');
            const img = document.getElementById('modal-img');
            img.src = `/api/media?path=${encodedPath}`;
            modal.style.display = 'flex';
        }

        function switchOpsSubTab(subTab) {
            const btnSystem = document.getElementById('ops-subtab-btn-system');
            const btnHealth = document.getElementById('ops-subtab-btn-health');
            const btnQuota = document.getElementById('ops-subtab-btn-quota');
            const btnCron = document.getElementById('ops-subtab-btn-cron');
            const btnResource = document.getElementById('ops-subtab-btn-resource');
            const btnSession = document.getElementById('ops-subtab-btn-session');
            const btnApprovals = document.getElementById('ops-subtab-btn-approvals');
            const secSystem = document.getElementById('ops-subtab-system');
            const secHealth = document.getElementById('ops-subtab-health');
            const secQuota = document.getElementById('ops-subtab-quota');
            const secCron = document.getElementById('ops-subtab-cron');
            const secResource = document.getElementById('ops-subtab-resource');
            const secSession = document.getElementById('ops-subtab-session');
            const secApprovals = document.getElementById('ops-subtab-approvals');

            if (subTab === 'health') {
                if (btnHealth) btnHealth.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnQuota) btnQuota.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secHealth) secHealth.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secQuota) secQuota.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 헬스체크 탭 전환 시 데이터 로드
                loadHealthCheck();
            } else if (subTab === 'quota') {
                if (btnQuota) btnQuota.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnHealth) btnHealth.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secQuota) secQuota.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secHealth) secHealth.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 쿼터 탭 전환 시 데이터 로드
                loadQuotaStatus();
            } else if (subTab === 'cron') {
                if (btnCron) btnCron.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secCron) secCron.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 크론 탭으로 전환 시 데이터 로드
                if (window._cachedCronJobs) {
                    renderCronJobs(window._cachedCronJobs);
                }
                if (window._cachedTimers) {
                    renderTimers(window._cachedTimers, 0, window._cachedTimerGroups || null);
                }
            } else if (subTab === 'resource') {
                if (btnResource) btnResource.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secResource) secResource.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 리소스 탭 전환 시 데이터 로드
                loadResourceMonitor();
            } else if (subTab === 'session') {
                if (btnSession) btnSession.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secSession) secSession.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 세션 탭 전환 시 데이터 로드
                loadSessionHandoff();
            } else if (subTab === 'model-routing') {
                const btnModelRouting = document.getElementById('ops-subtab-btn-model-routing');
                const secModelRouting = document.getElementById('ops-subtab-model-routing');
                if (btnModelRouting) btnModelRouting.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secModelRouting) secModelRouting.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 모델 라우팅 탭 전환 시 데이터 로드
                loadModelRoutingMetrics();
            } else if (subTab === 'knowledge-pipeline') {
                const btnKnowledgePipeline = document.getElementById('ops-subtab-btn-knowledge-pipeline');
                const secKnowledgePipeline = document.getElementById('ops-subtab-knowledge-pipeline');
                if (btnKnowledgePipeline) btnKnowledgePipeline.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secKnowledgePipeline) secKnowledgePipeline.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';

                // 지식 파이프라인 탭 전환 시 데이터 로드
                loadKnowledgePipelineStatus();
            } else if (subTab === 'approvals') {
                if (btnApprovals) btnApprovals.classList.add('active');
                if (btnSystem) btnSystem.classList.remove('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (secApprovals) secApprovals.style.display = 'block';
                if (secSystem) secSystem.style.display = 'none';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';

                // 승인 히스토리 로드
                loadApprovalsHistory();
            } else {
                if (btnSystem) btnSystem.classList.add('active');
                if (btnCron) btnCron.classList.remove('active');
                if (btnResource) btnResource.classList.remove('active');
                if (btnSession) btnSession.classList.remove('active');
                if (btnApprovals) btnApprovals.classList.remove('active');
                if (secSystem) secSystem.style.display = 'block';
                if (secCron) secCron.style.display = 'none';
                if (secResource) secResource.style.display = 'none';
                if (secSession) secSession.style.display = 'none';
                if (secApprovals) secApprovals.style.display = 'none';
            }
        }

        function switchSettingsSubTab(subTab) {
            const tabs = ['alerts', 'personal', 'security', 'system'];
            try { localStorage.setItem('hermes_settings_subtab', subTab); } catch (_) {}
            tabs.forEach(tab => {
                const btn = document.getElementById('settings-subtab-btn-' + tab);
                const sec = document.getElementById('settings-subtab-' + tab);
                if (tab === subTab) {
                    if (btn) btn.classList.add('active');
                    if (sec) sec.style.display = 'block';
                } else {
                    if (btn) btn.classList.remove('active');
                    if (sec) sec.style.display = 'none';
                }
            });

            // 각 탭 전환 시 필요한 데이터 로드 트리거
            if (subTab === 'alerts') {
                if (typeof loadAlertConfig === 'function') loadAlertConfig();
                if (typeof loadBackupList === 'function') loadBackupList();
            } else if (subTab === 'personal') {
                if (typeof loadPersonalizedSettings === 'function') loadPersonalizedSettings();
                if (typeof loadGatewayConfig === 'function') loadGatewayConfig();
                if (typeof loadStockMaster === 'function') loadStockMaster();
                if (typeof loadLayout === 'function') loadLayout();
            } else if (subTab === 'security') {
                if (typeof loadVault === 'function') loadVault();
                if (typeof loadGatewayConfig === 'function') loadGatewayConfig();
                if (typeof loadAuditLog === 'function') loadAuditLog();
            } else if (subTab === 'system') {
                if (typeof loadSystemMetrics === 'function') loadSystemMetrics();
                if (typeof loadCronHistory === 'function') loadCronHistory();
                if (typeof loadAppEnvSettings === 'function') loadAppEnvSettings();
            }
        }