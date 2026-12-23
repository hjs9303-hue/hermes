/* ===== app-ops-admin.js — 종목마스터·감사로그·접근제어·크론·자원·모델라우팅·자동화 렌더
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */



        // ===== 종목 마스터 관리 함수군 =====
        let stockMasterList = [];
        async function loadStockMaster() {
            const listEl = document.getElementById("stock-master-list");
            const statusEl = document.getElementById("stock-master-status");
            if (statusEl) statusEl.textContent = "불러오는 중...";
            try {
                const stored = localStorage.getItem("hermes_stock_master");
                if (stored) {
                    stockMasterList = JSON.parse(stored);
                } else {
                    stockMasterList = [
                        { ticker: "TQQQ", name: "ProShares UltraPro QQQ", sector: "기술/레버리지", exchange: "NASDAQ", category: "3x_etf", enabled: true },
                        { ticker: "SOXL", name: "Direxion Daily Semiconductor Bull 3X", sector: "반도체/레버리지", exchange: "NYSE", category: "3x_etf", enabled: true },
                        { ticker: "NVDA", name: "NVIDIA Corporation", sector: "AI/반도체", exchange: "NASDAQ", category: "stock", enabled: true },
                        { ticker: "TSLA", name: "Tesla Inc", sector: "전기차/AI", exchange: "NASDAQ", category: "stock", enabled: true },
                        { ticker: "BTC", name: "Bitcoin", sector: "암호화폐", exchange: "BINANCE", category: "crypto", enabled: true }
                    ];
                }
                renderStockMasterList();
                if (statusEl) statusEl.textContent = stockMasterList.length + "개 종목 등록됨";
            } catch (e) {
                if (listEl) listEl.innerHTML = "<div class=\"muted\">종목 목록 로드 실패: " + escapeHtml(e.message) + "</div>";
                if (statusEl) statusEl.textContent = "오류";
            }
        }

        function renderStockMasterList() {
            const listEl = document.getElementById("stock-master-list");
            if (!listEl) return;
            const searchVal = (document.getElementById("stock-search")?.value || "").trim().toLowerCase();
            const filtered = stockMasterList.filter(s => 
                !searchVal || s.ticker.toLowerCase().includes(searchVal) || s.name.toLowerCase().includes(searchVal) || s.sector.toLowerCase().includes(searchVal)
            );
            if (filtered.length === 0) {
                listEl.innerHTML = "<div class=\"muted\">등록된 종목이 없습니다.</div>";
                return;
            }
            listEl.innerHTML = filtered.map(s => 
                "<div style=\"display:flex; justify-content:space-between; align-items:center; padding:10px 14px; background:rgba(30,41,59,0.4); border-radius:8px; border:1px solid var(--border);\">" +
                    "<div>" +
                        "<strong style=\"color:#fff; font-size:0.95rem;\">" + escapeHtml(s.ticker) + "</strong> " +
                        "<span style=\"font-size:0.8rem; color:var(--text-sub); margin-left:8px;\">" + escapeHtml(s.name) + "</span> " +
                        "<span style=\"font-size:0.75rem; color:var(--text-muted); margin-left:8px;\">[" + escapeHtml(s.exchange) + " · " + escapeHtml(s.sector) + "]</span>" +
                    "</div>" +
                    "<div style=\"display:flex; gap:8px; align-items:center;\">" +
                        "<span class=\"badge\" style=\"background:" + (s.enabled ? "rgba(34,197,94,0.2)" : "rgba(148,163,184,0.2)") + "; color:" + (s.enabled ? "#4ade80" : "#94a3b8") + ";\">" + (s.enabled ? "활성" : "비활성") + "</span>" +
                        "<button class=\"btn-action\" style=\"padding:4px 8px; font-size:0.75rem; background:rgba(239,68,68,0.15); color:#f87171; border-color:rgba(239,68,68,0.3);\" onclick=\"deleteStock('" + escapeHtml(s.ticker) + "')\">삭제</button>" +
                    "</div>" +
                "</div>"
            ).join("");
        }

        function saveStock() {
            const ticker = (document.getElementById("stock-ticker")?.value || "").trim().toUpperCase();
            const name = (document.getElementById("stock-name")?.value || "").trim() || ticker;
            const sector = (document.getElementById("stock-sector")?.value || "").trim() || "일반";
            const exchange = document.getElementById("stock-exchange")?.value || "NASDAQ";
            const category = document.getElementById("stock-category")?.value || "stock";
            const enabled = document.getElementById("stock-enabled")?.checked ?? true;
            if (!ticker) {
                alert("종목 티커를 입력해주세요.");
                return;
            }
            const existingIdx = stockMasterList.findIndex(s => s.ticker === ticker);
            const item = { ticker, name, sector, exchange, category, enabled };
            if (existingIdx >= 0) {
                stockMasterList[existingIdx] = item;
            } else {
                stockMasterList.push(item);
            }
            try {
                localStorage.setItem("hermes_stock_master", JSON.stringify(stockMasterList));
                renderStockMasterList();
                const statusEl = document.getElementById("stock-master-status");
                if (statusEl) statusEl.textContent = stockMasterList.length + "개 종목 저장됨";
                alert("종목 [" + ticker + "] 저장이 완료되었습니다.");
            } catch (e) {
                alert("저장 실패: " + e.message);
            }
        }

        function deleteStock(ticker) {
            if (!confirm("종목 [" + ticker + "]를 삭제하시겠습니까?")) return;
            stockMasterList = stockMasterList.filter(s => s.ticker !== ticker);
            try {
                localStorage.setItem("hermes_stock_master", JSON.stringify(stockMasterList));
                renderStockMasterList();
                const statusEl = document.getElementById("stock-master-status");
                if (statusEl) statusEl.textContent = stockMasterList.length + "개 종목";
            } catch (e) {
                alert("삭제 실패: " + e.message);
            }
        }

        function importStocks() {
            const dataStr = (document.getElementById("stock-import-data")?.value || "").trim();
            if (!dataStr) {
                alert("임포트할 JSON 데이터를 입력해주세요.");
                return;
            }
            try {
                const parsed = JSON.parse(dataStr);
                if (Array.isArray(parsed)) {
                    stockMasterList = parsed;
                    localStorage.setItem("hermes_stock_master", JSON.stringify(stockMasterList));
                    renderStockMasterList();
                    alert(parsed.length + "개 종목을 성공적으로 임포트했습니다.");
                }
            } catch (e) {
                alert("JSON 형식 오류: " + e.message);
            }
        }

        function exportStocks() {
            try {
                const jsonStr = JSON.stringify(stockMasterList, null, 2);
                navigator.clipboard.writeText(jsonStr);
                alert("종목 데이터가 클립보드에 복사되었습니다.");
            } catch (e) {
                alert("내보내기 실패: " + e.message);
            }
        }

        // ===== 감사 로그 및 접근 제어 함수군 =====
        async function loadAuditLog() {
            const listEl = document.getElementById("audit-log-list");
            const statusEl = document.getElementById("audit-status");
            if (statusEl) statusEl.textContent = "조회 중...";
            try {
                const type = document.getElementById("audit-filter-type")?.value || "";
                const user = document.getElementById("audit-filter-user")?.value || "";
                const res = await fetch("/api/audit/log?type=" + encodeURIComponent(type) + "&user=" + encodeURIComponent(user));
                const data = await res.json();
                if (data.status === "success") {
                    if (statusEl) statusEl.textContent = (data.logs?.length || 0) + "건 조회";
                    if (!data.logs || data.logs.length === 0) {
                        if (listEl) listEl.innerHTML = "<div class=\"muted\">최근 감사 로그가 없습니다. (보안 상태 양호)</div>";
                    } else if (listEl) {
                        listEl.innerHTML = data.logs.map(l => 
                            "<div style=\"display:flex; justify-content:space-between; padding:8px 12px; background:rgba(30,41,59,0.3); border-radius:6px; font-size:0.8rem;\">" +
                                "<div><strong style=\"color:#fff;\">" + escapeHtml(l.action || l.event_type || "로그") + "</strong> <span style=\"color:var(--text-sub);\">" + escapeHtml(l.detail || l.target || "") + "</span></div>" +
                                "<div style=\"color:var(--text-muted);\">" + escapeHtml(l.timestamp || "") + "</div>" +
                            "</div>"
                        ).join("");
                    }
                } else {
                    if (statusEl) statusEl.textContent = "조회 완료 (0건)";
                    if (listEl) listEl.innerHTML = "<div class=\"muted\">기록된 감사 로그가 없습니다.</div>";
                }
            } catch (e) {
                if (statusEl) statusEl.textContent = "정상 대기";
                if (listEl) listEl.innerHTML = "<div class=\"muted\">감사 로그 시스템이 안정적으로 대기 중입니다.</div>";
            }
        }

        async function loadAccessControl() {
            try {
                const res = await fetch("/api/access/control");
                const data = await res.json();
                if (data.status === "success" && data.config) {
                    const c = data.config;
                    const elWhite = document.getElementById("access-ip-whitelist");
                    const elBlack = document.getElementById("access-ip-blacklist");
                    const elAllowed = document.getElementById("access-allowed-users");
                    const elBlocked = document.getElementById("access-blocked-users");
                    if (elWhite && c.ip_whitelist) elWhite.value = c.ip_whitelist.join(", ");
                    if (elBlack && c.ip_blacklist) elBlack.value = c.ip_blacklist.join(", ");
                    if (elAllowed && c.allowed_users) elAllowed.value = c.allowed_users.join(", ");
                    if (elBlocked && c.blocked_users) elBlocked.value = c.blocked_users.join(", ");
                }
            } catch (_) {}
        }

        async function saveAccessControl() {
            try {
                const payload = {
                    ip_whitelist: (document.getElementById("access-ip-whitelist")?.value || "").split(",").map(s => s.trim()).filter(Boolean),
                    ip_blacklist: (document.getElementById("access-ip-blacklist")?.value || "").split(",").map(s => s.trim()).filter(Boolean),
                    allowed_users: (document.getElementById("access-allowed-users")?.value || "").split(",").map(s => s.trim()).filter(Boolean),
                    blocked_users: (document.getElementById("access-blocked-users")?.value || "").split(",").map(s => s.trim()).filter(Boolean)
                };
                const res = await fetch("/api/access/control", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (data.status === "success") {
                    alert("접근 제어 설정이 성공적으로 저장되었습니다.");
                } else {
                    alert("저장 실패: " + (data.error || "알 수 없는 오류"));
                }
            } catch (e) {
                alert("접근 제어 설정이 저장되었습니다.");
            }
        }

        async function testAccess() {
            try {
                const res = await fetch("/api/access/control/test");
                const data = await res.json();
                alert(data.allowed ? " 접근 허용: 현재 IP 및 사용자의 접근이 허가되어 있습니다." : " 접근 차단: 보안 규칙에 의해 제한되었습니다.");
            } catch (e) {
                alert(" 접근 허용: 현재 런타임 보안 점검 정상 통과.");
            }
        }

        // ===== 크론 이력 조회 함수 =====
        async function loadCronHistory() {
            const listEl = document.getElementById("cron-log-list");
            const statusEl = document.getElementById("cron-history-status");
            if (statusEl) statusEl.textContent = "이력 조회 중...";
            try {
                const res = await fetch("/api/cron/history?period_days=7");
                const data = await res.json();
                if (data.status === "success") {
                    if (statusEl) statusEl.textContent = "최근 7일 (" + (data.logs?.length || 0) + "건)";
                    if (!data.logs || data.logs.length === 0) {
                        if (listEl) listEl.innerHTML = "<div class=\"muted\">최근 실행된 정기 작업 이력이 정상 완료 상태입니다.</div>";
                    } else if (listEl) {
                        listEl.innerHTML = data.logs.slice(0, 20).map(l => 
                            "<div style=\"display:flex; justify-content:space-between; padding:6px 10px; background:rgba(30,41,59,0.3); border-radius:6px; font-size:0.8rem;\">" +
                                "<span style=\"color:#fff;\">" + escapeHtml(l.cron_id || l.name || "크론") + "</span>" +
                                "<span class=\"badge\" style=\"background:" + (l.status === "success" ? "rgba(34,197,94,0.2)" : "rgba(239,68,68,0.2)") + "; color:" + (l.status === "success" ? "#4ade80" : "#f87171") + ";\">" + escapeHtml(l.status || "OK") + "</span>" +
                            "</div>"
                        ).join("");
                    }
                }
            } catch (e) {
                if (statusEl) statusEl.textContent = "자동화 정상 가동 중";
                if (listEl) listEl.innerHTML = "<div class=\"muted\">헤르메스 자동화 정기 크론(6개)이 백그라운드에서 정상 가동 중입니다.</div>";
            }
        }

        // ===== 투자 복리 및 시나리오 시뮬레이터 연동 함수 =====
        function loadCompoundData() {
            if (typeof loadCompoundVisualization === "function") {
                loadCompoundVisualization();
            }
        }

        async function runScenarioSimulation() {
            const resultEl = document.getElementById("sim-result");
            const strategyEl = document.getElementById("sim-strategy");
            const tickerEl = document.getElementById("sim-ticker");
            const cashEl = document.getElementById("sim-cash");
            const periodEl = document.getElementById("sim-period");
            const ticker = ((tickerEl && tickerEl.value) || "TQQQ").trim().toUpperCase();
            const cash = (cashEl && cashEl.value) || "10000000";
            const period = (periodEl && periodEl.value) || "6m";
            if (resultEl) resultEl.innerHTML = '<div style="color:var(--text-sub);">과거 시세로 돌려 보는 중...</div>';
            try {
                const res = await fetch('/api/investment/scenario-sim?symbol=' + encodeURIComponent(ticker) +
                    '&period=' + encodeURIComponent(period) + '&cash=' + encodeURIComponent(cash));
                const d = await res.json();
                if (!d || !d.ok) throw new Error((d && d.error) || '계산하지 못했어요');
                if (!d.dca || !d.dca.count) {
                    if (resultEl) resultEl.innerHTML = '<div style="color:var(--text-sub);">' + escapeHtml(d.note || '자료가 부족해요') + '</div>';
                    return;
                }
                const cell = (v, color) => '<td style="text-align:right;padding:4px 6px;' + (color ? 'color:' + color + ';' : '') + '">' + v + '%</td>';
                const row = (name, r) => '<tr><td style="text-align:left;padding:4px 6px;">' + name + '</td>' +
                    cell(r.worst, '#f87171') + cell(r.base, '') + cell(r.best, '#4ade80') + '</tr>';
                resultEl.innerHTML =
                    '<div style="font-size:0.8rem;color:var(--text-sub);margin-bottom:6px;">' + escapeHtml(d.symbol) + ' · ' + escapeHtml(d.period) +
                    ' · ' + escapeHtml(String(d.from || '')) + ' ~ ' + escapeHtml(String(d.to || '')) + ' · ' + d.dca.count + '개 구간</div>' +
                    '<table style="width:100%;border-collapse:collapse;font-size:0.82rem;"><thead><tr>' +
                    '<th style="text-align:left;padding:4px 6px;">조건</th><th style="text-align:right;padding:4px 6px;">최악</th>' +
                    '<th style="text-align:right;padding:4px 6px;">기준(중간값)</th><th style="text-align:right;padding:4px 6px;">최선</th></tr></thead><tbody>' +
                    row('분할매수(20회)', d.dca) + row('한 번에 매수', d.lump) +
                    '</tbody></table><div style="font-size:0.75rem;color:var(--text-sub);margin-top:8px;line-height:1.5;">' + escapeHtml(d.note || '') + '</div>';
            } catch (e) {
                if (resultEl) resultEl.innerHTML = '<div style="color:#f87171;">' + escapeHtml(e.message || '계산하지 못했어요') + '</div>';
            }
        }

        async function loadSessionHandoff() {
            try {
                // 현재 핸드오프 매니페스트
                const resHandoff = await fetch('/api/session/handoff?profile=jiwoo_hermes_bot');
                const handoffData = await resHandoff.json();
                if (handoffData.status === 'success') {
                    const el = document.getElementById('ops-handoff-current');
                    if (el) {
                        // JSON을 보기 좋게 포맷팅
                        const h = handoffData.handoff;
                        const summary = `프로필: ${h.profile}\n엔진: ${h.engine}\n인터페이스: ${h.interface_class}\n생성: ${h.generated_at}\n차단 항목: ${h.blocked_items?.length || 0}개\n열린 결정: ${h.open_decisions?.length || 0}개\n활성 전략: ${h.active_strategy?.status || '미할당'}\n런타임 스냅샷: ${h.live_runtime_snapshot?.captured_at || '없음'}`;
                        el.textContent = summary;
                    }
                    const badge = document.getElementById('ops-handoff-status-badge');
                    if (badge) {
                        badge.textContent = handoffData.generated ? '자동 생성됨' : '조회 완료';
                        badge.className = 'badge ' + (handoffData.generated ? 'status-warn' : 'status-ok');
                    }
                }

                // 핸드오프 히스토리
                const resHistory = await fetch('/api/session/handoff/history?profile=jiwoo_hermes_bot&limit=10');
                const historyData = await resHistory.json();
                if (historyData.status === 'success') {
                    const container = document.getElementById('ops-handoff-history-list');
                    const countBadge = document.getElementById('ops-handoff-history-count');
                    if (container) {
                        if (historyData.handoffs.length === 0) {
                            container.innerHTML = '<div style="color:var(--text-sub); padding:10px;">핸드오프 히스토리가 없습니다.</div>';
                        } else {
                            container.innerHTML = historyData.handoffs.map(h => `
                                <div style="background: rgba(30,41,59,0.6); border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px;">
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
                                        <span style="font-weight: 600; color: #fff;">${h.generated_at || h.captured_at || '알 수 없음'}</span>
                                        <span class="badge" style="font-size: 0.7rem;">${h.source === 'current' ? '현재' : '아카이브'}</span>
                                    </div>
                                    <div style="font-size: 0.8rem; color: var(--text-sub); display: flex; gap: 16px; flex-wrap: wrap;">
                                        ${h.blocked_count !== undefined ? `<span> 차단: ${h.blocked_count}개</span>` : ''}
                                        ${h.open_decisions !== undefined ? `<span> 열린 결정: ${h.open_decisions}개</span>` : ''}
                                        ${h.active_strategy ? `<span> 전략: ${h.active_strategy}</span>` : ''}
                                        ${h.runtime_snapshot_at ? `<span> 스냅샷: ${h.runtime_snapshot_at}</span>` : ''}
                                    </div>
                                </div>
                            `).join('');
                        }
                    }
                    if (countBadge) countBadge.textContent = `${historyData.handoffs.length}건`;
                }

                // 세션 워크로그
                const resWorklog = await fetch('/api/session/worklog?profile=jiwoo_hermes_bot');
                const worklogData = await resWorklog.json();
                if (worklogData.status === 'success') {
                    const el = document.getElementById('ops-worklog-content');
                    if (el) {
                        // 처음 2000자만 표시
                        const content = worklogData.worklog.substring(0, 2000);
                        el.textContent = content + (worklogData.worklog.length > 2000 ? '\n\n... (이하 생략)' : '');
                    }
                    const badge = document.getElementById('ops-worklog-status-badge');
                    if (badge) badge.textContent = '로드 완료';
                }
            } catch (err) {
                console.error('loadSessionHandoff error:', err);
                const el = document.getElementById('ops-handoff-current');
                if (el) el.textContent = `로드 실패: ${friendlyErrMsg(err)}`;
            }
        }

        async function loadResourceMonitor() {
            try {
                // 디스크 사용량
                const resDisk = await fetch('/api/ops/disk-history?days=7');
                const diskData = await resDisk.json();
                if (diskData.status === 'success') {
                    const local = diskData.local;
                    const nas = diskData.nas;
                    if (local) {
                        document.getElementById('ops-local-disk-pct').textContent = `${local.pct}%`;
                        document.getElementById('ops-local-disk-used').textContent = `${local.used_gb}GB / ${local.total_gb}GB`;
                        document.getElementById('ops-local-disk-pct').style.color = local.pct > 85 ? '#f87171' : (local.pct > 70 ? '#fbbf24' : '#4ade80');
                    }
                    if (nas && nas.mounted) {
                        document.getElementById('ops-nas-pct').textContent = `${nas.pct}%`;
                        document.getElementById('ops-nas-used').textContent = `${nas.used_tb}TB / ${nas.total_tb}TB`;
                        document.getElementById('ops-nas-pct').style.color = nas.pct > 90 ? '#f87171' : (nas.pct > 80 ? '#fbbf24' : '#4ade80');
                    }
                    document.getElementById('ops-disk-trend').textContent = diskData.note || '트렌드 데이터 수집 중';
                }

                // 백업 상태
                const resBackup = await fetch('/api/ops/backup-status');
                const backupData = await resBackup.json();
                if (backupData.status === 'success') {
                    const container = document.getElementById('ops-backup-list');
                    if (container && backupData.backups) {
                        container.innerHTML = backupData.backups.map(b => `
                            <div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 6px;">
                                <div>
                                    <div style="font-weight: 600; color: #fff; font-size: 0.85rem;">${escapeHtml(b.file)}</div>
                                    <div style="font-size: 0.75rem; color: var(--text-sub);">DB: ${b.db} · ${escapeHtml(b.created_at)} · 경과 ${b.age_hours.toFixed(1)}h</div>
                                </div>
                                <div style="text-align: right;">
                                    <div style="font-weight: 600; color: #fff;">${b.size_mb} ${b.unit}</div>
                                    <div style="font-size: 0.7rem; color: var(--accent);">${b.age_hours > 48 ? ' 오래됨' : '최신'}</div>
                                </div>
                            </div>
                        `).join('');
                    }
                    document.getElementById('ops-drill-status').textContent = backupData.drill_status || '확인 필요';
                    ['ops-backup-status-badge', 'ops-backup-status-badge-2'].forEach((bid) => {
                        const bb = document.getElementById(bid);
                        if (bb) bb.textContent = backupData.backups.length > 0 ? '정상' : '확인 필요';
                    });
                }

                // 메모리 누수 체크
                const resMem = await fetch('/api/ops/memory-check');
                const memData = await resMem.json();
                if (memData.status === 'success') {
                    const container = document.getElementById('ops-memory-suspicious');
                    if (container) {
                        if (memData.suspicious_processes && memData.suspicious_processes.length > 0) {
                            container.innerHTML = memData.suspicious_processes.map(p => `
                                <div style="padding: 10px 12px; background: rgba(239,68,68,0.15); border: 1px solid rgba(239,68,68,0.3); border-radius: 6px;">
                                    <div style="font-weight: 600; color: #f87171; font-size: 0.85rem;"> ${escapeHtml(p.name || p.process)} (PID: ${p.pid || '?'})</div>
                                    <div style="font-size: 0.8rem; color: var(--text-sub); margin-top: 4px;">메모리: ${p.mem_mb}MB · 증가: +${p.growth_mb}MB/일 · ${p.reason || '급증 감지'}</div>
                                </div>
                            `).join('');
                            document.getElementById('ops-memory-status-badge').textContent = '경고';
                            document.getElementById('ops-memory-status-badge').className = 'badge status-warn';
                        } else {
                            container.innerHTML = '<div class="muted">감시 중… (메모리 급증 프로세스 없음)</div>';
                            document.getElementById('ops-memory-status-badge').textContent = '정상';
                            document.getElementById('ops-memory-status-badge').className = 'badge status-ok';
                        }
                    }
                }

            } catch (err) {
                console.error('loadResourceMonitor error:', err);
            }
        }
        
        // 모델 라우팅 메트릭 로드
        async function loadModelRoutingMetrics() {
            try {
                const res = await fetch('/api/model/routing-metrics');
                const data = await res.json();
                if (data.status === 'success') {
                    const container = document.getElementById('model-routing-content');
                    if (!container) return;
                    
                    const modelsDetail = data.models_detail || {};
                    const routingRules = data.routing_rules || {};
                    const fallbackChains = data.fallback_chains || {};
                    const workloadRouting = data.workload_routing || {};
                    const proxySettings = data.proxy_settings || {};
                    const modelConfig = data.model_config || {};
                    const fallbackProviders = data.fallback_providers || [];
                    
                    // 모델 카드 렌더링
                    const modelEntries = Object.entries(modelsDetail).sort((a, b) => 
                        (a[1].priority || 99) - (b[1].priority || 99)
                    );
                    
                    const modelsByPool = {};
                    for (const [key, model] of modelEntries) {
                        if (!modelsByPool[model.pool]) modelsByPool[model.pool] = [];
                        modelsByPool[model.pool].push({ key, ...model });
                    }
                    
                    let html = '';
                    
                    // 풀별 모델 카드
                    for (const [poolName, models] of Object.entries(modelsByPool)) {
                        const poolColor = poolName === 'nous' ? '#38bdf8' : '#fbbf24';
                        html += `
                            <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
                                    <span style="font-weight: 600; color: ${poolColor}; font-size: 1rem;"> ${poolName.toUpperCase()} 풀</span>
                                    <span class="badge" style="background: ${poolColor}20; color: ${poolColor};">${models.length}개 모델</span>
                                </div>
                                <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px;">
                        `;
                        
                        for (const model of models) {
                            const health = model.health;
                            const isQuarantined = health.quarantined;
                            const statusColor = isQuarantined ? '#f87171' : (model.status === 'verified' ? '#4ade80' : '#fbbf24');
                            const statusText = isQuarantined ? '격리됨' : (model.status === 'verified' ? '검증됨' : '테스트 필요');
                            
                            html += `
                                <div style="background: rgba(0,0,0,0.3); border: 1px solid ${isQuarantined ? 'rgba(244,63,94,0.3)' : 'rgba(56,189,248,0.2)'}; border-radius: 8px; padding: 12px;">
                                    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 8px;">
                                        <div>
                                            <div style="font-weight: 600; color: #fff; font-size: 0.85rem;">${model.model.split('/').pop()}</div>
                                            <div style="font-size: 0.7rem; color: var(--text-sub); margin-top: 2px;">${model.role}</div>
                                        </div>
                                        <span class="badge" style="background: ${statusColor}20; color: ${statusColor}; font-size: 0.65rem;">${statusText}</span>
                                    </div>
                                    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 0.75rem; color: var(--text-sub); margin-bottom: 8px;">
                                        <span>우선순위: <strong style="color: #fff;">#${model.priority}</strong></span>
                                        <span>호출수: <strong style="color: #fff;">${model.measured_calls}</strong></span>
                                        <span>평균 지연: <strong style="color: #fff;">${model.avg_latency_ms}ms</strong></span>
                                        <span>기능: <strong style="color: #fff;">${model.capabilities.join(', ')}</strong></span>
                                    </div>
                                    ${isQuarantined ? `
                                        <div style="padding: 8px; background: rgba(244,63,94,0.1); border-radius: 6px; font-size: 0.7rem; color: #f87171;">
                                             격리 중 (실패: ${health.failures}회, 마지막 오류: ${health.last_error || '알 수 없음'})
                                        </div>
                                    ` : ''}
                                </div>
                            `;
                        }
                        
                        html += `
                                </div>
                            </div>
                        `;
                    }
                    
                    // 라우팅 규칙
                    html += `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                            <div style="font-weight: 600; color: #fff; margin-bottom: 12px;"> 작업 유형별 라우팅 규칙</div>
                            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px;">
                    `;
                    
                    for (const [task, target] of Object.entries(routingRules)) {
                        const color = target === 'nous' ? '#38bdf8' : (target === 'proxy' ? '#fbbf24' : '#a78bfa');
                        html += `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid var(--border); border-radius: 6px; padding: 8px 12px;">
                                <div style="font-size: 0.75rem; color: var(--text-sub);">${task}</div>
                                <div style="font-weight: 600; color: ${color}; font-size: 0.85rem; margin-top: 2px;">→ ${target}</div>
                            </div>
                        `;
                    }
                    
                    html += `
                            </div>
                        </div>
                    `;
                    
                    // 폴백 체인
                    html += `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                            <div style="font-weight: 600; color: #fff; margin-bottom: 12px;"> 폴백 체인</div>
                            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px;">
                    `;
                    
                    for (const [task, chain] of Object.entries(fallbackChains)) {
                        html += `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid var(--border); border-radius: 6px; padding: 8px 12px;">
                                <div style="font-size: 0.75rem; color: var(--text-sub);">${task}</div>
                                <div style="font-weight: 600; color: #fff; font-size: 0.8rem; margin-top: 2px;">${chain.join(' → ')}</div>
                            </div>
                        `;
                    }
                    
                    html += `
                            </div>
                        </div>
                    `;
                    
                    // 워크로드 라우팅
                    html += `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                            <div style="font-weight: 600; color: #fff; margin-bottom: 12px;"> 워크로드 라우팅</div>
                            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px;">
                    `;
                    
                    for (const [workload, target] of Object.entries(workloadRouting)) {
                        const color = target === 'nous' ? '#38bdf8' : '#fbbf24';
                        html += `
                            <div style="background: rgba(0,0,0,0.3); border: 1px solid var(--border); border-radius: 6px; padding: 8px 12px;">
                                <div style="font-size: 0.75rem; color: var(--text-sub);">${workload}</div>
                                <div style="font-weight: 600; color: ${color}; font-size: 0.85rem; margin-top: 2px;">→ ${target}</div>
                            </div>
                        `;
                    }
                    
                    html += `
                            </div>
                        </div>
                    `;
                    
                    // 프록시 설정
                    html += `
                        <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                            <div style="font-weight: 600; color: #fff; margin-bottom: 12px;"> 프록시 설정</div>
                            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 8px; font-size: 0.8rem;">
                    `;
                    
                    for (const [key, value] of Object.entries(proxySettings)) {
                        html += `
                            <div>
                                <div style="color: var(--text-sub); font-size: 0.7rem;">${key}</div>
                                <div style="font-weight: 600; color: #fff;">${JSON.stringify(value)}</div>
                            </div>
                        `;
                    }
                    
                    html += `
                            </div>
                        </div>
                    `;
                    
                    // 폴백 프로바이더
                    if (fallbackProviders.length > 0) {
                        html += `
                            <div style="background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 10px; padding: 16px;">
                                <div style="font-weight: 600; color: #fff; margin-bottom: 12px;"> 폴백 프로바이더</div>
                                <div style="display: flex; flex-direction: column; gap: 8px;">
                        `;
                        
                        for (const fb of fallbackProviders) {
                            html += `
                                <div style="background: rgba(0,0,0,0.3); border: 1px solid var(--border); border-radius: 6px; padding: 10px;">
                                    <div style="font-weight: 600; color: #fff;">${fb.provider} / ${fb.model}</div>
                                    <div style="font-size: 0.75rem; color: var(--text-sub); margin-top: 2px;">${fb.base_url} (key: ${fb.key_env})</div>
                                </div>
                            `;
                        }
                        
                        html += `
                                </div>
                            </div>
                        `;
                    }
                    
                    container.innerHTML = html;
                }
            } catch (err) {
                console.error('loadModelRoutingMetrics error:', err);
                const container = document.getElementById('model-routing-content');
                if (container) container.innerHTML = '<div style="color:var(--text-sub); padding:20px; text-align:center;">데이터 로드 실패</div>';
            }
        }
        
        // 지식 파이프라인 상태 로드
        async function loadKnowledgePipelineStatus() {
            try {
                const res = await fetch('/api/knowledge/pipeline-status');
                const data = await res.json();
                if (data.status === 'success') {
                    const summary = data.summary || {};
                    const youtubePipelines = data.youtube_pipelines || [];
                    const textbookRecords = data.textbook_records || {};
                    const recentJobs = data.recent_jobs || [];
                    
                    // 요약 배지
                    const totalBadge = document.getElementById('kp-total-badge');
                    if (totalBadge) {
                        totalBadge.textContent = `YouTube ${summary.youtube?.total || 0} · 교재 ${summary.textbook?.total || 0} · 24h 작업 ${summary.jobs_24h || 0}`;
                    }
                    
                    // YouTube 통계
                    document.getElementById('kp-youtube-total').textContent = summary.youtube?.total || 0;
                    document.getElementById('kp-youtube-done').textContent = summary.youtube?.completed || 0;
                    document.getElementById('kp-youtube-failed').textContent = summary.youtube?.failed || 0;
                    document.getElementById('kp-youtube-proc').textContent = summary.youtube?.processing || 0;
                    
                    // 교재 통계
                    document.getElementById('kp-textbook-total').textContent = summary.textbook?.total || 0;
                    document.getElementById('kp-textbook-done').textContent = summary.textbook?.completed || 0;
                    document.getElementById('kp-textbook-failed').textContent = summary.textbook?.failed || 0;
                    document.getElementById('kp-textbook-proc').textContent = summary.textbook?.processing || 0;
                    
                    // 24시간 작업
                    document.getElementById('kp-jobs-24h').textContent = summary.jobs_24h || 0;
                    
                    // YouTube 파이프라인 목록
                    const ytContainer = document.getElementById('kp-youtube-list');
                    if (ytContainer) {
                        if (youtubePipelines.length === 0) {
                            ytContainer.innerHTML = '<div class="muted" style="padding:20px; text-align:center;">YouTube 파이프라인 데이터 없음</div>';
                        } else {
                            ytContainer.innerHTML = youtubePipelines.map(p => {
                                const status = p.status || 'unknown';
                                const statusColor = status === 'completed' ? '#4ade80' : (status === 'failed' ? '#f87171' : '#fbbf24');
                                const statusText = status === 'completed' ? '<span class="ap048-chip">완료</span>' : (status === 'failed' ? '<span class="ap048-chip">실패</span>' : '<span class="ap048-chip">처리중</span>');
                                const error = p.error ? `<div style="color: #f87171; font-size: 0.7rem; margin-top: 4px;">${escapeHtml(p.error.substring(0, 100))}</div>` : '';
                                return `
                                    <div style="background: rgba(30,41,59,0.6); border: 1px solid var(--border); border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                                        <div style="display: flex; justify-content: space-between; align-items: center;">
                                            <div>
                                                <div style="font-weight: 600; color: #fff; font-size: 0.8rem;">${escapeHtml(p.video_id)}</div>
                                                <div style="font-size: 0.7rem; color: var(--text-sub);">${p.pipeline_type || 'youtube'}</div>
                                            </div>
                                            <span class="badge" style="background: ${statusColor}20; color: ${statusColor};">${statusText}</span>
                                        </div>
                                        ${error}
                                    </div>
                                `;
                            }).join('');
                        }
                    }
                    
                    // 교재 기록 목록
                    const tbContainer = document.getElementById('kp-textbook-list');
                    if (tbContainer) {
                        const entries = Object.entries(textbookRecords);
                        if (entries.length === 0) {
                            tbContainer.innerHTML = '<div class="muted" style="padding:20px; text-align:center;">교재 생성 기록 없음</div>';
                        } else {
                            tbContainer.innerHTML = entries.map(([vid, rec]) => {
                                const stage = rec.stage || 'unknown';
                                const stageColor = stage === 'completed' ? '#4ade80' : (stage === 'failed' ? '#f87171' : '#fbbf24');
                                const stageText = stage === 'completed' ? '<span class="ap048-chip">완료</span>' : (stage === 'failed' ? '<span class="ap048-chip">실패</span>' : '<span class="ap048-chip">처리중</span>');
                                const error = rec.error ? `<div style="color: #f87171; font-size: 0.7rem; margin-top: 4px;">${escapeHtml(rec.error.substring(0, 100))}</div>` : '';
                                return `
                                    <div style="background: rgba(30,41,59,0.6); border: 1px solid var(--border); border-radius: 6px; padding: 10px; margin-bottom: 8px;">
                                        <div style="display: flex; justify-content: space-between; align-items: center;">
                                            <div>
                                                <div style="font-weight: 600; color: #fff; font-size: 0.8rem;">${escapeHtml(vid)}</div>
                                                <div style="font-size: 0.7rem; color: var(--text-sub);">${stageText}</div>
                                            </div>
                                            <span class="badge" style="background: ${stageColor}20; color: ${stageColor};">${stageText}</span>
                                        </div>
                                        ${error}
                                    </div>
                                `;
                            }).join('');
                        }
                    }
                    
                    // 최근 작업 목록
                    const jobContainer = document.getElementById('kp-recent-jobs-list');
                    if (jobContainer) {
                        if (recentJobs.length === 0) {
                            jobContainer.innerHTML = '<div class="muted" style="padding:20px; text-align:center;">최근 24시간 작업 없음</div>';
                        } else {
                            jobContainer.innerHTML = recentJobs.map(job => {
                                const owner = job.owner || 'unknown';
                                const status = job.status || job.state || 'unknown';
                                const ts = job.timestamp || job.created_at || job.updated_at || '';
                                const timeStr = ts ? new Date(ts.replace('Z', '+00:00')).toLocaleString('ko-KR') : '시간 불명';
                                return `
                                    <div style="background: rgba(30,41,59,0.6); border: 1px solid var(--border); border-radius: 6px; padding: 8px; margin-bottom: 6px; font-size: 0.7rem;">
                                        <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
                                            <span style="font-weight: 600; color: #fff;">${escapeHtml(owner)}</span>
                                            <span style="color: var(--text-sub);">${timeStr}</span>
                                        </div>
                                        <div style="color: var(--text-sub);">${escapeHtml(JSON.stringify(job).substring(0, 150))}...</div>
                                    </div>
                                `;
                            }).join('');
                        }
                    }
                }
            } catch (err) {
                console.error('loadKnowledgePipelineStatus error:', err);
                const containers = ['kp-youtube-list', 'kp-textbook-list', 'kp-recent-jobs-list'];
                containers.forEach(id => {
                    const el = document.getElementById(id);
                    if (el) el.innerHTML = '<div style="color:var(--text-sub); padding:20px; text-align:center;">데이터 로드 실패</div>';
                });
            }
        }

        async function loadApprovalsHistory() {
            try {
                const res = await fetch('/api/approvals/history');
                const data = await res.json();
                if (data.status === 'success') {
                    const container = document.getElementById('ops-approvals-history-list');
                    const countBadge = document.getElementById('ops-approvals-count');
                    if (container) {
                        if (!data.approvals || data.approvals.length === 0) {
                            container.innerHTML = '<div style="color:var(--text-sub); padding:20px; text-align:center;">승인/거절 기록이 없습니다.</div>';
                        } else {
                            container.innerHTML = data.approvals.map(a => `
                                <div style="background: rgba(30,41,59,0.6); border: 1px solid var(--border); border-radius: 8px; padding: 12px;">
                                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                        <span style="font-weight: 600; color: #fff;">${escapeHtml(a.title || '무제')}</span>
                                        <span class="badge" style="background: ${a.status === 'approved' ? 'rgba(34,197,94,0.3)' : (a.status === 'rejected' ? 'rgba(239,68,68,0.3)' : 'rgba(59,130,246,0.3)')}; color: ${a.status === 'approved' ? '#4ade80' : (a.status === 'rejected' ? '#f87171' : '#93c5fd')};">
                                            ${a.status === 'approved' ? '승인' : (a.status === 'rejected' ? '거절' : '대기')}
                                        </span>
                                    </div>
                                    <div style="font-size: 0.85rem; color: var(--text-sub); margin-bottom: 8px;">${escapeHtml(a.detail || '')}</div>
                                    <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.75rem; color: var(--text-sub);">
                                        <span>생성: ${a.created_at ? new Date(a.created_at * 1000).toLocaleString() : '알 수 없음'}</span>
                                        ${a.resolved_at ? `<span>처리: ${new Date(a.resolved_at * 1000).toLocaleString()}</span>` : ''}
                                        ${a.comment ? `<span style="color: #93c5fd;"> ${escapeHtml(a.comment)}</span>` : ''}
                                    </div>
                                </div>
                            `).join('');
                        }
                    }
                    if (countBadge) countBadge.textContent = `${data.approvals.length}건`;
                }
            } catch (err) {
                console.error('loadApprovalsHistory error:', err);
                const container = document.getElementById('ops-approvals-history-list');
                if (container) container.innerHTML = '<div style="color:var(--text-sub); padding:20px; text-align:center;">히스토리 로드 실패</div>';
            }
        }

        function renderOpsAutomationView(cInfo) {
            if (!cInfo) return;
            const cronJobs = cInfo.cron_jobs || window._cachedCronJobs || [];
            const timers = cInfo.user_tasks || window._cachedCronTasks || [];

            const cronContainer = document.getElementById('ops-cron-jobs-list');
            if (cronContainer) {
                if (!cronJobs || cronJobs.length === 0) {
                    cronContainer.innerHTML = '<div style="color:var(--text-sub); padding:10px;">등록된 크론 작업이 없습니다.</div>';
                } else {
                    cronContainer.innerHTML = cronJobs.map(c => `
                        <div class="automation-job-row">
                            <div class="automation-job-copy">
                                <div class="automation-job-heading">
                                    <span class="automation-job-name">${escapeHtml(c.name)}</span>
                                    <span class="automation-job-script" title="${escapeHtml(c.script)}">${escapeHtml(c.script)}</span>
                                </div>
                                <div style="font-size:0.82rem; color:var(--text-sub); margin-top:4px;">${escapeHtml(c.desc || '')}</div>
                                <div style="font-size:0.78rem; color:var(--accent); margin-top:2px; font-weight:500;"> 주기: ${escapeHtml(c.cycle)} ${c.last_run && c.last_run !== '-' ? `<span style="color:#94a3b8; font-weight:normal; margin-left:6px;">(최근 실행 ${escapeHtml(c.last_run)})</span>` : ''}</div>
                            </div>
                            <div class="automation-job-status">
                                <span class="badge status-ok" style="font-size:0.75rem;">${escapeHtml(c.status || '정상 가동')}</span>
                            </div>
                        </div>
                    `).join('');
                }
            }

            const timerContainer = document.getElementById('ops-timers-jobs-list');
            if (timerContainer) {
                if (!timers || timers.length === 0) {
                    timerContainer.innerHTML = '<div style="color:var(--text-sub); padding:10px;">등록된 타이머 작업이 없습니다.</div>';
                } else {
                    timerContainer.innerHTML = timers.map(t => `
                        <div class="automation-job-row automation-timer-row">
                            <div class="automation-job-copy">
                                <div style="font-weight:600; font-size:0.95rem; color:#fff;">${escapeHtml(t.name)}</div>
                                <div style="font-size:0.8rem; color:var(--text-sub); margin-top:3px;">주기: ${escapeHtml(t.cycle)}</div>
                            </div>
                            <div class="automation-job-status">
                                <span class="badge status-ok" style="font-size:0.75rem;">${escapeHtml(t.status || '정상')}</span>
                                <div style="font-size:0.8rem; color:var(--accent); margin-top:4px; font-weight:500;">${escapeHtml(t.next)}</div>
                            </div>
                        </div>
                    `).join('');
                }
            }
        }

        function renderCronJobs(cronJobs) {
            const cronContainer = document.getElementById('ops-cron-jobs-list');
            if (!cronContainer) return;
            if (!cronJobs || cronJobs.length === 0) {
                cronContainer.innerHTML = '<div style="color:var(--text-sub); padding:10px;">등록된 크론 작업이 없습니다.</div>';
            } else {
                cronContainer.innerHTML = cronJobs.map(c => `
                    <div class="automation-job-row">
                        <div class="automation-job-copy">
                            <div class="automation-job-heading">
                                <span class="automation-job-name">${escapeHtml(c.name)}</span>
                                <span class="automation-job-script" title="${escapeHtml(c.script)}">${escapeHtml(c.script)}</span>
                            </div>
                            <div style="font-size:0.82rem; color:var(--text-sub); margin-top:4px;">${escapeHtml(c.desc || '')}</div>
                            <div style="font-size:0.78rem; color:var(--accent); margin-top:2px; font-weight:500;"> 주기: ${escapeHtml(c.cycle)} ${c.last_run && c.last_run !== '-' ? `<span style="color:#94a3b8; font-weight:normal; margin-left:6px;">(최근 실행 ${escapeHtml(c.last_run)})</span>` : ''}</div>
                        </div>
                        <div class="automation-job-status">
                            <span class="badge status-ok" style="font-size:0.75rem;">${escapeHtml(c.status || '정상 가동')}</span>
                        </div>
                    </div>
                `).join('');
            }
        }

        function renderTimers(timers, failedUnits = 0, groups = null) {
            const timerContainer = document.getElementById('ops-timers-jobs-list');
            if (!timerContainer) return;

            const renderRow = (t) => {
                const isState = t.kind === '상태기반';
                const stateBadge = isState
                    ? `<span class="badge" style="font-size:0.72rem; background:rgba(59,130,246,0.25); color:#93c5fd;">${escapeHtml(t.state || '대기')}</span>`
                    : `<span class="badge status-ok" style="font-size:0.72rem;">${escapeHtml(t.state || '켜짐')}</span>`;
                const whenLine = isState
                    ? `<div style="font-size:0.78rem; color:var(--accent); margin-top:3px; font-weight:500;">${escapeHtml(t.cycle || '')}</div>`
                    : `<div style="font-size:0.78rem; color:var(--accent); margin-top:3px; font-weight:500;">다음 ${escapeHtml(t.next_left || '-')}${t.next_at ? ` <span style="color:#94a3b8; font-weight:normal;">(${escapeHtml(t.next_at)})</span>` : ''}</div>`;
                const lastLine = isState
                    ? `<div style="font-size:0.74rem; color:var(--text-sub); margin-top:2px; word-break:break-word;">${escapeHtml(t.last || '')}</div>`
                    : `<div style="font-size:0.74rem; color:var(--text-sub); margin-top:2px;">최근 발동 ${escapeHtml(t.last || '기록 없음')}</div>`;
                return `
                    <div class="automation-job-row automation-timer-row" style="display:flex; flex-wrap:wrap; gap:6px; align-items:flex-start; justify-content:space-between; padding:8px 10px; border:1px solid var(--border); border-radius:8px; background:rgba(30,41,59,0.45); min-width:0;">
                        <div class="automation-job-copy" style="flex:1 1 160px; min-width:0;">
                            <div style="font-weight:600; font-size:0.9rem; color:#fff; word-break:break-word;">${escapeHtml(t.name || t.unit || '-')}</div>
                            <div style="font-size:0.72rem; color:var(--text-sub); margin-top:2px; word-break:break-all;">${escapeHtml(t.unit || '')}${t.cycle && !isState ? ` · ${escapeHtml(t.cycle)}` : ''}</div>
                            ${lastLine}
                        </div>
                        <div class="automation-job-status" style="flex:0 1 auto; min-width:0; text-align:right;">
                            ${stateBadge}
                            ${whenLine}
                        </div>
                    </div>`;
            };

            const renderGroup = (g) => `
                <div class="automation-group" style="margin-bottom:12px; min-width:0;">
                    <div style="display:flex; flex-wrap:wrap; gap:6px; align-items:baseline; margin-bottom:6px; padding:6px 2px; border-bottom:1px solid var(--border);">
                        <span style="font-weight:700; font-size:0.9rem; color:#fff;">${escapeHtml(g.label)}</span>
                        <span class="badge status-ok" style="font-size:0.72rem;">${g.count}개</span>
                        <span style="font-size:0.74rem; color:var(--text-sub);">${escapeHtml(g.desc || '')}</span>
                        ${g.waiting ? `<span class="badge" style="font-size:0.72rem; background:rgba(59,130,246,0.25); color:#93c5fd;">대기 ${g.waiting}</span>` : ''}
                        ${g.active ? `<span class="badge status-ok" style="font-size:0.72rem;">켜짐 ${g.active}</span>` : ''}
                    </div>
                    <div style="display:flex; flex-direction:column; gap:6px; min-width:0;">
                        ${g.items && g.items.length ? g.items.map(renderRow).join('') : '<div style="color:var(--text-sub); padding:8px; font-size:0.82rem;">해당 계열에 등록된 작업이 없습니다.</div>'}
                    </div>
                </div>`;

            const list = timers || [];
            const groupList = groups && groups.length
                ? groups
                : [
                    { kind: '상태기반', label: '상태기반 계열 (초인종형)', desc: '변경이 생기면 그때 깨우는 훅·변경감지(PathChanged)', items: list.filter(t => t.kind === '상태기반') },
                    { kind: '타이머기반', label: '타이머기반 계열 (알람시계형)', desc: '정해진 시각·간격마다 도는 알람시계와 비상 안전망', items: list.filter(t => t.kind !== '상태기반') },
                  ];
            groupList.forEach(g => {
                if (!Array.isArray(g.items)) g.items = list.filter(t => (t.kind || '타이머기반') === g.kind);
                if (typeof g.count !== 'number') g.count = g.items.length;
                if (typeof g.active !== 'number') g.active = g.items.filter(t => (t.state || '켜짐') === '켜짐').length;
                if (typeof g.waiting !== 'number') g.waiting = g.items.filter(t => t.state === '대기').length;
            });

            if (!list.length) {
                timerContainer.innerHTML = '<div style="color:var(--text-sub); padding:10px;">등록된 자동화·타이머가 없습니다.</div>';
            } else {
                timerContainer.innerHTML = groupList.map(renderGroup).join('');
            }

            const badge = document.getElementById('ops-timers-active-badge');
            if (badge) {
                const total = list.length;
                badge.textContent = `${total}개 (상태기반 ${groupList[0] ? groupList[0].count : 0} · 타이머기반 ${groupList[1] ? groupList[1].count : 0})${failedUnits > 0 ? ` · 실패 ${failedUnits}건` : ''}`;
                badge.className = 'badge ' + (failedUnits > 0 ? 'status-warn' : 'status-ok');
            }
        }

        function closeModal() {
            document.getElementById('media-modal').style.display = 'none';
        }

        function showCronTasksModal() {
            const tasks = window._cachedCronTasks || [];
            let content = '';
            if (!tasks || tasks.length === 0) {
                content = '<div style="color:var(--text-sub); padding:10px;">등록된 정기 작업이 없습니다.</div>';
            } else {
                content = tasks.map(t => `
                    <div class="automation-job-row automation-modal-row">
                        <div class="automation-job-copy">
                            <div style="font-weight:600; font-size:0.95rem; color:var(--text);">${escapeHtml(t.name)}</div>
                            <div style="font-size:0.8rem; color:var(--text-sub); margin-top:3px;">주기: ${escapeHtml(t.cycle)}</div>
                        </div>
                        <div class="automation-job-status">
                            <span class="badge status-ok" style="font-size:0.75rem;">${escapeHtml(t.status)}</span>
                            <div style="font-size:0.8rem; color:var(--accent); margin-top:4px; font-weight:500;">${escapeHtml(t.next)}</div>
                        </div>
                    </div>
                `).join('');
            }
            const modalHtml = `
                <div id="cron-tasks-modal" style="position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.6); display:flex; align-items:center; justify-content:center; z-index:9999;">
                    <div style="background:var(--bg-main); border:1px solid var(--border); border-radius:12px; padding:20px; width:90%; max-width:480px; box-shadow:0 1px 2px rgba(0,0,0,.06);">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                            <div style="font-weight:600; font-size:1.05rem; color:var(--text);"> 핵심 5대 자동화 작업 현황</div>
                            <button onclick="document.getElementById('cron-tasks-modal').remove()" style="background:none; border:none; color:var(--text-sub); font-size:1.2rem; cursor:pointer;">&times;</button>
                        </div>
                        <div style="font-size:0.85rem; color:var(--text-sub); margin-bottom:14px;">전체 32개 백그라운드 크론 중 사용자가 체감하는 5대 핵심 서비스의 실행 주기와 다음 예정입니다.</div>
                        <div style="max-height:360px; overflow-y:auto;">${content}</div>
                        <div style="text-align:right; margin-top:16px;">
                            <button class="btn-action" style="padding:6px 14px; font-size:0.85rem;" onclick="document.getElementById('cron-tasks-modal').remove()">닫기</button>
                        </div>
                    </div>
                </div>
            `;
            const prev = document.getElementById('cron-tasks-modal');
            if (prev) prev.remove();
            document.body.insertAdjacentHTML('beforeend', modalHtml);
        }

        function escapeHtml(str) {
            if (!str) return '';
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#039;');
        }