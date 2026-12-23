/* ===== app-invest-portfolio.js — 투자 내비게이션·IB 티커·계산기·야간주문·계좌/포트폴리오 배분
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */
        function switchInvestSubTab(sub, el) {
            document.querySelectorAll('#tab-investment button.pill-btn').forEach(b => {
                if (b.id && b.id.startsWith('subtab-btn-')) b.classList.remove('active');
            });
            if (el) el.classList.add('active');

            document.getElementById('invest-subview-chabun').style.display = sub === 'chabun' ? 'block' : 'none';
            const channelsView = document.getElementById('invest-subview-channels');
            if (channelsView) channelsView.style.display = sub === 'channels' ? 'block' : 'none';
            document.getElementById('invest-subview-gten').style.display = sub === 'gten' ? 'block' : 'none';
            const jasanView = document.getElementById('invest-subview-jasan');
            if (jasanView) jasanView.style.display = sub === 'jasan' ? 'block' : 'none';
            document.getElementById('invest-subview-search').style.display = sub === 'search' ? 'block' : 'none';
            document.getElementById('invest-subview-infinite').style.display = sub === 'infinite' ? 'block' : 'none';
            document.getElementById('invest-subview-vr').style.display = sub === 'vr' ? 'block' : 'none';
            const btView = document.getElementById('invest-subview-backtest');
            if (btView) btView.style.display = sub === 'backtest' ? 'block' : 'none';
            const pfView = document.getElementById('invest-subview-portfolio');
            if (pfView) pfView.style.display = sub === 'portfolio' ? 'block' : 'none';
            const toolsView = document.getElementById('invest-subview-tools');
            if (toolsView) toolsView.style.display = sub === 'tools' ? 'block' : 'none';
            const compoundView = document.getElementById('invest-subview-compound');
            if (compoundView) compoundView.style.display = sub === 'compound' ? 'block' : 'none';
            const knowledgeView = document.getElementById('invest-subview-knowledge');
            if (knowledgeView) knowledgeView.style.display = sub === 'knowledge' ? 'block' : 'none';
            const alertsView = document.getElementById('invest-subview-alerts');
            if (alertsView) alertsView.style.display = sub === 'alerts' ? 'block' : 'none';
            const validationView = document.getElementById('invest-subview-validation');
            if (validationView) validationView.style.display = sub === 'validation' ? 'block' : 'none';
            const workflowView = document.getElementById('invest-subview-workflow');
            if (workflowView) workflowView.style.display = sub === 'workflow' ? 'block' : 'none';

            if (sub === 'chabun') loadChabunCycles('');
            if (sub === 'channels') loadInvestmentChannels();
            if (sub === 'gten') loadGtenMaterials();
            if (sub === 'jasan') loadJasanjegopMaterials();
            if (sub === 'infinite') {
                restoreInfiniteInputs();
                const currentPrice = calculatorValue('ib-price');
                if (!currentPrice || Number(currentPrice) <= 0) {
                    loadMarketThermometer().finally(() => loadLatestClose('ib-ticker', 'ib-price', 'infinite-price-asof'));
                } else {
                    loadMarketThermometer();
                }
                updateIbSummaryCards();
            }
            if (sub === 'vr') {
                restoreVrInputs();
                switchVrMode('embed');
            }
            if (sub === 'portfolio') {
                loadPortfolioAllocation();
            }
            if (sub === 'compound') {
                onCompoundTabSwitch();
            }
            if (sub === 'knowledge') {
                onKnowledgeTabSwitch();
            }
            if (sub === 'alerts') {
                loadInvestmentAlertSettings();
            }
        }

        function primaryNavButton(name) {
            const key = name === 'investment' ? 'invest' : name === 'learning' ? 'study' : name;
            return document.querySelector(`.app-tabs .app-tab[data-nav="${key}"]`);
        }

        // 상단 통합 메뉴 한 즐만 쓸어준다 (하단 네비바 폐기, 2026-12-11)
        function markMainNav(tabId, el) {
            const items = document.querySelectorAll('.app-tabs .app-tab');
            if (!items.length) return;
            let target = null;
            if (el && el.classList && el.classList.contains('app-tab')) {
                target = el;
            } else {
                const key = (tabId === 'tab-charts' || tabId === 'tab-investment' || tabId === 'tab-vision') ? 'invest' : 'home';
                target = document.querySelector(`.app-tabs .app-tab[data-nav="${key}"]`);
            }
            items.forEach(a => a.classList.toggle('active', a === target));
        }

        // 메인 메뉴 '투자'는 별도 페이지가 아니라 이 화면의 투자 탭으로 이동한다.
        function navTo(dest) {
            if (dest === 'invest') {
                openInvestment('charts');
                return false;
            }
            return true;
        }

        function setShortcutActive(ids, activeId) {
            ids.forEach(id => {
                const button = document.getElementById(id);
                if (!button || !button.classList) return;
                button.classList.toggle('active', id === activeId);
            });
        }

        function updateInvestmentShortcut(destination) {
            setShortcutActive([
                'investment-shortcut-charts',
                'investment-shortcut-infinite',
                'investment-shortcut-vr'
            ], `investment-shortcut-${destination}`);
        }

        function updateLearningShortcut(destination) {
            const target = destination === 'nas' ? 'nas' : destination === 'research' ? 'research' : 'textbooks';
            setShortcutActive(
                ['learning-shortcut-textbooks', 'learning-shortcut-research', 'learning-shortcut-nas'],
                `learning-shortcut-${target}`
            );
            setShortcutActive(
                ['learning-shortcut-textbooks-nas', 'learning-shortcut-research-nas', 'learning-shortcut-nas-nas'],
                `learning-shortcut-${target === 'nas' ? 'nas-nas' : `${target}-nas`}`
            );
        }

        function openInvestment(destination = 'charts', navButton = null) {
            const target = destination === 'charts' ? 'tab-charts' : 'tab-investment';
            switchTab(target, navButton || primaryNavButton('investment'));
            if (destination !== 'charts') {
                const subview = destination === 'research' ? 'chabun' : destination;
                switchInvestSubTab(subview, document.getElementById(`subtab-btn-${subview}`));
                loadMarketThermometer();
            }
            updateInvestmentShortcut(destination);
        }

        function openLearning(destination = 'textbooks', navButton = null) {
            const target = destination === 'nas' ? 'tab-nas' : destination === 'research' ? 'tab-investment' : 'tab-textbooks';
            switchTab(target, navButton || primaryNavButton('learning'));
            if (destination === 'research') {
                switchInvestSubTab('chabun', document.getElementById('subtab-btn-chabun'));
                loadMarketThermometer();
            }
            updateLearningShortcut(destination);
        }

        function setIbTicker(ticker, el) {
            const input = document.getElementById('ib-ticker');
            if (input) input.value = ticker;
            if (el) {
                el.parentElement.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                el.classList.add('active');
            }
            loadLatestClose('ib-ticker', 'ib-price', 'infinite-price-asof');
        }

        function jumpToBacktestFromIb(ticker, cash, divisions) {
            const btTicker = document.getElementById('bt-ticker');
            const btCash = document.getElementById('bt-cash');
            const btDivisions = document.getElementById('bt-divisions');
            if (btTicker && ticker) btTicker.value = ticker;
            if (btCash && cash) btCash.value = cash;
            if (btDivisions && divisions) btDivisions.value = divisions;
            switchInvestSubTab('backtest', document.getElementById('subtab-btn-backtest'));
            runBacktestSimulation();
        }

        let vrSimulatedPlan = null;

        function jumpToPortfolioFromVr(cash, tShares, tPrice, sShares, sPrice, orderPlanJson) {
            const pfCash = document.getElementById('pf-cash');
            const pfTShares = document.getElementById('pf-tqqq-shares');
            const pfTPrice = document.getElementById('pf-tqqq-price');
            const pfSShares = document.getElementById('pf-soxl-shares');
            const pfSPrice = document.getElementById('pf-soxl-price');
            if (pfCash && cash) pfCash.value = cash;
            if (pfTShares && tShares) pfTShares.value = tShares;
            if (pfTPrice && tPrice) pfTPrice.value = tPrice;
            if (pfSShares && sShares) pfSShares.value = sShares;
            if (pfSPrice && sPrice) pfSPrice.value = sPrice;
            
            if (orderPlanJson) {
                try {
                    vrSimulatedPlan = typeof orderPlanJson === 'string' ? JSON.parse(orderPlanJson) : orderPlanJson;
                } catch (_) {
                    vrSimulatedPlan = null;
                }
            } else {
                vrSimulatedPlan = null;
            }

            const simBanner = document.getElementById('pf-sim-banner');
            if (simBanner) {
                if (vrSimulatedPlan) {
                    simBanner.style.display = 'block';
                } else {
                    simBanner.style.display = 'none';
                }
            }

            switchInvestSubTab('portfolio', document.getElementById('subtab-btn-portfolio'));
            if (typeof renderPortfolioAllocation === 'function') {
                renderPortfolioAllocation();
            }
        }

        function applyVrPlanToPortfolio(apply = true) {
            if (!vrSimulatedPlan) return;
            const pfCash = document.getElementById('pf-cash');
            const pfTShares = document.getElementById('pf-tqqq-shares');
            const pfSShares = document.getElementById('pf-soxl-shares');

            if (apply) {
                if (pfCash) pfCash.value = Math.max(0, vrSimulatedPlan.afterCash);
                if (pfTShares) pfTShares.value = Math.max(0, vrSimulatedPlan.afterTShares);
                if (pfSShares) pfSShares.value = Math.max(0, vrSimulatedPlan.afterSShares);
            } else {
                if (pfCash) pfCash.value = Math.max(0, vrSimulatedPlan.beforeCash);
                if (pfTShares) pfTShares.value = Math.max(0, vrSimulatedPlan.beforeTShares);
                if (pfSShares) pfSShares.value = Math.max(0, vrSimulatedPlan.beforeSShares);
            }
            renderPortfolioAllocation();
        }

        function calculatorValue(id) {
            return document.getElementById(id)?.value?.trim() || '';
        }

        function calculatorMessage(data) {
            const warnings = (data.warnings || []).map(escapeHtml).map(t => `<li>${t}</li>`).join('');
            return warnings ? `<ul style="margin:10px 0 0; padding-left:18px; color:var(--text-muted);">${warnings}</ul>` : '';
        }

        // 가격을 자동으로 채운 경우에만 출처·기준일을 결과에 남긴다.
        // 사용자가 값을 고치면 자동 조회 근거를 즉시 무효화한다.
        const calculatorPriceEvidence = {};

        function rememberPriceEvidence(inputId, ticker, date, price) {
            calculatorPriceEvidence[inputId] = {
                ticker: String(ticker || '').toUpperCase(),
                date: String(date || ''),
                price: Number(price),
            };
        }

        function priceEvidenceText(inputId, ticker) {
            const input = document.getElementById(inputId);
            const evidence = calculatorPriceEvidence[inputId];
            const samePrice = evidence && Number.isFinite(Number(input?.value))
                && Number(input.value) === evidence.price;
            if (samePrice && evidence.ticker === String(ticker || '').toUpperCase() && evidence.date) {
                return `${escapeHtml(evidence.ticker)}: 최근 일봉 종가 · 기준일 ${escapeHtml(evidence.date)} (최근 거래일 기준)`;
            }
            return `${escapeHtml(String(ticker || '').toUpperCase())}: 직접 입력 가격 · 기준일 미확인`;
        }

        function calculationEvidenceHtml(data, priceLines) {
            const computedAt = data.input_as_of ? new Date(data.input_as_of).toLocaleString('ko-KR') : '계산 시각 미확인';
            return `<div style="margin-top:10px; padding:10px; background:rgba(251,191,36,0.08); border:1px solid rgba(251,191,36,0.24); border-radius:8px; font-size:.82rem; color:#fde68a; line-height:1.6;">
                <strong>계산 기준</strong><br>${priceLines.map(escapeHtml).join('<br>')}<br>값 출처: ${escapeHtml(data.source || '사용자 입력')} · 계산 시각: ${escapeHtml(computedAt)}
            </div>`;
        }

        let homeNightOrderSummary = { infiniteText: '', vrText: '' };

        function toggleHomeNightSettings() {
            const panel = document.getElementById('home-night-settings-panel');
            if (!panel) return;
            const isHidden = panel.style.display === 'none';
            panel.style.display = isHidden ? 'block' : 'none';
            if (isHidden) {
                try {
                    const ib = JSON.parse(localStorage.getItem('hermes_infinite_inputs') || '{}');
                    const vr = JSON.parse(localStorage.getItem('hermes_vr_inputs') || '{}');
                    document.getElementById('h-cfg-ib-cash').value = ib.cash || '';
                    document.getElementById('h-cfg-ib-shares').value = ib.shares || '';
                    document.getElementById('h-cfg-ib-avg').value = ib.avgPrice || '';
                    document.getElementById('h-cfg-ib-t').value = ib.t !== undefined ? ib.t : '';
                    document.getElementById('h-cfg-vr-val').value = vr.tqqqValue || '';
                    document.getElementById('h-cfg-vr-cash').value = vr.cash || '';
                } catch (_) {}
            }
        }

        function saveHomeNightSettings() {
            try {
                let ib = JSON.parse(localStorage.getItem('hermes_infinite_inputs') || '{}');
                let vr = JSON.parse(localStorage.getItem('hermes_vr_inputs') || '{}');
                const cash = document.getElementById('h-cfg-ib-cash').value.trim();
                const shares = document.getElementById('h-cfg-ib-shares').value.trim();
                const avgPrice = document.getElementById('h-cfg-ib-avg').value.trim();
                const t = document.getElementById('h-cfg-ib-t').value.trim();
                const vrVal = document.getElementById('h-cfg-vr-val').value.trim();
                const vrCash = document.getElementById('h-cfg-vr-cash').value.trim();

                if (cash) ib.cash = cash;
                if (shares) ib.shares = shares;
                if (avgPrice) ib.avgPrice = avgPrice;
                if (t) ib.t = t;
                if (vrVal) vr.tqqqValue = vrVal;
                if (vrCash) vr.cash = vrCash;

                localStorage.setItem('hermes_infinite_inputs', JSON.stringify(ib));
                localStorage.setItem('hermes_vr_inputs', JSON.stringify(vr));
                toggleHomeNightSettings();
                loadHomeNightOrders();
            } catch (_) {}
        }

        async function loadHomeNightOrders() {
            const ibBox = document.getElementById('home-infinite-order-box');
            const vrBox = document.getElementById('home-vr-order-box');
            if (!ibBox && !vrBox) return;

            // 로컬 저장소에 저장된 사용자 포지션이 있으면 우선 반영, 없으면 기본값 사용
            let ibSaved = {};
            let vrSaved = {};
            try {
                ibSaved = JSON.parse(localStorage.getItem('hermes_infinite_inputs') || '{}');
            } catch (_) {}
            try {
                vrSaved = JSON.parse(localStorage.getItem('hermes_vr_inputs') || '{}');
            } catch (_) {}

            // 1. 무한매수 실전 주문 요약 비동기 로드
            if (ibBox) {
                const hasInfiniteInputs = ['cash', 'shares', 'avgPrice', 't'].every(key => Number(ibSaved[key]) >= 0)
                    && Number(ibSaved.cash) > 0 && Number(ibSaved.avgPrice) > 0;
                if (!hasInfiniteInputs) {
                    ibBox.textContent = '계산 결과가 없습니다. 주문 금액·보유 수량·평균단가·현재 회차를 확인한 뒤 계산하세요.';
                } else try {
                    const params = new URLSearchParams({
                        ticker: ibSaved.ticker || 'TQQQ',
                        divisions: ibSaved.divisions || '40',
                        cash: ibSaved.cash,
                        shares: ibSaved.shares,
                        avg_price: ibSaved.avgPrice,
                        price: ibSaved.price || '',
                        t: ibSaved.t
                    });
                    const res = await fetch(`/api/investment/infinite-buy?${params}`);
                    const data = await res.json();
                    if (data.result && data.result.order_plan) {
                        const op = data.result.order_plan;
                        const tTicker = escapeHtml(data.ticker || 'TQQQ');
                        homeNightOrderSummary.infiniteText = `[${tTicker} 무한매수 4.0 주문]\n- 1차 LOC: $${op.order1.price.toFixed(2)} (${op.order1.shares}주)\n- 2차 LOC: $${op.order2.price.toFixed(2)} (${op.order2.shares}주)\n- 익절 지정가: $${op.sell_order.price.toFixed(2)} (${op.sell_order.shares}주 전량)`;
                        ibBox.innerHTML = `
                            <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
                                <span class="badge" style="background:#1d4ed8; color:#fff; font-size:0.72rem;">1차 LOC</span>
                                <span style="font-weight:700; color:#60a5fa;">$${op.order1.price.toFixed(2)} · ${op.order1.shares}주</span>
                            </div>
                            <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
                                <span class="badge" style="background:#0284c7; color:#fff; font-size:0.72rem;">2차 LOC</span>
                                <span style="font-weight:700; color:#38bdf8;">$${op.order2.price.toFixed(2)} · ${op.order2.shares}주</span>
                            </div>
                            <div style="display:flex; justify-content:space-between; font-size:0.75rem; color:#fca5a5; margin-top:4px; border-top:1px dashed rgba(255,255,255,0.08); padding-top:4px;">
                                <span>익절 지정가 (+10%)</span>
                                <span>$${op.sell_order.price.toFixed(2)} · ${op.sell_order.shares}주 전량</span>
                            </div>
                        `;
                    } else {
                        ibBox.textContent = '주문 플랜을 불러오지 못했습니다.';
                    }
                } catch (_) {
                    ibBox.textContent = '시세 확인 중입니다.';
                }
            }

            // 2. VR 5.0 리밸런싱 주문 요약 비동기 로드
            if (vrBox) {
                const hasVrInputs = Number(vrSaved.tqqqShares) >= 0 && Number(vrSaved.tqqqValue) > 0 && Number(vrSaved.cash) >= 0;
                if (!hasVrInputs) {
                    vrBox.textContent = '계산 결과가 없습니다. 보유 수량·기준 V·주문 가능 현금을 확인한 뒤 밴드를 계산하세요.';
                } else try {
                    const vrTicker = 'TQQQ';
                    const vrShares = vrSaved.tqqqShares;
                    const vrVal = vrSaved.tqqqValue;
                    const vrCash = vrSaved.cash;
                    const res = await fetch(`/api/investment/vr-visual?ticker=${vrTicker}&shares=${vrShares}&v_val=${vrVal}&cash=${vrCash}`);
                    const data = await res.json();
                    if (data.status === 'success') {
                        const ord = data.order || {};
                        const actColor = ord.action === 'BUY' ? '#60a5fa' : (ord.action === 'SELL' ? '#f87171' : '#34d399');
                        const actBg = ord.action === 'BUY' ? 'rgba(59,130,246,0.2)' : (ord.action === 'SELL' ? 'rgba(239,68,68,0.2)' : 'rgba(16,185,129,0.2)');
                        const actStr = ord.action === 'BUY' ? '매수 권고' : (ord.action === 'SELL' ? '매도/익절 권고' : '안전 유지');

                        const vrActionDesc = ord.shares > 0 ? `${ord.shares}주 ${ord.action === 'BUY' ? '매수' : '매도'} (약 $${ord.amount.toLocaleString()})` : '추가 주문 없이 포지션 유지';
                        homeNightOrderSummary.vrText = `[TQQQ VR 5.0 리밸런싱 주문]\n- 권고: ${actStr}\n- 주문: ${vrActionDesc}\n- 기준 V: $${data.v_val.toLocaleString()} (다음 V: $${data.next_v.toLocaleString()})`;

                        vrBox.innerHTML = `
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                                <span style="font-size:0.75rem; color:var(--text-muted);">현재 평가 $${data.current_eval.toLocaleString()}</span>
                                <span class="badge" style="background:${actBg}; color:${actColor}; font-weight:700; font-size:0.72rem;">${actStr}</span>
                            </div>
                            <div style="font-size:0.95rem; font-weight:700; color:#f8fafc; margin:4px 0;">
                                ${vrActionDesc}
                            </div>
                            <div style="font-size:0.74rem; color:#94a3b8; display:flex; justify-content:space-between; border-top:1px dashed rgba(255,255,255,0.08); padding-top:4px; margin-top:4px;">
                                <span>기준 V: $${data.v_val.toLocaleString()}</span>
                                <span>2주 뒤 목표 V: $${data.next_v.toLocaleString()}</span>
                            </div>
                        `;
                    } else {
                        vrBox.textContent = 'VR 데이터를 불러오지 못했습니다.';
                    }
                } catch (_) {
                    vrBox.textContent = 'VR 밴드 확인 중입니다.';
                }
            }

            updateUsMarketTimerBadge();
        }

        function getAllNightOrdersText() {
            let text = ` [오늘 밤 미국장 실전 주문 요약 — 헤르메스]\n\n`;
            if (homeNightOrderSummary.infiniteText) {
                text += `${homeNightOrderSummary.infiniteText}\n\n`;
            }
            if (homeNightOrderSummary.vrText) {
                text += `${homeNightOrderSummary.vrText}\n\n`;
            }
            text += `헤르메스 웹 대시보드 (포트 8082)`;
            return text;
        }

        function copyAllNightOrders() {
            const text = getAllNightOrdersText();
            const btn = document.getElementById("btn-copy-home-night");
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

        async function sendAllNightOrdersToTelegram() {
            const text = getAllNightOrdersText();
            const btn = document.getElementById("btn-tg-home-night");
            if (btn) {
                btn.disabled = true;
                btn.textContent = "전송 중…";
            }
            try {
                const res = await fetch('/api/strategy/send_telegram', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        ticker: '오늘 밤 실전 주문',
                        text: text,
                        send_pdf: false
                    })
                });
                const data = await res.json();
                if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
                if (btn) {
                    btn.textContent = "알림 전송 완료";
                    btn.style.color = "#34d399";
                    btn.style.borderColor = "#34d399";
                    setTimeout(() => {
                        btn.textContent = "텔레그램으로 알림 받기";
                        btn.style.color = "#93c5fd";
                        btn.style.borderColor = "#60a5fa";
                        btn.disabled = false;
                    }, 2500);
                }
            } catch (err) {
                if (btn) {
                    btn.textContent = "전송 실패";
                    btn.style.color = "#f87171";
                    btn.style.borderColor = "#f87171";
                    setTimeout(() => {
                        btn.textContent = "텔레그램으로 알림 받기";
                        btn.style.color = "#93c5fd";
                        btn.style.borderColor = "#60a5fa";
                        btn.disabled = false;
                    }, 2500);
                }
            }
        }

        async function updateUsMarketTimerBadge() {
            const badge = document.getElementById('home-market-timer-badge');
            if (!badge) return;
            // 서버의 NYSE 정규 휴장·조기 폐장 규칙을 우선 사용한다.
            // 네트워크 오류 때만 아래의 최소 주말/시간 표시로 후퇴한다.
            try {
                const response = await fetch('/api/home/market-session', { cache: 'no-store' });
                const session = await response.json();
                if (response.ok && session?.status) {
                    let label = session.label || '미국장 상태 확인';
                    const target = session.status === 'PREOPEN' ? session.opens_at : (session.status === 'OPEN' ? session.closes_at : null);
                    if (target) {
                        const minutes = Math.max(0, Math.ceil((Date.parse(target) - Date.now()) / 60000));
                        label += ` · ${session.status === 'PREOPEN' ? '개장' : '마감'} ${Math.floor(minutes / 60)}시간 ${minutes % 60}분 전`;
                    }
                    if (session.early_close) label += ' · 조기 폐장일';
                    badge.textContent = label;
                    badge.style.background = session.status === 'OPEN' ? 'rgba(16,185,129,.15)' : (session.status === 'PREOPEN' ? 'rgba(251,191,36,.15)' : 'rgba(148,163,184,.15)');
                    badge.style.color = session.status === 'OPEN' ? '#34d399' : (session.status === 'PREOPEN' ? '#fbbf24' : '#94a3b8');
                    return;
                }
            } catch (_) {}
            const now = new Date();
            // 뉴욕 시간 (UTC-5 EST / UTC-4 EDT)
            const nyFormatter = new Intl.DateTimeFormat('en-US', {
                timeZone: 'America/New_York',
                hour12: false,
                weekday: 'short',
                year: 'numeric',
                month: 'numeric',
                day: 'numeric',
                hour: 'numeric',
                minute: 'numeric',
                second: 'numeric'
            });
            const parts = nyFormatter.formatToParts(now).reduce((acc, p) => { acc[p.type] = p.value; return acc; }, {});
            const dayOfWeek = parts.weekday; // Mon, Tue, ... Sun
            const hour = parseInt(parts.hour, 10);
            const minute = parseInt(parts.minute, 10);
            const totalMin = hour * 60 + minute;

            const isWeekend = (dayOfWeek === 'Sat' || dayOfWeek === 'Sun');
            // 미국 정규장: 09:30 ~ 16:00
            const openMin = 9 * 60 + 30;
            const closeMin = 16 * 60;

            if (isWeekend) {
                badge.textContent = '주말 휴장';
                badge.style.background = 'rgba(148,163,184,0.15)';
                badge.style.color = '#94a3b8';
            } else if (totalMin >= openMin && totalMin < closeMin) {
                const remMin = closeMin - totalMin;
                const h = Math.floor(remMin / 60);
                const m = remMin % 60;
                badge.textContent = ` 정규장 거래 중 (${h}시간 ${m}분 남음)`;
                badge.style.background = 'rgba(16,185,129,0.15)';
                badge.style.color = '#34d399';
            } else if (totalMin < openMin) {
                const remMin = openMin - totalMin;
                const h = Math.floor(remMin / 60);
                const m = remMin % 60;
                badge.textContent = ` 개장까지 ${h}시간 ${m}분`;
                badge.style.background = 'rgba(251,191,36,0.15)';
                badge.style.color = '#fbbf24';
            } else {
                badge.textContent = ' 정규장 마감 · 다음 거래일 일정 확인';
                badge.style.background = 'rgba(56,189,248,0.15)';
                badge.style.color = '#38bdf8';
            }
        }
        if (typeof setInterval === 'function') setInterval(() => { if (!document.hidden) updateUsMarketTimerBadge(); }, 30000);

        async function loadLatestClose(tickerInputId, priceInputId, statusId) {
            const ticker = calculatorValue(tickerInputId).toUpperCase();
            const status = document.getElementById(statusId);
            if (!ticker) {
                if (status) status.textContent = '종목 코드를 먼저 입력해 주세요.';
                return null;
            }
            const snapshot = window.lastMarketThermometerData?.snapshot;
            const snapshotItem = window.lastMarketThermometerData?.rsi?.items?.find(item => item.ticker === ticker);
            if (snapshot?.planner_price_eligible !== false && snapshotItem && Number.isFinite(Number(snapshotItem.close)) && snapshotItem.as_of) {
                const price = Number(snapshotItem.close);
                document.getElementById(priceInputId).value = price.toFixed(2);
                rememberPriceEvidence(priceInputId, ticker, snapshotItem.as_of, price);
                if (status) status.textContent = `${ticker} 시장 스냅샷 일봉 종가 $${price.toFixed(2)} · 기준일 ${snapshotItem.as_of}`;
                if (priceInputId === 'ib-price') updateIbSummaryCards();
                if (priceInputId === 'ib-price') refreshInfiniteDataCheck();
                return snapshotItem.as_of;
            }
            if (status) status.textContent = '최근 일봉 종가를 불러오는 중입니다...';
            try {
                const res = await fetch(`/api/charts/daily-series?ticker=${encodeURIComponent(ticker)}&timeframe=1d`);
                const data = await res.json();
                const latest = data.bars?.[data.bars.length - 1];
                if (!res.ok || !latest || !Number.isFinite(Number(latest.close))) {
                    throw new Error(data.error || '최근 종가를 확인하지 못했습니다.');
                }
                const price = Number(latest.close);
                const asOf = data.data_as_of || latest.date;
                document.getElementById(priceInputId).value = price.toFixed(2);
                rememberPriceEvidence(priceInputId, ticker, asOf, price);
                if (status) status.textContent = `${ticker} 최근 일봉 종가 $${price.toFixed(2)} · 기준일 ${asOf} (최근 거래일 기준)`;
                if (priceInputId === 'ib-price') updateIbSummaryCards();
                if (priceInputId === 'ib-price') refreshInfiniteDataCheck();
                return asOf;
            } catch (err) {
                if (status) status.textContent = `가격 조회 실패: ${friendlyErrMsg(err)}`;
                if (priceInputId === 'ib-price') refreshInfiniteDataCheck();
                return null;
            }
        }

        async function loadVrLatestCloses() {
            const status = document.getElementById('vr-price-asof');
            const dates = await Promise.all([
                loadLatestCloseValue('TQQQ', 'vr-tqqq-price'),
                loadLatestCloseValue('SOXL', 'vr-soxl-price'),
            ]);
            if (dates.every(Boolean)) {
                status.textContent = `최근 일봉 종가 기준 · TQQQ ${dates[0]} / SOXL ${dates[1]}`;
            } else {
                status.textContent = '일부 가격을 불러오지 못했습니다. 직접 입력해 주세요.';
            }
        }

        async function loadAccountOverview() {
            const badge = document.getElementById('account-overview-badge');
            const content = document.getElementById('account-overview-content');
            if (!badge || !content) return;
            badge.textContent = '조회 중';
            badge.className = 'badge';
            content.textContent = '증권사 연결 상태를 확인하는 중입니다.';
            try {
                const response = await fetch('/api/investment/account-balance', { cache: 'no-store' });
                const payload = await response.json();
                const data = payload?.data;
                if (!response.ok || payload?.status !== 'success' || !data) throw new Error(payload?.message || '계좌 조회 실패');
                const broker = escapeHtml(data.broker || '증권사');
                if (!data.configured) {
                    badge.textContent = '연결 필요';
                    badge.className = 'badge status-warn';
                    content.innerHTML = `<div style="line-height:1.6"><strong>${broker} 연결 정보가 설정되지 않았습니다.</strong><br><span style="color:var(--text-muted);font-size:.86rem">보유 수량·현금은 표시하지 않습니다. 설정 후 다시 조회하세요.</span></div>`;
                    return;
                }
                if (data.balance_available !== true) {
                    badge.textContent = '잔고 조회 미지원';
                    badge.className = 'badge status-warn';
                    content.innerHTML = `<div style="line-height:1.6"><strong>${broker} 인증정보는 준비되었지만 실제 잔고를 아직 받지 못합니다.</strong><br><span style="color:var(--text-muted);font-size:.86rem">0달러나 빈 보유 목록을 실제 계좌로 표시하지 않습니다. 계산기는 직접 입력값만 사용합니다.</span></div>`;
                    return;
                }
                const cash = Number(data.cash?.usd);
                const holdings = Array.isArray(data.holdings) ? data.holdings : [];
                badge.textContent = '읽기 전용 연결됨';
                badge.className = 'badge status-ok';
                const holdingRows = holdings.length ? holdings.map(item => {
                    const symbol = escapeHtml(item.symbol || item.ticker || '종목');
                    const shares = Number(item.shares);
                    const price = Number(item.current_price);
                    return `<div style="display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-top:1px solid var(--border)"><strong>${symbol}</strong><span>${Number.isFinite(shares) ? `${shares.toLocaleString()}주` : '수량 미확인'}${Number.isFinite(price) && price > 0 ? ` · $${price.toLocaleString()}` : ''}</span></div>`;
                }).join('') : '<div style="color:var(--text-muted);padding-top:10px">보유 종목이 없거나 수량을 받지 못했습니다.</div>';
                content.innerHTML = `<div style="margin-bottom:10px"><strong>${broker}</strong><span style="color:var(--text-muted);font-size:.82rem"> · 조회 시각 ${new Date().toLocaleString('ko-KR',{hour:'2-digit',minute:'2-digit',hour12:false})}</span></div><div style="padding:10px 12px;background:rgba(255,255,255,.03);border-radius:8px">주문 가능 현금: <strong>${Number.isFinite(cash) ? `$${cash.toLocaleString()}` : '확인 불가'}</strong></div><div style="margin-top:12px">${holdingRows}</div>`;
            } catch (error) {
                badge.textContent = '조회 실패';
                badge.className = 'badge status-warn';
                content.textContent = '계좌 정보를 불러오지 못했습니다. 잠시 후 다시 조회하세요.';
            }
        }

        async function syncAccountHoldingsToInputs(mode) {
            const statusEl = document.getElementById(mode === 'infinite' ? 'infinite-price-asof' : 'vr-price-asof');
            statusEl.textContent = '메리츠증권 계좌 잔고를 확인하는 중...';
            try {
                const res = await fetch('/api/investment/account-balance');
                const json = await res.json();
                const d = json.data || {};
                const brokerName = d.broker || '증권사 Open API';
                if (!d.configured) {
                    alert(`${brokerName} 인증키가 아직 설정되지 않았습니다.\nruntime/config/kis_openapi.env 또는 meritz_openapi.env 파일에 키를 입력해 주세요.`);
                    statusEl.textContent = `${brokerName} 키 미설정 (직접 입력 모드)`;
                    return;
                }
                if (d.balance_available !== true) {
                    statusEl.textContent = `${brokerName} 실제 잔고 조회 미지원 (직접 입력 모드)`;
                    return;
                }
                const cashUsd = Number(d.cash?.usd || 0);
                const holdings = d.holdings || [];
                const hMap = {};
                holdings.forEach(h => { if(h.symbol) hMap[h.symbol.toUpperCase()] = h; });

                if (mode === 'infinite') {
                    const ticker = calculatorValue('ib-ticker').toUpperCase();
                    if (cashUsd > 0) document.getElementById('ib-cash').value = cashUsd.toFixed(2);
                    if (hMap[ticker]) {
                        document.getElementById('ib-shares').value = hMap[ticker].shares || 0;
                        document.getElementById('ib-avg-price').value = Number(hMap[ticker].avg_price || 0).toFixed(2);
                        statusEl.textContent = `계좌 연동 완료: ${ticker} ${hMap[ticker].shares}주 보유, 현금 $${cashUsd}`;
                    } else {
                        statusEl.textContent = `계좌 연동 완료: ${ticker} 미보유, 현금 $${cashUsd}`;
                    }
                } else if (mode === 'vr') {
                    if (cashUsd > 0) document.getElementById('vr-cash').value = cashUsd.toFixed(2);
                    if (hMap['TQQQ']) document.getElementById('vr-tqqq-shares').value = hMap['TQQQ'].shares || 0;
                    if (hMap['SOXL']) document.getElementById('vr-soxl-shares').value = hMap['SOXL'].shares || 0;
                    statusEl.textContent = `계좌 연동 완료: 현금 $${cashUsd}, TQQQ ${hMap['TQQQ']?.shares || 0}주, SOXL ${hMap['SOXL']?.shares || 0}주`;
                }
            } catch (err) {
                statusEl.textContent = `계좌 연동 오류: ${friendlyErrMsg(err)}`;
            }
        }

        async function loadLatestCloseValue(ticker, priceInputId) {
            const res = await fetch(`/api/charts/daily-series?ticker=${encodeURIComponent(ticker)}&timeframe=1d`);
            const data = await res.json();
            const latest = data.bars?.[data.bars.length - 1];
            if (!res.ok || !latest || !Number.isFinite(Number(latest.close))) return null;
            const price = Number(latest.close);
            const asOf = data.data_as_of || latest.date || null;
            document.getElementById(priceInputId).value = price.toFixed(2);
            rememberPriceEvidence(priceInputId, ticker, asOf, price);
            return asOf;
        }

        // --- 포트폴리오 자산 배분 비중 (도넛 차트) ---
        function loadPortfolioAllocation() {
            restoreCustomPortfolioRows();
            renderPortfolioAllocation();
            fetchPortfolioCloses();
        }

        async function fetchPortfolioCloses() {
            const statusEl = document.getElementById("pf-status-asof");
            if (statusEl) statusEl.textContent = "최신 종가를 불러오는 중...";
            try {
                let updatedCount = 0;
                let latestDate = "";

                // 1. 기본 TQQQ, SOXL 종가 갱신 (매수가는 유지하고 현재가만 갱신)
                const [tRes, sRes] = await Promise.all([
                    fetch("/api/charts/daily-series?ticker=TQQQ&timeframe=1d").then(r => r.json()).catch(() => null),
                    fetch("/api/charts/daily-series?ticker=SOXL&timeframe=1d").then(r => r.json()).catch(() => null)
                ]);
                if (tRes && tRes.status === "success" && tRes.data && tRes.data.length > 0) {
                    const latest = tRes.data[tRes.data.length - 1];
                    const p = Number(latest.close || latest.c || 0);
                    if (p > 0) {
                        document.getElementById("pf-tqqq-price").value = p.toFixed(2);
                        updatedCount++;
                        if (latest.date || latest.t) latestDate = latest.date || latest.t;
                    }
                }
                if (sRes && sRes.status === "success" && sRes.data && sRes.data.length > 0) {
                    const latest = sRes.data[sRes.data.length - 1];
                    const p = Number(latest.close || latest.c || 0);
                    if (p > 0) {
                        document.getElementById("pf-soxl-price").value = p.toFixed(2);
                        updatedCount++;
                        if (!latestDate && (latest.date || latest.t)) latestDate = latest.date || latest.t;
                    }
                }

                // 2. 동적 추가된 커스텀 종목(QLD, UPRO 등) 종가 갱신 (매수가는 불변)
                const customRows = document.querySelectorAll("#pf-custom-rows .pf-custom-item");
                const customPromises = Array.from(customRows).map(async (row) => {
                    const tickerInput = row.querySelector(".pf-cust-ticker");
                    const priceInput = row.querySelector(".pf-cust-price");
                    const ticker = tickerInput?.value.trim().toUpperCase();
                    if (!ticker || !priceInput) return;
                    try {
                        const res = await fetch(`/api/charts/daily-series?ticker=${encodeURIComponent(ticker)}&timeframe=1d`);
                        const data = await res.json();
                        if (data && data.status === "success" && data.data && data.data.length > 0) {
                            const latest = data.data[data.data.length - 1];
                            const p = Number(latest.close || latest.c || 0);
                            if (p > 0) {
                                priceInput.value = p.toFixed(2);
                                updatedCount++;
                                if (!latestDate && (latest.date || latest.t)) latestDate = latest.date || latest.t;
                            }
                        }
                    } catch (_) {}
                });
                await Promise.all(customPromises);
                saveCustomPortfolioRows();

                if (statusEl) {
                    const dateTag = latestDate ? ` [기준일: ${latestDate}]` : "";
                    if (updatedCount > 0) {
                        statusEl.innerHTML = `<span style="color:#34d399; font-weight:600;">● 최신 종가 반영 (${updatedCount}건)${dateTag}</span>`;
                    } else {
                        statusEl.innerHTML = `<span style="color:#fbbf24;">● 이전 종가 유지 / 직접 입력 모드</span>`;
                    }
                }
                renderPortfolioAllocation();
            } catch (err) {
                if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">● 시세 조회 실패 (직접 입력 모드)</span>`;
            }
        }

        async function syncAccountToPortfolio() {
            const statusEl = document.getElementById("pf-status-asof");
            if (statusEl) statusEl.textContent = "메리츠증권 계좌 잔고를 확인하는 중...";
            try {
                const res = await fetch("/api/investment/account-balance");
                const json = await res.json();
                const d = json.data || {};
                if (!d.configured) {
                    alert("메리츠증권 Open API 인증키가 아직 설정되지 않았습니다.\nruntime/config/meritz_openapi.env 파일에 키를 입력해 주세요.");
                    if (statusEl) statusEl.textContent = "계좌 키 미설정 (직접 입력 모드)";
                    return;
                }
                if (d.balance_available !== true) {
                    if (statusEl) statusEl.textContent = "실제 잔고 조회 미지원 (직접 입력 모드)";
                    return;
                }
                const cashUsd = Number(d.cash?.usd || 0);
                const holdings = d.holdings || [];
                const hMap = {};
                holdings.forEach(h => { if (h.symbol) hMap[h.symbol.toUpperCase()] = h; });

                if (cashUsd > 0) document.getElementById("pf-cash").value = cashUsd.toFixed(2);
                if (hMap["TQQQ"]) {
                    document.getElementById("pf-tqqq-shares").value = hMap["TQQQ"].shares || 0;
                    if (hMap["TQQQ"].avg_price || hMap["TQQQ"].buy_price) {
                        document.getElementById("pf-tqqq-buy-price").value = Number(hMap["TQQQ"].avg_price || hMap["TQQQ"].buy_price).toFixed(2);
                    }
                    if (hMap["TQQQ"].current_price) {
                        document.getElementById("pf-tqqq-price").value = Number(hMap["TQQQ"].current_price).toFixed(2);
                    }
                }
                if (hMap["SOXL"]) {
                    document.getElementById("pf-soxl-shares").value = hMap["SOXL"].shares || 0;
                    if (hMap["SOXL"].avg_price || hMap["SOXL"].buy_price) {
                        document.getElementById("pf-soxl-buy-price").value = Number(hMap["SOXL"].avg_price || hMap["SOXL"].buy_price).toFixed(2);
                    }
                    if (hMap["SOXL"].current_price) {
                        document.getElementById("pf-soxl-price").value = Number(hMap["SOXL"].current_price).toFixed(2);
                    }
                }
                if (statusEl) statusEl.textContent = "계좌 잔고 동기화 완료";
                renderPortfolioAllocation();
            } catch (err) {
                if (statusEl) statusEl.textContent = "계좌 연동 오류: " + friendlyErrMsg(err);
            }
        }

        function resetPortfolioInputs() {
            document.getElementById("pf-cash").value = "10000";
            document.getElementById("pf-tqqq-shares").value = "150";
            document.getElementById("pf-tqqq-buy-price").value = "70.00";
            document.getElementById("pf-tqqq-price").value = "75.00";
            document.getElementById("pf-soxl-shares").value = "200";
            document.getElementById("pf-soxl-buy-price").value = "35.00";
            document.getElementById("pf-soxl-price").value = "38.00";
            document.getElementById("pf-other").value = "0";
            const statusEl = document.getElementById("pf-status-asof");
            if (statusEl) statusEl.textContent = "기본 예시 수치 적용";
            renderPortfolioAllocation();
        }

        function saveCustomPortfolioRows() {
            try {
                const rows = [];
                document.querySelectorAll('#pf-custom-rows .pf-custom-item').forEach(row => {
                    const ticker = row.querySelector('.pf-cust-ticker')?.value.trim().toUpperCase() || '';
                    const shares = row.querySelector('.pf-cust-shares')?.value || '0';
                    const buyPrice = row.querySelector('.pf-cust-buy-price')?.value || '0';
                    const price = row.querySelector('.pf-cust-price')?.value || '0';
                    if (ticker) rows.push({ ticker, shares, buyPrice, price });
                });
                localStorage.setItem('hermes_pf_custom_rows', JSON.stringify(rows));
            } catch (_) {}
        }

        function restoreCustomPortfolioRows() {
            const container = document.getElementById('pf-custom-rows');
            if (!container) return;
            try {
                const saved = localStorage.getItem('hermes_pf_custom_rows');
                if (!saved) return;
                const rows = JSON.parse(saved);
                if (Array.isArray(rows) && rows.length > 0) {
                    container.innerHTML = '';
                    rows.forEach(r => {
                        addCustomPortfolioRow(r.ticker, r.shares, r.buyPrice || r.price, r.price, false);
                    });
                }
            } catch (_) {}
        }

        function addCustomPortfolioRow(ticker = 'QLD', shares = 50, buyPrice = 70.00, price = 80.00, triggerSave = true) {
            const container = document.getElementById('pf-custom-rows');
            if (!container) return;
            const rowId = 'pf-custom-' + Date.now() + '-' + Math.floor(Math.random()*1000);
            const div = document.createElement('div');
            div.id = rowId;
            div.className = 'pf-custom-item';
            div.style.cssText = 'display:grid; grid-template-columns:repeat(auto-fit, minmax(110px, 1fr)) auto; gap:8px; align-items:center; background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:6px; padding:6px 10px;';
            div.innerHTML = `
                <div>
                    <label style="font-size:0.7rem; color:var(--text-muted); display:block; margin-bottom:2px;">종목 티커</label>
                    <input class="search-input pf-cust-ticker" value="${escapeHtml(ticker)}" placeholder="티커" style="text-transform:uppercase;" oninput="saveCustomPortfolioRows(); renderPortfolioAllocation();">
                </div>
                <div>
                    <label style="font-size:0.7rem; color:var(--text-muted); display:block; margin-bottom:2px;">수량 (주)</label>
                    <input class="search-input pf-cust-shares" type="number" min="0" step="1" value="${shares}" placeholder="수량" oninput="saveCustomPortfolioRows(); renderPortfolioAllocation();">
                </div>
                <div>
                    <label style="font-size:0.7rem; color:var(--text-muted); display:block; margin-bottom:2px;">매수가 ($ USD)</label>
                    <input class="search-input pf-cust-buy-price" type="number" min="0.01" step="0.01" value="${buyPrice}" placeholder="매수가" oninput="saveCustomPortfolioRows(); renderPortfolioAllocation();">
                </div>
                <div>
                    <label style="font-size:0.7rem; color:var(--text-muted); display:block; margin-bottom:2px;">현재가 ($ USD)</label>
                    <input class="search-input pf-cust-price" type="number" min="0.01" step="0.01" value="${price}" placeholder="현재가" oninput="saveCustomPortfolioRows(); renderPortfolioAllocation();">
                </div>
                <div style="text-align:right;">
                    <label style="font-size:0.7rem; color:transparent; display:block; margin-bottom:2px;">삭제</label>
                    <button type="button" class="btn-action" style="padding:4px 8px; font-size:0.75rem; color:#f87171; border-color:rgba(248,113,113,0.3);" onclick="document.getElementById('${rowId}').remove(); saveCustomPortfolioRows(); renderPortfolioAllocation();">삭제</button>
                </div>
            `;
            container.appendChild(div);
            if (triggerSave) saveCustomPortfolioRows();
            renderPortfolioAllocation();
        }

        function renderPortfolioAllocation() {
            const container = document.getElementById("portfolio-chart-container");
            if (!container) return;

            const cash = Math.max(0, parseFloat(document.getElementById("pf-cash")?.value || 0));
            const tqqqShares = Math.max(0, parseFloat(document.getElementById("pf-tqqq-shares")?.value || 0));
            const tqqqBuyPrice = Math.max(0, parseFloat(document.getElementById("pf-tqqq-buy-price")?.value || 0));
            const tqqqPrice = Math.max(0, parseFloat(document.getElementById("pf-tqqq-price")?.value || 0));
            const soxlShares = Math.max(0, parseFloat(document.getElementById("pf-soxl-shares")?.value || 0));
            const soxlBuyPrice = Math.max(0, parseFloat(document.getElementById("pf-soxl-buy-price")?.value || 0));
            const soxlPrice = Math.max(0, parseFloat(document.getElementById("pf-soxl-price")?.value || 0));
            const other = Math.max(0, parseFloat(document.getElementById("pf-other")?.value || 0));

            const tqqqCost = tqqqShares * tqqqBuyPrice;
            const tqqqVal = tqqqShares * tqqqPrice;
            const tqqqPnl = tqqqVal - tqqqCost;
            const tqqqPnlPct = tqqqCost > 0 ? (tqqqPnl / tqqqCost) * 100 : 0;

            const soxlCost = soxlShares * soxlBuyPrice;
            const soxlVal = soxlShares * soxlPrice;
            const soxlPnl = soxlVal - soxlCost;
            const soxlPnlPct = soxlCost > 0 ? (soxlPnl / soxlCost) * 100 : 0;

            // 추가 사용자 커스텀 종목 수집
            const customItems = [];
            let customCostTotal = 0;
            const palette = ["#ec4899", "#14b8a6", "#8b5cf6", "#f97316", "#06b6d4"];
            document.querySelectorAll("#pf-custom-rows .pf-custom-item").forEach((row, idx) => {
                const name = row.querySelector(".pf-cust-ticker")?.value.trim().toUpperCase() || "기타";
                const shares = Math.max(0, parseFloat(row.querySelector(".pf-cust-shares")?.value || 0));
                const buyPrice = Math.max(0, parseFloat(row.querySelector(".pf-cust-buy-price")?.value || 0));
                const price = Math.max(0, parseFloat(row.querySelector(".pf-cust-price")?.value || 0));
                const cost = shares * buyPrice;
                const val = shares * price;
                const pnl = val - cost;
                const pnlPct = cost > 0 ? (pnl / cost) * 100 : 0;
                customCostTotal += cost;

                if (val > 0) {
                    const pnlSign = pnl >= 0 ? "+" : "";
                    const pnlColor = pnl >= 0 ? "#34d399" : "#f87171";
                    customItems.push({
                        name: name,
                        value: val,
                        cost: cost,
                        pnl: pnl,
                        pnlPct: pnlPct,
                        color: palette[idx % palette.length],
                        desc: `${shares}주 · 매수 $${buyPrice.toFixed(2)} → 현재 $${price.toFixed(2)} (<span style="color:${pnlColor}; font-weight:600;">${pnlSign}$${pnl.toFixed(1)} / ${pnlSign}${pnlPct.toFixed(1)}%</span>)`
                    });
                }
            });

            const customTotal = customItems.reduce((acc, it) => acc + it.value, 0);
            const total = cash + tqqqVal + soxlVal + other + customTotal;
            const totalCost = cash + tqqqCost + soxlCost + other + customCostTotal;
            const totalPnl = total - totalCost;
            const totalPnlPct = (totalCost > cash && (totalCost - cash) > 0) ? (totalPnl / (totalCost - cash)) * 100 : 0;
            const fxUsdKrw = 1380; // 환율 보조 기준
            const totalKrw = Math.round(total * fxUsdKrw);

            if (total <= 0) {
                container.innerHTML = '<div style="color: var(--text-muted); text-align: center; padding: 20px;">평가액이 0원입니다. 자산 금액이나 수량을 입력해 주세요.</div>';
                return;
            }

            const formatPnl = (pnl, pct) => {
                const sign = pnl >= 0 ? "+" : "";
                const color = pnl >= 0 ? "#34d399" : "#f87171";
                return `<span style="color:${color}; font-weight:600;">${sign}$${pnl.toFixed(1)} (${sign}${pct.toFixed(1)}%)</span>`;
            };

            const baseItems = [
                { name: "현금 (USD)", value: cash, color: "#10b981", desc: "$" + cash.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1}) + ` (약 ₩${Math.round(cash * fxUsdKrw).toLocaleString()})` },
                { name: "TQQQ", value: tqqqVal, color: "#38bdf8", desc: `${tqqqShares}주 · 매수 $${tqqqBuyPrice.toFixed(2)} → 현재 $${tqqqPrice.toFixed(2)} (${formatPnl(tqqqPnl, tqqqPnlPct)})` },
                { name: "SOXL", value: soxlVal, color: "#f59e0b", desc: `${soxlShares}주 · 매수 $${soxlBuyPrice.toFixed(2)} → 현재 $${soxlPrice.toFixed(2)} (${formatPnl(soxlPnl, soxlPnlPct)})` },
                ...customItems,
                { name: "기타 자산", value: other, color: "#a855f7", desc: "$" + other.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1}) + ` (약 ₩${Math.round(other * fxUsdKrw).toLocaleString()})` }
            ].filter(it => it.value > 0);
            const items = baseItems;

            // SVG 도넛 차트 생성 (반지름 70, stroke-width 28, 중심 100, 100)
            const r = 70;
            const circumference = 2 * Math.PI * r;
            let currentOffset = 0;
            const strokeSegments = [];

            items.forEach(it => {
                const pct = it.value / total;
                const dashLen = pct * circumference;
                const spaceLen = circumference - dashLen;
                const offset = -currentOffset;
                currentOffset += dashLen;

                strokeSegments.push(
                    `<circle cx="100" cy="100" r="${r}" fill="none" stroke="${it.color}" stroke-width="26" ` +
                    `stroke-dasharray="${dashLen.toFixed(2)} ${spaceLen.toFixed(2)}" ` +
                    `stroke-dashoffset="${offset.toFixed(2)}" ` +
                    `style="transition: stroke-dasharray 0.5s ease;" ` +
                    `onmouseenter="document.getElementById('pf-donut-center-title').textContent='${it.name}'; document.getElementById('pf-donut-center-pct').textContent='${(pct * 100).toFixed(1)}%'; document.getElementById('pf-donut-center-val').innerHTML='${escapeHtml(it.name)}';" ` +
                    `onmouseleave="document.getElementById('pf-donut-center-title').textContent='총 자산'; document.getElementById('pf-donut-center-pct').textContent='$' + Number(${total.toFixed(1)}).toLocaleString(); document.getElementById('pf-donut-center-val').textContent='약 ₩${totalKrw.toLocaleString()}';" />`
                );
            });

            const totalPnlSign = totalPnl >= 0 ? "+" : "";
            const totalPnlColor = totalPnl >= 0 ? "#34d399" : "#f87171";

            const svgHtml = `
                <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:10px; padding:12px 16px; margin-bottom:14px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                    <div>
                        <div style="font-size:0.75rem; color:var(--text-muted); font-weight:600;">총 평가금액</div>
                        <div style="font-size:1.25rem; font-weight:800; color:#fff;">$${total.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})} <span style="font-size:0.8rem; color:var(--text-sub); font-weight:normal;">(약 ₩${totalKrw.toLocaleString()})</span></div>
                    </div>
                    <div style="text-align:right;">
                        <div style="font-size:0.75rem; color:var(--text-muted); font-weight:600;">총 평가손익 (투자 원금 대비)</div>
                        <div style="font-size:1.15rem; font-weight:800; color:${totalPnlColor};">${totalPnlSign}$${totalPnl.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})} (${totalPnlSign}${totalPnlPct.toFixed(2)}%)</div>
                    </div>
                </div>

                <div style="display: flex; flex-wrap: wrap; gap: 20px; align-items: center; justify-content: center; padding: 10px 0;">
                    <div style="position: relative; width: 200px; height: 200px; flex-shrink: 0;">
                        <svg viewBox="0 0 200 200" style="transform: rotate(-90deg); width: 100%; height: 100%;">
                            <circle cx="100" cy="100" r="${r}" fill="none" stroke="rgba(255,255,255,0.05)" stroke-width="26" />
                            ${strokeSegments.join("")}
                        </svg>
                        <div style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; pointer-events: none; text-align: center; padding: 10px;">
                            <span id="pf-donut-center-title" style="font-size: 0.72rem; color: var(--text-muted); font-weight: 600;">총 자산</span>
                            <span id="pf-donut-center-pct" style="font-size: 1.02rem; font-weight: 800; color: #fff; margin: 1px 0;">$${total.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})}</span>
                            <span id="pf-donut-center-val" style="font-size: 0.72rem; color: #38bdf8; font-weight:600;">약 ₩${totalKrw.toLocaleString()}</span>
                        </div>
                    </div>
                    <div style="flex: 1; min-width: 220px; display: flex; flex-direction: column; gap: 8px;">
                        ${items.map(it => {
                            const pct = ((it.value / total) * 100).toFixed(1);
                            return `
                                <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 8px; padding: 8px 12px; display: flex; justify-content: space-between; align-items: center;">
                                    <div style="display: flex; align-items: center; gap: 8px;">
                                        <span style="display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: ${it.color};"></span>
                                        <div>
                                            <div style="font-weight: 700; font-size: 0.88rem; color: #fff;">${it.name}</div>
                                            <div style="font-size: 0.75rem; color: var(--text-muted);">${it.desc}</div>
                                        </div>
                                    </div>
                                    <div style="text-align: right;">
                                        <div style="font-weight: 800; font-size: 0.95rem; color: ${it.color};">${pct}%</div>
                                        <div style="font-size: 0.72rem; color: var(--text-muted);">$${it.value.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})}</div>
                                    </div>
                                </div>
                            `;
                        }).join("")}
                    </div>
                </div>
            `;

            container.innerHTML = svgHtml;
        }

        window.lastMarketThermometerData = null;