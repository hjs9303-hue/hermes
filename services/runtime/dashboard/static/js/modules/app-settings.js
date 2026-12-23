/* ===== app-settings.js — 개인설정·게이트웨이·볼트·알림 채널/규칙
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        async function loadPersonalizedSettings() {
            const badge = document.getElementById('settings-status-badge');
            if (badge) badge.textContent = '동기화 중...';
            try {
                const res = await fetch('/api/settings');
                const data = await res.json();
                if (data.settings) {
                    const s = data.settings;
                    document.getElementById('setting-watchlist').value = Array.isArray(s.watchlist) ? s.watchlist.join(', ') : (s.watchlist || 'NVDA, SPY, QQQ');
                    document.getElementById('setting-briefing-time').value = s.briefing_time || '08:00';
                    document.getElementById('setting-risk-alert').checked = s.risk_alert !== false;
                    document.getElementById('setting-pdf-enabled').checked = s.pdf_enabled !== false;
                    const voiceInput = document.getElementById('setting-voice-enabled');
                    if (voiceInput) voiceInput.checked = s.voice_enabled !== false;
                    const languageInput = document.getElementById('setting-language');
                    if (languageInput && s.language) languageInput.value = s.language;
                    if (badge) badge.textContent = '동기화 완료';
                }
            } catch (err) {
                if (badge) badge.textContent = '연결 실패';
            }
        }

        async function savePersonalizedSettings() {
            const badge = document.getElementById('settings-status-badge');
            if (badge) badge.textContent = '저장 중...';
            const wl = document.getElementById('setting-watchlist').value;
            const bTime = document.getElementById('setting-briefing-time').value;
            const risk = document.getElementById('setting-risk-alert').checked;
            const pdf = document.getElementById('setting-pdf-enabled').checked;

            try {
                const payload = {
                    watchlist: wl,
                    briefing_time: bTime,
                    risk_alert: risk,
                    pdf_enabled: pdf
                };
                const res = await fetch('/api/settings', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (data.status === 'success') {
                    if (badge) badge.textContent = '저장 완료!';
                    setTimeout(() => { if (badge) badge.textContent = '동기화 완료'; }, 2000);
                } else {
                    if (badge) badge.textContent = '저장 실패';
                }
            } catch (err) {
                if (badge) badge.textContent = '저장 실패';
            }
                    }
        
                    // 게이트웨이 설정 편집기 함수들
                    async function loadGatewayConfig() {
                        const editor = document.getElementById('gateway-config-editor');
                        const badge = document.getElementById('gateway-config-status');
                        const validationDiv = document.getElementById('gateway-config-validation');
            
                        if (!editor || !badge) return;
            
                        if (badge) badge.textContent = '로드 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
                        validationDiv.style.display = 'none';
            
                        try {
                            const res = await fetch('/api/gateway/config');
                            const data = await res.json();
                            if (data.status === 'success') {
                                editor.value = data.content;
                                if (badge) badge.textContent = '로드 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                            } else {
                                if (badge) badge.textContent = '불러오기 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                            }
                        } catch (err) {
                            if (badge) badge.textContent = '연결 실패';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                        }
                    }
        
                    async function validateGatewayConfig() {
                        const editor = document.getElementById('gateway-config-editor');
                        const badge = document.getElementById('gateway-config-status');
                        const validationDiv = document.getElementById('gateway-config-validation');
                        const validationContent = document.getElementById('gateway-config-validation-content');
            
                        if (!editor || !badge || !validationDiv || !validationContent) return;
            
                        if (badge) badge.textContent = '검증 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
            
                        try {
                            const res = await fetch('/api/gateway/config/validate', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ content: editor.value })
                            });
                            const data = await res.json();
                
                            validationDiv.style.display = 'block';
                
                            if (data.valid) {
                                if (badge) badge.textContent = '검증 통과';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                validationContent.innerHTML = `
                                    <div style="color: #4ade80;"> YAML 문법 유효함</div>
                                    <div style="color: var(--text-sub); font-size: 0.8rem; margin-top: 4px;">섹션: ${data.config_keys.join(', ')}</div>
                                    ${data.warnings && data.warnings.length > 0 ? `
                                        <div style="color: #fbbf24; margin-top: 8px;"> 경고:
                                            <ul style="margin: 4px 0; padding-left: 20px;">
                                                ${data.warnings.map(w => `<li>${escapeHtml(w)}</li>`).join('')}
                                            </ul>
                                        </div>
                                    ` : ''}
                                `;
                            } else {
                                if (badge) badge.textContent = '검증 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                validationContent.innerHTML = `
                                    <div style="color: #f87171;"> ${data.message}</div>
                                    ${data.missing_sections && data.missing_sections.length > 0 ? `
                                        <div style="color: var(--text-sub); font-size: 0.8rem; margin-top: 4px;">누락된 필수 섹션: ${data.missing_sections.join(', ')}</div>
                                    ` : ''}
                                `;
                            }
                        } catch (err) {
                            if (badge) badge.textContent = '검증 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                        }
                    }
        
                    async function saveGatewayConfig() {
                        const editor = document.getElementById('gateway-config-editor');
                        const badge = document.getElementById('gateway-config-status');
            
                        if (!editor || !badge) return;
            
                        if (!confirm('게이트웨이 설정을 저장하시겠습니까? (자동으로 백업이 생성됩니다)')) return;
            
                        if (badge) badge.textContent = '저장 중...';
                        badge.style.background = 'rgba(59, 130, 246, 0.2)';
                        badge.style.color = '#93c5fd';
            
                        try {
                            const res = await fetch('/api/gateway/config/save', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ content: editor.value })
                            });
                            const data = await res.json();
                
                            if (data.status === 'success') {
                                if (badge) badge.textContent = '저장 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                alert('설정이 저장되었습니다.\n백업: ' + data.backup + '\n게이트웨이 재시작 시 적용됩니다.');
                                setTimeout(() => { if (badge) badge.textContent = '동기화 완료'; }, 3000);
                            } else {
                                if (badge) badge.textContent = '저장 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('저장 실패: ' + data.message);
                            }
                        } catch (err) {
                            if (badge) badge.textContent = '저장 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                        }
                    }
        
                    async function reloadGatewayConfig() {
                        const badge = document.getElementById('gateway-config-status');
            
                        if (!badge) return;
            
                        if (!confirm('게이트웨이에 리로드 신호를 전송하시겠습니까? (현재 처리 중인 요청이 끊길 수 있습니다)')) return;
            
                        if (badge) badge.textContent = '리로드 중...';
                        badge.style.background = 'rgba(139, 92, 246, 0.2)';
                        badge.style.color = '#a78bfa';
            
                        try {
                            const res = await fetch('/api/gateway/config/reload', {
                                method: 'POST'
                            });
                            const data = await res.json();
                
                            if (data.status === 'success') {
                                if (badge) badge.textContent = '리로드 완료';
                                badge.style.background = 'rgba(34, 197, 94, 0.2)';
                                badge.style.color = '#4ade80';
                                alert(data.message);
                                setTimeout(() => { if (badge) badge.textContent = '동기화 완료'; }, 3000);
                            } else {
                                if (badge) badge.textContent = '다시 불러오기 실패';
                                badge.style.background = 'rgba(239, 68, 68, 0.2)';
                                badge.style.color = '#f87171';
                                alert('다시 불러오기 실패: ' + data.message);
                            }
                        } catch (err) {
                            if (badge) badge.textContent = '리로드 오류';
                            badge.style.background = 'rgba(239, 68, 68, 0.2)';
                            badge.style.color = '#f87171';
                        }
                    }
        
                    // API 키 볼트 함수들
                    async function loadVault() {
                        const providerList = document.getElementById('vault-provider-list');
                        const statusBadge = document.getElementById('vault-status');
                        if (!providerList || !statusBadge) return;

                        statusBadge.textContent = '로드 중...';
                        statusBadge.style.background = 'rgba(59, 130, 246, 0.2)';
                        statusBadge.style.color = '#93c5fd';

                        try {
                            const res = await fetch('/api/vault/get');
                            const data = await res.json();
                            if (data.status === 'success') {
                                const vault = data.vault || {};
                                providerList.innerHTML = '';
                                
                                if (Object.keys(vault).length === 0) {
                                    providerList.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">저장된 키가 없습니다. 아래 폼에서 추가하세요.</div>';
                                } else {
                                    for (const [provider, keys] of Object.entries(vault)) {
                                        const providerDiv = document.createElement('div');
                                        providerDiv.style.cssText = 'background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px;';
                                        let keysHtml = '';
                                        for (const [keyName, keyValue] of Object.entries(keys)) {
                                            keysHtml += `<div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 0; border-bottom: 1px solid var(--border);">
                                                <span style="font-weight: 600; color: #fff;">${escapeHtml(keyName)}</span>
                                                <span class="badge" style="background: rgba(139, 92, 246, 0.2); color: #a78bfa; font-size: 0.7rem;">${escapeHtml(keyValue)}</span>
                                            </div>`;
                                        }
                                        providerDiv.innerHTML = `
                                            <div style="font-weight: 600; color: #fff; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center;">
                                                <span> ${provider.toUpperCase()}</span>
                                                <span class="badge" style="background: rgba(139, 92, 246, 0.2); color: #a78bfa;">${Object.keys(keys).length}개 키</span>
                                            </div>
                                            <div>${keysHtml}</div>
                                            <div style="display: flex; gap: 8px; margin-top: 8px;">
                                                <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem;" onclick="fillVaultForm('${escapeHtml(provider)}', '', '')"> 새 키 추가</button>
                                                <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem; background: rgba(244, 63, 94, 0.15); border-color: rgba(244, 63, 94, 0.3); color: #f87171;" onclick="deleteAllProviderKeys('${escapeHtml(provider)}')"> 전체 삭제</button>
                                            </div>
                                        `;
                                        providerList.appendChild(providerDiv);
                                    }
                                }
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

                    // 폼에 프로바이더/키 채우기
                    function fillVaultForm(provider, keyName, keyValue) {
                        document.getElementById('vault-provider').value = provider;
                        document.getElementById('vault-key-name').value = keyName;
                        document.getElementById('vault-key-value').value = keyValue || '';
                    }

                    async function saveVaultKey() {
                        const provider = document.getElementById('vault-provider').value;
                        const keyName = document.getElementById('vault-key-name').value.trim();
                        const keyValue = document.getElementById('vault-key-value').value;
                        
                        if (!provider) { alert('프로바이더를 선택하세요'); return; }
                        if (!keyName) { alert('키 이름을 입력하세요'); return; }
                        if (!keyValue) { alert('키 값을 입력하세요'); return; }

                        try {
                            const res = await fetch('/api/vault/set', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ provider, key_name: keyName, key_value: keyValue })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                document.getElementById('vault-key-name').value = '';
                                document.getElementById('vault-key-value').value = '';
                                loadVault();
                            } else {
                                alert('저장 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('저장 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function deleteVaultKey() {
                        const provider = document.getElementById('vault-provider').value;
                        const keyName = document.getElementById('vault-key-name').value.trim();
                        
                        if (!provider || !keyName) { alert('프로바이더와 키 이름을 모두 선택/입력하세요'); return; }
                        if (!confirm(`${provider}/${keyName} 키를 삭제하시겠습니까?`)) return;

                        try {
                            const res = await fetch('/api/vault/delete', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ provider, key_name: keyName })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                document.getElementById('vault-key-name').value = '';
                                document.getElementById('vault-key-value').value = '';
                                loadVault();
                            } else {
                                alert('삭제 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('삭제 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function testVaultKey() {
                        const provider = document.getElementById('vault-provider').value;
                        const keyName = document.getElementById('vault-key-name').value.trim();
                        
                        if (!provider || !keyName) { alert('프로바이더와 키 이름을 모두 선택/입력하세요'); return; }

                        const resultDiv = document.getElementById('vault-test-result');
                        const resultContent = document.getElementById('vault-test-result-content');
                        if (!resultDiv || !resultContent) return;

                        resultDiv.style.display = 'block';
                        resultContent.textContent = '테스트 중...';

                        try {
                            const res = await fetch('/api/vault/test', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ provider, key_name: keyName })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                resultContent.innerHTML = `<div style="color: #4ade80;"> ${data.message} (길이: ${data.length}자)</div>`;
                            } else {
                                resultContent.innerHTML = `<div style="color: #f87171;"> ${data.message}</div>`;
                            }
                        } catch (err) {
                            resultContent.innerHTML = `<div style="color: #f87171;"> 테스트 오류: ${friendlyErrMsg(err)}</div>`;
                        }
                    }

                    async function deleteAllProviderKeys(provider) {
                        if (!confirm(`${provider} 프로바이더의 모든 키를 삭제하시겠습니까?`)) return;
                        
                        // 볼트에서 프로바이더의 모든 키 조회 후 개별 삭제
                        try {
                            const res = await fetch('/api/vault/get');
                            const data = await res.json();
                            if (data.status === 'success' && data.vault[provider]) {
                                for (const keyName of Object.keys(data.vault[provider])) {
                                    await fetch('/api/vault/delete', {
                                        method: 'POST',
                                        headers: { 'Content-Type': 'application/json' },
                                        body: JSON.stringify({ provider, key_name: keyName })
                                    });
                                }
                                alert(`${provider}의 모든 키가 삭제되었습니다.`);
                                loadVault();
                            }
                        } catch (err) {
                            alert('삭제 중 오류: ' + friendlyErrMsg(err));
                        }
                    }
 
                    // 알림 채널/규칙 함수들
                    async function loadAlertConfig() {
                        const statusBadge = document.getElementById('alert-config-status');
                        if (!statusBadge) return;

                        statusBadge.textContent = '로드 중...';
                        statusBadge.style.background = 'rgba(59, 130, 246, 0.2)';
                        statusBadge.style.color = '#93c5fd';

                        try {
                            const res = await fetch('/api/alert/config');
                            const data = await res.json();
                            if (data.status === 'success') {
                                const config = data.config || { channels: {}, rules: [] };
                                renderAlertChannels(config.channels);
                                renderAlertRules(config.rules);
                                updateAlertChannelSelects(config.channels);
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

                    function renderAlertChannels(channels) {
                        const container = document.getElementById('alert-channel-list');
                        if (!container) return;

                        if (Object.keys(channels).length === 0) {
                            container.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">등록된 채널이 없습니다. 아래 폼에서 추가하세요.</div>';
                            return;
                        }

                        container.innerHTML = '';
                        for (const [channelId, channel] of Object.entries(channels)) {
                            const div = document.createElement('div');
                            div.style.cssText = 'background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px;';
                            const typeIcons = { telegram: '', slack: '', email: '', webhook: '', custom: '' };
                            const icon = typeIcons[channel.type] || '';
                            const enabledBadge = channel.enabled
                                ? '<span class="badge" style="background: rgba(34, 197, 94, 0.2); color: #4ade80;">활성</span>'
                                : '<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171;">비활성</span>';
                            div.innerHTML = `
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                    <span style="font-weight: 600; color: #fff;">${icon} ${escapeHtml(channelId)}</span>
                                    <span class="badge" style="background: rgba(139, 92, 246, 0.2); color: #a78bfa; font-size: 0.7rem;">${channel.type.toUpperCase()}</span>
                                    ${enabledBadge}
                                </div>
                                <div style="font-size: 0.75rem; color: var(--text-sub); font-family: monospace; background: rgba(0,0,0,0.3); padding: 8px; border-radius: 4px; margin-bottom: 8px; max-height: 100px; overflow: auto;">
                                    ${escapeHtml(JSON.stringify(channel.config, null, 2))}
                                </div>
                                <div style="display: flex; gap: 8px;">
                                    <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem;" onclick="fillAlertChannelForm('${escapeHtml(channelId)}')"> 수정</button>
                                    <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem; background: rgba(244, 63, 94, 0.15); border-color: rgba(244, 63, 94, 0.3); color: #f87171;" onclick="deleteAlertChannel('${escapeHtml(channelId)}')"> 삭제</button>
                                </div>
                            `;
                            container.appendChild(div);
                        }
                    }

                    function renderAlertRules(rules) {
                        const container = document.getElementById('alert-rule-list');
                        if (!container) return;

                        if (rules.length === 0) {
                            container.innerHTML = '<div class="muted" style="text-align: center; padding: 20px;">등록된 규칙이 없습니다. 아래 폼에서 추가하세요.</div>';
                            return;
                        }

                        container.innerHTML = '';
                        const severityIcons = { info: 'ℹ', warning: '', critical: '' };
                        for (const rule of rules) {
                            const div = document.createElement('div');
                            div.style.cssText = 'background: var(--bg-subcard); border: 1px solid var(--border); border-radius: 8px; padding: 12px;';
                            const severityIcon = severityIcons[rule.severity] || '';
                            const enabledBadge = rule.enabled
                                ? '<span class="badge" style="background: rgba(34, 197, 94, 0.2); color: #4ade80;">활성</span>'
                                : '<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171;">비활성</span>';
                            const channelTags = rule.channels.map(c => `<span class="badge" style="background: rgba(59, 130, 246, 0.2); color: #93c5fd; font-size: 0.65rem; margin-right: 4px;">${escapeHtml(c)}</span>`).join('');
                            div.innerHTML = `
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                    <div>
                                        <span style="font-weight: 600; color: #fff;">${severityIcon} ${escapeHtml(rule.name)}</span>
                                        <span class="badge" style="background: rgba(139, 92, 246, 0.2); color: #a78bfa; font-size: 0.65rem; margin-left: 8px;">${rule.id}</span>
                                    </div>
                                    <div>${enabledBadge}</div>
                                </div>
                                <div style="font-size: 0.75rem; color: var(--text-sub); margin-bottom: 8px;">
                                    <strong>조건:</strong> ${escapeHtml(rule.condition)}
                                </div>
                                <div style="font-size: 0.75rem; color: var(--text-sub); margin-bottom: 8px;">
                                    <strong>채널:</strong> ${channelTags || '<span class="muted">없음</span>'}
                                </div>
                                <div style="display: flex; gap: 8px;">
                                    <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem;" onclick="fillAlertRuleForm('${escapeHtml(rule.id)}')"> 수정</button>
                                    <button class="btn-action" style="padding: 4px 8px; font-size: 0.7rem; background: rgba(244, 63, 94, 0.15); border-color: rgba(244, 63, 94, 0.3); color: #f87171;" onclick="deleteAlertRule('${escapeHtml(rule.id)}')"> 삭제</button>
                                </div>
                            `;
                            container.appendChild(div);
                        }
                    }

                    function updateAlertChannelSelects(channels) {
                        const channelSelect = document.getElementById('alert-test-channel');
                        const ruleChannelSelect = document.getElementById('alert-rule-channels');
                        if (!channelSelect || !ruleChannelSelect) return;

                        const options = Object.keys(channels).map(id => `<option value="${escapeHtml(id)}">${escapeHtml(id)}</option>`).join('');
                        channelSelect.innerHTML = '<option value="">테스트할 채널 선택</option>' + options;
                        ruleChannelSelect.innerHTML = '<option value="">대상 채널 선택 (Ctrl+클릭으로 다중 선택)</option>' + options;
                    }

                    async function fillAlertChannelForm(channelId) {
                        const res = await fetch('/api/alert/config');
                        const data = await res.json();
                        if (data.status === 'success' && data.config.channels[channelId]) {
                            const ch = data.config.channels[channelId];
                            document.getElementById('alert-channel-type').value = ch.type;
                            document.getElementById('alert-channel-id').value = channelId;
                            document.getElementById('alert-channel-config').value = JSON.stringify(ch.config, null, 2);
                            document.getElementById('alert-channel-enabled').checked = ch.enabled;
                        }
                    }

                    async function saveAlertChannel() {
                        const channelId = document.getElementById('alert-channel-id').value.trim();
                        const channelType = document.getElementById('alert-channel-type').value;
                        const config = document.getElementById('alert-channel-config').value;
                        const enabled = document.getElementById('alert-channel-enabled').checked;

                        if (!channelId) { alert('채널 ID를 입력하세요'); return; }
                        if (!channelType) { alert('채널 유형을 선택하세요'); return; }

                        try {
                            const res = await fetch('/api/alert/channel/set', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ channel_id: channelId, channel_type: channelType, config, enabled })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                loadAlertConfig();
                            } else {
                                alert('저장 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('저장 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function deleteAlertChannel(channelId) {
                        const id = channelId || document.getElementById('alert-channel-id').value.trim();
                        if (!id) { alert('채널 ID를 입력하세요'); return; }
                        if (!confirm(`채널 ${id}를 삭제하시겠습니까?`)) return;

                        try {
                            const res = await fetch('/api/alert/channel/delete', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ channel_id: id })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                loadAlertConfig();
                                document.getElementById('alert-channel-id').value = '';
                                document.getElementById('alert-channel-config').value = '';
                            } else {
                                alert('삭제 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('삭제 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function saveAlertRule() {
                        const ruleId = document.getElementById('alert-rule-id').value.trim();
                        const name = document.getElementById('alert-rule-name').value.trim();
                        const condition = document.getElementById('alert-rule-condition').value.trim();
                        const severity = document.getElementById('alert-rule-severity').value;
                        const channels = Array.from(document.getElementById('alert-rule-channels').selectedOptions).map(o => o.value);
                        const enabled = document.getElementById('alert-rule-enabled').checked;

                        if (!ruleId) { alert('규칙 ID를 입력하세요'); return; }
                        if (!name) { alert('규칙 이름을 입력하세요'); return; }
                        if (!condition) { alert('조건을 입력하세요'); return; }
                        if (channels.length === 0) { alert('최소 하나의 채널을 선택하세요'); return; }

                        try {
                            const res = await fetch('/api/alert/rule/set', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ rule_id: ruleId, name, condition, channels: channels.join(','), severity, enabled })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                loadAlertConfig();
                                document.getElementById('alert-rule-id').value = '';
                                document.getElementById('alert-rule-name').value = '';
                                document.getElementById('alert-rule-condition').value = '';
                                document.getElementById('alert-rule-channels').value = '';
                            } else {
                                alert('저장 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('저장 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    function fillAlertRuleForm(ruleId) {
                        // 규칙 데이터를 로드하여 폼에 채우기 (필요시 구현)
                    }

                    async function deleteAlertRule(ruleId) {
                        const id = ruleId || document.getElementById('alert-rule-id').value.trim();
                        if (!id) { alert('규칙 ID를 입력하세요'); return; }
                        if (!confirm(`규칙 ${id}를 삭제하시겠습니까?`)) return;

                        try {
                            const res = await fetch('/api/alert/rule/delete', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ rule_id: id })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                alert(data.message);
                                loadAlertConfig();
                                document.getElementById('alert-rule-id').value = '';
                                document.getElementById('alert-rule-name').value = '';
                                document.getElementById('alert-rule-condition').value = '';
                            } else {
                                alert('삭제 실패: ' + (data.message || '알 수 없는 오류'));
                            }
                        } catch (err) {
                            alert('삭제 중 오류: ' + friendlyErrMsg(err));
                        }
                    }

                    async function testAlertChannel() {
                        const channelId = document.getElementById('alert-test-channel').value;
                        const message = document.getElementById('alert-test-message').value || '테스트 알림';
                        const resultDiv = document.getElementById('alert-test-result');
                        const resultContent = document.getElementById('alert-test-result-content');

                        if (!channelId) { alert('채널을 선택하세요'); return; }

                        resultDiv.style.display = 'block';
                        resultContent.innerHTML = '<div style="color: #93c5fd;">발송 중...</div>';

                        try {
                            const res = await fetch('/api/alert/test', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ channel_id: channelId, message })
                            });
                            const data = await res.json();
                            if (data.status === 'success') {
                                resultContent.innerHTML = `<div style="color: #4ade80;"> ${data.message}</div><div style="color: var(--text-sub); font-size: 0.8rem; margin-top: 4px;">채널: ${data.channel_type}</div>`;
                            } else {
                                resultContent.innerHTML = `<div style="color: #f87171;"> ${data.message}</div>`;
                            }
                        } catch (err) {
                            resultContent.innerHTML = `<div style="color: #f87171;"> 오류: ${friendlyErrMsg(err)}</div>`;
                        }
                    }