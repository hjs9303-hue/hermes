/* ===== app-backup-layout.js — 백업·레이아웃 카드·시스템/LLM 지표·트레이스
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */
        
                    // DB 백업/복원 함수들
                    async function loadBackupList() {
                        const listEl = document.getElementById('backup-list');
                        const selectEl = document.getElementById('backup-restore-select');
                        const badge = document.getElementById('backup-status');
                        
                        if (!listEl || !badge) return;
                        
                        badge.textContent = '로드 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
                        
                        try {
                            const res = await fetch('/api/backup/list');
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                const backups = data.backups || [];
                                const manifest = data.manifest || {};
                                
                                // 리스트 렌더링
                                if (backups.length === 0) {
                                    listEl.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">백업 파일이 없습니다.</div>';
                                } else {
                                    listEl.innerHTML = backups.map(b => `
                                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px;">
                                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                                <span style="font-weight: 600; color: #fff;">${escapeHtml(b.name)}</span>
                                                <span class="badge" style="background: rgba(59, 130, 246, 0.2); color: #93c5fd; font-size: 0.7rem;">${b.size_mb} MB</span>
                                            </div>
                                            <div style="font-size: 0.75rem; color: var(--text-sub);">
                                                수정: ${new Date(b.mtime).toLocaleString('ko-KR')}
                                            </div>
                                        </div>
                                    `).join('');
                                }
                                
                                // 복원 선택 드롭다운 업데이트
                                if (selectEl) {
                                    selectEl.innerHTML = '<option value="">복원할 백업 선택 (먼저 새로고침)</option>' + 
                                        backups.map(b => `<option value="${escapeHtml(b.name)}">${escapeHtml(b.name)} (${b.size_mb} MB, ${new Date(b.mtime).toLocaleString('ko-KR')})</option>`).join('');
                                }
                                
                                // 매니페스트 표시
                                if (manifest && Object.keys(manifest).length > 0) {
                                    document.getElementById('backup-manifest').style.display = 'block';
                                    document.getElementById('backup-manifest-content').textContent = JSON.stringify(manifest, null, 2);
                                }
                                
                                badge.textContent = `${backups.length}개 백업`;
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                            } else {
                                badge.textContent = '로드 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                            }
                        } catch (err) {
                            badge.textContent = '연결 실패';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                        }
                    }
                    
                    async function createBackup() {
                        const badge = document.getElementById('backup-status');
                        if (!badge) return;
                        
                        if (!confirm('수동 백업을 생성하시겠습니까? (기존 DB 복사본 생성)')) return;
                        
                        badge.textContent = '백업 생성 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
                        
                        try {
                            const res = await fetch('/api/backup/create', { method: 'POST' });
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                badge.textContent = '백업 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                loadBackupList();
                            } else {
                                badge.textContent = '백업 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('백업 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            badge.textContent = '백업 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                            alert('백업 실행 오류: ' + friendlyErrMsg(err));
                        }
                    }
                    
                    async function verifyLatestBackup() {
                        const badge = document.getElementById('backup-status');
                        if (!badge) return;
                        
                        badge.textContent = '무결성 검사 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
                        
                        try {
                            const res = await fetch('/api/backup/integrity', { method: 'POST' });
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                const ok = data.ok;
                                badge.textContent = ok ? '무결성 검사 통과' : '무결성 검사 실패';
                                badge.style.background = ok ? 'rgba(34, 197, 94, 0.2)' : 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = ok ? '#4ade80' : '#f87171';
                                alert('무결성 검사: ' + (data.detail || (ok ? '통과' : '실패')));
                                loadBackupList();
                            } else {
                                badge.textContent = '검사 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('무결성 검사 오류: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            badge.textContent = '검사 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                            alert('무결성 검사 오류: ' + friendlyErrMsg(err));
                        }
                    }
                    
                    async function testRestoreLatest() {
                        const badge = document.getElementById('backup-status');
                        if (!badge) return;
                        
                        if (!confirm('최신 백업을 임시 경로에 복원하여 검증하시겠습니까? (현재 DB 영향 없음)')) return;
                        
                        badge.textContent = '복원 테스트 중...';
                        badge.style.background = 'rgba(139, 92, 246, 0.2)';
                        badge.style.color = '#a78bfa';
                        
                        try {
                            const res = await fetch('/api/backup/verify-restore', { method: 'POST' });
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                badge.textContent = '복원 테스트 통과';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                alert('복원 테스트: ' + (data.detail?.detail || '성공'));
                            } else {
                                badge.textContent = '복원 테스트 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('복원 테스트 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            badge.textContent = '테스트 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                            alert('복원 테스트 오류: ' + friendlyErrMsg(err));
                        }
                    }
                    
                    async function pruneBackups() {
                        const badge = document.getElementById('backup-status');
                        if (!badge) return;
                        
                        if (!confirm('30일 이전 백업을 정리하시겠습니까? (복구 불가)')) return;
                        
                        badge.textContent = '정리 중...';
                        badge.style.background = 'rgba(245, 158, 11, 0.2)';
                        badge.style.color = '#fbbf24';
                        
                        try {
                            const res = await fetch('/api/backup/prune', { 
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ keep_days: 30 })
                            });
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                badge.textContent = '정리 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                loadBackupList();
                            } else {
                                badge.textContent = '정리 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('정리 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            badge.textContent = '정리 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                            alert('정리 오류: ' + friendlyErrMsg(err));
                        }
                    }
                    
                    async function restoreBackup() {
                        const selectEl = document.getElementById('backup-restore-select');
                        const badge = document.getElementById('backup-status');
                        
                        if (!selectEl || !badge) return;
                        const backupName = selectEl.value;
                        if (!backupName) { alert('백업을 선택하세요'); return; }
                        
                        if (!confirm(` "${backupName}" 백업으로 복원하시겠습니까?\n현재 DB가 덮어써집니다. 되돌릴 수 없습니다.`)) return;
                        
                        badge.textContent = '복원 중...';
                        badge.style.background = 'rgba(244, 63, 94, 0.2)';
                        badge.style.color = '#f87171';
                        
                        try {
                            const res = await fetch('/api/backup/restore', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ backup_name: backupName })
                            });
                            const data = await res.json();
                            
                            if (data.status === 'success') {
                                badge.textContent = '복원 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                alert('복원 완료: ' + (data.detail?.detail || '성공'));
                                loadBackupList();
                            } else {
                                badge.textContent = '복원 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('복원 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            badge.textContent = '복원 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                            alert('복원 오류: ' + friendlyErrMsg(err));
                        }
                    }
        
                    // 대시보드 레이아웃 커스터마이징 함수들
                    async function loadLayout() {
                        const cardList = document.getElementById('layout-card-list');
                        const widgetList = document.getElementById('layout-widget-list');
                        const statusBadge = document.getElementById('layout-status');
                        const themeSelect = document.getElementById('layout-theme');
                        const compactCheckbox = document.getElementById('layout-compact');
                        
                        if (!cardList || !widgetList || !statusBadge || !themeSelect || !compactCheckbox) return;

                        statusBadge.textContent = '로드 중...';
                        statusBadge.style.background = 'rgba(59, 130, 246, 0.2)';
                        statusBadge.style.color = '#93c5fd';

                        try {
                            const res = await fetch('/api/layout');
                            const data = await res.json();
                            if (data.status === 'success') {
                                const config = data.config || { cards: {}, widgets: {}, global: {} };
                                
                                // 카드 순서 렌더링 (draggable)
                                renderDraggableCards(config.cards || {}, cardList);
                                
                                // 위젯 토글 렌더링
                                renderWidgetToggles(config.widgets || {}, widgetList);
                                
                                // 전역 설정 적용
                                const global = config.global || { theme: 'dark', compact: false };
                                themeSelect.value = global.theme || 'dark';
                                compactCheckbox.checked = global.compact || false;
                                
                                statusBadge.textContent = '로드 완료';
                                statusBadge.style.background = 'rgba(34, 197, 94, 0.2)';
                                statusBadge.style.color = '#4ade80';
                            } else {
                                statusBadge.textContent = '로드 실패';
                                statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                                statusBadge.style.color = '#f87171';
                            }
                        } catch (err) {
                            statusBadge.textContent = '연결 실패';
                            statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                            statusBadge.style.color = '#f87171';
                        }
                    }

                    function renderDraggableCards(cards, container) {
                        container.innerHTML = '';
                        
                        // 기본 카드 순서 (설정에 없으면 기본값 사용)
                        const defaultOrder = [
                            'investment-validation', 'investment-compound', 'charts', 
                            'ops-system', 'ops-bots', 'ops-model-routing', 'ops-knowledge-pipeline',
                            'ops-approvals', 'ops-alerts', 'books', 'textbooks', 'nas',
                            'fitness', 'account', 'settings'
                        ];
                        
                        const orderedKeys = Object.keys(cards).length > 0 
                            ? Object.entries(cards).sort((a, b) => (a[1].order || 999) - (b[1].order || 999)).map(e => e[0])
                            : defaultOrder;
                        
                        orderedKeys.forEach((cardId, index) => {
                            const cardConfig = cards[cardId] || { visible: true, order: index };
                            const cardEl = document.createElement('div');
                            cardEl.draggable = true;
                            cardEl.dataset.cardId = cardId;
                            cardEl.style.cssText = 'display: flex; align-items: center; gap: 12px; padding: 10px 12px; background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; cursor: grab;';
                            cardEl.innerHTML = `
                                <span class="drag-handle" style="color: var(--text-muted); cursor: grab; font-size: 1.2rem;">⋮⋮</span>
                                <input type="checkbox" ${cardConfig.visible ? 'checked' : ''} onchange="toggleCardVisibility('${cardId}', this.checked)" style="width: 18px; height: 18px;">
                                <span style="flex: 1; font-weight: 500; color: #fff;">${getCardLabel(cardId)}</span>
                                <span class="badge" style="font-size: 0.7rem;">${cardConfig.visible ? '표시' : '숨김'}</span>
                            `;
                            
                            // 드래그 이벤트
                            cardEl.addEventListener('dragstart', (e) => {
                                e.dataTransfer.setData('text/plain', cardId);
                                cardEl.style.opacity = '0.5';
                            });
                            cardEl.addEventListener('dragend', () => {
                                cardEl.style.opacity = '1';
                            });
                            cardEl.addEventListener('dragover', (e) => e.preventDefault());
                            cardEl.addEventListener('drop', (e) => {
                                e.preventDefault();
                                const draggedId = e.dataTransfer.getData('text/plain');
                                if (draggedId && draggedId !== cardId) {
                                    reorderCards(draggedId, cardId);
                                }
                            });
                            
                            container.appendChild(cardEl);
                        });
                    }

                    function renderWidgetToggles(widgets, container) {
                        container.innerHTML = '';
                        
                        const widgetDefinitions = [
                            { id: 'validation-loop', label: ' 검증 루프', default: true },
                            { id: 'bot-health', label: ' 봇 헬스', default: true },
                            { id: 'model-routing', label: ' 모델 라우팅', default: true },
                            { id: 'knowledge-pipeline', label: ' 지식 파이프라인', default: true },
                            { id: 'cron-history', label: ' 크론 이력', default: true },
                            { id: 'investment-summary', label: ' 투자 요약', default: true },
                            { id: 'news-feed', label: ' 뉴스 피드', default: true },
                            { id: 'chart-quick', label: ' 차트 퀵뷰', default: true },
                            { id: 'system-metrics', label: ' 시스템 메트릭', default: false },
                            { id: 'alert-panel', label: ' 알림 패널', default: true },
                        ];
                        
                        widgetDefinitions.forEach(w => {
                            const config = widgets[w.id] || { visible: w.default };
                            const el = document.createElement('label');
                            el.style.cssText = 'display: flex; align-items: center; gap: 8px; padding: 8px 12px; background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; cursor: pointer;';
                            el.innerHTML = `
                                <input type="checkbox" ${config.visible ? 'checked' : ''} onchange="toggleWidget('${w.id}', this.checked)" style="width: 18px; height: 18px;">
                                <span style="color: #fff; font-size: 0.85rem;">${w.label}</span>
                            `;
                            container.appendChild(el);
                        });
                    }

                    function getCardLabel(cardId) {
                        const labels = {
                            'investment-validation': ' 투자 검증 루프',
                            'investment-compound': ' 복리 시각화',
                            'charts': ' 차트 분석',
                            'ops-system': ' 시스템 상태',
                            'ops-bots': ' 봇 관리',
                            'ops-model-routing': ' 모델 라우팅',
                            'ops-knowledge-pipeline': ' 지식 파이프라인',
                            'ops-approvals': ' 승인 관리',
                            'ops-alerts': ' 알림 설정',
                            'books': ' 독서 파이프라인',
                            'textbooks': ' 교재 생성',
                            'nas': ' NAS 탐색',
                            'fitness': ' 피트니스',
                            'account': ' 계정',
                            'settings': ' 설정',
                        };
                        return labels[cardId] || cardId;
                    }

                    window.toggleCardVisibility = function(cardId, visible) {
                        // 나중에 저장 시 포함되도록 처리
                    };

                    window.toggleWidget = function(widgetId, visible) {
                        // 나중에 저장 시 포함되도록 처리
                    };

                    function reorderCards(draggedId, targetId) {
                        const container = document.getElementById('layout-card-list');
                        const cards = Array.from(container.children);
                        const draggedIdx = cards.findIndex(c => c.dataset.cardId === draggedId);
                        const targetIdx = cards.findIndex(c => c.dataset.cardId === targetId);
                        if (draggedIdx === -1 || targetIdx === -1) return;
                        
                        const [dragged] = cards.splice(draggedIdx, 1);
                        cards.splice(targetIdx, 0, dragged);
                        container.innerHTML = '';
                        cards.forEach(c => container.appendChild(c));
                    }

                    async function saveLayout() {
                        const cardList = document.getElementById('layout-card-list');
                        const widgetList = document.getElementById('layout-widget-list');
                        const statusBadge = document.getElementById('layout-status');
                        
                        if (!cardList || !widgetList || !statusBadge) return;

                        statusBadge.textContent = '저장 중...';
                        statusBadge.style.background = 'rgba(59, 130, 246, 0.2)';
                        statusBadge.style.color = '#93c5fd';

                        // 카드 순서/표시 수집
                        const cards = {};
                        Array.from(cardList.children).forEach((el, index) => {
                            const cardId = el.dataset.cardId;
                            const checkbox = el.querySelector('input[type="checkbox"]');
                            cards[cardId] = { order: index, visible: checkbox?.checked ?? true };
                        });

                        // 위젯 수집
                        const widgets = {};
                        Array.from(widgetList.querySelectorAll('input[type="checkbox"]')).forEach(cb => {
                            const label = cb.nextElementSibling?.textContent?.trim();
                            const widgetDef = [
                                'validation-loop', 'bot-health', 'model-routing', 'knowledge-pipeline',
                                'cron-history', 'investment-summary', 'news-feed', 'chart-quick',
                                'system-metrics', 'alert-panel'
                            ];
                            const idx = Array.from(widgetList.querySelectorAll('label')).findIndex(l => l.textContent.trim() === label);
                            if (idx >= 0) {
                                widgets[widgetDef[idx]] = { visible: cb.checked };
                            }
                        });

                        try {
                            const res = await fetch('/api/layout/save', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ cards, widgets })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                statusBadge.textContent = '저장 완료';
                                statusBadge.style.background = 'rgba(34, 197, 94, 0.2)';
                                statusBadge.style.color = '#4ade80';
                                setTimeout(() => {
                                    statusBadge.textContent = '동기화 완료';
                                }, 3000);
                            } else {
                                statusBadge.textContent = '저장 실패';
                                statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                                statusBadge.style.color = '#f87171';
                                alert('저장 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            statusBadge.textContent = '저장 오류';
                            statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                            statusBadge.style.color = '#f87171';
                            alert('저장 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function saveGlobalLayout() {
                        const themeSelect = document.getElementById('layout-theme');
                        const compactCheckbox = document.getElementById('layout-compact');
                        const statusBadge = document.getElementById('layout-status');
                        
                        if (!themeSelect || !compactCheckbox || !statusBadge) return;

                        const global = {
                            theme: themeSelect.value,
                            compact: compactCheckbox.checked
                        };

                        try {
                            const res = await fetch('/api/layout/save', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ global })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                statusBadge.textContent = '전역 설정 저장됨';
                                statusBadge.style.background = 'rgba(34, 197, 94, 0.2)';
                                statusBadge.style.color = '#4ade80';
                                setTimeout(() => { statusBadge.textContent = '동기화 완료'; }, 3000);
                            } else {
                                alert('저장 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('저장 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function resetLayout() {
                        if (!confirm('레이아웃을 기본값으로 리셋하시겠습니까? 사용자 설정이 모두 삭제됩니다.')) return;
                        
                        const statusBadge = document.getElementById('layout-status');
                        if (!statusBadge) return;

                        statusBadge.textContent = '리셋 중...';
                        statusBadge.style.background = 'rgba(244, 63, 94, 0.2)';
                        statusBadge.style.color = '#f87171';

                        try {
                            const res = await fetch('/api/layout/reset', { method: 'POST' });
                            const data = await res.json();
                            if (data.status === 'success') {
                                statusBadge.textContent = '리셋 완료';
                                statusBadge.style.background = 'rgba(34, 197, 94, 0.2)';
                                statusBadge.style.color = '#4ade80';
                                loadLayout();
                            } else {
                                statusBadge.textContent = '리셋 실패';
                                statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                                statusBadge.style.color = '#f87171';
                                alert('리셋 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            statusBadge.textContent = '리셋 오류';
                            statusBadge.style.background = 'rgba(239, 68, 68, 0.2)';
                            statusBadge.style.color = '#f87171';
                            alert('리셋 오류: ' + friendlyErrMsg(err));
                        }
                                }
        
                                            // 실시간 메트릭/트레이싱 함수들
                                            async function loadSystemMetrics() {
                                                const badge = document.getElementById('metrics-status');
                                                const cpuEl = document.getElementById('metric-cpu');
                                                const memEl = document.getElementById('metric-memory');
                                                const diskEl = document.getElementById('metric-disk');
                                                const netEl = document.getElementById('metric-network');
                                                const gpuEl = document.getElementById('metric-gpu');
                                                const procEl = document.getElementById('metric-processes');
                        
                                                if (!badge) return;
                        
                                                badge.textContent = '로드 중...';
                                                badge.style.background = 'rgba(59, 130, 246, 0.2)';
                                                badge.style.color = '#93c5fd';
                        
                                                try {
                                                    const res = await fetch('/api/metrics/system');
                                                    const data = await res.json();
                            
                                                    if (data.status === 'success') {
                                                        badge.textContent = '로드 완료';
                                                        badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                                        badge.style.color = '#4ade80';
                                
                                                        if (cpuEl) cpuEl.querySelector('.metric-num').textContent = data.cpu.percent.toFixed(1) + '%';
                                                        if (memEl) memEl.querySelector('.metric-num').textContent = data.memory.percent.toFixed(1) + '%';
                                                        if (diskEl) diskEl.querySelector('.metric-num').textContent = data.disk.percent.toFixed(1) + '%';
                                                        if (netEl) netEl.querySelector('.metric-num').textContent = ((data.network.bytes_sent_mb + data.network.bytes_recv_mb) / 1024).toFixed(2) + ' MB/s';
                                                        if (gpuEl) gpuEl.querySelector('.metric-num').textContent = data.gpu.length > 0 ? data.gpu[0].utilization + '%' : 'N/A';
                                                        if (procEl) procEl.querySelector('.metric-num').textContent = data.process.threads;
                                                    } else {
                                                        badge.textContent = '로드 실패';
                                                        badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                                        badge.style.color = '#f87171';
                                                    }
                                                } catch (err) {
                                                    badge.textContent = '연결 실패';
                                                    badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                                    badge.style.color = '#f87171';
                                                }
                                            }
                    
                                            async function loadLLMProxyMetrics() {
                                                const container = document.getElementById('llm-proxy-metrics');
                                                if (!container) return;
                        
                                                container.innerHTML = '<div style="color: #93c5fd;">로드 중...</div>';
                        
                                                try {
                                                    const res = await fetch('/api/metrics/llm-proxy');
                                                    const data = await res.json();
                            
                                                    if (data.status === 'success') {
                                                        const lastHour = data.last_hour || {};
                                                        const byModel = data.by_model || {};
                                
                                                        container.innerHTML = `
                                                            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px;">
                                                                <div class="metric-card">
                                                                    <div class="metric-num">${lastHour.total_requests || 0}</div>
                                                                    <div class="metric-label">총 요청 수 (1시간)</div>
                                                                </div>
                                                                <div class="metric-card">
                                                                    <div class="metric-num">${lastHour.successful || 0}</div>
                                                                    <div class="metric-label">성공</div>
                                                                </div>
                                                                <div class="metric-card">
                                                                    <div class="metric-num">${lastHour.failed || 0}</div>
                                                                    <div class="metric-label">실패</div>
                                                                </div>
                                                                <div class="metric-card">
                                                                    <div class="metric-num">${((lastHour.success_rate || 0) * 100).toFixed(1)}%</div>
                                                                    <div class="metric-label">성공률</div>
                                                                </div>
                                                                <div class="metric-card">
                                                                    <div class="metric-num">${(lastHour.avg_duration_ms || 0).toFixed(0)}ms</div>
                                                                    <div class="metric-label">평균 지연시간</div>
                                                                </div>
                                                            </div>
                                                        `;
                                
                                                        // 모델별 상세
                                                        if (Object.keys(byModel).length > 0) {
                                                            container.innerHTML += '<div style="font-weight: 600; color: #fff; margin-top: 16px; margin-bottom: 8px;">모델별 상세</div>';
                                                            for (const [model, stats] of Object.entries(byModel)) {
                                                                container.innerHTML += `
                                                                    <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px; margin-bottom: 8px;">
                                                                        <div style="font-weight: 600; color: #fff; margin-bottom: 8px;">${model}</div>
                                                                        <div style="display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; font-size: 0.8rem;">
                                                                            <div>요청: ${stats.total_requests || 0}</div>
                                                                            <div>성공: ${stats.successful || 0}</div>
                                                                            <div>실패: ${stats.failed || 0}</div>
                                                                            <div>평균: ${stats.avg_duration_ms || 0}ms</div>
                                                                        </div>
                                                                    </div>
                                                                `;
                                                            }
                                                        }
                                                    } else {
                                                        container.innerHTML = '<div style="color: #f87171;">로드 실패: ' + (data.message || '알 수 없는 오류') + '</div>';
                                                    }
                                                } catch (err) {
                                                    container.innerHTML = '<div style="color: #f87171;">연결 실패: ' + friendlyErrMsg(err) + '</div>';
                                                }
                                            }
                    
                                            async function loadTraceData() {
                                                const container = document.getElementById('trace-list');
                                                const filter = document.getElementById('trace-filter')?.value || 'all';
                                                if (!container) return;
                        
                                                container.innerHTML = '<div style="color: #93c5fd;">로드 중...</div>';
                        
                                                try {
                                                    const res = await fetch('/api/metrics/trace');
                                                    const data = await res.json();
                            
                                                    if (data.status === 'success') {
                                                        let traces = data.traces || [];
                                
                                                        // 필터 적용
                                                        if (filter === 'success') {
                                                            traces = traces.filter(t => t.status === 'success');
                                                        } else if (filter === 'error') {
                                                            traces = traces.filter(t => t.status === 'error');
                                                        } else if (filter === 'slow') {
                                                            traces = traces.filter(t => (t.duration_ms || 0) > 5000);
                                                        }
                                
                                                        if (traces.length === 0) {
                                                            container.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">조건에 맞는 트레이스가 없습니다.</div>';
                                                            return;
                                                        }
                                
                                                        container.innerHTML = traces.map(t => `
                                                            <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px; display: grid; grid-template-columns: 1fr auto auto auto; gap: 12px; align-items: center; font-size: 0.8rem;">
                                                                <div style="font-weight: 600; color: #fff;">${escapeHtml(t.request_id || t.id || 'unknown')}</div>
                                                                <div style="color: ${t.status === 'error' ? '#f87171' : '#4ade80'};">${t.status || 'unknown'}</div>
                                                                <div>${(t.duration_ms || 0).toFixed(0)}ms</div>
                                                                <div style="color: var(--text-sub);">${new Date(t.timestamp).toLocaleTimeString()}</div>
                                                            </div>
                                                        `).join('');
                                                    } else {
                                                        container.innerHTML = '<div style="color: #f87171;">로드 실패: ' + (data.message || '알 수 없는 오류') + '</div>';
                                                    }
                                                } catch (err) {
                                                    container.innerHTML = '<div style="color: #f87171;">연결 실패: ' + friendlyErrMsg(err) + '</div>';
                                                }
                                            }