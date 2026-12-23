/* ===== app-invest-vr.js — 시장온도계·무한매수/VR 주문·거래일지·VR 비주얼·백테스트
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        async function loadMarketThermometer() {
            try {
                const res = await fetch('/api/investment/thermometer');
                const data = await res.json();
                if (data.status !== 'success') return;
                window.lastMarketThermometerData = data;

                const badge = document.getElementById('thermo-badge');
                const bar = document.getElementById('thermo-bar');
                const metrics = document.getElementById('thermo-metrics');
                const guide = document.getElementById('thermo-guide');
                const externalReference = document.getElementById('thermo-external-reference');
                const rsiReference = document.getElementById('thermo-rsi-reference');

                if (badge) {
                    badge.textContent = `${data.temperature}°C · ${data.zone_label}`;
                    badge.style.background = data.zone_color;
                }
                if (bar) {
                    bar.style.width = `${Math.min(100, Math.max(5, data.temperature))}%`;
                    bar.style.background = data.zone_color;
                }
                if (metrics) {
                    metrics.textContent = `공포탐욕: ${data.metrics.fear_greed} (${data.metrics.fear_greed_label}) · VIX: ${data.metrics.vix}`;
                }
                if (guide) {
                    guide.innerHTML = `<strong>시장 진단:</strong> ${escapeHtml(data.guide)}`;
                }
                if (externalReference) {
                    const reference = data.external_reference;
                    if (reference && reference.available) {
                        const freshness = reference.stale
                            ? `기준일 ${escapeHtml(reference.as_of)} · ${Number(reference.age_days)}일 전 자료`
                            : `기준일 ${escapeHtml(reference.as_of)}`;
                        const freshnessColor = reference.stale ? '#fbbf24' : '#94a3b8';
                        externalReference.style.display = 'block';
                        externalReference.innerHTML = `
                            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                                <strong style="color:#93c5fd;">참고 · 외부 3축 시장 온도</strong>
                                <span style="color:${freshnessColor};">${freshness}</span>
                            </div>
                            <div style="margin-top:4px;">온도 ${Number(reference.temperature).toFixed(1)} · ${escapeHtml(reference.regime)} · VIX ${Number(reference.vix).toFixed(2)} · 공포탐욕 ${Number(reference.fear_greed).toFixed(1)} · 선행 PER ${Number(reference.forward_pe).toFixed(2)}</div>
                            <div style="margin-top:3px; color:var(--text-muted);">헤르메스의 주문 계산과 시장 진단에는 반영하지 않는 참고 지표입니다.</div>`;
                    } else {
                        externalReference.style.display = 'none';
                        externalReference.textContent = '';
                    }
                }
                if (rsiReference) {
                    const rsi = data.rsi;
                    if (rsi && rsi.available && Array.isArray(rsi.items) && rsi.items.length) {
                        const snapshot = data.snapshot || {};
                        const freshness = rsi.stale
                            ? `기준일 ${escapeHtml(rsi.as_of)} · ${Number(rsi.age_days)}일 전 종가`
                            : `기준일 ${escapeHtml(rsi.as_of)} 종가`;
                        const freshnessColor = rsi.stale ? '#fbbf24' : '#94a3b8';
                        const plannerNote = snapshot.planner_price_eligible === false
                            ? '기준일이 오래돼 플래너 자동 입력에는 사용하지 않습니다. 최신 시세를 다시 조회해 주세요.'
                            : '같은 일봉 종가는 무한매수 플래너에도 사용됩니다.';
                        const items = rsi.items.map(item => {
                            const value = Number(item.rsi);
                            const color = value <= 35 ? '#60a5fa' : value >= 65 ? '#fbbf24' : '#cbd5e1';
                            return `<span style="color:${color}; white-space:nowrap;">${escapeHtml(item.ticker)} ${value.toFixed(1)} · ${escapeHtml(item.label)}</span>`;
                        }).join('<span style="color:var(--text-muted);">&nbsp;|&nbsp;</span>');
                        rsiReference.style.display = 'block';
                        rsiReference.innerHTML = `
                            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap;">
                                <strong style="color:#93c5fd;">RSI 14 · 무한매수 대상 ETF</strong>
                                <span style="color:${freshnessColor};">${freshness}</span>
                            </div>
                            <div style="display:flex; gap:4px; flex-wrap:wrap; margin-top:4px;">${items}</div>
                            <div style="margin-top:3px; color:var(--text-muted);">35 이하 과매도 · 65 이상 과매수 참고이며, ${plannerNote}</div>`;
                    } else {
                        rsiReference.style.display = 'none';
                        rsiReference.textContent = '';
                    }
                }
                refreshInfiniteDataCheck();
                return data;
            } catch (err) {
                console.warn('Thermometer load failed:', err);
                return null;
            }
        }

        function getInfiniteOrderPlanText(ticker, p1, s1, p2, s2, sp, ss) {
            let text = `[${ticker} 무한매수 4.0 오늘 밤 주문 플랜]\n` +
                       `1차 LOC: $${p1} (${s1}주)\n` +
                       `2차 LOC: $${p2} (${s2}주)\n`;
            if (ss > 0 && sp > 0) {
                text += `전량 익절(지정가 +10%): $${sp} (${ss}주)\n`;
            }
            text += `\n헤르메스 웹 대시보드 실전 투자연구소`;
            return text;
        }

        function copyInfiniteOrderPlan(ticker, p1, s1, p2, s2, sp, ss) {
            const text = getInfiniteOrderPlanText(ticker, p1, s1, p2, s2, sp, ss);
            const btn = document.getElementById("btn-copy-infinite-plan");
            const onSuccess = () => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = "복사 완료!";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = original;
                        btn.style.color = "#38bdf8";
                        btn.style.borderColor = "#38bdf8";
                    }, 2000);
                }
            };

            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(() => fallbackCopy(text, btn, onSuccess));
            } else {
                fallbackCopy(text, btn, onSuccess);
            }
        }

        async function sendInfiniteOrderPlanToTelegram(ticker, p1, s1, p2, s2, sp, ss) {
            const btn = document.getElementById("btn-tg-infinite-plan");
            if (btn) {
                btn.disabled = true;
                btn.textContent = "전송 중…";
            }
            try {
                const text = getInfiniteOrderPlanText(ticker, p1, s1, p2, s2, sp, ss);
                const res = await fetch('/api/strategy/send_telegram', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        ticker: `${ticker} 무한매수 주문`,
                        text: text,
                        send_pdf: false
                    })
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
                if (btn) {
                    btn.textContent = "텔레그램 발송 완료";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = "텔레그램 전송";
                        btn.style.color = "#60a5fa";
                        btn.style.borderColor = "rgba(96,165,250,0.4)";
                        btn.disabled = false;
                    }, 2500);
                }
            } catch (err) {
                if (btn) {
                    btn.textContent = "전송 실패";
                    btn.style.color = "#f87171";
                    btn.style.borderColor = "#f87171";
                    setTimeout(() => {
                        btn.textContent = "텔레그램 전송";
                        btn.style.color = "#60a5fa";
                        btn.style.borderColor = "rgba(96,165,250,0.4)";
                        btn.disabled = false;
                    }, 2500);
                }
            }
        }

        function getVrOrderPlanText(tAction, tPrice, tShares, tAmount, sAction, sPrice, sShares, sAmount) {
            let text = `[VR 5.0 2주 리밸런싱 주문 플랜]\n`;
            if (tShares > 0) {
                text += `TQQQ: ${tAction === 'BUY' ? '매수' : '매도'} $${tPrice} (${tShares}주, 약 $${tAmount})\n`;
            } else {
                text += `TQQQ: 유지 (적정 밴드 내)\n`;
            }
            if (sShares > 0) {
                text += `SOXL: ${sAction === 'BUY' ? '매수' : '매도'} $${sPrice} (${sShares}주, 약 $${sAmount})\n`;
            } else {
                text += `SOXL: 유지 (적정 밴드 내)\n`;
            }
            text += `\n헤르메스 웹 대시보드 실전 투자연구소`;
            return text;
        }

        function copyVrOrderPlan(tAction, tPrice, tShares, tAmount, sAction, sPrice, sShares, sAmount) {
            const text = getVrOrderPlanText(tAction, tPrice, tShares, tAmount, sAction, sPrice, sShares, sAmount);
            const btn = document.getElementById("btn-copy-vr-plan");
            const onSuccess = () => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = "복사 완료!";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = original;
                        btn.style.color = "#38bdf8";
                        btn.style.borderColor = "#38bdf8";
                    }, 2000);
                }
            };

            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(() => fallbackCopy(text, btn, onSuccess));
            } else {
                fallbackCopy(text, btn, onSuccess);
            }
        }

        async function sendVrOrderPlanToTelegram(tAction, tPrice, tShares, tAmount, sAction, sPrice, sShares, sAmount) {
            const btn = document.getElementById("btn-tg-vr-plan");
            if (btn) {
                btn.disabled = true;
                btn.textContent = "전송 중…";
            }
            try {
                const text = getVrOrderPlanText(tAction, tPrice, tShares, tAmount, sAction, sPrice, sShares, sAmount);
                const res = await fetch('/api/strategy/send_telegram', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        ticker: 'VR 5.0 주문',
                        text: text,
                        send_pdf: false
                    })
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
                if (btn) {
                    btn.textContent = "텔레그램 발송 완료";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = "텔레그램 전송";
                        btn.style.color = "#60a5fa";
                        btn.style.borderColor = "rgba(96,165,250,0.4)";
                        btn.disabled = false;
                    }, 2500);
                }
            } catch (err) {
                if (btn) {
                    btn.textContent = "전송 실패";
                    btn.style.color = "#f87171";
                    btn.style.borderColor = "#f87171";
                    setTimeout(() => {
                        btn.textContent = "텔레그램 전송";
                        btn.style.color = "#60a5fa";
                        btn.style.borderColor = "rgba(96,165,250,0.4)";
                        btn.disabled = false;
                    }, 2500);
                }
            }
        }

        async function toggleTradeLogSection() {
            const container = document.getElementById('trade-log-container');
            const arrow = document.getElementById('trade-log-toggle-arrow');
            if (!container) return;
            const isHidden = container.style.display === 'none';
            container.style.display = isHidden ? 'block' : 'none';
            if (arrow) arrow.textContent = isHidden ? '▲' : '▼';
            if (isHidden) {
                loadTradeLogList();
            }
        }

        let tradeLogCachedTrades = [];
        let tradeLogCurrentFilter = 'ALL';

        function filterTradeLogTicker(ticker, el) {
            tradeLogCurrentFilter = ticker;
            if (el && el.parentElement) {
                el.parentElement.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                el.classList.add('active');
            }
            renderFilteredTradeLogList();
        }

        function renderFilteredTradeLogList() {
            const listEl = document.getElementById('trade-log-list');
            if (!listEl) return;
            const trades = tradeLogCachedTrades || [];
            const filtered = tradeLogCurrentFilter === 'ALL' 
                ? trades 
                : trades.filter(t => (t.ticker || '').toUpperCase() === tradeLogCurrentFilter);

            if (filtered.length === 0) {
                listEl.innerHTML = `<div style="color:var(--text-muted); padding:4px 0;">${tradeLogCurrentFilter} 체결 내역이 없습니다.</div>`;
                return;
            }
            listEl.innerHTML = filtered.slice(0, 10).map(t => {
                const sideColor = t.signal === 'BUY' ? '#60a5fa' : '#f87171';
                const sideStr = t.signal === 'BUY' ? '매수' : '매도';
                const pnlStr = t.closed_pnl !== 0 ? ` · 실현손익: $${t.closed_pnl.toFixed(2)}` : '';
                return `
                    <div style="display:flex; justify-content:space-between; align-items:center; padding:6px 0; border-bottom:1px solid rgba(255,255,255,0.05);">
                        <div>
                            <span class="badge" style="background:rgba(255,255,255,0.08); color:${sideColor}; font-weight:700; margin-right:4px;">${sideStr}</span>
                            <strong style="color:#e2e8f0;">${escapeHtml(t.ticker)}</strong>
                            <span style="color:#94a3b8; font-size:0.75rem;">${t.quantity}주 @ $${t.price}</span>
                        </div>
                        <div style="text-align:right; font-size:0.75rem; color:#64748b;">
                            <span>${escapeHtml(t.date || t.created_at?.slice(5, 16) || '')}</span>
                            <span style="color:${t.closed_pnl >= 0 ? '#34d399' : '#f87171'}; font-weight:600;">${pnlStr}</span>
                        </div>
                    </div>
                `;
            }).join('');
        }

        async function loadTradeLogList() {
            const badgeEl = document.getElementById('trade-log-count-badge');
            try {
                const res = await fetch('/api/investment/trade-log');
                const data = await res.json();
                if (data.status !== 'success') throw new Error(data.message || '조회 실패');
                tradeLogCachedTrades = data.trades || [];
                if (badgeEl) badgeEl.textContent = `${tradeLogCachedTrades.length}건`;
                renderFilteredTradeLogList();
            } catch (err) {
                const listEl = document.getElementById('trade-log-list');
                if (listEl) listEl.innerHTML = `<div style="color:#f87171;">체결 일지 로드 실패: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        function updateIbSummaryCards() {
            const shares = Number(calculatorValue('ib-shares')) || 0;
            const avgPrice = Number(calculatorValue('ib-avg-price')) || 0;
            const curPrice = Number(calculatorValue('ib-price')) || avgPrice;
            const t = Number(calculatorValue('ib-t')) || 0;
            const div = Number(document.getElementById('ib-divisions')?.value) || 40;

            const avgEl = document.getElementById('ib-stat-avg');
            const closeEl = document.getElementById('ib-stat-close');
            const pnlEl = document.getElementById('ib-stat-pnl');
            const retEl = document.getElementById('ib-stat-return');
            const sharesEl = document.getElementById('ib-stat-shares');
            const invEl = document.getElementById('ib-stat-invested');
            const tEl = document.getElementById('ib-stat-t');
            const phaseEl = document.getElementById('ib-stat-phase');

            if (avgEl) avgEl.textContent = avgPrice > 0 ? `$${avgPrice.toFixed(2)}` : '--';
            if (closeEl) closeEl.textContent = curPrice > 0 ? `현재가: $${curPrice.toFixed(2)}` : '종가: --';

            if (shares > 0 && avgPrice > 0 && curPrice > 0) {
                const invested = shares * avgPrice;
                const evalVal = shares * curPrice;
                const pnl = evalVal - invested;
                const retPct = ((curPrice - avgPrice) / avgPrice) * 100;
                const isPlus = pnl >= 0;

                if (pnlEl) {
                    pnlEl.textContent = `${isPlus ? '+' : ''}$${pnl.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})}`;
                    pnlEl.style.color = isPlus ? '#f87171' : '#38bdf8';
                }
                if (retEl) {
                    retEl.textContent = `수익률: ${isPlus ? '+' : ''}${retPct.toFixed(2)}%`;
                    retEl.style.color = isPlus ? '#f87171' : '#38bdf8';
                }
                if (invEl) invEl.textContent = `누적: $${Math.round(invested).toLocaleString()}`;
            } else {
                if (pnlEl) { pnlEl.textContent = '--'; pnlEl.style.color = '#94a3b8'; }
                if (retEl) { retEl.textContent = '수익률: --'; retEl.style.color = '#94a3b8'; }
                if (invEl) invEl.textContent = '누적: $0';
            }

            if (sharesEl) sharesEl.textContent = `${shares}주`;
            if (tEl) tEl.textContent = `T ${t.toFixed(1)} / ${div}`;
            if (phaseEl) {
                const isFirst = t < (div / 2);
                phaseEl.textContent = isFirst ? `전반전 (T<${div/2})` : `후반전 (T≥${div/2})`;
                phaseEl.style.color = isFirst ? '#38bdf8' : '#fbbf24';
            }
            refreshInfiniteDataCheck();
        }

        function refreshInfiniteDataCheck() {
            const panel = document.getElementById('infinite-data-check');
            if (!panel) return false;

            const ticker = calculatorValue('ib-ticker').toUpperCase();
            const cashText = calculatorValue('ib-cash');
            const priceText = calculatorValue('ib-price');
            const shares = Number(calculatorValue('ib-shares')) || 0;
            const avgPrice = Number(calculatorValue('ib-avg-price')) || 0;
            const price = Number(priceText);
            const hasCash = cashText !== '' && Number.isFinite(Number(cashText)) && Number(cashText) >= 0;
            const hasPrice = Number.isFinite(price) && price > 0;
            const holdingPairValid = shares === 0 || avgPrice > 0;
            const evidence = calculatorPriceEvidence['ib-price'];
            const automaticPrice = Boolean(
                evidence && hasPrice && evidence.ticker === ticker && evidence.date && Number(evidence.price) === price
            );
            const priceStatus = automaticPrice
                ? `<span style="color:#94a3b8;">시세: ${escapeHtml(ticker)} 최근 일봉 종가 · ${escapeHtml(evidence.date)}</span>`
                : hasPrice
                    ? '<span style="color:#fbbf24;">시세: 직접 입력 · 기준일 미확인</span>'
                    : '<span style="color:#f87171;">시세: 기준 종가가 필요합니다</span>';
            const positionStatus = !hasCash
                ? '<span style="color:#f87171;">계좌: 남은 현금을 입력해 주세요</span>'
                : !holdingPairValid
                    ? '<span style="color:#f87171;">계좌: 보유 수량에는 평단가가 필요합니다</span>'
                    : '<span style="color:#94a3b8;">계좌 입력: 확인됨</span>';
            const rsi = window.lastMarketThermometerData?.rsi;
            const snapshot = window.lastMarketThermometerData?.snapshot;
            const rsiStatus = rsi?.available
                ? `<span style="color:${rsi.stale ? '#fbbf24' : '#94a3b8'};">RSI 14: ${escapeHtml(rsi.as_of)}${rsi.stale ? ` · ${Number(rsi.age_days)}일 전 종가` : ''}</span>`
                : '<span style="color:var(--text-muted);">RSI 14: 자료 확인 중</span>';
            const snapshotStatus = snapshot
                ? `<span style="color:${snapshot.planner_price_eligible === false ? '#fbbf24' : '#94a3b8'};">시장 스냅샷: ${escapeHtml(snapshot.label || '확인 중')} · ${Number(snapshot.age_seconds || 0)}초 전 갱신</span>`
                : '<span style="color:var(--text-muted);">시장 스냅샷: 확인 중</span>';
            const ready = Boolean(ticker && hasCash && hasPrice && holdingPairValid);
            panel.style.borderColor = ready ? 'rgba(56,189,248,0.25)' : 'rgba(248,113,113,0.35)';
            panel.innerHTML = `
                <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; margin-bottom:4px;">
                    <strong style="color:${ready ? '#93c5fd' : '#fca5a5'};">오늘 주문 전 확인</strong>
                    <span style="color:${ready ? '#94a3b8' : '#fca5a5'};">${ready ? '참고 계산 가능' : '필수 입력 확인 필요'}</span>
                </div>
                <div style="display:flex; flex-direction:column; gap:2px;">${priceStatus}${positionStatus}${rsiStatus}${snapshotStatus}</div>
                <div style="margin-top:4px; color:var(--text-muted);">참고 계산이며 주문이나 계좌를 변경하지 않습니다.</div>`;
            return ready;
        }

        function jumpToBacktestFromInfinite() {
            const ticker = calculatorValue('ib-ticker').toUpperCase() || 'TQQQ';
            const div = document.getElementById('ib-divisions')?.value || '40';
            const cash = Number(calculatorValue('ib-cash')) || 20000;
            const shares = Number(calculatorValue('ib-shares')) || 0;
            const avgPrice = Number(calculatorValue('ib-avg-price')) || 0;
            const totalSeed = Math.round(cash + (shares * avgPrice)) || 20000;

            const btTicker = document.getElementById('bt-ticker');
            const btDiv = document.getElementById('bt-divisions');
            const btCash = document.getElementById('bt-cash');
            if (btTicker) btTicker.value = ticker;
            if (btDiv) btDiv.value = div;
            if (btCash) btCash.value = totalSeed > 0 ? totalSeed : 20000;

            switchInvestSubTab('backtest', document.getElementById('subtab-btn-backtest'));
            if (typeof runBacktestSimulation === 'function') {
                runBacktestSimulation();
            }
        }

        function saveInfiniteInputs() {
            try {
                const state = {
                    ticker: calculatorValue('ib-ticker'),
                    divisions: calculatorValue('ib-divisions'),
                    cash: calculatorValue('ib-cash'),
                    shares: calculatorValue('ib-shares'),
                    avgPrice: calculatorValue('ib-avg-price'),
                    t: calculatorValue('ib-t'),
                };
                localStorage.setItem('hermes_infinite_inputs', JSON.stringify(state));
            } catch (_) {}
        }

        function restoreInfiniteInputs() {
            try {
                const raw = localStorage.getItem('hermes_infinite_inputs');
                if (!raw) return;
                const state = JSON.parse(raw);
                if (state.ticker) document.getElementById('ib-ticker').value = state.ticker;
                if (state.divisions) document.getElementById('ib-divisions').value = state.divisions;
                if (state.cash !== undefined && state.cash !== '') document.getElementById('ib-cash').value = state.cash;
                if (state.shares !== undefined && state.shares !== '') document.getElementById('ib-shares').value = state.shares;
                if (state.avgPrice !== undefined && state.avgPrice !== '') document.getElementById('ib-avg-price').value = state.avgPrice;
                if (state.t !== undefined && state.t !== '') document.getElementById('ib-t').value = state.t;
            } catch (_) {}
        }

        function saveVrInputs() {
            try {
                const state = {
                    tqqqShares: calculatorValue('vr-tqqq-shares'),
                    soxlShares: calculatorValue('vr-soxl-shares'),
                    cash: calculatorValue('vr-cash'),
                    tqqqValue: calculatorValue('vr-tqqq-value'),
                    soxlValue: calculatorValue('vr-soxl-value'),
                };
                localStorage.setItem('hermes_vr_inputs', JSON.stringify(state));
            } catch (_) {}
        }

        function restoreVrInputs() {
            try {
                const raw = localStorage.getItem('hermes_vr_inputs');
                if (!raw) return;
                const state = JSON.parse(raw);
                if (state.tqqqShares !== undefined && state.tqqqShares !== '') document.getElementById('vr-tqqq-shares').value = state.tqqqShares;
                if (state.soxlShares !== undefined && state.soxlShares !== '') document.getElementById('vr-soxl-shares').value = state.soxlShares;
                if (state.cash !== undefined && state.cash !== '') document.getElementById('vr-cash').value = state.cash;
                if (state.tqqqValue !== undefined && state.tqqqValue !== '') document.getElementById('vr-tqqq-value').value = state.tqqqValue;
                if (state.soxlValue !== undefined && state.soxlValue !== '') document.getElementById('vr-soxl-value').value = state.soxlValue;
            } catch (_) {}
        }

        function resetInfiniteInputs() {
            try {
                localStorage.removeItem('hermes_infinite_inputs');
            } catch (_) {}
            document.getElementById('ib-ticker').value = 'TQQQ';
            document.getElementById('ib-divisions').value = '40';
            document.getElementById('ib-cash').value = '';
            document.getElementById('ib-shares').value = '0';
            document.getElementById('ib-avg-price').value = '0';
            document.getElementById('ib-price').value = '';
            document.getElementById('ib-t').value = '0';
            const res = document.getElementById('infinite-buy-result');
            if (res) res.style.display = 'none';
            loadLatestClose('ib-ticker', 'ib-price', 'infinite-price-asof');
        }

        function switchVrMode(mode) {
            // 공식 VR의 사이클·거래 원장을 기준으로 사용한다. 헤르메스 시각화는
            // 실제 기록이 아닌 추정값이므로 주문 화면으로 다시 열지 않는다.
            if (mode === 'visual') mode = 'embed';
            const visualContainer = document.getElementById('vr-container-visual');
            const embedContainer = document.getElementById('vr-container-embed');
            const calcContainer = document.getElementById('vr-container-calc');
            const visualBtn = document.getElementById('vr-mode-visual-btn');
            const embedBtn = document.getElementById('vr-mode-embed-btn');
            const calcBtn = document.getElementById('vr-mode-calc-btn');

            if (visualContainer) visualContainer.style.display = 'none';
            if (embedContainer) embedContainer.style.display = mode === 'embed' ? 'block' : 'none';
            if (calcContainer) calcContainer.style.display = mode === 'calc' ? 'block' : 'none';

            if (visualBtn) visualBtn.classList.toggle('active', mode === 'visual');
            if (embedBtn) embedBtn.classList.toggle('active', mode === 'embed');
            if (calcBtn) calcBtn.classList.toggle('active', mode === 'calc');

            if (mode === 'embed') {
                refreshVrEmbedBalance();
            }
        }

        async function refreshVrEmbedBalance() {
            const textEl = document.getElementById('vr-embed-balance-text');
            if (!textEl) return;
            textEl.textContent = '확인 중...';
            try {
                const res = await fetch('/api/investment/account-balance');
                const json = await res.json();
                const data = json.data || {};
                if (json.status !== 'success' || !data.configured || data.balance_available !== true) {
                    textEl.textContent = '실제 잔고 미확인';
                    return;
                }
                const holdings = data.holdings || [];
                const tqqq = holdings.find(h => (h.symbol || h.ticker || '').toUpperCase() === 'TQQQ');
                const soxl = holdings.find(h => (h.symbol || h.ticker || '').toUpperCase() === 'SOXL');
                const cash = Number(data.cash?.usd || 0);

                const parts = [];
                if (tqqq) parts.push(`TQQQ ${tqqq.shares}주 ($${Number(tqqq.eval_amount || 0).toLocaleString()})`);
                if (soxl) parts.push(`SOXL ${soxl.shares}주 ($${Number(soxl.eval_amount || 0).toLocaleString()})`);
                if (cash > 0) parts.push(`예수금 $${cash.toLocaleString()}`);

                textEl.textContent = parts.length ? parts.join(' | ') : '보유 풀 없음 (예수금 $0)';
            } catch (e) {
                textEl.textContent = '조회 불가';
            }
        }

        function loadVrEmbedApp(url, btn) {
            const iframe = document.getElementById('vr-official-iframe');
            if (iframe && url) {
                iframe.src = url;
            }
            if (btn && btn.parentElement) {
                btn.parentElement.querySelectorAll('.pill-btn').forEach(b => {
                    b.classList.remove('active');
                    b.style.borderColor = '';
                });
                btn.classList.add('active');
                btn.style.borderColor = '#38bdf8';
            }
        }

        function toggleVrFullscreen() {
            const wrapper = document.getElementById('vr-iframe-wrapper');
            if (!wrapper) return;
            const isFull = wrapper.getAttribute('data-fullscreen') === 'true';
            if (!isFull) {
                wrapper.setAttribute('data-fullscreen', 'true');
                wrapper.style.position = 'fixed';
                wrapper.style.top = '0';
                wrapper.style.left = '0';
                wrapper.style.width = '100vw';
                wrapper.style.height = '100vh';
                wrapper.style.zIndex = '9999';
                wrapper.style.borderRadius = '0';
                wrapper.style.padding = '0';
            } else {
                wrapper.setAttribute('data-fullscreen', 'false');
                wrapper.style.position = 'relative';
                wrapper.style.top = 'auto';
                wrapper.style.left = 'auto';
                wrapper.style.width = '100%';
                wrapper.style.height = 'min(780px, calc(100vh - 200px))';
                wrapper.style.zIndex = 'auto';
                wrapper.style.borderRadius = '12px';
            }
        }

        let vrVisualCurrentTicker = 'TQQQ';
        let vrVisualLastData = null;
        let vrVisualChartDays = 45;

        function changeVrChartDays(days, el) {
            vrVisualChartDays = days;
            if (el && el.parentElement) {
                el.parentElement.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                el.classList.add('active');
            }
            loadVrVisualDashboard();
        }

        function getVrVisualOrderText() {
            return '';
        }

        function copyVrVisualCurrentOrder() {
            const text = getVrVisualOrderText();
            if (!text) return;
            const btn = document.getElementById("btn-copy-vis-order");
            const onSuccess = () => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = "복사 완료!";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = original;
                        btn.style.color = "#38bdf8";
                        btn.style.borderColor = "#38bdf8";
                    }, 2000);
                }
            };
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(() => fallbackCopy(text, btn, onSuccess));
            } else {
                fallbackCopy(text, btn, onSuccess);
            }
        }

        async function sendVrVisualOrderToTelegram() {
            const text = getVrVisualOrderText();
            if (!text) {
                alert('전송할 VR 주문 계획이 없습니다. 시각화 데이터를 먼저 불러와 주세요.');
                return;
            }
            const btn = document.getElementById('btn-tg-vis-order');
            if (btn) {
                btn.disabled = true;
                btn.textContent = '전송 중…';
            }
            try {
                const res = await fetch('/api/strategy/send_telegram', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ticker: `${vrVisualCurrentTicker || 'VR'} VR 주문`, text, send_pdf: false}),
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
                if (btn) btn.textContent = '전송 완료';
            } catch (err) {
                if (btn) btn.textContent = '전송 실패';
                alert('텔레그램 전송 실패: ' + friendlyErrMsg(err));
            } finally {
                if (btn) setTimeout(() => {
                    btn.disabled = false;
                    btn.textContent = '텔레그램 전송';
                }, 2500);
            }
        }

        function applyNextVToCurrentPool() {
            if (!vrVisualLastData || !vrVisualLastData.next_v) return;
            const btn = document.getElementById("btn-apply-next-v");
            const nextV = vrVisualLastData.next_v;
            const vEl = document.getElementById('vr-ctrl-vval');
            if (vEl) {
                vEl.value = Math.round(nextV);
            }
            const poolVEl = document.getElementById(
                vrVisualCurrentTicker === 'SOXL' ? 'vr-soxl-value' : 'vr-tqqq-value'
            );
            if (poolVEl) poolVEl.value = Math.round(nextV);
            saveVrInputs();
            if (btn) {
                btn.textContent = "반영 완료!";
                btn.style.color = "#34d399";
                btn.style.borderColor = "#34d399";
                setTimeout(() => {
                    btn.textContent = "다음 V 반영";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                }, 1800);
            }
            loadVrVisualDashboard();
        }

        function jumpToPortfolioFromVisual() {
            if (!vrVisualLastData) return;
            const d = vrVisualLastData;
            const ord = d.order || {};
            const isTqqq = d.ticker === 'TQQQ';
            const price = d.current_price;
            const shares = d.shares;
            const cash = d.pool_cash;

            const orderShares = ord.shares || 0;
            const orderAmount = ord.amount || 0;
            const deltaShares = ord.action === 'BUY' ? orderShares : (ord.action === 'SELL' ? -orderShares : 0);
            const deltaCash = ord.action === 'BUY' ? -orderAmount : (ord.action === 'SELL' ? orderAmount : 0);

            const beforeCash = Number(cash) || 0;
            const beforeTShares = isTqqq ? shares : 0;
            const beforeSShares = isTqqq ? 0 : shares;
            const afterCash = Math.round((beforeCash + deltaCash) * 100) / 100;
            const afterTShares = isTqqq ? (shares + deltaShares) : 0;
            const afterSShares = isTqqq ? 0 : (shares + deltaShares);

            jumpToPortfolioFromVr(
                cash,
                isTqqq ? shares : 0,
                isTqqq ? price : 0,
                isTqqq ? 0 : shares,
                isTqqq ? 0 : price,
                {
                    beforeCash: beforeCash,
                    beforeTShares: beforeTShares,
                    beforeSShares: beforeSShares,
                    afterCash: afterCash,
                    afterTShares: afterTShares,
                    afterSShares: afterSShares
                }
            );
        }

        function switchVrVisualTicker(ticker) {
            vrVisualCurrentTicker = ticker.toUpperCase();
            const tBtn = document.getElementById('vr-ticker-tqqq-btn');
            const sBtn = document.getElementById('vr-ticker-soxl-btn');
            if (tBtn) tBtn.classList.toggle('active', vrVisualCurrentTicker === 'TQQQ');
            if (sBtn) sBtn.classList.toggle('active', vrVisualCurrentTicker === 'SOXL');

            const tabT = document.getElementById('vr-chart-tab-tqqq');
            const tabS = document.getElementById('vr-chart-tab-soxl');
            if (tabT) tabT.classList.toggle('active', vrVisualCurrentTicker === 'TQQQ');
            if (tabS) tabS.classList.toggle('active', vrVisualCurrentTicker === 'SOXL');

            const sEl = document.getElementById('vr-ctrl-shares');
            const vEl = document.getElementById('vr-ctrl-vval');
            const cEl = document.getElementById('vr-ctrl-cash');
            if (vrVisualCurrentTicker === 'SOXL') {
                if (sEl) sEl.value = '200';
                if (vEl) vEl.value = '8000';
                if (cEl) cEl.value = '6000';
            } else {
                if (sEl) sEl.value = '150';
                if (vEl) vEl.value = '10000';
                if (cEl) cEl.value = '8000';
            }
            loadVrVisualDashboard();
        }

        let vrVisualUpdateTimer = null;
        function debounceVrVisualUpdate() {
            clearTimeout(vrVisualUpdateTimer);
            vrVisualUpdateTimer = setTimeout(() => {
                loadVrVisualDashboard();
            }, 300);
        }

        function setVrQuickPreset(shares, vval, cash) {
            const sEl = document.getElementById('vr-ctrl-shares');
            const vEl = document.getElementById('vr-ctrl-vval');
            const cEl = document.getElementById('vr-ctrl-cash');
            if (sEl) sEl.value = shares;
            if (vEl) vEl.value = vval;
            if (cEl) cEl.value = cash;
            loadVrVisualDashboard();
        }

        async function loadVrVisualDashboard() {
            const chartBox = document.getElementById('vr-chart-svg-container');
            try {
                const ticker = vrVisualCurrentTicker || 'TQQQ';
                // 컨트롤러 바 값 우선 참조, 없으면 계산기 입력값/기본값 사용
                const ctrlShares = document.getElementById('vr-ctrl-shares')?.value;
                const ctrlVval = document.getElementById('vr-ctrl-vval')?.value;
                const ctrlCash = document.getElementById('vr-ctrl-cash')?.value;
                const ctrlG = document.getElementById('vr-ctrl-gcycles')?.value || '10';

                const defShares = ticker === 'SOXL' ? 200 : 150;
                const defV = ticker === 'SOXL' ? 8000 : 10000;
                const defCash = ticker === 'SOXL' ? 6000 : 8000;

                const shares = Number(ctrlShares !== undefined ? ctrlShares : (ticker === 'SOXL' ? calculatorValue('vr-soxl-shares') : calculatorValue('vr-tqqq-shares'))) || defShares;
                const vVal = Number(ctrlVval !== undefined ? ctrlVval : (ticker === 'SOXL' ? calculatorValue('vr-soxl-value') : calculatorValue('vr-tqqq-value'))) || defV;
                const cash = Number(ctrlCash !== undefined ? ctrlCash : calculatorValue('vr-cash')) || defCash;
                const res = await fetch(`/api/investment/vr-visual?ticker=${ticker}&shares=${shares}&v_val=${vVal}&cash=${cash}&g_cycles=${ctrlG}&days=${vrVisualChartDays}`);
                const data = await res.json();
                if (data.status !== 'success') throw new Error(data.message || '데이터 로드 실패');
                vrVisualLastData = data;

                // 헤더 및 라벨 갱신
                const pLabel = document.getElementById('vr-vis-price-label');
                if (pLabel) pLabel.textContent = `${ticker} 현재가`;
                const evLabel = document.getElementById('vr-vis-eval-label');
                if (evLabel) evLabel.textContent = `현재 평가액 (${shares}주)`;
                const chTitle = document.getElementById('vr-chart-title');
                const daysLabel = vrVisualChartDays === 20 ? '1개월' : (vrVisualChartDays === 60 ? '3개월' : '45일');
                if (chTitle) chTitle.textContent = ` ${ticker} 평가금 흐름 vs VR 밴드 (최근 ${daysLabel})`;
                const techTitle = document.getElementById('vr-vis-tech-title');
                if (techTitle) techTitle.textContent = ` ${ticker} 실전 기술분석 타점`;

                // 상단 지표 카드 바인딩
                const pEl = document.getElementById('vr-vis-price');
                if (pEl) pEl.textContent = `$${data.current_price.toFixed(2)}`;
                const stEl = document.getElementById('vr-vis-stance');
                if (stEl) stEl.textContent = `${data.strategy.stance} (RSI ${data.strategy.rsi})`;
                const evEl = document.getElementById('vr-vis-eval');
                if (evEl) evEl.textContent = `$${data.current_eval.toLocaleString()}`;
                const evDiffEl = document.getElementById('vr-vis-eval-diff');
                const diffPct = (((data.current_eval - data.v_val) / data.v_val) * 100).toFixed(1);
                if (evDiffEl) {
                    evDiffEl.textContent = `기준 V 대비 ${diffPct > 0 ? '+' : ''}${diffPct}%`;
                    evDiffEl.style.color = diffPct > 15 ? '#f87171' : (diffPct < -15 ? '#38bdf8' : '#94a3b8');
                }
                const vEl = document.getElementById('vr-vis-vval');
                if (vEl) vEl.textContent = `$${data.v_val.toLocaleString()}`;
                const bEl = document.getElementById('vr-vis-bands');
                if (bEl) bEl.textContent = `밴드: $${data.lower_band.toLocaleString()} ~ $${data.upper_band.toLocaleString()}`;
                const nvEl = document.getElementById('vr-vis-nextv');
                if (nvEl) nvEl.textContent = `$${data.next_v.toLocaleString()}`;
                const viEl = document.getElementById('vr-vis-vincrement');
                if (viEl) viEl.textContent = `+P/G: +$${data.v_increment.toLocaleString()}`;

                // 차트 하단 1줄 비교 배지 갱신 (계획 대비 달성률 & 원금 대비 손익)
                const rateEl = document.getElementById('vr-vis-rate-badge');
                if (rateEl) {
                    const planPct = ((data.current_eval / Math.max(1, data.v_val)) * 100).toFixed(1);
                    rateEl.textContent = ` 계획 V 달성률: ${planPct}%`;
                    rateEl.style.color = planPct >= 100 ? '#34d399' : '#38bdf8';
                    rateEl.style.background = planPct >= 100 ? 'rgba(52,211,153,0.15)' : 'rgba(56,189,248,0.15)';
                }
                const netEl = document.getElementById('vr-vis-net-badge');
                if (netEl) {
                    const netDiff = data.current_eval - data.v_val;
                    const netDiffPct = ((netDiff / Math.max(1, data.v_val)) * 100).toFixed(1);
                    const netSign = netDiff >= 0 ? '+' : '';
                    netEl.textContent = ` 원금 대비: ${netSign}$${Math.round(netDiff).toLocaleString()} (${netSign}${netDiffPct}%)`;
                    netEl.style.color = netDiff >= 0 ? '#f87171' : '#60a5fa';
                    netEl.style.background = netDiff >= 0 ? 'rgba(239,68,68,0.15)' : 'rgba(59,130,246,0.15)';
                }

                // 게이지 바 렌더링
                const ptr = document.getElementById('vr-vis-gauge-pointer');
                const lbl = document.getElementById('vr-vis-gauge-label');
                const gMin = document.getElementById('vr-vis-gauge-min');
                const gV = document.getElementById('vr-vis-gauge-v');
                const gMax = document.getElementById('vr-vis-gauge-max');
                if (gMin) gMin.textContent = `하단 매수선: $${data.lower_band.toLocaleString()}`;
                if (gV) gV.textContent = `중심선 V: $${data.v_val.toLocaleString()}`;
                if (gMax) gMax.textContent = `상단 매도선: $${data.upper_band.toLocaleString()}`;

                // 게이지 위치 백분율 계산 (하단 20%, V 50%, 상단 80% 매핑)
                const bandSpread = data.upper_band - data.lower_band;
                const posInBand = (data.current_eval - data.lower_band) / bandSpread;
                const gaugePct = Math.min(96, Math.max(4, 20 + posInBand * 60));
                if (ptr) ptr.style.left = `${gaugePct}%`;
                if (lbl) {
                    if (data.current_eval < data.lower_band) {
                        lbl.textContent = '하단 밴드 이탈 (적극 매수 권역)';
                        lbl.style.color = '#38bdf8';
                    } else if (data.current_eval > data.upper_band) {
                        lbl.textContent = '상단 밴드 돌파 (분할 매도/익절 권역)';
                        lbl.style.color = '#f87171';
                    } else {
                        lbl.textContent = '적정 밴드 내 순항 (홀딩/관망 권역)';
                        lbl.style.color = '#34d399';
                    }
                }

                // 2주 주문 플랜 및 기술적 분석 카드 채우기
                const ordEl = document.getElementById('vr-vis-order-content');
                if (ordEl) {
                    const ord = data.order;
                    const remCash = ord.action === 'BUY' ? Math.max(0, data.pool_cash - ord.amount) : (ord.action === 'SELL' ? data.pool_cash + ord.amount : data.pool_cash);
                    const remShares = ord.action === 'BUY' ? data.shares + ord.shares : (ord.action === 'SELL' ? Math.max(0, data.shares - ord.shares) : data.shares);
                    if (ord.action === 'BUY') {
                        ordEl.innerHTML = `<span class="badge" style="background:#1e3a8a; color:#60a5fa; margin-right:6px;">하단 매수</span>` +
                            `현재 평가액이 하단 밴드보다 낮습니다. <strong>${ord.shares}주 매수</strong> (약 $${ord.amount.toLocaleString()})로 V 복귀를 유도합니다.<br>` +
                            `<span style="font-size:0.75rem; color:#94a3b8; display:block; margin-top:4px; border-top:1px dashed rgba(255,255,255,0.08); padding-top:4px;">` +
                            `체결 후 예상: 보유 ${remShares}주 · 잔여 풀 현금 $${remCash.toLocaleString()} (현재가 $${data.current_price.toFixed(2)} 기준)` +
                            `</span>`;
                    } else if (ord.action === 'SELL') {
                        ordEl.innerHTML = `<span class="badge" style="background:#7f1d1d; color:#f87171; margin-right:6px;">상단 매도</span>` +
                            `현재 평가액이 상단 밴드를 초과했습니다. <strong>${ord.shares}주 매도</strong> (약 $${ord.amount.toLocaleString()})로 현금 풀(Pool)을 확보합니다.<br>` +
                            `<span style="font-size:0.75rem; color:#94a3b8; display:block; margin-top:4px; border-top:1px dashed rgba(255,255,255,0.08); padding-top:4px;">` +
                            `체결 후 예상: 보유 ${remShares}주 · 확보 풀 현금 $${remCash.toLocaleString()} (현재가 $${data.current_price.toFixed(2)} 기준)` +
                            `</span>`;
                    } else {
                        ordEl.innerHTML = `<span class="badge" style="background:rgba(255,255,255,0.08); color:#cbd5e1; margin-right:6px;">유지/관망</span>` +
                            `평가액이 안정적 밴드(±15%) 내에 위치하여 <strong>추가 주문 없이 포지션을 유지</strong>합니다.<br>` +
                            `<span style="font-size:0.75rem; color:#94a3b8; display:block; margin-top:4px; border-top:1px dashed rgba(255,255,255,0.08); padding-top:4px;">` +
                            `현재 풀 유지: ${data.shares}주 · 풀 현금 $${data.pool_cash.toLocaleString()} (V $${data.v_val.toLocaleString()})` +
                            `</span>`;
                    }
                }

                const techEl = document.getElementById('vr-vis-tech-content');
                if (techEl) {
                    const st = data.strategy;
                    techEl.innerHTML = `• <strong>진단:</strong> ${escapeHtml(st.stance)}<br>` +
                        `• <strong>단기 지지/저항:</strong> 지지 $${st.stop_loss || '--'} · 1차 목표 $${st.target1 || '--'}<br>` +
                        `• <strong>모멘텀:</strong> RSI 14 ${st.rsi} (체제: ${escapeHtml(st.regime)})`;
                }

                // 인터랙티브 SVG 밴드 차트 그리기
                renderVrBandSvgChart(data.series, data.v_val, data.upper_band, data.lower_band);
            } catch (err) {
                if (chartBox) {
                    chartBox.innerHTML = `<div style="display:flex; height:100%; justify-content:center; align-items:center; color:#f87171; font-size:0.84rem;">차트 로드 실패: ${escapeHtml(friendlyErrMsg(err))}</div>`;
                }
            }
        }

        let vrChartLayers = { band: true, v: true, principal: true, eval: true };
        function toggleVrChartLayer(layer) {
            if (vrChartLayers[layer] !== undefined) {
                vrChartLayers[layer] = !vrChartLayers[layer];
                if (vrVisualLastData && vrVisualLastData.series) {
                    renderVrBandSvgChart(vrVisualLastData.series, vrVisualLastData.v_val, vrVisualLastData.upper_band, vrVisualLastData.lower_band);
                }
            }
        }

        function renderVrBandSvgChart(series, vVal, upperBand, lowerBand) {
            const container = document.getElementById('vr-chart-svg-container');
            if (!container || !series || series.length < 2) return;

            const w = container.clientWidth || 500;
            const h = 200;
            const padL = 45;
            const padR = 20;
            const padT = 15;
            const padB = 25;
            const plotW = w - padL - padR;
            const plotH = h - padT - padB;

            const allVals = series.flatMap(s => [s.eval, s.upper, s.lower, s.v, s.principal || s.v]);
            const minVal = Math.min(...allVals) * 0.95;
            const maxVal = Math.max(...allVals) * 1.05;
            const valRange = maxVal - minVal || 1;

            const getX = (idx) => padL + (idx / (series.length - 1)) * plotW;
            const getY = (val) => padT + plotH - ((val - minVal) / valRange) * plotH;

            // 상단-하단 밴드 영역 다각형 및 곡선 경로 생성
            let bandPoly = ``;
            for (let i = 0; i < series.length; i++) {
                bandPoly += `${getX(i).toFixed(1)},${getY(series[i].upper).toFixed(1)} `;
            }
            for (let i = series.length - 1; i >= 0; i--) {
                bandPoly += `${getX(i).toFixed(1)},${getY(series[i].lower).toFixed(1)} `;
            }

            // 상단선, 중심 계획 V곡선, 하단선 곡선(polyline) 좌표 생성
            const upperPoints = series.map((s, i) => `${getX(i).toFixed(1)},${getY(s.upper).toFixed(1)}`).join(' ');
            const vPoints = series.map((s, i) => `${getX(i).toFixed(1)},${getY(s.v).toFixed(1)}`).join(' ');
            const lowerPoints = series.map((s, i) => `${getX(i).toFixed(1)},${getY(s.lower).toFixed(1)}`).join(' ');

            // 원금(Principal) 수평 기준선 좌표
            const pVal = series[series.length - 1].principal || vVal;
            const pY = getY(pVal).toFixed(1);

            // 평가액 꺾은선
            const evalPoints = series.map((s, i) => `${getX(i).toFixed(1)},${getY(s.eval).toFixed(1)}`).join(' ');

            // 마지막 시점(현재)의 Y 좌표
            const lastIdx = series.length - 1;
            const upY = getY(series[lastIdx].upper).toFixed(1);
            const vY = getY(series[lastIdx].v).toFixed(1);
            const lowY = getY(series[lastIdx].lower).toFixed(1);

            // 인터랙티브 포인트 원 (마우스 호버 및 모바일 터치 지원)
            const dots = series.map((s, i) => {
                const cx = getX(i).toFixed(1);
                const cy = getY(s.eval).toFixed(1);
                const tip = `${s.date} · 평가: $${s.eval.toLocaleString()} (계획V: $${s.v.toLocaleString()} / 원금: $${(s.principal || vVal).toLocaleString()})`;
                return `<circle cx="${cx}" cy="${cy}" r="4" fill="#38bdf8" opacity="0.85" style="cursor:pointer;" onmouseenter="document.getElementById('vr-chart-hover-info').textContent='${tip}'; this.setAttribute('r', '7');" onmouseleave="this.setAttribute('r', '4');" ontouchstart="document.getElementById('vr-chart-hover-info').textContent='${tip}'; this.setAttribute('r', '7');" ontouchend="setTimeout(() => this.setAttribute('r', '4'), 1500);"><title>${tip}</title></circle>`;
            }).join('');

            // X축 날짜 라벨 (처음, 중간, 끝)
            const firstDate = series[0].date.slice(5);
            const midDate = series[Math.floor(series.length / 2)].date.slice(5);
            const lastDate = series[series.length - 1].date.slice(5);

            const showBand = vrChartLayers.band ? 'block' : 'none';
            const showV = vrChartLayers.v ? 'block' : 'none';
            const showP = vrChartLayers.principal ? 'block' : 'none';
            const showEval = vrChartLayers.eval ? 'block' : 'none';

            container.innerHTML = `
                <svg width="100%" height="100%" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" style="overflow:visible;">
                    <!-- ±15% 밴드 영역 음영 (계획 속도에 따른 우상향 곡선) -->
                    <g style="display:${showBand};">
                        <polygon points="${bandPoly}" fill="rgba(56,189,248,0.12)"/>
                        <polyline fill="none" stroke="#f87171" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.75" points="${upperPoints}"/>
                        <polyline fill="none" stroke="#34d399" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.75" points="${lowerPoints}"/>
                    </g>

                    <!-- 원금(Baseline Seed) 기준 수평선 -->
                    <g style="display:${showP};">
                        <line x1="${padL}" y1="${pY}" x2="${w - padR}" y2="${pY}" stroke="#94a3b8" stroke-width="1.2" stroke-dasharray="2,3" opacity="0.6"/>
                    </g>

                    <!-- 계획 속도 곡선: 중심 계획 V선 -->
                    <g style="display:${showV};">
                        <polyline fill="none" stroke="#60a5fa" stroke-width="1.8" stroke-dasharray="4,3" opacity="0.9" points="${vPoints}"/>
                    </g>

                    <!-- Y축 현재 기준 가격 텍스트 -->
                    <text x="${padL - 6}" y="${parseFloat(upY) + 3}" fill="#f87171" font-size="10" text-anchor="end">$${Math.round(series[lastIdx].upper / 1000)}k</text>
                    <text x="${padL - 6}" y="${parseFloat(vY) + 3}" fill="#60a5fa" font-size="10" text-anchor="end">계획V</text>
                    <text x="${padL - 6}" y="${parseFloat(lowY) + 3}" fill="#34d399" font-size="10" text-anchor="end">$${Math.round(series[lastIdx].lower / 1000)}k</text>

                    <!-- 현재 실전 평가금 실선 추세 (스카이블루) 및 포인트 -->
                    <g style="display:${showEval};">
                        <polyline fill="none" stroke="#38bdf8" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" points="${evalPoints}"/>
                        ${dots}
                    </g>

                    <!-- X축 라벨 -->
                    <text x="${padL}" y="${h - 6}" fill="#64748b" font-size="10">${firstDate}</text>
                    <text x="${w / 2}" y="${h - 6}" fill="#64748b" font-size="10" text-anchor="middle">${midDate}</text>
                    <text x="${w - padR}" y="${h - 6}" fill="#64748b" font-size="10" text-anchor="end">${lastDate}</text>
                </svg>
            `;
        }

        function applyVrSample(type, el) {
            if (el) {
                el.parentElement.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                el.classList.add('active');
            }
            if (type === 'tqqq_only') {
                document.getElementById('vr-tqqq-shares').value = '200';
                document.getElementById('vr-soxl-shares').value = '0';
                document.getElementById('vr-cash').value = '10000';
                document.getElementById('vr-tqqq-value').value = '15000';
                document.getElementById('vr-soxl-value').value = '0';
            } else {
                document.getElementById('vr-tqqq-shares').value = '150';
                document.getElementById('vr-soxl-shares').value = '200';
                document.getElementById('vr-cash').value = '12000';
                document.getElementById('vr-tqqq-value').value = '12000';
                document.getElementById('vr-soxl-value').value = '8000';
            }
            loadVrLatestCloses();
        }

        function resetVrInputs() {
            try {
                localStorage.removeItem('hermes_vr_inputs');
            } catch (_) {}
            document.getElementById('vr-tqqq-price').value = '';
            document.getElementById('vr-soxl-price').value = '';
            document.getElementById('vr-tqqq-shares').value = '0';
            document.getElementById('vr-soxl-shares').value = '0';
            document.getElementById('vr-cash').value = '0';
            document.getElementById('vr-tqqq-value').value = '';
            document.getElementById('vr-soxl-value').value = '';
            const res = document.getElementById('vr-result');
            if (res) res.style.display = 'none';
            loadVrLatestCloses();
        }

        function copyCalculatorResult(btn, text) {
            const onSuccess = () => {
                const orig = btn.textContent;
                btn.textContent = ' 복사 완료';
                btn.style.color = '#38bdf8';
                setTimeout(() => {
                    btn.textContent = orig;
                    btn.style.color = '';
                }, 2000);
            };

            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(() => fallbackCopy(text, btn, onSuccess));
            } else {
                fallbackCopy(text, btn, onSuccess);
            }
        }

        function copyBacktestSummary(ticker, period, finalEquity, totalReturn, cycles, mdd) {
            let text = `[무한매수 4.0 백테스팅 성과 요약]\n` +
                       `종목/기간: ${ticker} (${period})\n` +
                       `최종 자산: $${Number(finalEquity).toLocaleString()}\n` +
                       `누적 수익률: ${totalReturn > 0 ? '+' : ''}${totalReturn}%\n` +
                       `완주 사이클: ${cycles}회\n` +
                       `최대 낙폭(MDD): -${mdd}%\n` +
                       `헤르메스 투자연구소 자동 분석`;

            const btn = document.getElementById("btn-copy-backtest");
            const onSuccess = () => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = "복사 완료!";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = original;
                        btn.style.color = "#38bdf8";
                        btn.style.borderColor = "#38bdf8";
                    }, 2000);
                }
            };

            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(() => fallbackCopy(text, btn, onSuccess));
            } else {
                fallbackCopy(text, btn, onSuccess);
            }
        }

        function fallbackCopy(text, btn, onSuccess) {
            try {
                const textArea = document.createElement('textarea');
                textArea.value = text;
                textArea.style.position = 'fixed';
                textArea.style.left = '-9999px';
                textArea.style.top = '0';
                document.body.appendChild(textArea);
                textArea.focus();
                textArea.select();
                const successful = document.execCommand('copy');
                document.body.removeChild(textArea);
                if (successful) onSuccess();
                else btn.textContent = '복사 실패';
            } catch (_) {
                btn.textContent = '복사 실패';
            }
        }

        async function calculateInfiniteBuy() {
            if (!refreshInfiniteDataCheck()) {
                const result = document.getElementById('infinite-buy-result');
                result.style.display = 'block';
                result.innerHTML = '<span style="color:#fca5a5;">남은 현금, 기준 종가, 보유 수량·평단가를 확인한 뒤 다시 계산해 주세요.</span>';
                return;
            }
            saveInfiniteInputs();
            updateIbSummaryCards();
            const result = document.getElementById('infinite-buy-result');
            const params = new URLSearchParams({
                ticker: calculatorValue('ib-ticker'), divisions: calculatorValue('ib-divisions'),
                cash: calculatorValue('ib-cash'), shares: calculatorValue('ib-shares'),
                avg_price: calculatorValue('ib-avg-price'), price: calculatorValue('ib-price'), t: calculatorValue('ib-t'),
            });
            result.style.display = 'block';
            result.textContent = '입력값으로 참고 계산 중입니다...';
            try {
                const res = await fetch(`/api/investment/infinite-buy?${params}`);
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || '계산을 완료하지 못했습니다.');
                const r = data.result;
                const actionEligible = data.action_eligible === true;
                const status = data.status === 'UNRESOLVED' ? '리버스 규칙 확인 필요' : '참고 계산 완료';
                result.innerHTML = `
                    <div style="font-weight:700; color:#93c5fd;">${status} · ${escapeHtml(data.ticker)}</div>
                    <div style="margin-top:8px; line-height:1.7;">
                        <span class="badge" style="background:rgba(56,189,248,0.15); color:#38bdf8; border:1px solid rgba(56,189,248,0.3); font-weight:600; margin-right:6px;">${escapeHtml(r.phase)}</span>
                        <span class="badge" style="background:rgba(148,163,184,0.15); color:#cbd5e1; border:1px solid rgba(148,163,184,0.3);">T ${escapeHtml(data.inputs.t)} / ${escapeHtml(data.inputs.divisions)}</span>
                    </div>
                    <div style="margin-top:8px; line-height:1.7;">
                    1회분 참고 금액: $${Number(r.per_div_amount).toLocaleString()}<br>
                    별 기준: $${Number(r.star_level).toLocaleString()} (${Number(r.star_pct).toFixed(2)}%)<br>
                    남은 분할: ${escapeHtml(r.remaining_divisions)}회</div>
                    <div style="margin-top:10px; padding:10px; background:rgba(15,23,42,0.6); border-radius:8px; border:1px solid rgba(255,255,255,0.06); font-size:.86rem; color:#e2e8f0; line-height:1.6;">
                        <span style="color:#38bdf8; font-weight:600;">매수 참고:</span> ${escapeHtml(r.buy_reference)}
                    </div>
                    ${r.order_plan ? `
                    <div style="margin-top:12px; background:rgba(30,41,59,0.5); border:1px solid rgba(56,189,248,0.2); border-radius:8px; padding:12px;">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-wrap:wrap; gap:6px;">
                            <div style="font-weight:700; color:#38bdf8; font-size:0.9rem;"> 주문 수량 참고 계산</div>
                            ${actionEligible ? `<div style="display:flex; gap:6px;">
                                <button id="btn-copy-infinite-plan" class="btn-action" style="padding:4px 10px; font-size:0.75rem; background:rgba(56,189,248,0.15); border-color:#38bdf8; color:#38bdf8;" onclick="copyInfiniteOrderPlan('${escapeHtml(data.ticker)}', ${r.order_plan.order1.price.toFixed(2)}, ${r.order_plan.order1.shares}, ${r.order_plan.order2.price.toFixed(2)}, ${r.order_plan.order2.shares}, ${r.order_plan.sell_order.price > 0 ? r.order_plan.sell_order.price.toFixed(2) : 0}, ${r.order_plan.sell_order.shares || 0})"> 복사</button>
                                <button id="btn-tg-infinite-plan" class="btn-action" style="padding:4px 10px; font-size:0.75rem; background:rgba(59,130,246,0.15); border-color:rgba(96,165,250,0.4); color:#60a5fa;" onclick="sendInfiniteOrderPlanToTelegram('${escapeHtml(data.ticker)}', ${r.order_plan.order1.price.toFixed(2)}, ${r.order_plan.order1.shares}, ${r.order_plan.order2.price.toFixed(2)}, ${r.order_plan.order2.shares}, ${r.order_plan.sell_order.price > 0 ? r.order_plan.sell_order.price.toFixed(2) : 0}, ${r.order_plan.sell_order.shares || 0})">텔레그램 전송</button>
                            </div>` : `<span style="font-size:.75rem;color:#f0cf8c;">${escapeHtml(data.action_block_reason || '실제 잔고 확인 전 참고 계산입니다.')}</span>`}
                        </div>
                        <div style="display:flex; flex-direction:column; gap:8px;">
                            <div class="order-receipt-card" style="background:rgba(15,23,42,0.7); border:1px solid rgba(59,130,246,0.3); border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center;">
                                <div>
                                    <span class="badge" style="background:#1d4ed8; color:#fff; font-size:0.75rem; margin-right:4px;">1차 LOC</span>
                                    <span style="font-size:0.82rem; color:#94a3b8;">시세 추종 0.5회분</span>
                                </div>
                                <div style="text-align:right;">
                                    <span style="font-size:1.05rem; font-weight:700; color:#60a5fa;">$${r.order_plan.order1.price.toFixed(2)}</span>
                                    <span style="font-size:0.85rem; color:#f8fafc; font-weight:600; margin-left:6px;">${r.order_plan.order1.shares}주</span>
                                    <div style="font-size:0.75rem; color:#64748b;">약 $${r.order_plan.order1.estimated_amount.toLocaleString()}</div>
                                </div>
                            </div>
                            <div class="order-receipt-card" style="background:rgba(15,23,42,0.7); border:1px solid rgba(56,189,248,0.3); border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center;">
                                <div>
                                    <span class="badge" style="background:#0284c7; color:#fff; font-size:0.75rem; margin-right:4px;">2차 LOC</span>
                                    <span style="font-size:0.82rem; color:#94a3b8;">별% 기준 0.5회분</span>
                                </div>
                                <div style="text-align:right;">
                                    <span style="font-size:1.05rem; font-weight:700; color:#38bdf8;">$${r.order_plan.order2.price.toFixed(2)}</span>
                                    <span style="font-size:0.85rem; color:#f8fafc; font-weight:600; margin-left:6px;">${r.order_plan.order2.shares}주</span>
                                    <div style="font-size:0.75rem; color:#64748b;">약 $${r.order_plan.order2.estimated_amount.toLocaleString()}</div>
                                </div>
                            </div>
                            ${r.order_plan.sell_order.shares > 0 ? `
                            <div class="order-receipt-card" style="background:rgba(15,23,42,0.7); border:1px solid rgba(239,68,68,0.3); border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center;">
                                <div>
                                    <span class="badge" style="background:#b91c1c; color:#fff; font-size:0.75rem; margin-right:4px;">전량 익절</span>
                                    <span style="font-size:0.82rem; color:#fca5a5;">지정가 (+10%)</span>
                                </div>
                                <div style="text-align:right;">
                                    <span style="font-size:1.05rem; font-weight:700; color:#f87171;">$${r.order_plan.sell_order.price.toFixed(2)}</span>
                                    <span style="font-size:0.85rem; color:#f8fafc; font-weight:600; margin-left:6px;">${r.order_plan.sell_order.shares}주</span>
                                    <div style="font-size:0.75rem; color:#64748b;">총 $${r.order_plan.sell_order.estimated_amount.toLocaleString()}</div>
                                </div>
                            </div>
                            ` : ''}
                        </div>
                        <!-- 오늘 밤 LOC 매수 체결 시 예상되는 보유 포지션 시뮬레이션 -->
                        ${(() => {
                            const curShares = Number(data.inputs.shares) || 0;
                            const curAvg = Number(data.inputs.avg_price) || 0;
                            const curCash = Number(data.inputs.cash) || 0;
                            const o1Shares = r.order_plan.order1.shares || 0;
                            const o1Amount = r.order_plan.order1.estimated_amount || 0;
                            const o2Shares = r.order_plan.order2.shares || 0;
                            const o2Amount = r.order_plan.order2.estimated_amount || 0;
                            
                            // 1차만 체결된 경우 vs 1+2차 모두 체결된 경우
                            const totShares1 = curShares + o1Shares;
                            const newAvg1 = totShares1 > 0 ? ((curShares * curAvg + o1Amount) / totShares1) : 0;
                            const remCash1 = Math.max(0, curCash - o1Amount);

                            const totSharesAll = curShares + o1Shares + o2Shares;
                            const newAvgAll = totSharesAll > 0 ? ((curShares * curAvg + o1Amount + o2Amount) / totSharesAll) : 0;
                            const remCashAll = Math.max(0, curCash - o1Amount - o2Amount);

                            return `
                            <div style="margin-top:10px; padding:10px 12px; background:rgba(15,23,42,0.85); border:1px dashed rgba(56,189,248,0.3); border-radius:6px; font-size:0.78rem; color:#cbd5e1; line-height:1.6;">
                                <div style="font-weight:700; color:#38bdf8; margin-bottom:4px;"> 오늘 밤 LOC 체결 시 포지션 예상</div>
                                <div>• <strong>1차만 체결 시:</strong> 총 ${totShares1}주 · 예상 평단 $${newAvg1.toFixed(2)} · 잔여 현금 $${remCash1.toLocaleString()}</div>
                                <div>• <strong>1·2차 모두 체결 시:</strong> 총 ${totSharesAll}주 · 예상 평단 $${newAvgAll.toFixed(2)} · 잔여 현금 $${remCashAll.toLocaleString()}</div>
                            </div>
                            `;
                        })()}
                    </div>
                    <!-- 무한매수 4.0 전용 40분할 진행 게이지 시각화 -->
                    <div style="margin-top:12px; background:rgba(15,23,42,0.6); border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:12px;">
                        <div style="display:flex; justify-content:space-between; font-size:0.82rem; margin-bottom:6px;">
                            <span style="color:#94a3b8;">40분할 사이클 진행도</span>
                            <span style="font-weight:700; color:#38bdf8;">${((Number(data.inputs.t)/Number(data.inputs.divisions))*100).toFixed(1)}% (T ${data.inputs.t}/${data.inputs.divisions})</span>
                        </div>
                        <div style="background:rgba(0,0,0,0.4); border-radius:6px; height:8px; width:100%; overflow:hidden;">
                            <div style="background:linear-gradient(90deg, #3b82f6, #38bdf8); height:100%; width:${Math.min(100, Math.max(3, (Number(data.inputs.t)/Number(data.inputs.divisions))*100))}%;"></div>
                        </div>
                        <div style="display:flex; justify-content:space-between; font-size:0.75rem; color:#64748b; margin-top:4px;">
                            <span>전반전 (T 0~20)</span>
                            <span>후반전 (T 21~38)</span>
                            <span>리버스 (T 39~40)</span>
                        </div>
                    </div>` : ''}
                    <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;">
                        <button class="btn-action" style="font-size:0.8rem; padding:6px 12px;" onclick="copyCalculatorResult(this, '무한매수 V4 참고 결과\\n- 종목: ${escapeHtml(data.ticker)}\\n- 상태: ${escapeHtml(r.phase)} (T ${escapeHtml(data.inputs.t)}/${escapeHtml(data.inputs.divisions)})\\n- 1회분 금액: $${Number(r.per_div_amount).toLocaleString()}\\n- 별 기준가: $${Number(r.star_level).toLocaleString()}\\n- 남은 분할: ${escapeHtml(r.remaining_divisions)}회\\n- 매수 참고: ${escapeHtml(r.buy_reference)}')"> 결과 복사</button>
                        <button class="btn-action" style="font-size:0.8rem; padding:6px 12px; background:rgba(245,158,11,0.15); border-color:#fbbf24; color:#fbbf24;" onclick="jumpToBacktestFromIb('${escapeHtml(data.ticker)}', '${escapeHtml(data.inputs.cash)}', '${escapeHtml(data.inputs.divisions)}')"> 이 설정으로 백테스팅 검증</button>
                    </div>
                    ${calculationEvidenceHtml(data, [priceEvidenceText('ib-price', data.ticker)])}
                    ${calculatorMessage(data)}`;
            } catch (err) {
                result.innerHTML = `<div style="color: #f87171; font-size: 0.88rem; padding: 4px 0;">계산 실패: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        async function runBacktestSimulation() {
            const result = document.getElementById('backtest-result');
            const ticker = document.getElementById('bt-ticker').value.trim().toUpperCase() || 'TQQQ';
            const cash = document.getElementById('bt-cash').value.trim() || '20000';
            const divisions = document.getElementById('bt-divisions').value;
            const period = document.getElementById('bt-period') ? document.getElementById('bt-period').value : '1y';
            const targetProfit = document.getElementById('bt-target-profit') ? document.getElementById('bt-target-profit').value : '0.10';

            result.style.display = 'block';
            result.textContent = `${ticker} 시세 데이터를 불러와 시뮬레이션 중입니다...`;
            try {
                const res = await fetch(`/api/investment/backtest?ticker=${encodeURIComponent(ticker)}&cash=${cash}&divisions=${divisions}&period=${period}&target_profit=${targetProfit}`);
                const data = await res.json();
                if (data.status !== 'success') throw new Error(data.message || '백테스팅 실패');

                const profitColor = data.total_return_pct >= 0 ? '#38bdf8' : '#f87171';
                
                // SVG 자산 성장 추이 미니 꺾은선 차트 및 인터랙티브 호버 점/툴팁 렌더링
                let chartSvg = '';
                if (data.equity_curve && data.equity_curve.length > 1) {
                    const curve = data.equity_curve;
                    const equities = curve.map(c => c.equity);
                    const minEq = Math.min(...equities) * 0.98;
                    const maxEq = Math.max(...equities) * 1.02;
                    const rangeEq = Math.max(1, maxEq - minEq);
                    const w = 480;
                    const h = 80;
                    const points = curve.map((c, i) => {
                        const x = (i / (curve.length - 1)) * w;
                        const y = h - ((c.equity - minEq) / rangeEq) * (h - 10) - 5;
                        return `${x.toFixed(1)},${y.toFixed(1)}`;
                    }).join(' ');

                    const dots = curve.map((c, i) => {
                        const x = (i / (curve.length - 1)) * w;
                        const y = h - ((c.equity - minEq) / rangeEq) * (h - 10) - 5;
                        return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5" fill="${profitColor}" opacity="0.85" style="cursor:pointer;" onclick="document.getElementById('bt-hover-info').textContent='${c.date} 평가액: $' + Number(${c.equity}).toLocaleString()" onmouseenter="document.getElementById('bt-hover-info').textContent='${c.date} 평가액: $' + Number(${c.equity}).toLocaleString()" onmouseleave="setTimeout(()=>{const el=document.getElementById('bt-hover-info');if(el&&el.textContent.includes('${c.date}'))el.textContent='포인트에 마우스나 손가락을 대면 해당 일자 평가액이 표시됩니다'},3000)"><title>${c.date}: $${c.equity.toLocaleString()}</title></circle>`;
                    }).join('');

                    const startEq = curve[0].equity;
                    const endEq = curve[curve.length - 1].equity;

                    chartSvg = `
                        <div style="margin-top:12px; background:rgba(15,23,42,0.6); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:10px 12px;">
                            <div style="display:flex; justify-content:space-between; font-size:0.75rem; color:#94a3b8; margin-bottom:6px;">
                                <span>자산 성장 추이 곡선</span>
                                <span style="color:#fbbf24; font-weight:600;">$${startEq.toLocaleString()}  $${endEq.toLocaleString()}</span>
                            </div>
                            <div id="bt-hover-info" style="font-size:0.76rem; color:#38bdf8; min-height:1.2rem; margin-bottom:4px; font-weight:500;">포인트에 마우스나 손가락을 대면 해당 일자 평가액이 표시됩니다</div>
                            <svg viewBox="0 0 ${w} ${h}" style="width:100%; height:75px; overflow:visible;">
                                <polyline fill="none" stroke="${profitColor}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${points}" />
                                ${dots}
                            </svg>
                            <div style="display:flex; justify-content:space-between; font-size:0.7rem; color:#64748b; margin-top:4px;">
                                <span>${curve[0].date}</span>
                                <span>${curve[Math.floor(curve.length / 2)].date}</span>
                                <span>${curve[curve.length - 1].date}</span>
                            </div>
                        </div>
                    `;
                }

                result.innerHTML = `
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-wrap:wrap; gap:6px;">
                        <div>
                            <div style="font-weight:700; color:#fbbf24; font-size:0.95rem;"> 백테스팅 결과 · ${escapeHtml(data.ticker)} (${data.period})</div>
                            <div style="display:flex; gap:6px; margin-top:4px;">
                                <span class="badge" style="background:rgba(59,130,246,0.15); color:#60a5fa; border:1px solid rgba(59,130,246,0.3); font-size:0.7rem;">${divisions}분할</span>
                                <span class="badge" style="background:rgba(16,185,129,0.15); color:#34d399; border:1px solid rgba(16,185,129,0.3); font-size:0.7rem;">목표 ${(Number(targetProfit)*100).toFixed(0)}% 익절</span>
                                <span class="badge" style="background:rgba(251,191,36,0.15); color:#fbbf24; border:1px solid rgba(251,191,36,0.3); font-size:0.7rem;">시작 $${Number(cash).toLocaleString()}</span>
                            </div>
                        </div>
                        <button id="btn-copy-backtest" class="btn-action" style="padding:4px 10px; font-size:0.75rem; background:rgba(251,191,36,0.15); border-color:#fbbf24; color:#fbbf24;" onclick="copyBacktestSummary('${escapeHtml(data.ticker)}', '${data.period}', ${data.final_equity}, ${data.total_return_pct}, ${data.completed_cycles}, ${data.max_drawdown_pct})"> 성과 요약 복사</button>
                    </div>
                    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(130px, 1fr)); gap:8px; margin-top:10px;">
                        <div style="background:rgba(0,0,0,0.3); padding:8px; border-radius:6px;">
                            <div style="font-size:0.75rem; color:#94a3b8;">최종 평가 자산</div>
                            <div style="font-size:1.1rem; font-weight:700; color:${profitColor};">$${data.final_equity.toLocaleString()}</div>
                        </div>
                        <div style="background:rgba(0,0,0,0.3); padding:8px; border-radius:6px;">
                            <div style="font-size:0.75rem; color:#94a3b8;">총 누적 수익률</div>
                            <div style="font-size:1.1rem; font-weight:700; color:${profitColor};">${data.total_return_pct > 0 ? '+' : ''}${data.total_return_pct}%</div>
                        </div>
                        <div style="background:rgba(0,0,0,0.3); padding:8px; border-radius:6px;">
                            <div style="font-size:0.75rem; color:#94a3b8;">10% 익절 사이클</div>
                            <div style="font-size:1.1rem; font-weight:700; color:#34d399;">${data.completed_cycles}회 완주</div>
                        </div>
                        <div style="background:rgba(0,0,0,0.3); padding:8px; border-radius:6px;">
                            <div style="font-size:0.75rem; color:#94a3b8;">최대 낙폭 (MDD)</div>
                            <div style="font-size:1.1rem; font-weight:700; color:#f87171;">-${data.max_drawdown_pct}%</div>
                        </div>
                    </div>
                    ${chartSvg}
                    ${data.recent_cycles && data.recent_cycles.length > 0 ? `
                        <div class="backtest-summary-accordion" style="margin-top:12px; background:rgba(15,23,42,0.5); border:1px solid rgba(255,255,255,0.08); border-radius:8px; overflow:hidden;">
                            <details style="cursor:pointer;">
                                <summary style="padding:10px 12px; font-size:0.82rem; font-weight:600; color:#38bdf8; outline:none; display:flex; justify-content:space-between; align-items:center;">
                                    <span> 완주 익절 사이클 상세 내역 (${data.recent_cycles.length}건)</span>
                                    <span style="font-size:0.75rem; color:#94a3b8;">열기/닫기 ▼</span>
                                </summary>
                                <div class="backtest-scroll-area" style="padding:0 12px 10px 12px; border-top:1px solid rgba(255,255,255,0.06); max-height:240px; overflow-y:auto; -webkit-overflow-scrolling:touch;">
                                    ${data.recent_cycles.map(c => `
                                        <div style="display:flex; justify-content:space-between; align-items:center; padding:6px 0; border-bottom:1px dashed rgba(255,255,255,0.05); font-size:0.78rem;">
                                            <div>
                                                <span style="color:#fbbf24; font-weight:600;">제${c.cycle}사이클</span>
                                                <span style="color:#94a3b8; margin-left:6px;">(${c.exit_date} 익절 · T ${c.t_reached})</span>
                                            </div>
                                            <div style="text-align:right;">
                                                <span style="color:#34d399; font-weight:700;">+$${Number(c.profit_usd).toLocaleString()}</span>
                                                <span style="color:#94a3b8; margin-left:4px;">(+${c.profit_pct}%)</span>
                                            </div>
                                        </div>
                                    `).join('')}
                                </div>
                            </details>
                        </div>
                    ` : ''}
                    <div style="margin-top:12px; font-size:0.84rem; line-height:1.6; color:#cbd5e1;">
                        <strong>현재 진행 사이클:</strong> ${data.current_holding.shares}주 보유 (평단가 $${data.current_holding.avg_price} / 현재가 $${data.current_holding.current_price})<br>
                        <strong>남은 대기 현금:</strong> $${data.current_holding.current_cash.toLocaleString()} (진행 T: ${data.current_holding.t_count}/${divisions})
                    </div>
                `;
            } catch (err) {
                result.innerHTML = `<div style="color: #f87171; font-size: 0.88rem; padding: 4px 0;">시뮬레이션 오류: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }

        async function calculateVr() {
            saveVrInputs();
            const result = document.getElementById('vr-result');
            const params = new URLSearchParams({
                tqqq_price: calculatorValue('vr-tqqq-price'), soxl_price: calculatorValue('vr-soxl-price'),
                tqqq_shares: calculatorValue('vr-tqqq-shares'), soxl_shares: calculatorValue('vr-soxl-shares'),
                cash: calculatorValue('vr-cash'), tqqq_vr: calculatorValue('vr-tqqq-value'), soxl_vr: calculatorValue('vr-soxl-value'),
            });
            result.style.display = 'block';
            result.textContent = '입력값으로 참고 계산 중입니다...';
            try {
                const res = await fetch(`/api/investment/vr?${params}`);
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || '계산을 완료하지 못했습니다.');
                const r = data.result;
                const actionEligible = data.action_eligible === true;
                const isBuy = r.signal === 'BUY';
                const isSell = r.signal === 'SELL';
                const sigColor = isBuy ? '#38bdf8' : (isSell ? '#f87171' : '#cbd5e1');
                const sigBg = isBuy ? 'rgba(56,189,248,0.15)' : (isSell ? 'rgba(248,113,113,0.15)' : 'rgba(148,163,184,0.15)');
                const sigBorder = isBuy ? 'rgba(56,189,248,0.3)' : (isSell ? 'rgba(248,113,113,0.3)' : 'rgba(148,163,184,0.3)');
                result.innerHTML = `
                    <div style="font-weight:700; color:#93c5fd;">참고 계산 완료 · VR 리밸런싱</div>
                    <div style="margin-top:8px; line-height:1.7;">
                        <span class="badge" style="background:${sigBg}; color:${sigColor}; border:1px solid ${sigBorder}; font-weight:600; margin-right:6px;">${escapeHtml(r.signal)}</span>
                        <span class="badge" style="background:rgba(148,163,184,0.15); color:#cbd5e1; border:1px solid rgba(148,163,184,0.3);">${escapeHtml(r.mode)}</span>
                    </div>
                    <div style="margin-top:8px; line-height:1.7;">
                    ${escapeHtml(r.reason)}<br>
                    참고 투입 현금: $${Number(r.cash_reference).toLocaleString()}</div>
                    <div style="margin-top:10px; padding:10px; background:rgba(15,23,42,0.6); border-radius:8px; border:1px solid rgba(255,255,255,0.06); font-size:.86rem; color:#e2e8f0; line-height:1.6;">
                        <span style="color:#38bdf8; font-weight:600;">이론 목표 수량:</span> TQQQ ${Number(r.tqqq_theoretical_target).toFixed(2)}주 · SOXL ${Number(r.soxl_theoretical_target).toFixed(2)}주
                    </div>
                    ${r.bands ? `
                    <div style="margin-top:12px; background:rgba(30,41,59,0.5); border:1px solid rgba(56,189,248,0.2); border-radius:8px; padding:12px;">
                        <div style="font-weight:700; color:#38bdf8; font-size:0.9rem; margin-bottom:8px;"> VR 5.0 풀 밴드 및 참고 계산</div>
                        <div style="font-size:0.84rem; line-height:1.7; color:#cbd5e1; margin-bottom:8px;">
                            <strong>총 평가 자산:</strong> $${r.evaluation.total_equity.toLocaleString()} (주식 $${r.evaluation.total_eval.toLocaleString()} + 현금 $${Number(data.inputs.cash).toLocaleString()})<br>
                            <strong>TQQQ 밴드:</strong> 최소 $${r.bands.tqqq.min.toLocaleString()} ~ 기준 $${r.bands.tqqq.target.toLocaleString()} ~ 최대 $${r.bands.tqqq.max.toLocaleString()} (현재 평가 $${r.evaluation.tqqq_eval.toLocaleString()})<br>
                            <strong>SOXL 밴드:</strong> 최소 $${r.bands.soxl.min.toLocaleString()} ~ 기준 $${r.bands.soxl.target.toLocaleString()} ~ 최대 $${r.bands.soxl.max.toLocaleString()} (현재 평가 $${r.evaluation.soxl_eval.toLocaleString()})
                        </div>

                        <!-- VR 5.0 시각화 밴드 게이지 (TQQQ / SOXL) -->
                        <div style="margin-top:10px; padding:10px; background:rgba(15,23,42,0.7); border-radius:6px;">
                            <div style="font-size:0.8rem; color:#94a3b8; margin-bottom:4px; display:flex; justify-content:space-between;">
                                <span>TQQQ 밴드 위치</span>
                                <span style="color:#38bdf8; font-weight:700;">$${r.evaluation.tqqq_eval.toLocaleString()} / $${r.bands.tqqq.target.toLocaleString()}</span>
                            </div>
                            <div style="position:relative; background:rgba(255,255,255,0.06); height:12px; border-radius:6px; overflow:hidden;">
                                <div style="position:absolute; left:20%; width:60%; height:100%; background:rgba(56,189,248,0.2); border-left:1px dashed #60a5fa; border-right:1px dashed #60a5fa;"></div>
                                <div style="position:absolute; left:${Math.min(95, Math.max(5, ((r.evaluation.tqqq_eval - r.bands.tqqq.min)/(r.bands.tqqq.max - r.bands.tqqq.min))*60 + 20))}%; width:8px; height:100%; background:#38bdf8; border-radius:4px; transform:translateX(-50%);"></div>
                            </div>
                            <div style="display:flex; justify-content:space-between; font-size:0.72rem; color:#64748b; margin-top:2px;">
                                <span>하단 $${r.bands.tqqq.min.toLocaleString()}</span>
                                <span>기준 V $${r.bands.tqqq.target.toLocaleString()}</span>
                                <span>상단 $${r.bands.tqqq.max.toLocaleString()}</span>
                            </div>

                            <div style="font-size:0.8rem; color:#94a3b8; margin-top:10px; margin-bottom:4px; display:flex; justify-content:space-between;">
                                <span>SOXL 밴드 위치</span>
                                <span style="color:#38bdf8; font-weight:700;">$${r.evaluation.soxl_eval.toLocaleString()} / $${r.bands.soxl.target.toLocaleString()}</span>
                            </div>
                            <div style="position:relative; background:rgba(255,255,255,0.06); height:12px; border-radius:6px; overflow:hidden;">
                                <div style="position:absolute; left:20%; width:60%; height:100%; background:rgba(56,189,248,0.2); border-left:1px dashed #60a5fa; border-right:1px dashed #60a5fa;"></div>
                                <div style="position:absolute; left:${Math.min(95, Math.max(5, ((r.evaluation.soxl_eval - r.bands.soxl.min)/(r.bands.soxl.max - r.bands.soxl.min))*60 + 20))}%; width:8px; height:100%; background:#38bdf8; border-radius:4px; transform:translateX(-50%);"></div>
                            </div>
                            <div style="display:flex; justify-content:space-between; font-size:0.72rem; color:#64748b; margin-top:2px;">
                                <span>하단 $${r.bands.soxl.min.toLocaleString()}</span>
                                <span>기준 V $${r.bands.soxl.target.toLocaleString()}</span>
                                <span>상단 $${r.bands.soxl.max.toLocaleString()}</span>
                            </div>
                        </div>

                        <div style="padding-top:10px; margin-top:10px; border-top:1px solid rgba(255,255,255,0.08);">
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; flex-wrap:wrap; gap:6px;">
                                <div style="font-weight:700; color:#38bdf8; font-size:0.9rem;"> 이론 수량 참고</div>
                                ${actionEligible ? `<div style="display:flex; gap:6px;">
                                    <button id="btn-copy-vr-plan" class="btn-action" style="padding:4px 10px; font-size:0.75rem; background:rgba(56,189,248,0.15); border-color:#38bdf8; color:#38bdf8;" onclick="copyVrOrderPlan('${r.orders.tqqq.action}', ${r.orders.tqqq.price.toFixed(2)}, ${r.orders.tqqq.shares}, ${r.orders.tqqq.amount}, '${r.orders.soxl.action}', ${r.orders.soxl.price.toFixed(2)}, ${r.orders.soxl.shares}, ${r.orders.soxl.amount})"> 복사</button>
                                    <button id="btn-tg-vr-plan" class="btn-action" style="padding:4px 10px; font-size:0.75rem; background:rgba(59,130,246,0.15); border-color:rgba(96,165,250,0.4); color:#60a5fa;" onclick="sendVrOrderPlanToTelegram('${r.orders.tqqq.action}', ${r.orders.tqqq.price.toFixed(2)}, ${r.orders.tqqq.shares}, ${r.orders.tqqq.amount}, '${r.orders.soxl.action}', ${r.orders.soxl.price.toFixed(2)}, ${r.orders.soxl.shares}, ${r.orders.soxl.amount})">텔레그램 전송</button>
                                </div>` : `<span style="font-size:.75rem;color:#f0cf8c;">${escapeHtml(data.action_block_reason || '실제 잔고 확인 전 참고 계산입니다.')}</span>`}
                            </div>
                            <div style="display:flex; flex-direction:column; gap:8px;">
                                <div class="order-receipt-card" style="background:rgba(15,23,42,0.7); border:1px solid ${r.orders.tqqq.shares > 0 ? (r.orders.tqqq.action==='BUY'?'rgba(59,130,246,0.4)':'rgba(239,68,68,0.4)') : 'rgba(255,255,255,0.08)'}; border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center;">
                                    <div>
                                        <span class="badge" style="background:${r.orders.tqqq.shares > 0 ? (r.orders.tqqq.action==='BUY'?'#1d4ed8':'#b91c1c') : '#475569'}; color:#fff; font-size:0.75rem; margin-right:4px;">TQQQ ${r.orders.tqqq.shares > 0 ? (r.orders.tqqq.action==='BUY'?'매수':'매도') : '유지'}</span>
                                        <span style="font-size:0.82rem; color:#94a3b8;">${r.orders.tqqq.shares > 0 ? (r.orders.tqqq.action==='BUY'?'하단 밴드 이탈 진입':'상단 밴드 돌파 익절') : '밴드 내 적정 범위'}</span>
                                    </div>
                                    <div style="text-align:right;">
                                        ${r.orders.tqqq.shares > 0 ? `
                                        <span style="font-size:1.05rem; font-weight:700; color:${r.orders.tqqq.action==='BUY'?'#60a5fa':'#f87171'};">$${r.orders.tqqq.price.toFixed(2)}</span>
                                        <span style="font-size:0.85rem; color:#f8fafc; font-weight:600; margin-left:6px;">${r.orders.tqqq.shares}주</span>
                                        <div style="font-size:0.75rem; color:#64748b;">약 $${r.orders.tqqq.amount.toLocaleString()}</div>
                                        ` : `
                                        <span style="font-size:0.9rem; font-weight:600; color:#94a3b8;">관망 (0주)</span>
                                        `}
                                    </div>
                                </div>
                                <div class="order-receipt-card" style="background:rgba(15,23,42,0.7); border:1px solid ${r.orders.soxl.shares > 0 ? (r.orders.soxl.action==='BUY'?'rgba(56,189,248,0.4)':'rgba(239,68,68,0.4)') : 'rgba(255,255,255,0.08)'}; border-radius:6px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center;">
                                    <div>
                                        <span class="badge" style="background:${r.orders.soxl.shares > 0 ? (r.orders.soxl.action==='BUY'?'#0284c7':'#b91c1c') : '#475569'}; color:#fff; font-size:0.75rem; margin-right:4px;">SOXL ${r.orders.soxl.shares > 0 ? (r.orders.soxl.action==='BUY'?'매수':'매도') : '유지'}</span>
                                        <span style="font-size:0.82rem; color:#94a3b8;">${r.orders.soxl.shares > 0 ? (r.orders.soxl.action==='BUY'?'하단 밴드 이탈 진입':'상단 밴드 돌파 익절') : '밴드 내 적정 범위'}</span>
                                    </div>
                                    <div style="text-align:right;">
                                        ${r.orders.soxl.shares > 0 ? `
                                        <span style="font-size:1.05rem; font-weight:700; color:${r.orders.soxl.action==='BUY'?'#38bdf8':'#f87171'};">$${r.orders.soxl.price.toFixed(2)}</span>
                                        <span style="font-size:0.85rem; color:#f8fafc; font-weight:600; margin-left:6px;">${r.orders.soxl.shares}주</span>
                                        <div style="font-size:0.75rem; color:#64748b;">약 $${r.orders.soxl.amount.toLocaleString()}</div>
                                        ` : `
                                        <span style="font-size:0.9rem; font-weight:600; color:#94a3b8;">관망 (0주)</span>
                                        `}
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>` : ''}
                    <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;">
                        <button class="btn-action" style="font-size:0.8rem; padding:6px 12px;" onclick="copyCalculatorResult(this, 'VR 리밸런싱 참고 결과\\n- 시그널: ${escapeHtml(r.signal)} (${escapeHtml(r.mode)})\\n- 사유: ${escapeHtml(r.reason)}\\n- 참고 투입 현금: $${Number(r.cash_reference).toLocaleString()}\\n- TQQQ 이론 목표: ${Number(r.tqqq_theoretical_target).toFixed(2)}주\\n- SOXL 이론 목표: ${Number(r.soxl_theoretical_target).toFixed(2)}주')"> 결과 복사</button>
                        <button class="btn-action" style="font-size:0.8rem; padding:6px 12px; background:rgba(16,185,129,0.15); border-color:#34d399; color:#34d399;" onclick="jumpToPortfolioFromVr('${escapeHtml(data.inputs.cash)}', '${escapeHtml(data.inputs.tqqq_shares)}', '${escapeHtml(data.inputs.tqqq_price)}', '${escapeHtml(data.inputs.soxl_shares)}', '${escapeHtml(data.inputs.soxl_price)}', {beforeCash:Number(data.inputs.cash)||0, beforeTShares:Number(data.inputs.tqqq_shares)||0, beforeSShares:Number(data.inputs.soxl_shares)||0, afterCash:Math.round(((Number(data.inputs.cash)||0)-(r.orders.tqqq.action==='BUY'?r.orders.tqqq.amount:(r.orders.tqqq.action==='SELL'?-r.orders.tqqq.amount:0))-(r.orders.soxl.action==='BUY'?r.orders.soxl.amount:(r.orders.soxl.action==='SELL'?-r.orders.soxl.amount:0)))*100)/100, afterTShares:(Number(data.inputs.tqqq_shares)||0)+(r.orders.tqqq.action==='BUY'?r.orders.tqqq.shares:(r.orders.tqqq.action==='SELL'?-r.orders.tqqq.shares:0)), afterSShares:(Number(data.inputs.soxl_shares)||0)+(r.orders.soxl.action==='BUY'?r.orders.soxl.shares:(r.orders.soxl.action==='SELL'?-r.orders.soxl.shares:0))})"> 포트폴리오 비중 차트로 보기</button>
                    </div>
                    ${calculationEvidenceHtml(data, [priceEvidenceText('vr-tqqq-price', 'TQQQ'), priceEvidenceText('vr-soxl-price', 'SOXL')])}
                    ${calculatorMessage(data)}`;
            } catch (err) {
                result.innerHTML = `<div style="color: #f87171; font-size: 0.88rem; padding: 4px 0;">계산 실패: ${escapeHtml(friendlyErrMsg(err))}</div>`;
            }
        }