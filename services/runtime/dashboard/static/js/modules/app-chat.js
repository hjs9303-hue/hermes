/* ===== app-chat.js — 채팅 패널 IIFE
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        (() => {
            const storageKey = 'hermes-dashboard-chat-v1';
            const panel = document.getElementById('hermes-chat');
            const open = document.getElementById('hermes-chat-open');
            const close = document.getElementById('hermes-chat-close');
            const form = document.getElementById('hermes-chat-form');
            const input = document.getElementById('hermes-chat-input');
            const messages = document.getElementById('hermes-chat-messages');
            const send = document.getElementById('hermes-chat-send');
            const cancel = document.getElementById('hermes-chat-cancel');
            let turns = [];
            try { turns = JSON.parse(localStorage.getItem(storageKey) || '[]'); } catch (_) { turns = []; }
            if (!Array.isArray(turns)) turns = [];
            turns = turns.filter(turn => turn && (turn.role === 'user' || turn.role === 'assistant') && typeof turn.content === 'string' && turn.content.trim()).slice(-30);
            let activeRequest = null;

            const save = () => localStorage.setItem(storageKey, JSON.stringify(turns.slice(-30)));
            const resizeInput = () => {
                input.style.height = 'auto';
                input.style.height = `${Math.min(input.scrollHeight, 110)}px`;
            };
            const setBusy = busy => {
                if (busy) form.dataset.busy = '1'; else delete form.dataset.busy;
                send.disabled = busy;
                cancel.hidden = !busy;
                document.querySelectorAll('[data-chat-prompt]').forEach(b => { b.disabled = busy; });
            };

            let currentTtsUtterance = null;
            let currentTtsBtn = null;
            const stopTts = () => {
                if ('speechSynthesis' in window) {
                    window.speechSynthesis.cancel();
                }
                if (currentTtsBtn) {
                    currentTtsBtn.textContent = '듣기';
                    currentTtsBtn.classList.remove('playing');
                    currentTtsBtn = null;
                }
                currentTtsUtterance = null;
            };

            const playTts = (text, btn) => {
                if (!('speechSynthesis' in window)) {
                    alert('이 브라우저는 음성 읽기(TTS)를 지원하지 않습니다.');
                    return;
                }
                if (currentTtsBtn === btn && window.speechSynthesis.speaking) {
                    stopTts();
                    return;
                }
                stopTts();

                const cleanText = String(text || '')
                    .replace(/https?:\/\/\S+/g, '')
                    .replace(/[#*`_~]/g, '')
                    .replace(/\s+/g, ' ')
                    .trim();
                if (!cleanText) return;

                const utterance = new SpeechSynthesisUtterance(cleanText);
                utterance.lang = 'ko-KR';
                const rateSel = document.getElementById('hermes-chat-tts-rate');
                const savedRate = parseFloat(localStorage.getItem('hermes_tts_rate') || (rateSel ? rateSel.value : '1.1'));
                utterance.rate = savedRate || 1.1;

                const voices = window.speechSynthesis.getVoices();
                const koVoice = voices.find(v => v.lang === 'ko-KR' || v.lang.startsWith('ko'));
                if (koVoice) utterance.voice = koVoice;

                btn.textContent = ' 정지';
                btn.classList.add('playing');
                currentTtsBtn = btn;
                currentTtsUtterance = utterance;

                utterance.onend = () => {
                    stopTts();
                };
                utterance.onerror = () => {
                    stopTts();
                };

                window.speechSynthesis.speak(utterance);
            };

            const append = (role, content, links = []) => {
                const item = document.createElement('article');
                item.className = `hermes-chat-message ${role}`;
                const text = document.createElement('div');
                text.textContent = content;
                item.appendChild(text);

                if (role === 'assistant' && content) {
                    const actionRow = document.createElement('div');
                    actionRow.style.cssText = 'display: flex; align-items: center; justify-content: flex-end; gap: 6px; margin-top: 6px;';
                    const ttsBtn = document.createElement('button');
                    ttsBtn.type = 'button';
                    ttsBtn.className = 'hermes-chat-tts-btn';
                    ttsBtn.style.cssText = 'background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); border-radius: 6px; color: #93c5fd; font-size: 0.72rem; padding: 2px 7px; cursor: pointer; display: inline-flex; align-items: center; gap: 3px;';
                    ttsBtn.textContent = '듣기';
                    ttsBtn.onclick = () => playTts(content, ttsBtn);
                    actionRow.appendChild(ttsBtn);
                    item.appendChild(actionRow);
                }

                if (links.length) {
                    const nav = document.createElement('nav');
                    links.forEach(link => {
                        const button = document.createElement('button');
                        button.type = 'button'; button.textContent = link.label;
                        button.onclick = () => {
                            stopTts();
                            switchTab(link.target);
                            if (link.target === 'tab-charts' && link.ticker && typeof loadStockChartAndStrategy === 'function') {
                                loadStockChartAndStrategy(link.ticker);
                            }
                            panel.hidden = true;
                        };
                        nav.appendChild(button);
                    });
                    item.appendChild(nav);
                }
                messages.appendChild(item); messages.scrollTop = messages.scrollHeight;
            };
            const render = () => {
                stopTts();
                messages.replaceChildren();
                if (!turns.length) append('assistant', '안녕하세요. 뉴스, 종목, 저장 교재와 Hermes 운영 현황을 찾아드릴게요.');
                turns.forEach(turn => append(turn.role, turn.content, turn.links || []));
            };
            window.openHermesChat = () => { panel.hidden = false; render(); input.focus(); };
            open.onclick = window.openHermesChat;
            close.onclick = () => { stopTts(); panel.hidden = true; };
            document.querySelectorAll('[data-chat-prompt]').forEach(button => button.onclick = () => {
                panel.hidden = false;
                render();
                submitMessage(button.dataset.chatPrompt);
            });
            const submitMessage = async message => {
                if (!message || form.dataset.busy) return;
                const history = turns.slice(-10).map(({role, content}) => ({role, content}));
                append('user', message); input.value = ''; resizeInput();
                setBusy(true);
                const pending = document.createElement('article'); pending.className = 'hermes-chat-message assistant pending'; pending.textContent = '헤르메스가 확인 중입니다…'; messages.appendChild(pending);
                const controller = new AbortController(); activeRequest = controller;
                try {
                    const response = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({message, history}), signal: controller.signal});
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.error || '응답을 만들지 못했습니다.');
                    pending.remove(); turns.push({role: 'user', content: message}, {role: 'assistant', content: data.answer, links: data.links || []}); save(); append('assistant', data.answer, data.links || []);
                } catch (error) {
                    const isAbort = error.name === 'AbortError';
                    pending.textContent = isAbort ? '요청을 취소했습니다.' : (error.message || '응답을 만들지 못했습니다. 잠시 후 다시 시도해 주세요.');
                    const retry = document.createElement('button'); retry.type = 'button'; retry.className = 'hermes-chat-retry';
                    retry.textContent = isAbort ? '다시 질문하기' : '다시 시도';
                    retry.onclick = () => { pending.remove(); submitMessage(message); };
                    pending.appendChild(retry);
                } finally { activeRequest = null; setBusy(false); input.focus(); }
            };
            form.onsubmit = event => {
                event.preventDefault();
                submitMessage(input.value.trim());
            };
            cancel.onclick = () => activeRequest?.abort();
            input.oninput = resizeInput;
            input.onkeydown = event => {
                if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); form.requestSubmit(); }
            };
            resizeInput();
        })();