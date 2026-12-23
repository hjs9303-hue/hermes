
        // Service Worker 등록 (PWA)
        if ('serviceWorker' in navigator) {
            window.addEventListener('load', () => {
                navigator.serviceWorker.register('/sw.js')
                    .then(reg => {
                        
                        // 주기적 동기화 등록 (24시간마다)
                        if ('periodicSync' in reg) {
                            reg.periodicSync.register('refresh-metrics', { minInterval: 24 * 60 * 60 * 1000 })
                                .catch(() => {});
                        }
                    })
                    .catch(() => {});
            });
        }
        
        // Telegram WebApp 초기화
        window.TelegramWebApp = null;
        function initTelegramWebApp() {
            if (window.Telegram && window.Telegram.WebApp) {
                window.TelegramWebApp = window.Telegram.WebApp;
                const tg = window.TelegramWebApp;
                
                // 초기화
                tg.ready();
                tg.expand(); // 풀스크린
                if (typeof tg.disableVerticalSwipes === 'function') tg.disableVerticalSwipes();
                
                // 메인 버튼 설정
                tg.MainButton.setParams({
                    text: ' 투자 브리핑 열기',
                    color: '#3b82f6',
                    text_color: '#ffffff',
                    is_visible: true
                });
                tg.MainButton.onClick(() => {
                    window.location.href = '/?tab=investment&webapp=true';
                });
                tg.MainButton.show();
                
                // 백 버튼 (설정 등에서 뒤로가기)
                tg.BackButton.onClick(() => {
                    if (window.location.pathname !== '/') {
                        window.history.back();
                    } else {
                        tg.close();
                    }
                });
                
                // 햅틱 피드백
                window.hapticFeedback = (type = 'light') => {
                    if (tg.HapticFeedback) tg.HapticFeedback.impactOccurred(type);
                };
                
                // 테마 동기화
                const theme = tg.colorScheme || 'dark';
                document.documentElement.dataset.theme = theme;
                localStorage.setItem('hermes-dashboard-theme', theme);
                
                // 사용자 정보
                window.tgUser = tg.initDataUnsafe?.user || null;
                
            }
        }
        
        // Telegram WebApp 스크립트 로드 대기
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', initTelegramWebApp);
        } else {
            initTelegramWebApp();
        }

        // 실시간 WebSocket(:8083)은 2026-12-11 폐기. 화면마다 HTTP 폴링으로 갱신한다.
        window.wsClient = null;
        window.wsReconnectAttempts = 0;
        window.wsMaxReconnectAttempts = 0;

        function connectWebSocket() {
            // 죽은 :8083 소켓 대신 /api/* 폴링을 쓴다. (남은 호출부가 있어도 조용히 무시)
            return;
        }
        
        function handleWebSocketMessage(msg) {
                    switch (msg.type) {
                        case 'init':
                            break;
                        case 'metrics_update':
                            updateMetricsDisplay(msg.data);
                            break;
                        case 'bot_status':
                            updateBotStatusDisplay(msg.data);
                            break;
                        case 'investment_trade_opened':
                        case 'investment_trade_closed':
                            showToast(`${msg.type}: ${JSON.stringify(msg.data)}`);
                            if (typeof loadInvestmentValidationLoop === 'function') {
                                loadInvestmentValidationLoop();
                            }
                            break;
                        case 'approval_update':
                            if (typeof loadApprovals === 'function') {
                                loadApprovals();
                            }
                            break;
                        default:
                    }
                }

                // ===== 앱 환경 설정 토글 함수들 =====
                function toggleWebSocket(enabled) {
                    localStorage.setItem('hermes-env-websocket', enabled);
                    if (enabled) {
                        connectWebSocket();
                        showToast('WebSocket 실시간 푸시 활성화됨');
                    } else {
                        if (window.wsClient) {
                            window.wsClient.close();
                            window.wsClient = null;
                        }
                        showToast('WebSocket 실시간 푸시 비활성화됨');
                    }
                }

                function togglePWA(enabled) {
                    localStorage.setItem('hermes-env-pwa', enabled);
                    if (enabled && 'serviceWorker' in navigator) {
                        navigator.serviceWorker.register('/sw.js').catch(() => {});
                        showToast('PWA 오프라인 지원 활성화됨');
                    } else if (!enabled) {
                        if ('serviceWorker' in navigator) {
                            navigator.serviceWorker.getRegistrations().then(regs => {
                                regs.forEach(r => r.unregister());
                            });
                        }
                        showToast('PWA 오프라인 지원 비활성화됨 (캐시 유지됨)');
                    }
                }

                function toggleWebApp(enabled) {
                    localStorage.setItem('hermes-env-webapp', enabled);
                    if (enabled) {
                        if (window.TelegramWebApp) {
                            window.TelegramWebApp.expand();
                            if (typeof window.TelegramWebApp.disableVerticalSwipes === 'function') window.TelegramWebApp.disableVerticalSwipes();
                            window.TelegramWebApp.MainButton.show();
                        }
                        showToast('Telegram WebApp 모드 활성화됨');
                    } else {
                        if (window.TelegramWebApp) {
                            window.TelegramWebApp.BackButton.hide();
                            window.TelegramWebApp.MainButton.hide();
                        }
                        showToast('Telegram WebApp 모드 비활성화됨');
                    }
                }

                function toggleSW(enabled) {
                    localStorage.setItem('hermes-env-sw', enabled);
                    if (enabled) {
                        if ('serviceWorker' in navigator) {
                            navigator.serviceWorker.register('/sw.js').catch(() => {});
                        }
                        showToast('Service Worker 자동 등록 활성화됨');
                    } else {
                        showToast('Service Worker 자동 등록 비활성화됨');
                    }
                }

                // 앱 환경 설정 로드
                function loadAppEnvSettings() {
                    // WebSocket
                    const wsEnabled = localStorage.getItem('hermes-env-websocket') !== 'false';
                    document.getElementById('toggle-websocket').checked = wsEnabled;
                    if (!wsEnabled && window.wsClient) {
                        window.wsClient.close();
                        window.wsClient = null;
                    }

                    // PWA
                    const pwaEnabled = localStorage.getItem('hermes-env-pwa') !== 'false';
                    document.getElementById('toggle-pwa').checked = pwaEnabled;
                    if (!pwaEnabled && 'serviceWorker' in navigator) {
                        navigator.serviceWorker.getRegistrations().then(regs => {
                            regs.forEach(r => r.unregister());
                        });
                    }

                    // WebApp
                    const webappEnabled = localStorage.getItem('hermes-env-webapp') !== 'false';
                    document.getElementById('toggle-webapp').checked = webappEnabled;
                    if (!webappEnabled && window.TelegramWebApp) {
                        window.TelegramWebApp.BackButton.hide();
                        window.TelegramWebApp.MainButton.hide();
                    }

                    // SW
                    const swEnabled = localStorage.getItem('hermes-env-sw') !== 'false';
                    document.getElementById('toggle-sw').checked = swEnabled;
                }

                function updateMetricsDisplay(data) {
            // 메트릭 카드 업데이트
            if (data.cpu !== undefined) {
                document.getElementById('metric-cpu').querySelector('.metric-num').textContent = `${data.cpu.percent}%`;
            }
            if (data.memory !== undefined) {
                document.getElementById('metric-memory').querySelector('.metric-num').textContent = `${data.memory.percent}%`;
            }
            if (data.disk !== undefined) {
                document.getElementById('metric-disk').querySelector('.metric-num').textContent = `${data.disk.percent}%`;
            }
        }
        
        function updateBotStatusDisplay(data) {
            // 봇 상태 뱃지 업데이트
            const badge = document.getElementById('topbar-bots-badge');
            if (badge) {
                badge.textContent = data.online === data.total ? '시스템 정상' : '확인 필요';
                badge.className = badge.className.replace(/status-\w+/, data.online === data.total ? 'status-ok' : 'status-warn');
            }
        }
        
        // 초기 연결
        connectWebSocket();
        
        // 테마 초기화 (Telegram WebApp 없을 때 기본값)
        try {
            if (localStorage.getItem('hermes-dashboard-theme') === 'light') {
                document.documentElement.dataset.theme = 'light';
            }
        } catch (_) {}
    