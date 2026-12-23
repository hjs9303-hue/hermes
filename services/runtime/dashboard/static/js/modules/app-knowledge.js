/* ===== app-knowledge.js — 복리/검증 뷰·통합검색·지식그래프
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        // ===== 투자 복리 시각화 관련 함수 =====
        async function loadCompoundVisualization() {
            const container = document.getElementById('invest-subview-compound');
            if (!container) return;
            
            container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; text-align: center; padding: 20px;"> 복리 시각화 데이터를 불러오는 중...</div>';
            
            try {
                // 4개 API 병렬 호출
                const [timelineRes, contribRes, compoundRes] = await Promise.all([
                    fetch('/api/investment/portfolio-timeline?period=1m'),
                    fetch('/api/investment/strategy-contribution?period=1m'),
                    fetch('/api/investment/compound-loop')
                ]);
                
                const timelineData = await timelineRes.json();
                const contribData = await contribRes.json();
                const compoundData = await compoundRes.json();
                
                renderCompoundView(timelineData, contribData, compoundData);
            } catch (err) {
                            container.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">복리 시각화 로딩 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
                        }
                    }

                    // 검증 루프 데이터 로드
                    async function loadValidationLoop() {
                        const container = document.getElementById('invest-subview-compound');
                        if (!container) return;

                        const validationView = document.getElementById('compound-view-validation');
                        if (!validationView) return;

                        validationView.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; text-align: center; padding: 20px;"> 검증 루프 데이터를 불러오는 중...</div>';

                        try {
                            const res = await fetch('/api/investment/validation-loop?period=1m');
                            const data = await res.json();

                            if (data.status === 'success') {
                                renderValidationView(data);
                            } else {
                                validationView.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">검증 루프 로딩 실패: ${escapeHtml(data.message || '알 수 없는 오류')}</div>`;
                            }
                        } catch (err) {
                            validationView.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">검증 루프 로딩 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
                        }
                    }

                    function renderValidationView(data) {
                        const validationView = document.getElementById('compound-view-validation');
                        if (!validationView) return;

                        const summary = data.summary || {};
                        const opportunities = data.opportunities || [];
                        const recentTrades = data.recent_trades || [];
                        const validatedTrades = data.validated_trades || [];
                        const pendingTrades = data.pending_trades || [];
                        const lessons = data.lessons || [];

                        // 요약 지표 업데이트
                        const elOpp = document.getElementById('validation-total-opportunities');
                        const elTrades = document.getElementById('validation-total-trades');
                        const elExecRate = document.getElementById('validation-execution-rate');
                        const elCompRate = document.getElementById('validation-completion-rate');
                        const elValRate = document.getElementById('validation-validation-rate');
                        const elPending = document.getElementById('validation-pending-count');

                        if (elOpp) elOpp.textContent = summary.total_opportunities || 0;
                        if (elTrades) elTrades.textContent = summary.total_trades || 0;
                        if (elExecRate) elExecRate.textContent = summary.execution_rate || 0;
                        if (elCompRate) elCompRate.textContent = summary.completion_rate || 0;
                        if (elValRate) elValRate.textContent = summary.validation_rate || 0;
                        if (elPending) elPending.textContent = summary.pending_validation || 0;

                        // 단계별 설명 업데이트
                        const step1 = document.getElementById('v-step1-desc');
                        const step2 = document.getElementById('v-step2-desc');
                        const step3 = document.getElementById('v-step3-desc');
                        const step4 = document.getElementById('v-step4-desc');
                        const step5 = document.getElementById('v-step5-desc');

                        if (step1) step1.textContent = `${summary.total_opportunities || 0}건 감지`;
                        if (step2) step2.textContent = `${summary.total_trades || 0}건 판단`;
                        if (step3) step3.textContent = `${summary.executed_trades || 0}건 체결`;
                        if (step4) step4.textContent = `${summary.validated_trades || 0}건 완료`;
                        if (step5) step5.textContent = `${lessons.length}건 학습`;

                        // 최근 기회 목록
                        const oppList = document.getElementById('validation-opportunity-list');
                        if (oppList) {
                            oppList.innerHTML = opportunities.slice(0, 10).map(o => `
                                <div style="padding: 8px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; gap: 8px;">
                                    <div style="flex: 1; min-width: 0;">
                                        <div style="font-weight: 600; color: #fff; font-size: 0.85rem;">${escapeHtml(o.ticker || '-')}</div>
                                        <div style="font-size: 0.7rem; color: var(--text-sub);">${escapeHtml(o.trigger_reason || o.trigger_type || '-')}</div>
                                    </div>
                                    <div style="font-size: 0.7rem; color: #94a3b8; white-space: nowrap;">${o.detected_at ? new Date(o.detected_at).toLocaleString('ko-KR') : '-'}</div>
                                </div>
                            `).join('') || '<div style="color: var(--text-sub); font-size: 0.8rem; text-align: center; padding: 12px;">데이터 없음</div>';
                        }

                        // 최근 주문 목록
                        const tradeList = document.getElementById('validation-trade-list');
                        if (tradeList) {
                            tradeList.innerHTML = recentTrades.slice(0, 10).map(t => `
                                <div style="padding: 8px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; gap: 8px;">
                                    <div style="flex: 1; min-width: 0;">
                                        <div style="font-weight: 600; color: ${t.side === 'BUY' ? '#34d399' : '#f87171'}; font-size: 0.85rem;">
                                            ${escapeHtml(t.symbol || '-')} ${escapeHtml(t.side || '-')}
                                        </div>
                                        <div style="font-size: 0.7rem; color: var(--text-sub);">
                                            @ ${Number(t.price || 0).toLocaleString()} × ${t.quantity || 0}주
                                        </div>
                                    </div>
                                    <div style="font-size: 0.7rem; color: ${t.validated ? '#34d399' : '#fbbf24'}; white-space: nowrap;">
                                        ${t.validated ? ' 검증됨' : ' 대기중'}
                                    </div>
                                </div>
                            `).join('') || '<div style="color: var(--text-sub); font-size: 0.8rem; text-align: center; padding: 12px;">데이터 없음</div>';
                        }

                        // 검증 완료/학습 목록
                        const lessonList = document.getElementById('validation-lesson-list');
                        if (lessonList) {
                            lessonList.innerHTML = lessons.slice(0, 10).map(l => `
                                <div style="padding: 8px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; gap: 8px;">
                                    <div style="flex: 1; min-width: 0;">
                                        <div style="font-weight: 600; color: ${l.is_correct ? '#34d399' : '#f87171'}; font-size: 0.85rem;">
                                            ${escapeHtml(l.ticker || '-')} ${l.signal_direction === 1 ? '매수' : '매도'}
                                        </div>
                                        <div style="font-size: 0.7rem; color: var(--text-sub);">
                                            진입가 ${Number(l.entry_price || 0).toFixed(2)} → 1일후 ${Number(l.price_1d || 0).toFixed(2)} (${Number(l.pnl_1d_pct || 0) >= 0 ? '+' : ''}${Number(l.pnl_1d_pct || 0).toFixed(2)}%)
                                        </div>
                                    </div>
                                    <div style="font-size: 0.7rem; color: ${l.is_correct ? '#34d399' : '#f87171'}; white-space: nowrap;">
                                        ${l.is_correct ? ' 적중' : ' 빗나감'}
                                    </div>
                                </div>
                            `).join('') || '<div style="color: var(--text-sub); font-size: 0.8rem; text-align: center; padding: 12px;">데이터 없음</div>';
                        }
                    }

                    function renderCompoundView(timelineData, contribData, compoundData) {
            const container = document.getElementById('invest-subview-compound');
            if (!container) return;
            
            const summary = timelineData.summary || {};
            const timeline = timelineData.timeline || [];
            const contributions = contribData.contributions || {};
            const completionRates = compoundData.completion_rates || {};
            const recentDecisions = compoundData.recent_decisions || {};
            const validationResults = compoundData.validation_results || [];
            
            // 총 자산 및 PnL
            const totalValue = (summary.total_value || 0).toLocaleString();
            const cash = (summary.cash || 0).toLocaleString();
            const pnlPct = (summary.pnl_pct || 0).toFixed(2);
            const pnlColor = pnlPct >= 0 ? '#34d399' : '#f87171';
            
            // 완료율
            const execRate = completionRates.execution_rate || 0;
            const compRate = completionRates.completion_rate || 0;
            const valRate = completionRates.validation_rate || 0;
            
            // 전략별 기여도 상위 5개
            const contribEntries = Object.entries(contributions).sort((a, b) => 
                (b[1].total_contribution || 0) - (a[1].total_contribution || 0)
            ).slice(0, 5);
            
            // 타임라인 차트용 데이터 (최근 30일)
            const recentTimeline = timeline.slice(-30);
            const timelineLabels = recentTimeline.map(t => t.date).join(',');
            const timelineValues = recentTimeline.map(t => t.total_value).join(',');
            
            container.innerHTML = `
                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px;">
                    <!-- 요약 카드 -->
                    <div class="card" style="border: 1px solid rgba(59, 130, 246, 0.2); background: rgba(15, 23, 42, 0.4);">
                        <div class="card-header">
                            <span class="card-title">포트폴리오 요약</span>
                            <span class="badge" style="background: rgba(59, 130, 246, 0.2); color: #93c5fd;">실시간</span>
                        </div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; text-align: center;">
                            <div style="background: rgba(0,0,0,0.3); padding: 12px; border-radius: 8px;">
                                <div style="font-size: 1.5rem; font-weight: 700; color: #fff;">₩${totalValue}</div>
                                <div style="font-size: 0.75rem; color: #94a3b8;">총 평가금액</div>
                            </div>
                            <div style="background: rgba(0,0,0,0.3); padding: 12px; border-radius: 8px;">
                                <div style="font-size: 1.5rem; font-weight: 700; color: #fff;">₩${cash}</div>
                                <div style="font-size: 0.75rem; color: #94a3b8;">현금 잔고</div>
                            </div>
                            <div style="background: rgba(0,0,0,0.3); padding: 12px; border-radius: 8px; grid-column: span 2;">
                                <div style="font-size: 2rem; font-weight: 700; color: ${pnlColor};">
                                    ${pnlPct >= 0 ? '+' : ''}${pnlPct}%
                                </div>
                                <div style="font-size: 0.75rem; color: #94a3b8;">총 수익률 (원금 대비)</div>
                            </div>
                        </div>
                    </div>
                    
                    <!-- 복리 루프 완료율 -->
                    <div class="card" style="border: 1px solid rgba(16, 185, 129, 0.2); background: rgba(15, 23, 42, 0.4);">
                        <div class="card-header">
                            <span class="card-title">지식 복리 루프 (30일)</span>
                        </div>
                        <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; text-align: center;">
                            <div style="background: rgba(16, 185, 129, 0.15); padding: 12px; border-radius: 8px; border: 1px solid rgba(16, 185, 129, 0.3);">
                                <div style="font-size: 1.8rem; font-weight: 700; color: #34d399;">${execRate}%</div>
                                <div style="font-size: 0.7rem; color: #94a3b8;">판단→실행</div>
                            </div>
                            <div style="background: rgba(59, 130, 246, 0.15); padding: 12px; border-radius: 8px; border: 1px solid rgba(59, 130, 246, 0.3);">
                                <div style="font-size: 1.8rem; font-weight: 700; color: #60a5fa;">${compRate}%</div>
                                <div style="font-size: 0.7rem; color: #94a3b8;">실행→결과</div>
                            </div>
                            <div style="background: rgba(139, 92, 246, 0.15); padding: 12px; border-radius: 8px; border: 1px solid rgba(139, 92, 246, 0.3);">
                                <div style="font-size: 1.8rem; font-weight: 700; color: #a78bfa;">${valRate}%</div>
                                <div style="font-size: 0.7rem; color: #94a3b8;">결과→지식</div>
                            </div>
                        </div>
                        <div style="margin-top: 8px; font-size: 0.75rem; color: #94a3b8;">
                            총 판단: ${recentDecisions.total_decisions || 0} | 실행: ${recentDecisions.executed || 0} | 완료: ${recentDecisions.completed || 0} | 검증: ${recentDecisions.validated || 0}
                        </div>
                    </div>
                </div>
                
                <!-- 전략별 기여도 -->
                <div class="card" style="margin-top: 16px; border: 1px solid rgba(245, 158, 11, 0.2); background: rgba(15, 23, 42, 0.4);">
                    <div class="card-header">
                        <span class="card-title">전략별 기여도 (1개월)</span>
                        <span class="badge" style="background: rgba(245, 158, 11, 0.2); color: #fbbf24;">${Object.keys(contributions).length}개 전략</span>
                    </div>
                    <div style="display: flex; flex-direction: column; gap: 8px;">
                        ${contribEntries.length > 0 ? contribEntries.map(([strategy, data]) => {
                            const contrib = data.total_contribution || 0;
                            const contribColor = contrib >= 0 ? '#34d399' : '#f87171';
                            const contribSign = contrib >= 0 ? '+' : '';
                            return `
                                <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 12px; display: flex; justify-content: space-between; align-items: center;">
                                    <div style="display: flex; flex-direction: column; gap: 2px;">
                                        <div style="font-weight: 600; color: #fff;">${escapeHtml(strategy)}</div>
                                        <div style="font-size: 0.7rem; color: #94a3b8;">
                                            ${data.trade_count || 0}건 | 승률 ${data.win_rate || 0}% | 평균 ${(data.avg_return || 0).toFixed(2)}%
                                        </div>
                                    </div>
                                    <div style="text-align: right;">
                                        <div style="font-size: 1.1rem; font-weight: 700; color: ${contribColor};">
                                            ${contribSign}${contrib.toFixed(2)}%
                                        </div>
                                        <div style="font-size: 0.7rem; color: #94a3b8;">기여도</div>
                                    </div>
                                </div>
                            `;
                        }).join('') : '<div style="color: var(--text-muted); text-align: center; padding: 20px;">기여도 데이터가 없습니다.</div>'}
                    </div>
                </div>
                
                <!-- 검증 결과 -->
                <div class="card" style="margin-top: 16px; border: 1px solid rgba(56, 189, 248, 0.2); background: rgba(15, 23, 42, 0.4);">
                    <div class="card-header">
                        <span class="card-title">최근 검증 완료 (24시간)</span>
                        <span class="badge" style="background: rgba(56, 189, 248, 0.2); color: #38bdf8;">${validationResults.length}건</span>
                    </div>
                    <div style="display: flex; flex-direction: column; gap: 8px; max-height: 300px; overflow-y: auto;">
                        ${validationResults.length > 0 ? validationResults.map(v => `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 12px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                    <div style="font-weight: 600; color: #fff;">${escapeHtml(v.ticker || '-')}</div>
                                    <span class="badge status-ok" style="font-size: 0.7rem;">${escapeHtml(v.outcome || '검증됨')}</span>
                                </div>
                                <div style="font-size: 0.8rem; color: var(--text-sub);">
                                    진입: ${escapeHtml(v.entry_price || '-')} → 청산: ${escapeHtml(v.exit_price || '-')} | 
                                    PnL: ${(v.pnl_pct || 0).toFixed(2)}% | 
                                    사유: ${escapeHtml(v.reason || '-')}
                                </div>
                            </div>
                        `).join('') : '<div style="color: var(--text-muted); text-align: center; padding: 20px;">최근 검증 완료 내역이 없습니다.</div>'}
                    </div>
                </div>
            `;
        }
        
        // 검증 루프 데이터 로드 및 렌더링
        async function loadValidationLoop() {
            const container = document.getElementById('invest-subview-compound');
            if (!container) return;
            
            const validationView = document.getElementById('compound-view-validation');
            if (!validationView) return;
            
            validationView.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; text-align: center; padding: 20px;"> 검증 루프 데이터를 불러오는 중...</div>';
            
            try {
                const res = await fetch('/api/investment/validation-loop?period=1m');
                const data = await res.json();
                
                if (data.status === 'success') {
                    renderValidationView(data);
                } else {
                    validationView.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">검증 루프 로딩 오류: ${escapeHtml(data.message || '알 수 없는 오류')}</div>`;
                }
            } catch (err) {
                validationView.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">검증 루프 로딩 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }
        
        function renderValidationView(data) {
            const summary = data.summary || {};
            const opportunities = data.opportunities || [];
            const trades = data.recent_trades || [];
            const lessons = data.lessons || [];
            
            // 요약 지표 업데이트
            const updateMetric = (id, value, fallback = '-') => {
                const el = document.getElementById(id);
                if (el) el.textContent = value !== undefined && value !== null ? value : fallback;
            };
            
            updateMetric('validation-total-opportunities', summary.total_opportunities);
            updateMetric('validation-total-trades', summary.total_trades);
            updateMetric('validation-execution-rate', summary.execution_rate !== undefined ? summary.execution_rate + '%' : '0%');
            updateMetric('validation-completion-rate', summary.completion_rate !== undefined ? summary.completion_rate + '%' : '0%');
            updateMetric('validation-validation-rate', summary.validation_rate !== undefined ? summary.validation_rate + '%' : '0%');
            updateMetric('validation-pending-count', summary.pending_validation);
            
            // 단계별 설명 업데이트
            const updateStepDesc = (id, text) => {
                const el = document.getElementById(id);
                if (el) el.textContent = text;
            };
            
            updateStepDesc('v-step1-desc', `${opportunities.length}개 기회 감지`);
            updateStepDesc('v-step2-desc', '분석·타점·근거 기록');
            updateStepDesc('v-step3-desc', `${trades.length}건 주문 체결`);
            updateStepDesc('v-step4-desc', `${trades.filter(t => t.status === 'CLOSED').length}건 완료`);
            updateStepDesc('v-step5-desc', `${lessons.length}건 검증 완료`);
            
            // 기회 목록 렌더링
            const oppContainer = document.getElementById('validation-opportunity-list');
            if (oppContainer) {
                if (opportunities.length > 0) {
                    oppContainer.innerHTML = opportunities.slice(0, 10).map(opp => `
                        <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                <div style="font-weight: 600; color: #fff;">${escapeHtml(opp.ticker || '-')}</div>
                                <span class="badge" style="font-size: 0.65rem; background: rgba(56,189,248,0.2); color: #38bdf8;">${escapeHtml(opp.trigger_type || '신호')}</span>
                            </div>
                            <div style="font-size: 0.7rem; color: var(--text-sub); margin-bottom: 2px;">
                                ${escapeHtml(opp.trigger_reason || opp.trigger_detail || '세부사항 없음').slice(0, 80)}
                            </div>
                            <div style="display: flex; gap: 12px; font-size: 0.65rem; color: var(--text-sub);">
                                <span>가격: ${escapeHtml(opp.price_at_detection || '-')}</span>
                                <span>중요도: ${escapeHtml(opp.importance || '-')}</span>
                                <span>${new Date(opp.detected_at).toLocaleString('ko-KR', {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'})}</span>
                            </div>
                        </div>
                    `).join('');
                } else {
                    oppContainer.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">감지된 기회가 없습니다.</div>';
                }
            }
            
            // 체결/검증 목록 렌더링
            const tradeContainer = document.getElementById('validation-trade-list');
            if (tradeContainer) {
                if (trades.length > 0) {
                    tradeContainer.innerHTML = trades.slice(0, 10).map(trade => {
                        const isClosed = trade.status === 'CLOSED';
                        const pnl = trade.pnl;
                        const pnlPct = trade.pnl_pct;
                        const pnlColor = pnl !== null && pnl !== undefined && pnl >= 0 ? '#34d399' : (pnl !== null && pnl !== undefined ? '#f87171' : 'var(--text-sub)');
                        return `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                    <div style="font-weight: 600; color: #fff;">${escapeHtml(trade.symbol || '-')} ${escapeHtml(trade.side || '')}</div>
                                    <span class="badge" style="font-size: 0.65rem; background: ${isClosed ? 'rgba(34,197,94,0.2)' : 'rgba(251,191,36,0.2)'}; color: ${isClosed ? '#22c55e' : '#fbbf24'};">${escapeHtml(trade.status || '-')}</span>
                                </div>
                                <div style="font-size: 0.7rem; color: var(--text-sub); margin-bottom: 2px;">
                                    진입: ${escapeHtml(trade.price || '-')} × ${escapeHtml(trade.quantity || '-')}주
                                </div>
                                <div style="display: flex; gap: 12px; font-size: 0.65rem; color: var(--text-sub);">
                                    <span style="color: ${pnlColor};">PnL: ${pnl !== null && pnl !== undefined ? (pnl >= 0 ? '+' : '') + pnl.toLocaleString() : '-'} (${pnlPct !== null && pnlPct !== undefined ? (pnlPct >= 0 ? '+' : '') + pnlPct.toFixed(2) + '%' : '-'})</span>
                                    <span>${new Date(trade.created_at).toLocaleString('ko-KR', {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'})}</span>
                                </div>
                            </div>
                        `;
                    }).join('');
                } else {
                    tradeContainer.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">체결 내역이 없습니다.</div>';
                }
            }
            
            // 학습 내용 렌더링
            const lessonContainer = document.getElementById('validation-lesson-list');
            if (lessonContainer) {
                if (lessons.length > 0) {
                    lessonContainer.innerHTML = lessons.slice(0, 10).map(lesson => {
                        const isCorrect = lesson.is_correct;
                        const pnlPct = lesson.pnl_1d_pct;
                        const pnlColor = pnlPct !== null && pnlPct !== undefined && pnlPct >= 0 ? '#34d399' : (pnlPct !== null && pnlPct !== undefined ? '#f87171' : 'var(--text-sub)');
                        return `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                    <div style="font-weight: 600; color: #fff;">${escapeHtml(lesson.ticker || '-')} ${lesson.signal_direction === 1 ? '매수' : '매도'}</div>
                                    <span class="badge" style="font-size: 0.65rem; background: ${isCorrect ? 'rgba(34,197,94,0.2)' : 'rgba(248,113,113,0.2)'}; color: ${isCorrect ? '#22c55e' : '#f87171'};">${isCorrect ? '정답' : '오답'}</span>
                                </div>
                                <div style="font-size: 0.7rem; color: var(--text-sub); margin-bottom: 2px;">
                                    진입가: ${escapeHtml(lesson.entry_price || '-')} → 1일 후: ${escapeHtml(lesson.price_1d || '-')}
                                </div>
                                <div style="display: flex; gap: 12px; font-size: 0.65rem; color: var(--text-sub);">
                                    <span style="color: ${pnlColor};">1일 PnL: ${pnlPct !== null && pnlPct !== undefined ? (pnlPct >= 0 ? '+' : '') + pnlPct.toFixed(2) + '%' : '-'}</span>
                                    <span>신뢰도: ${lesson.signal_score !== null && lesson.signal_score !== undefined ? (lesson.signal_score * 100).toFixed(0) + '%' : '-'}</span>
                                    <span>${new Date(lesson.created_at).toLocaleString('ko-KR', {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'})}</span>
                                </div>
                            </div>
                        `;
                    }).join('');
                } else {
                    lessonContainer.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">검증 완료 내역이 없습니다.</div>';
                }
            }
        }
        
        // 복리 탭 전환 시 데이터 로드
        function onCompoundTabSwitch() {
            loadCompoundVisualization();
        }
        
        // 복리 내부 탭 전환 (타임라인/기여도/시뮬레이터/복리/검증)
        function switchCompoundTab(tab, el) {
            document.querySelectorAll('#invest-subview-compound button.pill-btn[id^="compound-tab-"]').forEach(b => {
                b.classList.remove('active');
            });
            if (el) el.classList.add('active');

            document.getElementById('compound-view-timeline').style.display = tab === 'timeline' ? 'block' : 'none';
            document.getElementById('compound-view-contribution').style.display = tab === 'contribution' ? 'block' : 'none';
            document.getElementById('compound-view-simulator').style.display = tab === 'simulator' ? 'block' : 'none';
            document.getElementById('compound-view-compound').style.display = tab === 'compound' ? 'block' : 'none';
            document.getElementById('compound-view-validation').style.display = tab === 'validation' ? 'block' : 'none';

            if (tab === 'validation') {
                loadValidationLoop();
            } else {
                loadCompoundVisualization();
            }
        }

        // ===== 지식 베이스 검색·연결 탐색기 관련 함수 =====
        async function runUnifiedSearch() {
            const input = document.getElementById('knowledge-search-input');
            const q = input ? input.value.trim() : '';
            if (!q) {
                alert('검색어를 입력해주세요.');
                return;
            }
            const sources = [];
            if (document.getElementById('kb-source-concepts')?.checked) sources.push('concepts');
            if (document.getElementById('kb-source-telegram')?.checked) sources.push('telegram');
            if (document.getElementById('kb-source-youtube')?.checked) sources.push('youtube');
            if (document.getElementById('kb-source-textbooks')?.checked) sources.push('textbooks');
            if (sources.length === 0) {
                alert('최소 하나의 소스를 선택해주세요.');
                return;
            }
            const limit = parseInt(document.getElementById('knowledge-limit')?.value || '20', 10);
            
            const container = document.getElementById('knowledge-search-results');
            if (container) container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; text-align: center; padding: 20px;"> 검색 중...</div>';
            
            try {
                const params = new URLSearchParams();
                params.set('q', q);
                sources.forEach(s => params.append('sources', s));
                params.set('limit', String(limit));
                
                const res = await fetch('/api/knowledge/search/unified?' + params.toString());
                const data = await res.json();
                
                if (data.results && data.results.length > 0) {
                    container.innerHTML = data.results.map(r => `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px;">
                            <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;">
                                <div style="flex: 1;">
                                    <div style="font-weight: 600; color: #fff; margin-bottom: 4px;">${escapeHtml(r.name || r.title || '제목 없음')}</div>
                                    <div style="font-size: 0.8rem; color: var(--text-sub); margin-bottom: 4px;">
                                        <span class="badge" style="background: ${r.source_type === 'news' ? 'rgba(34,197,94,0.2)' : r.source_type === 'telegram' ? 'rgba(234,179,8,0.2)' : r.source_type === 'youtube' ? 'rgba(248,113,113,0.2)' : 'rgba(167,139,250,0.2)'}; color: ${r.source_type === 'news' ? '#4ade80' : r.source_type === 'telegram' ? '#fbbf24' : r.source_type === 'youtube' ? '#f87171' : '#a78bfa'};">
                                            ${r.source_type || r.type || 'concept'}
                                        </span>
                                        ${r.domain ? `<span class="badge" style="background: rgba(56,189,248,0.2); color: #38bdf8; margin-left: 6px;">${escapeHtml(r.domain)}</span>` : ''}
                                    </div>
                                    <div style="font-size: 0.85rem; color: var(--text-body); line-height: 1.5; max-height: 60px; overflow: hidden; text-overflow: ellipsis;">${escapeHtml(r.snippet || r.definition || r.content || '')}</div>
                                </div>
                                <div style="font-size: 0.7rem; color: #94a3b8; white-space: nowrap;">${r.created_at ? new Date(r.created_at).toLocaleString('ko-KR') : ''}</div>
                            </div>
                        </div>
                    `).join('');
                } else {
                    container.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; text-align: center; padding: 20px;">검색 결과가 없습니다.</div>';
                }
            } catch (err) {
                container.innerHTML = `<div style="color: var(--red); font-size: 0.9rem; text-align: center; padding: 20px;">검색 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        function switchKbTab(tab) {
            const searchView = document.getElementById('kb-view-search');
            const graphView = document.getElementById('kb-view-graph');
            const btnSearch = document.getElementById('kb-tab-search');
            const btnGraph = document.getElementById('kb-tab-graph');
            
            if (tab === 'search') {
                if (searchView) searchView.style.display = 'block';
                if (graphView) graphView.style.display = 'none';
                if (btnSearch) btnSearch.classList.add('active');
                if (btnGraph) btnGraph.classList.remove('active');
            } else {
                if (searchView) searchView.style.display = 'none';
                if (graphView) graphView.style.display = 'block';
                if (btnSearch) btnSearch.classList.remove('active');
                if (btnGraph) btnGraph.classList.add('active');
            }
        }

        async function loadKnowledgeGraph() {
            const center = document.getElementById('graph-center-input')?.value?.trim() || '볼린저';
            const depth = parseInt(document.getElementById('graph-depth')?.value || '2', 10);
            const limit = parseInt(document.getElementById('graph-limit')?.value || '50', 10);
            
            const canvas = document.getElementById('knowledge-graph-canvas');
            if (!canvas) return;
            
            // 로딩 표시
            const ctx = canvas.getContext('2d');
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            ctx.fillStyle = '#fff';
            ctx.font = '14px sans-serif';
            ctx.fillText(' 그래프 로드 중...', canvas.width/2 - 60, canvas.height/2);
            
            try {
                const params = new URLSearchParams();
                params.set('center', center);
                params.set('depth', String(depth));
                params.set('limit', String(limit));
                
                const res = await fetch('/api/knowledge/graph?' + params.toString());
                const data = await res.json();
                
                renderKnowledgeGraph(data, canvas);
            } catch (err) {
                ctx.fillStyle = '#f87171';
                ctx.fillText('그래프 로드 오류: ' + friendlyErrMsg(err), canvas.width/2 - 100, canvas.height/2);
            }
        }

        function renderKnowledgeGraph(data, canvas) {
            const ctx = canvas.getContext('2d');
            const width = canvas.width = canvas.offsetWidth;
            const height = canvas.height = canvas.offsetHeight;
            
            ctx.clearRect(0, 0, width, height);
            
            if (!data.nodes || !data.edges) {
                ctx.fillStyle = '#94a3b8';
                ctx.font = '14px sans-serif';
                ctx.fillText('데이터 없음', width/2 - 30, height/2);
                return;
            }
            
            const nodes = data.nodes;
            const edges = data.edges;
            
            // 노드 위치 계산 (간단한 원형 레이아웃)
            const positions = {};
            const centerX = width / 2;
            const centerY = height / 2;
            const radius = Math.min(width, height) * 0.35;
            
            nodes.forEach((node, i) => {
                if (node.id === 'center' || node.group === 'center') {
                    positions[node.id] = { x: centerX, y: centerY };
                } else {
                    const angle = (i / Math.max(1, nodes.length - 1)) * 2 * Math.PI;
                    positions[node.id] = {
                        x: centerX + radius * Math.cos(angle),
                        y: centerY + radius * Math.sin(angle)
                    };
                }
            });
            
            // 간선 그리기
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.3)';
            ctx.lineWidth = 1;
            edges.forEach(edge => {
                const from = positions[edge.from] || positions[edge.source];
                const to = positions[edge.to] || positions[edge.target];
                if (from && to) {
                    ctx.beginPath();
                    ctx.moveTo(from.x, from.y);
                    ctx.lineTo(to.x, to.y);
                    ctx.stroke();
                }
            });
            
            // 노드 그리기
            nodes.forEach(node => {
                const pos = positions[node.id];
                if (!pos) return;
                
                const isCenter = node.id === 'center' || node.group === 'center';
                const radius = isCenter ? 18 : 12;
                
                let color = '#94a3b8';
                if (node.group === 'investment') color = '#22c55e';
                else if (node.group === 'technical') color = '#38bdf8';
                else if (node.group === 'concept') color = '#a78bfa';
                else if (node.group === 'channel') color = '#fbbf24';
                else if (node.group === 'youtube') color = '#f87171';
                else if (node.group === 'textbook') color = '#fbbf24';
                else if (node.group === 'cluster') color = '#a78bfa';
                if (isCenter) color = '#38bdf8';
                
                // 노드 원
                ctx.beginPath();
                ctx.arc(pos.x, pos.y, radius, 0, 2 * Math.PI);
                ctx.fillStyle = color;
                ctx.fill();
                ctx.strokeStyle = '#fff';
                ctx.lineWidth = 2;
                ctx.stroke();
                
                // 라벨
                ctx.fillStyle = '#fff';
                ctx.font = '11px sans-serif';
                ctx.textAlign = 'center';
                const label = node.label || node.id;
                ctx.fillText(label.length > 12 ? label.slice(0, 12) + '…' : label, pos.x, pos.y + radius + 14);
            });
        }

        function onKnowledgeTabSwitch() {
            // 탭 전환 시 필요한 처리
        }
    