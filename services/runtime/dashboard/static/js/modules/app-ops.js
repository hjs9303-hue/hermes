/* ===== app-ops.js — 운영 상태·헬스체크·쿼터·검증루프·워크플로·팀/파이프라인·봇 재시작
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        async function loadOps() {
            try {
                // 실시간 인프라 및 DB 실측 상태 통계 조회
                try {
                    const resStats = await fetch('/api/ops/stats');
                    const statsData = await resStats.json();
                    if (statsData.stats) {
                        const s = statsData.stats;
                        document.getElementById('ops-5434-cnt').textContent = s.news_count || '0';
                        document.getElementById('ops-5435-cnt').textContent = (s.knowledge_count || 0).toLocaleString();
                        
                        // 로컬 NVMe 용량
                        const lDisk = s.local_disk;
                        const elLDisk = document.getElementById('ops-local-disk');
                        if (elLDisk && lDisk) {
                            elLDisk.textContent = `${lDisk.pct}% 사용 중 (${lDisk.free_gb}GB 남음)`;
                            elLDisk.style.color = lDisk.pct > 85 ? '#f87171' : '#4ade80';
                        }

                        // NAS 용량
                        const nDisk = s.nas_disk;
                        const elNDisk = document.getElementById('ops-nas-status');
                        if (elNDisk && nDisk) {
                            elNDisk.textContent = nDisk.mounted ? `${nDisk.pct}% 사용 중 (${nDisk.free_tb}TB 남음)` : '마운트 필요';
                            elNDisk.style.color = nDisk.pct > 90 ? '#f87171' : (nDisk.pct > 80 ? '#fbbf24' : '#4ade80');
                        }

                        // NAS 4TB 여유 공간 (ops_status 실측, 261212-80)
                        fetch('/api/ops-status').then(r => r.json()).then(o => {
                            const el4 = document.getElementById('ops-nas-4tb');
                            if (!el4) return;
                            if (o && Number.isFinite(Number(o.nas_4tb_free_gb))) {
                                const free = Number(o.nas_4tb_free_gb);
                                el4.textContent = `${(free / 1024).toFixed(2)}TB 남음`;
                                el4.style.color = free < 200 ? '#f87171' : (free < 500 ? '#fbbf24' : '#4ade80');
                            } else {
                                el4.textContent = o && o.nas_4tb_ok ? '연동됨 · 용량 확인 중' : '확인 필요';
                                el4.style.color = '#fbbf24';
                            }
                        }).catch(() => {
                            const el4 = document.getElementById('ops-nas-4tb');
                            if (el4) { el4.textContent = '조회 실패'; el4.style.color = '#fbbf24'; }
                        });

                        // 정기 타이머(크론) 상태
                        const cInfo = s.cron_info;
                        const elCron = document.getElementById('ops-cron-status');
                        if (elCron && cInfo) {
                            const autoTotal = (cInfo.timers_total || 0) + ((cInfo.cron_jobs || []).length);
                            const autoFailed = cInfo.failed_units || 0;
                            elCron.textContent = autoTotal > 0 ? `${autoTotal - autoFailed}/${autoTotal} 정상` : '확인 중';
                            elCron.style.color = autoFailed > 0 ? '#f87171' : '#4ade80';
                            window._cachedCronTasks = cInfo.user_tasks || [];
                            window._cachedCronJobs = cInfo.cron_jobs || [];
                            renderOpsAutomationView(cInfo);
                        }

                        document.getElementById('ops-llm-status').textContent = s.llm_proxy_online ? '정상 가동' : '오프라인';

                        if (s.backup) {
                            const b = s.backup;
                            document.getElementById('ops-backup-time').textContent = b.last_dump_time || '-';
                            const elNext = document.getElementById('ops-backup-next');
                            if (elNext) elNext.textContent = b.next_dump_time || '매일 04:00';
                            const el5434 = document.getElementById('ops-backup-5434');
                            if (el5434) {
                                el5434.innerHTML = `${escapeHtml(b.dump_5434_size || '-')}${b.dump_5434_diff ? ` <span style="font-size:0.75rem; color:#94a3b8; font-weight:normal;">(${escapeHtml(b.dump_5434_diff)})</span>` : ''}`;
                            }
                            const el5435 = document.getElementById('ops-backup-5435');
                            if (el5435) {
                                el5435.innerHTML = `${escapeHtml(b.dump_5435_size || '-')}${b.dump_5435_diff ? ` <span style="font-size:0.75rem; color:#94a3b8; font-weight:normal;">(${escapeHtml(b.dump_5435_diff)})</span>` : ''}`;
                            }
                            const elDrill = document.getElementById('ops-backup-drill');
                            if (elDrill) {
                                elDrill.textContent = b.drill_status || '-';
                                if (b.drill_time && b.drill_time !== '-') {
                                    elDrill.title = `최근 훈련: ${b.drill_time}`;
                                }
                            }
                            const elProof = document.getElementById('ops-backup-proof');
                            if (elProof) elProof.textContent = b.restore_proof || '검증 완료';
                            const drillText = b.drill_status || '기록 없음';
                            const drillPass = String(drillText).indexOf('PASS') >= 0;
                            const elDrillSub = document.getElementById('ops-drill-status');
                            if (elDrillSub) {
                                elDrillSub.textContent = drillText + (b.drill_time && b.drill_time !== '-' ? ` · 마지막 훈련 ${b.drill_time}` : '');
                                elDrillSub.style.color = drillPass ? '#4ade80' : '#fbbf24';
                            }
                            const elIntegrity = document.getElementById('ops-integrity-reason');
                            if (elIntegrity) {
                                elIntegrity.textContent = drillPass
                                    ? `무결성 점검 정상: 복구 모의훈련 4종 통과${b.drill_time && b.drill_time !== '-' ? ' · 마지막 훈련 ' + b.drill_time : ''}`
                                    : `확인 필요: ${b.drill_detail || '마지막 모의훈련 기록이 없거나 통과하지 못했습니다.'}`;
                                elIntegrity.style.color = drillPass ? 'var(--text-muted)' : '#fbbf24';
                            }
                            const elDrillReason = document.getElementById('ops-drill-reason');
                            if (elDrillReason) {
                                elDrillReason.textContent = drillPass
                                    ? `정기 복구 모의훈련 4종을 모두 통과했습니다. 위 배지·모의훈련 결과와 같은 기준(백업 상태 API의 drill_status)을 씁니다.`
                                    : `확인이 필요한 이유: ${b.drill_detail || '마지막 모의훈련 기록이 없거나 통과하지 못했습니다.'} · 재점검 버튼을 누르면 다시 읽습니다.`;
                            }
                            const isPass = (b.drill_status || '').includes('PASS');
                            ['ops-backup-status-badge', 'ops-backup-status-badge-2'].forEach((bid) => {
                                const bBadge = document.getElementById(bid);
                                if (!bBadge) return;
                                bBadge.textContent = isPass ? '검증 완료' : (b.drill_status || '확인 필요');
                                bBadge.className = 'badge ' + (isPass ? 'status-ok' : 'status-warn');
                            });
                        }
                    }
                } catch(e) {
                                    console.warn('ops stats 조회 실패:', e && e.message);
                                }
                
                                // 크론 작업 상세 조회
                                try {
                                    const resCron = await fetch('/api/ops/cron');
                                    const cronData = await resCron.json();
                                    if (cronData.cron_jobs) {
                                        window._cachedCronJobs = cronData.cron_jobs || [];
                                        // 자동화 탭이 현재 표시 중이면 렌더링
                                        if (document.getElementById('ops-subtab-cron')?.style.display !== 'none') {
                                            renderCronJobs(window._cachedCronJobs);
                                        }
                                    }
                                } catch(e) {
                                    console.warn('ops cron 조회 실패:', e && e.message);
                                }
                
                                // systemd 타이머 상세 조회
                                try {
                                    const resTimers = await fetch('/api/ops/timers');
                                    const timersData = await resTimers.json();
                                    if (timersData.timers) {
                                        window._cachedTimers = timersData.timers || [];
                                        window._cachedTimerGroups = timersData.groups || null;
                                        // 자동화 탭이 현재 표시 중이면 렌더링
                                        if (document.getElementById('ops-subtab-cron')?.style.display !== 'none') {
                                            renderTimers(window._cachedTimers, timersData.failed_units || 0, window._cachedTimerGroups);
                                        }
                                        const _tb = document.getElementById('ops-timers-active-badge');
                                        if (_tb) {
                                            const _g = window._cachedTimerGroups || [];
                                            const _c0 = _g[0] ? _g[0].count : 0;
                                            const _c1 = _g[1] ? _g[1].count : 0;
                                            _tb.textContent = `${timersData.timers?.length || 0}개 (상태기반 ${_c0} · 타이머기반 ${_c1})`;
                                        }
                                    }
                                } catch(e) {
                                    console.warn('ops timers 조회 실패:', e && e.message);
                                }
                
                                // 12봇 운영 상황판 조회
                                loadBotsStatus();

                // 2026-12-21 전앱검수: latest 조회가 탭 이동·일시 끊김으로 실패하면
                // loadOps 전체가 console.error로 죽고 알림 목록까지 안 그려졌다.
                // 실패는 배지에 '확인 필요'로 보이고 나머지는 계속 그린다.
                let latest = null;
                try {
                    const resLatest = await fetch('/data/latest.json');
                    if (resLatest.ok) latest = await resLatest.json();
                } catch (e) { console.warn('ops latest 조회 실패:', e && e.message); }
                
                const badge = document.getElementById('ops-health-badge');
                if (latest && latest.control_plane) {
                    const cpStatus = latest.control_plane.status || 'GREEN';
                    badge.textContent = cpStatus;
                    if (cpStatus === 'OK' || cpStatus === 'GREEN') {
                        badge.className = 'badge ' + (latest.control_plane.status === 'OK' ? 'status-ok' : 'status-warn');
                    } else if (cpStatus === 'DEGRADED') {
                        badge.className = 'badge status-warn';
                    } else {
                        badge.className = 'badge';
                    }
                } else if (badge) {
                    badge.textContent = '확인 필요';
                    badge.className = 'badge status-warn';
                }

                let alertsData = { alerts: [] };
                try {
                    const resAlerts = await fetch('/data/alerts.json');
                    if (resAlerts.ok) alertsData = await resAlerts.json();
                } catch (e) { console.warn('ops alerts 조회 실패:', e && e.message); }

                try {
                    const newsResponse = await fetch('/api/news/feed');
                    if(newsResponse.ok){ const newsData=await newsResponse.json();
                        const cntEl=document.getElementById('ops-5434-cnt');
                        if(cntEl && newsData.stats)cntEl.textContent=newsData.stats.collected;
                    }
                } catch (e) { console.warn('ops news 조회 실패:', e && e.message); }

                const aEl = document.getElementById('ops-alerts-list');
                if (alertsData.alerts && alertsData.alerts.length > 0) {
                    const tierMap = {
                        'CRITICAL': '심각',
                        'WARN': '주의',
                        'ALERT': '알림',
                        'INFO': '정상'
                    };

                    aEl.innerHTML = alertsData.alerts.slice(0, 10).map(al => {
                        let timeStr = al.timestamp ? new Date(al.timestamp).toLocaleString('ko-KR', {timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false}) + ' KST' : '기록 시간 없음';
                        let humanReason = al.reason || al.message || al.text || '시스템 안정성 자동 체크';
                        let tier = al.tier || al.level || 'INFO';
                        let humanTier = tierMap[tier] || tier;
                        let badgeClass = (tier === 'CRITICAL' || tier === 'WARN') ? 'status-warn' : 'status-ok';
                        let detailText = al.detail ? `<div style="font-size: 0.72rem; color: #94a3b8; margin-top: 3px; font-family: monospace;">${escapeHtml(al.detail)}</div>` : '';

                        return `
                            <div class="result-item" style="display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border-bottom: 1px solid rgba(255,255,255,0.05);">
                                <div style="flex: 1; padding-right: 12px;">
                                    <div style="font-weight: 600; color: #f1f5f9; font-size: 0.9rem;">${escapeHtml(humanReason)}</div>
                                    <div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 2px;">시각: ${escapeHtml(timeStr)}</div>
                                    ${detailText}
                                </div>
                                <span class="status-pill ${badgeClass}">${escapeHtml(humanTier)}</span>
                            </div>
                        `;
                    }).join('');
                } else {
                    renderOpsLogFromEvents(aEl);
                }
            } catch (err) {
                // 조회 실패는 위에서 각각 화면 상태로 처리한다. 여기까지 온
                // fetch 실패(탭 이동 중단 포함)는 오류가 아니라 경고로 남긴다.
                if (err && /Failed to fetch|AbortError|NetworkError/.test(String(err.message || err))) {
                    console.warn('loadOps 조회 중단:', err.message);
                } else {
                    console.error('loadOps error:', err);
                }
            }
            loadUserSettings();
        }

        // 헬스체크 로드
        async function loadHealthCheck() {
            try {
                const res = await fetch('/api/bots/health?auto_heal=false');
                const data = await res.json();
                if (data.status === 'success') {
                    // 전체 배지 업데이트
                    const overallBadge = document.getElementById('health-overall-badge');
                    if (overallBadge) {
                        const healthy = data.summary.healthy;
                        const total = data.summary.total;
                        overallBadge.textContent = `${healthy}/${total} 정상`;
                        overallBadge.className = 'badge ' + (healthy === total ? 'status-ok' : 'status-warn');
                    }

                    // 게이트웨이 섹션
                    const gateway = data.gateway;
                    const gatewayEl = document.getElementById('health-gateway');
                    if (gatewayEl && gateway) {
                        const memWarning = gateway.memory_mb && gateway.memory_mb > 2048 ? '  메모리 임계치 초과' : '';
                        const cpuWarning = gateway.cpu_percent && gateway.cpu_percent > 80 ? '  CPU 임계치 초과' : '';
                        gatewayEl.innerHTML = `
                            <div class="card" style="border-left: 4px solid ${gateway.active ? '#10b981' : '#ef4444'};">
                                <div style="padding: 12px 16px;">
                                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                                        <span style="font-weight:600; font-size:1rem;"> 공유 게이트웨이 (hermes-gateway.service)</span>
                                        <span class="badge ${gateway.active ? 'status-ok' : ''}">${gateway.active ? '가동 중' : '중지됨'}</span>
                                    </div>
                                    <div style="font-size:0.85rem; color:var(--text-sub); display:flex; gap:16px; flex-wrap:wrap;">
                                        <div>PID: ${gateway.pids?.join(', ') || 'N/A'}</div>
                                        <div>프로세스 수: ${gateway.process_count || 0}</div>
                                        <div>메모리: ${gateway.memory_mb || 0} MB${memWarning}</div>
                                        <div>CPU: ${gateway.cpu_percent?.toFixed(1) || 0}%${cpuWarning}</div>
                                    </div>
                                    <div style="font-size:0.75rem; color:var(--text-muted); margin-top:8px;">
                                        ${escapeHtml((gateway.cmdlines || []).map(humanizeCmd).join(' · ') || '-')}
                                        ${(gateway.cmdlines || []).length ? `<details style="margin-top:4px;"><summary style="cursor:pointer;">상세</summary><div style="font-family:monospace; word-break:break-all;">${escapeHtml((gateway.cmdlines || []).join(' | '))}</div></details>` : ''}
                                    </div>
                                </div>
                            </div>
                        `;
                    }

                    // 브리지 섹션
                    const bridges = data.bridges;
                    const bridgesEl = document.getElementById('health-bridges');
                    if (bridgesEl && bridges) {
                        bridgesEl.innerHTML = Object.entries(bridges).map(([id, info]) => {
                            const memWarning = info.memory_mb && info.memory_mb > 2048 ? ' ' : '';
                            const cpuWarning = info.cpu_percent && info.cpu_percent > 80 ? ' ' : '';
                            return `
                                <div class="card" style="border-left: 4px solid ${info.active ? '#10b981' : '#ef4444'};">
                                    <div style="padding: 12px 16px;">
                                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
                                            <span style="font-weight:600; font-size:0.95rem;">${info.name || id}</span>
                                            <span class="badge ${info.active ? 'status-ok' : ''}">${info.active ? '가동 중' : '중지됨'}</span>
                                        </div>
                                        <div style="font-size:0.85rem; color:var(--text-sub); display:flex; flex-direction:column; gap:4px;">
                                            <div>PID: ${info.pid || 'N/A'}</div>
                                            <div>메모리: ${info.memory_mb || 0} MB${memWarning}</div>
                                            <div>CPU: ${info.cpu_percent?.toFixed(1) || 0}%${cpuWarning}</div>
                                        </div>
                                        <div style="font-size:0.7rem; color:var(--text-muted); margin-top:6px;">
                                            ${escapeHtml(humanizeCmd(info.cmdline) || '-')}
                                            ${info.cmdline ? `<details style="margin-top:4px;"><summary style="cursor:pointer;">상세</summary><div style="font-family:monospace; word-break:break-all;">${escapeHtml(info.cmdline)}</div></details>` : ''}
                                        </div>
                                    </div>
                                </div>
                            `;
                        }).join('');
                    }

                    // 경고 표시
                    if (data.warnings && data.warnings.length > 0) {
                        const warnEl = document.getElementById('health-warnings');
                        const warnListEl = document.getElementById('health-warnings-list');
                        if (warnEl && warnListEl) {
                            warnEl.style.display = 'block';
                            warnListEl.innerHTML = data.warnings.map(w => `<div>• ${escapeHtml(plainChatText(w))}</div>`).join('');
                        }
                    } else {
                        const warnEl = document.getElementById('health-warnings');
                        if (warnEl) warnEl.style.display = 'none';
                    }

                    // 복구 완료 표시
                    if (data.healed && data.healed.length > 0) {
                        const healedEl = document.getElementById('health-healed');
                        const healedListEl = document.getElementById('health-healed-list');
                        if (healedEl && healedListEl) {
                            healedEl.style.display = 'block';
                            healedListEl.innerHTML = data.healed.map(h => `<div>• ${h.target}: ${h.result}</div>`).join('');
                        }
                    } else {
                        const healedEl = document.getElementById('health-healed');
                        if (healedEl) healedEl.style.display = 'none';
                    }
                }
            } catch (err) {
                console.error('loadHealthCheck error:', err);
            }
        }

        // 자동 복구 트리거
        async function triggerAutoHeal() {
            const btn = event.target;
            const originalText = btn.textContent;
            btn.textContent = ' 복구 실행 중...';
            btn.disabled = true;

            try {
                const res = await fetch('/api/bots/health?auto_heal=true');
                const data = await res.json();
                if (data.status === 'success') {
                    if (data.healed && data.healed.length > 0) {
                        alert('자동 복구 완료:\n' + data.healed.map(h => `• ${h.target}: ${h.result}`).join('\n'));
                    } else {
                        alert('복구할 대상이 없습니다. (모두 정상)');
                    }
                    loadHealthCheck(); // 결과 갱신
                } else {
                    alert('복구 실패: ' + (data.message || '알 수 없는 오류'));
                }
            } catch (err) {
                console.error('triggerAutoHeal error:', err);
                alert('복구 요청 실패: ' + friendlyErrMsg(err));
            } finally {
                btn.textContent = originalText;
                btn.disabled = false;
            }
        }

        // 쿼터 상태 로드
        async function loadQuotaStatus() {
            try {
                const res = await fetch('/api/bots/quota');
                const data = await res.json();
                if (data.status === 'success') {
                    // 전체 배지
                    const overallBadge = document.getElementById('quota-overall-badge');
                    if (overallBadge) {
                        const summary = data.summary;
                        overallBadge.textContent = `${summary.healthy_count} 정상 / ${summary.warning_count} 경고 / ${summary.critical_count} 위험`;
                        overallBadge.className = 'badge ' + (summary.warning_count === 0 && summary.critical_count === 0 ? 'status-ok' : 'status-warn');
                    }

                    // 요약 그리드
                    const summary = data.summary;
                    const summaryEl = document.getElementById('quota-summary');
                    if (summaryEl) {
                        summaryEl.innerHTML = `
                            <div class="metric-card">
                                <div class="metric-value" style="color: ${summary.total_pct_used > 90 ? '#ef4444' : summary.total_pct_used > 70 ? '#fbbf24' : '#10b981'};">${summary.total_pct_used.toFixed(1)}%</div>
                                <div class="metric-label">전체 주간 사용률</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value">${(summary.total_week_used / 1000000).toFixed(1)}M / ${(summary.total_week_target / 1000000).toFixed(1)}M</div>
                                <div class="metric-label">주간 토큰 사용</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value">${summary.healthy_count} / ${summary.total_bots}</div>
                                <div class="metric-label">정상 봇 수</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value">${summary.cooldown_count}</div>
                                <div class="metric-label">쿨다운 중</div>
                            </div>
                        `;
                    }

                    // 봇별 상세
                    const bots = data.bots;
                    const botsEl = document.getElementById('quota-bots');
                    if (botsEl && bots) {
                        botsEl.innerHTML = Object.entries(bots).map(([name, info]) => {
                            const weekPct = info.week.pct_used;
                            const weekColor = weekPct > 100 ? '#ef4444' : weekPct > 80 ? '#fbbf24' : '#10b981';
                            const dayPct = info.day.pct_used;
                            const dayColor = dayPct > 80 ? '#fbbf24' : '#10b981';
                            const statusColor = info.status === 'healthy' ? '#10b981' : info.status === 'warning' ? '#fbbf24' : '#ef4444';
                            const cooldownActive = info.cooldown?.active;
                            return `
                                <div class="card" style="border-left: 4px solid ${statusColor};">
                                    <div style="padding: 14px 16px;">
                                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
                                            <span style="font-weight:600; font-size:1rem;">안티그래비티 ${name}</span>
                                            <span class="badge" style="background:${statusColor}22; color:${statusColor}; border-color:${statusColor}55;">${info.status === 'healthy' ? '정상' : info.status === 'warning' ? '경고' : '위험'}</span>
                                        </div>
                                        <div style="margin-bottom:10px;">
                                            <div style="display:flex; justify-content:space-between; font-size:0.8rem; margin-bottom:4px; color:var(--text-sub);">
                                                <span>주간 (목표 ${(info.week.target/1000000).toFixed(1)}M)</span>
                                                <span style="color:${weekColor}; font-weight:600;">${(info.week.used/1000000).toFixed(2)}M / ${info.week.pct_used.toFixed(1)}%</span>
                                            </div>
                                            <div style="height:6px; background:rgba(255,255,255,0.08); border-radius:3px; overflow:hidden;">
                                                <div style="height:100%; width:${Math.min(info.week.pct_used, 100)}%; background:${weekColor}; border-radius:3px; transition:width 0.3s;"></div>
                                            </div>
                                        </div>
                                        <div style="margin-bottom:10px;">
                                            <div style="display:flex; justify-content:space-between; font-size:0.8rem; margin-bottom:4px; color:var(--text-sub);">
                                                <span>일일 (목표 ${(info.day.target/100000).toFixed(1)}k)</span>
                                                <span style="color:${dayColor}; font-weight:600;">${(info.day.used/1000).toFixed(1)}k / ${info.day.pct_used.toFixed(1)}%</span>
                                            </div>
                                            <div style="height:6px; background:rgba(255,255,255,0.08); border-radius:3px; overflow:hidden;">
                                                <div style="height:100%; width:${Math.min(info.day.pct_used, 100)}%; background:${dayColor}; border-radius:3px; transition:width 0.3s;"></div>
                                            </div>
                                        </div>
                                        <div style="font-size:0.75rem; color:var(--text-muted); display:flex; gap:12px; flex-wrap:wrap;">
                                            <div>턴: ${info.week.turns?.toLocaleString() || 0}회</div>
                                            <div>쿨다운: ${cooldownActive ? ' 활성 (' + info.cooldown.remaining_seconds + '초)' : '대기 중'}</div>
                                            <div>턴당 제한: ${info.cooldown?.max_calls_per_turn || 60}콜</div>
                                        </div>
                                        <div style="font-size:0.7rem; color:var(--text-muted); margin-top:6px; font-family:monospace;">
                                            ${info.brain_dir || '-'}
                                        </div>
                                    </div>
                                </div>
                            `;
                        }).join('');
                    }

                    // 리셋 정보
                    if (data.weekly_reset) {
                        const nextResetEl = document.getElementById('quota-next-reset');
                        const timeUntilEl = document.getElementById('quota-time-until-reset');
                        if (nextResetEl) nextResetEl.textContent = data.weekly_reset.next_reset_kst || '-';
                        if (timeUntilEl) timeUntilEl.textContent = data.weekly_reset.time_until_reset || '-';
                    }
                }
            } catch (err) {
                console.error('loadQuotaStatus error:', err);
            }
        }

        // 검증 루프 로드
        async function loadValidationLoop() {
            try {
                const period = document.getElementById('validation-period').value;
                const res = await fetch('/api/investment/validation-loop?period=' + period);
                const data = await res.json();
                if (data.status === 'success') {
                    // 요약 카드
                    const summary = data.summary;
                    const summaryEl = document.getElementById('validation-summary');
                    if (summaryEl) {
                        summaryEl.innerHTML = `
                            <div class="metric-card">
                                <div class="metric-value" style="color: ${summary.opportunities > 0 ? '#38bdf8' : '#ef4444'}">${summary.opportunities}</div>
                                <div class="metric-label">탐지된 기회</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value" style="color: ${summary.executed > 0 ? '#fbbf24' : '#ef4444'}">${summary.executed}</div>
                                <div class="metric-label">실행된 주문</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value" style="color: ${summary.verified > 0 ? '#22c55e' : '#ef4444'}">${summary.verified}</div>
                                <div class="metric-label">검증 완료</div>
                            </div>
                            <div class="metric-card">
                                <div class="metric-value" style="color: ${summary.lessons > 0 ? '#a78bfa' : '#ef4444'}">${summary.lessons}</div>
                                <div class="metric-label">축적된 교훈</div>
                            </div>
                        `;
                    }

                    // 1단계: 기회
                    const oppEl = document.getElementById('validation-opportunities');
                    if (oppEl && data.opportunities) {
                        oppEl.innerHTML = data.opportunities.map(o => `
                            <div style="padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.05);">
                                <div style="display:flex; justify-content:space-between; font-size:0.85rem; margin-bottom:4px;">
                                    <span style="font-weight:600; color:#38bdf8;">${o.ticker || o.symbol}</span>
                                    <span style="color:#fbbf24;">${o.direction || o.side}</span>
                                </div>
                                <div style="font-size:0.75rem; color:var(--text-sub); display:flex; gap:12px; flex-wrap:wrap;">
                                    <div>진입: ${o.entry_price || '-'}</div>
                                    <div>손절: ${o.stop_loss || '-'}</div>
                                    <div>목표: ${o.target_price || '-'}</div>
                                    <div>신뢰도: ${o.confidence || '-'}</div>
                                </div>
                                <div style="font-size:0.7rem; color:var(--text-muted); margin-top:4px;">${o.reason || ''}</div>
                            </div>
                        `).join('');
                    }

                    // 2단계: 실행
                    const tradesEl = document.getElementById('validation-trades');
                    if (tradesEl && data.trades) {
                        tradesEl.innerHTML = data.trades.map(t => `
                            <div style="padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.05);">
                                <div style="display:flex; justify-content:space-between; font-size:0.85rem; margin-bottom:4px;">
                                    <span style="font-weight:600; color:#fbbf24;">${t.ticker || t.symbol}</span>
                                    <span style="color:#38bdf8;">${t.side || 'BUY'}</span>
                                </div>
                                <div style="font-size:0.75rem; color:var(--text-sub); display:flex; gap:12px; flex-wrap:wrap;">
                                    <div>수량: ${t.quantity || '-'}</div>
                                    <div>체결가: ${t.fill_price || '-'}</div>
                                    <div>상태: ${t.status || '-'}</div>
                                    <div>시간: ${t.created_at || t.timestamp || '-'}</div>
                                </div>
                            </div>
                        `).join('');
                    }

                    // 3단계: 결과 (대기/완료)
                    const pendingEl = document.getElementById('validation-pending');
                    if (pendingEl && data.pending) {
                        pendingEl.innerHTML = data.pending.map(p => `
                            <div style="padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.05);">
                                <div style="display:flex; justify-content:space-between; font-size:0.85rem; margin-bottom:4px;">
                                    <span style="font-weight:600; color:#22c55e;">${p.ticker || p.symbol}</span>
                                    <span style="color:#fbbf24;">${p.verification_status || '대기중'}</span>
                                </div>
                                <div style="font-size:0.75rem; color:var(--text-sub); display:flex; gap:12px; flex-wrap:wrap;">
                                    <div>진입: ${p.entry_price || '-'}</div>
                                    <div>청산: ${p.exit_price || '-'}</div>
                                    <div>수익률: ${p.pnl_pct ? p.pnl_pct.toFixed(2)+'%' : '-'}</div>
                                    <div>R:R: ${p.rr || '-'}</div>
                                </div>
                                <div style="font-size:0.7rem; color:var(--text-muted); margin-top:4px;">${p.outcome_note || ''}</div>
                            </div>
                        `).join('');
                    }

                    // 4단계: 교훈
                    const lessonsEl = document.getElementById('validation-lessons');
                    if (lessonsEl && data.lessons) {
                        lessonsEl.innerHTML = data.lessons.map(l => `
                            <div style="padding: 10px 12px; border-bottom: 1px solid rgba(255,255,255,0.05);">
                                <div style="display:flex; justify-content:space-between; font-size:0.85rem; margin-bottom:4px;">
                                    <span style="font-weight:600; color:#a78bfa;">${l.title || '교훈'}</span>
                                    <span style="color:#38bdf8;">${l.category || '전략'}</span>
                                </div>
                                <div style="font-size:0.8rem; color:var(--text-sub); margin-bottom:4px;">${l.content || ''}</div>
                                <div style="font-size:0.7rem; color:var(--text-muted); display:flex; gap:12px;">
                                    <div>적용: ${l.applied_count || 0}회</div>
                                    <div>최종 업데이트: ${l.updated_at || '-'}</div>
                                </div>
                            </div>
                        `).join('');
                    }
                }
            } catch (err) {
                console.error('loadValidationLoop error:', err);
            }
        }

        // 통합 투자 워크플로 로드
        async function loadInvestmentWorkflow() {
            try {
                const ticker = document.getElementById('workflow-ticker').value.trim().toUpperCase();
                if (!ticker) return;
                const res = await fetch('/api/investment/workflow?ticker=' + encodeURIComponent(ticker));
                const data = await res.json();
                if (data.status === 'success') {
                    renderWorkflow(data);
                }
            } catch (err) {
                console.error('loadInvestmentWorkflow error:', err);
            }
        }

        // 차트+전략 생성 (백그라운드 작업 트리거)
        async function generateChartAndStrategy() {
            try {
                const ticker = document.getElementById('workflow-ticker').value.trim().toUpperCase();
                if (!ticker) return;
                
                // 버튼 비활성화
                const btn = event.target;
                const originalText = btn.textContent;
                btn.disabled = true;
                btn.textContent = ' 생성 중...';
                
                // 차트 생성 작업 트리거 (대시보드 액션 API — /api/jobs/queue 는 404)
                const res = await fetch('/api/action/trigger?action=generate_chart&ticker=' + encodeURIComponent(ticker), { cache: 'no-store' });
                const jobData = await res.json();
                
                btn.textContent = ' 요청됨';
                btn.style.background = '#10b981';
                
                // 상태 폴링으로 완료 대기 후 워크플로 새로고침
                if (jobData.job_id) {
                    pollWorkflowJob(jobData.job_id, ticker);
                } else {
                    setTimeout(() => loadInvestmentWorkflow(), 3000);
                }
                
                setTimeout(() => {
                    btn.disabled = false;
                    btn.textContent = originalText;
                    btn.style.background = '';
                }, 2000);
            } catch (err) {
                console.error('generateChartAndStrategy error:', err);
            }
        }

        // 워크플로 작업 폴링
        async function pollWorkflowJob(jobId, ticker) {
            try {
                const res = await fetch('/api/action/jobs', { cache: 'no-store' });
                const data = await res.json();
                const jobs = (data && data.jobs) || [];
                const mine = jobs.find(j => j && j.id === jobId);
                if (mine && (mine.status === 'completed' || mine.status === 'failed')) {
                    loadInvestmentWorkflow();
                    return;
                }
                if (!mine && data && data.status === 'success' && jobs.length) {
                    loadInvestmentWorkflow();
                    return;
                }
                // 5초 후 다시 폴링
                setTimeout(() => pollWorkflowJob(jobId, ticker), 5000);
            } catch (err) {
                setTimeout(() => loadInvestmentWorkflow(), 5000);
            }
        }

        // 워크플로 데이터 렌더링
        function renderWorkflow(data) {
            // 차트 4종 상태
            const charts = data.charts || {};
            const chartPaths = charts.paths || {};
            
            const weeklyEl = document.getElementById('workflow-chart-weekly');
            const dailyEl = document.getElementById('workflow-chart-daily');
            const h4El = document.getElementById('workflow-chart-4h');
            const pdfEl = document.getElementById('workflow-chart-pdf');
            
            if (weeklyEl) weeklyEl.textContent = chartPaths['weekly_chart.png'] ? ' 존재' : ' 없음';
            if (dailyEl) dailyEl.textContent = chartPaths['daily_chart.png'] ? ' 존재' : ' 없음';
            if (h4El) h4El.textContent = chartPaths['4h_chart.png'] ? ' 존재' : ' 없음';
            if (pdfEl) pdfEl.textContent = chartPaths['technical_analysis_report.pdf'] ? ' 존재' : ' 없음';
            
            // 전략 브리핑
            const strategy = data.strategy || {};
            const strategyEl = document.getElementById('workflow-strategy');
            if (strategyEl && strategy.full_report) {
                strategyEl.textContent = strategy.full_report;
            } else if (strategyEl) {
                strategyEl.textContent = '전략 데이터 없음';
            }
            
            // 교재 리스트
            const textbooks = data.textbooks || [];
            const textbooksEl = document.getElementById('workflow-textbooks');
            if (textbooksEl) {
                if (textbooks.length > 0) {
                    textbooksEl.innerHTML = textbooks.map(tb => `
                        <div style="padding: 8px 12px; border-bottom: 1px solid rgba(255,255,255,0.05); display: flex; justify-content: space-between; align-items: center;">
                            <span style="font-size: 0.8rem;">${tb.filename}</span>
                            <span style="font-size: 0.7rem; color: var(--text-muted);">${(tb.size/1024).toFixed(1)} KB · ${new Date(tb.modified).toLocaleDateString('ko-KR')}</span>
                        </div>
                    `).join('');
                } else {
                    textbooksEl.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">관련 교재 없음</div>';
                }
            }
        }

        // 261212-55: 실제 운영 팀(워커) 현황 — /api/worker-status 실측
        function teamFmtTime(iso) {
            if (!iso) return '-';
            const s = String(iso);
            const m = s.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
            if (!m) return s;
            return m[2] + '-' + m[3] + ' ' + m[4] + ':' + m[5];
        }

        function teamRecentAt(w) {
            const a = (w && w.recent && w.recent[0] && w.recent[0].at) ? w.recent[0].at : '';
            const b = (w && w.notices && w.notices[0] && w.notices[0].at) ? w.notices[0].at : '';
            if (!a) return b;
            if (!b) return a;
            return (Date.parse(a) >= Date.parse(b)) ? a : b;
        }
        function teamWithinHours(iso, hours) {
            if (!iso) return false;
            const t = Date.parse(iso);
            return !isNaN(t) && (Date.now() - t) < hours * 3600 * 1000;
        }

        async function loadTeamStatus() {
            try {
                const res = await fetch('/api/worker-status');
                const data = await res.json();
                const grid = document.getElementById('team-grid');
                const badge = document.getElementById('bots-overall-badge');
                const topbarBadge = document.getElementById('topbar-bots-badge');
                const strip = document.getElementById('team-alert-strip');
                const gwRow = document.getElementById('team-gateway-row');
                const workers = Array.isArray(data.workers) ? data.workers : [];
                const stale = workers.filter(w => w.fresh === false && !teamWithinHours(teamRecentAt(w), 6));
                const hasClaim = w => !!(w && w.ticket && String(w.ticket).trim());
                // 261213-162: 에이전트 탭(collab.js isWorkingState)과 같은 기준.
                // 조율 담당(뮤즈·뮤즈2)은 '조율 중', 검증 단계는 '검증 중'도 일하는 상태다.
                const isWorkingKr = s => /^(작업 중|검증 중|조율 중)$/.test(String(s || ''));
                const working = workers.filter(w => isWorkingKr(w.state_kr));
                const total = workers.length;
                const okCount = total - stale.length;
                const stamp = teamFmtTime(data.measured_at || data.ts);
                if (badge) {
                    badge.textContent = total ? (okCount + '/' + total + ' 정상 · 작업 ' + working.length) : '확인 중';
                    badge.title = '등록 ' + total + '명 · 작업 중 ' + working.length + '명 · 신호 끊김 ' + stale.length + '명 (실측 ' + stamp + ')';
                    badge.className = 'badge ' + (stale.length === 0 ? 'status-ok' : 'status-warn');
                }
                if (topbarBadge) {
                    topbarBadge.textContent = stale.length === 0 ? '시스템 정상' : ('확인 ' + stale.length + '명');
                    topbarBadge.title = '팀 ' + okCount + '/' + total + ' 정상 · 실측 ' + stamp + ' · 자세한 내용은 운영 탭';
                    topbarBadge.className = 'badge ' + (stale.length === 0 ? 'status-ok' : 'status-warn');
                }
                if (strip) {
                    if (stale.length > 0) {
                        strip.style.display = 'block';
                        strip.innerHTML = '⚠ ' + stale.map(w => escapeHtml(w.name || w.worker)).join(', ') + ' 상태 파일이 오래됐습니다. 마지막 확인 시각 이후 새 기록이 없어 신호 끊김으로 표시합니다.';
                    } else if (total > 0 && working.length === 0) {
                        strip.style.display = 'block';
                        strip.innerHTML = '지금 작업 중인 워커가 없습니다. 큐에 대기 티켓만 남았는지 협업판에서 확인하세요.';
                    } else {
                        strip.style.display = 'none';
                        strip.innerHTML = '';
                    }
                }
                const homeEmergency = document.getElementById('home-emergency-alert');
                if (homeEmergency) {
                    if (total > 0 && okCount === 0) {
                        homeEmergency.style.display = 'block';
                        const msg = document.getElementById('home-emergency-msg');
                        if (msg) msg.textContent = '워커 신호가 모두 끊겼습니다 · 운영 탭에서 확인 필요';
                    } else {
                        homeEmergency.style.display = 'none';
                    }
                }
                if (grid) {
                    if (workers.length === 0) {
                        grid.innerHTML = '<div class="muted">워커 상태 파일이 없습니다.</div>';
                    } else {
                        grid.innerHTML = workers.map(w => {
                            const isWorking = isWorkingKr(w.state_kr);
                            const isStale = w.fresh === false && !teamWithinHours(teamRecentAt(w), 6);
                            const cls = isStale ? 'is-warn' : (isWorking ? 'is-hot' : '');
                            const badgeCls = isStale ? 'status-danger' : (isWorking ? 'status-ok' : 'status-warn');
                            const what = hasClaim(w)
                                ? (escapeHtml(w.ticket) + ' 처리 중')
                                : (isWorkingKr(w.state_kr) ? escapeHtml(w.state_kr) : escapeHtml(w.text || '대기'));
                            const recent = (w.recent && w.recent[0]) ? w.recent[0] : null;
                            const recentLine = recent
                                ? ('최근: ' + escapeHtml((recent.id ? recent.id + ' ' : '') + (recent.title || '')))
                                : '최근 기록 없음';
                            const lane = w.lane_kr ? escapeHtml(w.lane_kr) : '맡은 갈래 없음';
                            const fileNote = (w.fresh === false && !isStale) ? ' · 상태 파일 미갱신' : '';
                            return `
                                <div class="team-card ${cls}">
                                    <div class="team-head">
                                        <span class="team-name">${escapeHtml(w.name || w.worker)}</span>
                                        <span class="badge ${badgeCls} team-badge-mobile" style="font-size:0.68rem; padding:2px 6px; white-space:nowrap;">${escapeHtml(w.state_kr || w.state || '-')}</span>
                                    </div>
                                    <div class="team-what">${what}</div>
                                    <div class="team-line" title="${escapeHtml(recentLine)}">${recentLine}</div>
                                    <div class="team-line team-hide-mobile">${lane} · 신호 ${teamFmtTime(w.measured_at)}${fileNote}</div>
                                </div>`;
                        }).join('');
                    }
                }
                if (gwRow) {
                    try {
                        const gres = await fetch('/api/bots/status');
                        const g = await gres.json();
                        const profiles = (g.bots || []).filter(b => (b.type || '').indexOf('게이트웨이') >= 0);
                        const procOk = (g.process_active_count || 0) > 0;
                        gwRow.innerHTML = '공유 게이트웨이 <b>' + (procOk ? '가동 중' : '중지') + '</b>' +
                            ' · 프로필 <b>' + profiles.length + '개</b>' +
                            ' · 모델 <b>gateway-managed</b>' +
                            ' · 확인 방법 <b>pgrep hermes_cli.main</b>' +
                            ' · 실측 <b>' + escapeHtml(teamFmtTime(g.measured_at)) + '</b>';
                    } catch (e) {
                        gwRow.innerHTML = '공유 게이트웨이 상태를 확인하지 못했습니다.';
                    }
                }
            } catch (e) {
                console.warn('loadTeamStatus 조회 실패:', e && e.message);
            }
            loadPipelines();
            loadPriceSourceStatus();
        }

        // 예전 이름을 부르는 곳이 남아 있어도 같은 화면을 그리게 둔다.
        async function loadBotsStatus() {
            return loadTeamStatus();
        }

        // 파이프라인 4종(뉴스·차트·유튜브·교재) 실데이터
        async function loadPipelines() {
            const grid = document.getElementById('pipeline-grid');
            const badge = document.getElementById('pipeline-overall-badge');
            if (!grid) return;
            const cardHtml = (title, value, lines, cls) => `
                <div class="team-card ${cls || ''}">
                    <div class="team-head"><span class="team-name">${escapeHtml(title)}</span></div>
                    <div class="team-what" style="font-weight:600;">${value}</div>
                    ${lines.map(l => `<div class="team-line">${l}</div>`).join('')}
                </div>`;
            try {
                const [newsRes, priceRes, knRes, cronRes, opsRes] = await Promise.all([
                    fetch('/api/news/feed').then(r => r.json()).catch(() => null),
                    fetch('/api/investment/price-sources').then(r => r.json()).catch(() => null),
                    fetch('/api/knowledge/pipeline-status').then(r => r.json()).catch(() => null),
                    fetch('/api/ops/cron').then(r => r.json()).catch(() => null),
                    fetch('/api/ops-status').then(r => r.json()).catch(() => null)
                ]);
                const cronJobs = (cronRes && cronRes.cron_jobs) || [];
                const newsJob = cronJobs.find(c => (c.name || '').indexOf('뉴스') >= 0);
                const out = [];
                let warn = 0;
                if (newsRes && newsRes.stats && newsRes.stats.collected !== undefined) {
                    out.push(cardHtml('뉴스 수집',
                        Number(newsRes.stats.collected).toLocaleString() + '건 보관',
                        ['마지막 실행 ' + escapeHtml(newsJob && newsJob.last_run ? newsJob.last_run : '-'),
                         escapeHtml(newsJob ? newsJob.cycle : '1시간 주기 수집'),
                         '중요 ' + escapeHtml(String(newsRes.stats.important || 0)) + '건'],
                        'is-hot'));
                }
                if (priceRes && priceRes.status === 'success') {
                    const srcs = priceRes.sources || [];
                    if (!priceRes.all_healthy) warn++;
                    out.push(cardHtml('차트·시세',
                        escapeHtml(priceRes.active_source || '확인 중'),
                        ['소스 ' + srcs.filter(s => s.healthy).length + '/' + srcs.length + ' 정상',
                         '우선순위대로 자동 폴백'],
                        priceRes.all_healthy ? 'is-hot' : 'is-warn'));
                }
                const kn = (knRes && knRes.summary) ? knRes.summary : null;
                if (kn && kn.youtube) {
                    const y = kn.youtube;
                    if ((y.failed || 0) > 0) warn++;
                    out.push(cardHtml('유튜브 학습',
                        '처리 ' + (y.total - (y.failed || 0)) + '/' + y.total,
                        ['실패 ' + (y.failed || 0) + '건',
                         '최근 24시간 작업 ' + (kn.jobs_24h || 0) + '건'],
                        (y.failed || 0) > 0 ? 'is-warn' : ''));
                }
                if (opsRes && opsRes.ocr_total) {
                    const done = Number(opsRes.ocr_done || 0);
                    const total = Number(opsRes.ocr_total || 0);
                    const pct = Number.isFinite(Number(opsRes.ocr_pct)) ? Number(opsRes.ocr_pct) : (total ? done / total * 100 : 0);
                    out.push(cardHtml('교재·독서',
                        'OCR ' + done.toLocaleString() + '/' + total.toLocaleString() + ' (' + pct.toFixed(1) + '%)',
                        ['남은 쪽 ' + (total - done).toLocaleString(),
                         '실측 ' + escapeHtml(teamFmtTime(opsRes.measured_at))],
                        ''));
                } else if (kn && kn.textbook) {
                    const t = kn.textbook;
                    out.push(cardHtml('교재·독서',
                        '완료 ' + (t.completed || 0) + '/' + (t.total || 0),
                        ['OCR·색인 파이프라인', '실측 집계 대기'],
                        ''));
                }
                grid.innerHTML = out.join('') || '<div class="muted">파이프라인 정보를 불러오지 못했습니다.</div>';
                if (badge) {
                    const ok = out.length - warn;
                    badge.textContent = out.length ? (ok + '/' + out.length + ' 정상') : '확인 필요';
                    badge.className = 'badge ' + (warn === 0 ? 'status-ok' : 'status-warn');
                }
            } catch (e) {
                console.error('loadPipelines error:', e);
                grid.innerHTML = '<div class="muted">파이프라인 정보를 불러오지 못했습니다.</div>';
            }
        }

        // 운영 로그: 고정 문구 대신 최근 실제 기록(유닛 실패·자동화 실패·워커 완료)
        async function renderOpsLogFromEvents(aEl) {
            if (!aEl) return;
            try {
                const [cronHist, tm, wk] = await Promise.all([
                    fetch('/api/cron/history').then(r => r.json()).catch(() => null),
                    fetch('/api/ops/timers').then(r => r.json()).catch(() => null),
                    fetch('/api/worker-status').then(r => r.json()).catch(() => null)
                ]);
                const lines = [];
                const failedUnits = (tm && tm.failed_units) || 0;
                const timerCount = ((tm && tm.timers) || []).length;
                lines.push(failedUnits > 0
                    ? { tier: '주의', text: '실패한 systemd 유닛 ' + failedUnits + '건', when: '지금' }
                    : { tier: '정상', text: '실패한 systemd 유닛 없음 (타이머 ' + timerCount + '개 감시)', when: '지금' });
                const logs = (cronHist && cronHist.logs) ? cronHist.logs : [];
                logs.filter(l => l.status === 'failed').slice(0, 2).forEach(f => {
                    lines.push({
                        tier: '주의',
                        text: '자동화 실패: ' + (f.cron_id || f.job_id || '이름 없음') + (f.error ? ' — ' + String(f.error).slice(0, 60) : ''),
                        when: f.started_at || ''
                    });
                });
                ((wk && wk.workers) || []).forEach(w => {
                    const r = (w.recent && w.recent[0]) ? w.recent[0] : null;
                    if (r) {
                        lines.push({
                            tier: '정상',
                            text: (w.name || w.worker) + ' 최근 완료: ' + (r.id ? r.id + ' ' : '') + (r.title || ''),
                            when: r.at || ''
                        });
                    }
                });
                const lineHtml = l => `
                    <div class="result-item" style="display:flex; justify-content:space-between; align-items:center; padding:10px 4px; border-bottom:1px solid rgba(255,255,255,0.05);">
                        <div style="flex:1; min-width:0; padding-right:10px;">
                            <div style="font-weight:600; color:var(--text-title); font-size:0.86rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(l.text)}</div>
                            <div style="font-size:0.72rem; color:var(--text-muted); margin-top:2px;">${escapeHtml(teamFmtTime(l.when))}</div>
                        </div>
                        <span class="status-pill ${l.tier === '주의' ? 'status-warn' : 'status-ok'}">${escapeHtml(l.tier)}</span>
                    </div>`;
                const isRecent = l => teamWithinHours(l.when, 24) || l.when === '지금';
                const recent = lines.filter(isRecent);
                const older = lines.filter(l => !isRecent(l));
                const recentHtml = recent.slice(0, 6).map(lineHtml).join('');
                const olderHtml = older.length
                    ? `<details style="margin-top:6px;"><summary style="cursor:pointer; font-size:0.78rem; color:var(--text-muted); padding:6px 4px;">지난 기록 (24시간 이전) ${older.length}건 · 해결됨으로 접어 둠</summary>${older.slice(0, 12).map(l => lineHtml({...l, tier: l.tier === '주의' ? '해결됨' : l.tier})).join('')}</details>`
                    : '';
                aEl.innerHTML = (recentHtml || '<div style="color:var(--text-muted); font-size:0.9rem; padding:12px 16px;">최근 24시간 기록이 없습니다.</div>') + olderHtml;
            } catch (e) {
                console.error('renderOpsLogFromEvents error:', e);
                aEl.innerHTML = '<div style="color:var(--text-muted); font-size:0.9rem; padding:12px 16px;">운영 기록을 불러오지 못했습니다.</div>';
            }
        }

                // 개별 봇 재시작
        async function restartBot(botId, btn) {
            if (!confirm(`${botId} 봇을 재시작하시겠습니까?`)) return;
            
            btn.disabled = true;
            btn.textContent = ' 재시작 중...';
            
            try {
                const res = await fetch('/api/bots/restart?bot_id=' + encodeURIComponent(botId));
                const data = await res.json();
                
                if (data.status === 'success' && data.restart_success) {
                    btn.textContent = ' 완료';
                    btn.style.background = 'rgba(16, 185, 129, 0.15)';
                    btn.style.borderColor = 'rgba(16, 185, 129, 0.3)';
                    btn.style.color = '#4ade80';
                    
                    // 상태 새로고침
                    setTimeout(() => {
                        loadBotsStatus();
                        btn.disabled = false;
                    }, 2000);
                } else {
                    btn.textContent = ' 실패';
                    btn.style.background = 'rgba(244, 63, 94, 0.15)';
                    btn.style.borderColor = 'rgba(244, 63, 94, 0.3)';
                    btn.style.color = '#f87171';
                    btn.disabled = false;
                    alert('재시작 실패: ' + (data.message || '알 수 없는 오류'));
                }
            } catch (e) {
                btn.textContent = ' 오류';
                btn.style.background = 'rgba(244, 63, 94, 0.15)';
                btn.style.borderColor = 'rgba(244, 63, 94, 0.3)';
                btn.style.color = '#f87171';
                btn.disabled = false;
                alert('재시작 요청 오류: ' + e.message);
            }
        }