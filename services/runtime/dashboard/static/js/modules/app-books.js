/* ===== app-books.js — 교재·리더·차분 사이클
   261212-74: app-main.js(9,832줄)에서 기능별 분리. index.html 로드 순서 = 원본 순서.
   전역 함수/이벤트 호환 유지: 원본 순서 그대로 잘라 옮겨 중복 정의 시 우선순위도 동일. ===== */

        function updateRecentTextbookBanner() {
    try {
        const raw = localStorage.getItem('hermes_last_read_textbook');
        const banner = document.getElementById('textbook-resume-banner');
        const titleEl = document.getElementById('textbook-resume-title');
        if (!banner || !titleEl) return;
        if (!raw) {
            banner.style.display = 'none';
            return;
        }
        const data = JSON.parse(raw);
        if (data && data.path && data.title) {
            const cleanT = (typeof cleanBookTitle === 'function') ? cleanBookTitle(data.title) : data.title;
            titleEl.textContent = cleanT;
            banner.style.display = 'flex';
        } else {
            banner.style.display = 'none';
        }
    } catch (e) {
        const banner = document.getElementById('textbook-resume-banner');
        if (banner) banner.style.display = 'none';
    }
}

function resumeLastReadTextbook() {
    try {
        const raw = localStorage.getItem('hermes_last_read_textbook');
        if (!raw) return;
        const data = JSON.parse(raw);
        if (data && data.path) {
            openTextbookReader(data.path, data.title);
        }
    } catch (e) {}
}

async function loadBooksPipeline() {
            const listEl = document.getElementById('books-pipeline-list');
            const badgeEl = document.getElementById('books-pipeline-badge');
            if (listEl) listEl.innerHTML = '<div class="muted">도서 파이프라인 상태를 불러오는 중…</div>';
            try {
                const res = await fetch('/api/books');
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || '조회 실패');

                const items = data.items || [];
                if (badgeEl) {
                    badgeEl.textContent = `${items.length}권 기록 확인`;
                }

                if (items.length === 0) {
                    if (listEl) listEl.innerHTML = '<div class="muted">등록된 도서 진행 기록이 없습니다.</div>';
                    return;
                }

                if (listEl) {
                    listEl.innerHTML = items.map(item => {
                        const isPartial = item.writing_status === 'PARTIAL';
                        const isPass = item.chapter_status === 'PASS' && item.evidence_status === 'PASS' && !isPartial;
                        const statusColor = isPass ? '#34d399' : (isPartial ? '#fbbf24' : '#94a3b8');
                        const statusLabel = isPass ? '집필 완결 (PASS)' : (isPartial ? '부분본 (보강 대기)' : (item.writing_status || '미확인'));
                        const progressPct = isPass ? 100 : (isPartial ? 70 : 30);
                        const progressBarColor = isPass ? '#10b981' : (isPartial ? '#f59e0b' : '#3b82f6');

                        return `
                            <div style="background:var(--bg-subcard); border:1px solid var(--border); border-radius:10px; padding:14px 16px; display:flex; flex-direction:column; gap:8px;">
                                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                                    <div>
                                        <strong style="font-size:1.02rem; color:#fff;"> ${escapeHtml(item.title)}</strong>
                                        <span style="font-size:0.82rem; color:var(--text-muted); margin-left:6px;">저자: ${escapeHtml(item.author || '미확인')}</span>
                                    </div>
                                    <span class="badge" style="background:rgba(255,255,255,0.06); border:1px solid ${statusColor}; color:${statusColor}; font-size:0.75rem; padding:3px 8px;">${statusLabel}</span>
                                </div>
                                <!-- 프로그레스 바 -->
                                <div style="background:rgba(255,255,255,0.06); border-radius:4px; height:6px; width:100%; overflow:hidden;">
                                    <div style="height:100%; width:${progressPct}%; background:${progressBarColor};"></div>
                                </div>
                                <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; font-size:0.78rem; color:var(--text-sub);">
                                    <span>작업 상태: <code style="color:#cbd5e1;">${escapeHtml(item.job_status || '-')}</code> · 장 검증: <strong style="color:${item.chapter_status === 'PASS' ? '#34d399' : '#f87171'}">${escapeHtml(item.chapter_status || '-')}</strong> · 근거 검증: <strong style="color:${item.evidence_status === 'PASS' ? '#34d399' : '#f87171'}">${escapeHtml(item.evidence_status || '-')}</strong></span>
                                    <div style="display:flex; gap:6px;">
                                        ${item.has_pdf ? `<a href="/api/book/pdf?id=${encodeURIComponent(item.id)}" target="_blank" class="btn-action" style="padding:3px 8px; font-size:0.72rem; text-decoration:none; color:#38bdf8; border-color:rgba(56,189,248,0.4);"> PDF 열람 </a>` : ''}
                                        <span style="color:var(--text-muted);">기록: ${escapeHtml(item.saved_at || '-')}</span>
                                    </div>
                                </div>
                            </div>
                        `;
                    }).join('');
                }
            } catch (err) {
                if (listEl) listEl.innerHTML = `<span style="color:var(--red);">파이프라인 조회 실패: ${escapeHtml(friendlyErrMsg(err))}</span>`;
            }
        }

async function loadTextbooks() {
            const listEl = document.getElementById('textbooks-list');
            if (textbookLoadPromise) return textbookLoadPromise;
            textbookLoadPromise = (async () => {
                try {
                    const res = await fetch('/api/textbooks');
                    const data = await res.json();
                    allTextbooks = data.textbooks || [];
                    document.getElementById('textbook-count-badge').textContent = `${allTextbooks.length}권 보유`;
                    updateRecentTextbookBanner();
                    applyTextbookFilter();
                } catch (err) {
                    listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">교재 목록 로딩 실패: ${friendlyErrMsg(err)}</div>`;
                } finally {
                    textbookLoadPromise = null;
                }
            })();
            return textbookLoadPromise;
        }

        function filterTextbookCategory(cat, btn) {
            currentTextbookCategory = cat;
            if (btn && btn.parentElement) {
                btn.parentElement.querySelectorAll('.pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            applyTextbookFilter();
        }

        function onTextbookSearchInput(el) {
            const clearBtn = document.getElementById('btn-clear-textbook-search');
            if (clearBtn) clearBtn.style.display = el.value.trim() ? 'block' : 'none';
            applyTextbookFilter();
        }

        function clearTextbookSearch() {
            const input = document.getElementById('textbook-search-input');
            const clearBtn = document.getElementById('btn-clear-textbook-search');
            if (input) {
                input.value = '';
                input.focus();
            }
            if (clearBtn) clearBtn.style.display = 'none';
            applyTextbookFilter();
        }

        let currentTextbookRawContent = '';
        let currentTextbookTitle = '';

        function copyReaderSummaryClip() {
            const btn = document.getElementById('btn-copy-summary');
            if (!currentTextbookRawContent) {
                alert('복사할 교재 내용이 아직 로드되지 않았습니다.');
                return;
            }
            // 마크다운에서 섹션별 텍스트 파싱
            const lines = currentTextbookRawContent.replace(/^---[\s\S]*?---\s*/m, '').split('\n');
            const sections = {};
            let curSec = '';
            let chunks = [];
            for (let line of lines) {
                if (line.startsWith('## ')) {
                    if (curSec) sections[curSec] = chunks.join('\n').trim();
                    curSec = line.slice(3).trim();
                    chunks = [];
                } else if (curSec && !line.startsWith('<figure') && !line.startsWith('<img') && !line.startsWith('<figcaption')) {
                    chunks.push(line);
                }
            }
            if (curSec) sections[curSec] = chunks.join('\n').trim();

            const secClaim = sections['핵심 주장'] || sections['한눈에 이해하기'] || '본문 참조';
            const secLogic = sections['핵심 논리'] || sections['내용을 쉽게 풀어 설명'] || '본문 참조';
            const secKey = sections['핵심적으로 알아둘 것'] || '본문 참조';
            const secReview = sections['복습'] || sections['화자의 전망과 주장'] || '본문 참조';

            const summaryClip = ` [${currentTextbookTitle || '교재 핵심 요약'}]\n\n` +
                `1. 핵심 결론\n${secClaim.substring(0, 300).trim()}\n\n` +
                `2. 핵심 논리 메커니즘\n${secLogic.substring(0, 350).trim()}\n\n` +
                `3. 꼭 알아둘 개념\n${secKey.substring(0, 300).trim()}\n\n` +
                `4. 실전 복습 포인트\n${secReview.substring(0, 300).trim()}`;

            navigator.clipboard.writeText(summaryClip).then(() => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = '요약 복사됨';
                    setTimeout(() => { btn.textContent = original; }, 2000);
                }
            }).catch(err => {
                alert('복사 실패: ' + friendlyErrMsg(err));
            });
        }

        function copyReaderContent() {
            const rc = document.getElementById('reader-content');
            const btn = document.getElementById('btn-copy-reader');
            if (!rc) return;
            const textToCopy = rc.innerText || rc.textContent;
            navigator.clipboard.writeText(textToCopy).then(() => {
                if (btn) {
                    const original = btn.textContent;
                    btn.textContent = '복사됨';
                    setTimeout(() => { btn.textContent = original; }, 2000);
                }
            }).catch(err => {
                alert('복사 실패: ' + friendlyErrMsg(err));
            });
        }

        function scrollReaderTop() {
            const rc = document.getElementById('reader-content');
            if (rc) rc.scrollTo({ top: 0, behavior: 'smooth' });
        }

        function getTextbookFavorites() {
            try {
                return JSON.parse(localStorage.getItem('hermes_textbook_favorites') || '[]');
            } catch (e) {
                return [];
            }
        }

        function isTextbookFavorite(key) {
            return getTextbookFavorites().includes(key);
        }

        function toggleTextbookFavorite(key, btn) {
            try {
                let favs = getTextbookFavorites();
                if (favs.includes(key)) {
                    favs = favs.filter(k => k !== key);
                    if (btn) btn.textContent = '☆';
                } else {
                    favs.push(key);
                    if (btn) btn.textContent = '★';
                }
                localStorage.setItem('hermes_textbook_favorites', JSON.stringify(favs));
                if (currentTextbookCategory === 'favorite') {
                    applyTextbookFilter();
                }
            } catch (e) {}
        }

        function filterTextbooks() {
            applyTextbookFilter();
        }

        // 파일명 정돈 및 한글 유니코드 정규화 헬퍼
        function cleanBookTitle(title) {
            if (!title) return "제목 미정";
            let t = String(title).normalize('NFC');
            t = t.replace(/\.(md|pdf|txt)$/i, '');
            if (t.includes('-') && !t.includes('—') && !t.includes('–')) {
                t = t.replace(/([가-힣a-zA-Z0-9])-([가-힣a-zA-Z0-9])/g, '$1 $2');
                t = t.replace(/-/g, ' ');
            }
            if (t.includes('_')) {
                t = t.replace(/_/g, ' ');
            }
            t = t.replace(/\s*\(?1\)?$/, '');
            return t.replace(/\s+/g, ' ').trim();
        }

        function getCategoryBadgeStyle(cat) {
            const styles = {
                'investment': { bg: 'rgba(59, 130, 246, 0.15)', text: '#93c5fd', border: 'rgba(59, 130, 246, 0.35)', label: '투자·경제' },
                'bitcoin': { bg: 'rgba(245, 158, 11, 0.15)', text: '#fcd34d', border: 'rgba(245, 158, 11, 0.35)', label: '비트코인' },
                'realestate': { bg: 'rgba(16, 185, 129, 0.15)', text: '#6ee7b7', border: 'rgba(16, 185, 129, 0.35)', label: '부동산' },
                'chabun_study': { bg: 'rgba(168, 85, 247, 0.15)', text: '#d8b4fe', border: 'rgba(168, 85, 247, 0.35)', label: '기술적 분석' },
                'general': { bg: 'rgba(100, 116, 139, 0.2)', text: '#cbd5e1', border: 'rgba(148, 163, 184, 0.3)', label: '생활·교양' },
            };
            return styles[cat] || { bg: 'rgba(59, 130, 246, 0.12)', text: '#93c5fd', border: 'rgba(59, 130, 246, 0.3)', label: cat || '교재' };
        }

        function formatBookSource(t) {
            const parts = [];
            const catMap = {
                'investment': '투자·경제',
                'chabun_study': '차트·기술분석',
                'bitcoin': '비트코인',
                'realestate': '부동산',
                'general': '생활·교양',
                'mixed': '종합 분석',
                'experimental': '연구·실험'
            };
            if (t.category && catMap[t.category]) {
                parts.push(catMap[t.category]);
            }
            if (t.channel) {
                parts.push(t.channel.replace('부읽남TV_내집마련부터건물주까지', '부읽남TV').replace('Understanding : All the Knowledge in the World', '언더스탠딩'));
            } else if (t.pdf_path && t.pdf_path.startsWith('/mnt/nas_10tb')) {
                parts.push('NAS');
            } else {
                parts.push('유튜브 교재');
            }
            if (t.has_pdf) parts.push('PDF');
            else parts.push('MD');
            return parts.join(' · ');
        }

        function applyTextbookFilter() {
            const q = document.getElementById('textbook-search-input').value.trim().toLowerCase();
            let filtered = allTextbooks;

            if (currentTextbookCategory === 'favorite') {
                const favs = getTextbookFavorites();
                filtered = filtered.filter(t => favs.includes(t.md_path || t.title));
            } else if (currentTextbookCategory === 'pdf') {
                filtered = filtered.filter(t => t.has_pdf);
            } else if (currentTextbookCategory === 'youtube') {
                filtered = filtered.filter(t => !(t.pdf_path && t.pdf_path.startsWith('/mnt/nas_10tb')) && !((t.channel || '').includes('NAS')));
            } else if (currentTextbookCategory === 'nas_study') {
                filtered = filtered.filter(t => (t.pdf_path && t.pdf_path.startsWith('/mnt/nas_10tb')) || ((t.channel || '').includes('NAS')));
            } else if (currentTextbookCategory) {
                filtered = filtered.filter(t => t.category === currentTextbookCategory);
            }

            if (q) {
                filtered = filtered.filter(t => {
                    const rawTitle = (t.title || '').toLowerCase();
                    const cleanT = cleanBookTitle(t.title).toLowerCase();
                    const ch = (t.channel || '').toLowerCase();
                    const cat = (t.category || '').toLowerCase();
                    return rawTitle.includes(q) || cleanT.includes(q) || ch.includes(q) || cat.includes(q);
                });
            }
            renderTextbooksList(filtered);
        }

        function renderTextbooksList(list) {
            const listEl = document.getElementById('textbooks-list');
            if (!list || list.length === 0) {
                listEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem; padding: 24px 0; text-align: center;">검색된 교재가 없습니다.</div>';
                return;
            }

            listEl.innerHTML = `
                <div style="display: flex; flex-direction: column; border-top: 1px solid rgba(255,255,255,0.08);">
                    ${list.map(t => {
                        const displayTitle = cleanBookTitle(t.title);
                        const sourceInfo = formatBookSource(t);
                        const isFav = isTextbookFavorite(t.md_path || t.title);
                        const targetPath = t.md_path || t.pdf_path;
                        const encodedPath = encodeURIComponent(targetPath);
                        const pdfUrl = (t.has_pdf && t.pdf_path) ? `/api/media?path=${encodeURIComponent(t.pdf_path)}` : '';
                        const badgeStyle = getCategoryBadgeStyle(t.category);

                        return `
                            <div class="book-board-row" data-reader-path="${encodedPath}" data-reader-title="${encodeURIComponent(displayTitle)}"
                                 style="display: flex; align-items: center; justify-content: space-between; padding: 12px 6px; border-bottom: 1px solid rgba(255,255,255,0.08); cursor: pointer; transition: background 0.15s ease; gap: 10px; min-height: 64px; box-sizing: border-box;">
                                <div style="display: flex; align-items: flex-start; gap: 8px; min-width: 0; flex: 1;">
                                    <button type="button" data-textbook-favorite="${encodeURIComponent(t.md_path || t.title)}"
                                            style="background: none; border: none; font-size: 0.95rem; cursor: pointer; padding: 2px 4px; line-height: 1.2; flex-shrink: 0; color: ${isFav ? '#fbbf24' : '#64748b'};"
                                            title="즐겨찾기">
                                        ${isFav ? '★' : '☆'}
                                    </button>
                                    <div style="min-width: 0; flex: 1;">
                                        <div style="font-size: 0.92rem; font-weight: 600; color: #f1f5f9; line-height: 1.38; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; word-break: keep-all; margin-bottom: 4px;">
                                            ${escapeHtml(displayTitle)}
                                        </div>
                                        <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                                            <span style="font-size: 0.68rem; font-weight: 600; padding: 1px 6px; border-radius: 4px; background: ${badgeStyle.bg}; color: ${badgeStyle.text}; border: 1px solid ${badgeStyle.border}; flex-shrink: 0;">
                                                ${escapeHtml(badgeStyle.label)}
                                            </span>
                                            <span style="font-size: 0.72rem; color: #94a3b8; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                                                ${escapeHtml(sourceInfo)}
                                            </span>
                                        </div>
                                    </div>
                                </div>
                                <div style="display: flex; align-items: center; gap: 6px; flex-shrink: 0;">
                                    ${pdfUrl ? `
                                        <a href="${pdfUrl}" target="_blank" rel="noopener" 
                                           title="PDF 원본 열람/다운로드"
                                           style="display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 6px; background: rgba(59, 130, 246, 0.12); border: 1px solid rgba(59, 130, 246, 0.3); color: #93c5fd; font-size: 0.76rem; text-decoration: none;">
                                            
                                        </a>
                                    ` : ''}
                                    <span style="font-size: 0.85rem; color: #64748b; padding-left: 2px;">›</span>
                                </div>
                            </div>
                        `;
                    }).join('')}
                </div>
            `;
            listEl.querySelectorAll('[data-reader-path]').forEach(row => {
                row.addEventListener('click', event => {
                    if (event.target.closest('a, [data-textbook-favorite]')) return;
                    openTextbookReader(row.dataset.readerPath, decodeURIComponent(row.dataset.readerTitle || ''));
                });
            });
            listEl.querySelectorAll('[data-textbook-favorite]').forEach(button => {
                button.addEventListener('click', event => {
                    event.stopPropagation();
                    toggleTextbookFavorite(decodeURIComponent(button.dataset.textbookFavorite || ''), button);
                });
            });
        }

        let currentReaderFontSize = 0.95;

        function changeFontSize(delta) {
            currentReaderFontSize = Math.max(0.8, Math.min(1.3, currentReaderFontSize + delta * 0.08));
            const rc = document.getElementById('reader-content');
            if (rc) rc.style.fontSize = `${currentReaderFontSize.toFixed(2)}rem`;
        }

        let textbookReaderOriginScrollY = 0;

        let currentTextbookVideoId = '';

        function jumpToYoutubeTimestamp(seconds) {
            if (!currentTextbookVideoId) {
                const ytLink = document.getElementById("reader-yt-link");
                if (ytLink && ytLink.href && ytLink.href.includes('youtu.be/')) {
                    const m = ytLink.href.match(/youtu\.be\/([a-zA-Z0-9_-]{11})/);
                    if (m && m[1]) currentTextbookVideoId = m[1];
                }
            }
            if (currentTextbookVideoId) {
                window.open(`https://youtu.be/${currentTextbookVideoId}?t=${seconds}`, '_blank');
            }
        }

        function openTextbookFromOutside(encodedPath, title) {
            return openTextbookReader(encodedPath, title);
        }

        async function openTextbookReader(encodedPath, title) {
            if (typeof switchTab === 'function' && currentActiveTab !== 'tab-textbooks') {
                textbookReaderOriginScrollY = window.scrollY || window.pageYOffset || 0;
                switchTab('tab-textbooks');
            }
            try {
                localStorage.setItem("hermes_last_read_textbook", JSON.stringify({
                    path: encodedPath,
                    title: title || "최근 열람 교재",
                    read_at: new Date().toISOString()
                }));
                // 교재 열람 시 독서/학습 퀘스트 자동 체크인 연동
                fetch('/api/fitness/rpg/quick-checkin', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({type: 'reading'})
                }).then(() => {
                    if (typeof renderHomeQuestsAndGrowth === 'function') renderHomeQuestsAndGrowth();
                }).catch(() => {});
            } catch(e) {}

            const readerView = document.getElementById("textbook-reader-view");
            const readerContent = document.getElementById("reader-content");
            const readerTitle = document.getElementById("reader-title");
            const tocBar = document.getElementById("reader-toc-bar");

            readerTitle.textContent = title || "교재 열람";
            currentTextbookVideoId = '';
            const ytLink = document.getElementById("reader-yt-link");
            if (ytLink) {
                const dec = decodeURIComponent(encodedPath);
                const m = dec.match(/([a-zA-Z0-9_-]{11})\.(md|pdf)$/);
                if (m && m[1]) {
                    currentTextbookVideoId = m[1];
                    ytLink.href = `https://youtu.be/${m[1]}`;
                    ytLink.style.display = "inline-flex";
                } else {
                    ytLink.style.display = "none";
                }
            }
            readerContent.innerHTML = "교재 본문을 불러오는 중...";
            if (tocBar) tocBar.innerHTML = "";
            readerView.style.display = "block";
            readerView.scrollIntoView({ behavior: "smooth" });

            try {
                const res = await fetch(`/api/textbook/content?path=${encodedPath}`);
                const data = await res.json();
                if (!res.ok) throw new Error("본문 조회 실패");
                if (data.content) {
                    currentTextbookRawContent = data.content;
                    currentTextbookTitle = title || "교재 열람";
                    const rawHtml = formatMarkdown(data.content);
                    readerContent.innerHTML = rawHtml;

                    // 교재 섹션 목차 앵커 태그 추출 및 목차 점프 버튼 생성
                    if (tocBar) {
                        const headers = readerContent.querySelectorAll("h3, h2");
                        if (headers.length > 0) {
                            tocBar.innerHTML = Array.from(headers).map((h, idx) => {
                                const hId = `sec-heading-${idx}`;
                                h.id = hId;
                                const shortText = h.textContent.replace(/^[0-9.\s]+/, "").trim().substring(0, 10);
                                return `<button class="pill-btn" style="padding: 5px 12px; font-size: 0.78rem; white-space: nowrap; flex-shrink: 0;" onclick="document.getElementById('${hId}').scrollIntoView({ behavior: 'smooth', block: 'start' })">${escapeHtml(shortText)}</button>`;
                            }).join("");
                        }
                    }

                    // 이전 스크롤 위치 복원
                    try {
                        const savedPos = localStorage.getItem("hermes_scroll_" + encodedPath);
                        if (savedPos) {
                            setTimeout(() => {
                                readerContent.scrollTop = Number(savedPos);
                            }, 100);
                        }
                    } catch(e) {}

                    // 스크롤 시 위치 저장 및 실시간 읽기 진행률 갱신
                    const updateReaderProgress = () => {
                        const maxScroll = readerContent.scrollHeight - readerContent.clientHeight;
                        const pct = maxScroll > 0 ? Math.min(100, Math.max(0, (readerContent.scrollTop / maxScroll) * 100)) : 0;
                        const pBar = document.getElementById("reader-progress-bar");
                        if (pBar) pBar.style.width = `${pct.toFixed(1)}%`;
                    };
                    readerContent.onscroll = () => {
                        updateReaderProgress();
                        try {
                            localStorage.setItem("hermes_scroll_" + encodedPath, String(readerContent.scrollTop));
                        } catch(e) {}
                    };
                    updateReaderProgress();
                } else {
                    readerContent.innerHTML = "본문 내용이 없습니다.";
                }
            } catch (err) {
                readerContent.innerHTML = `<span style="color: var(--red);">본문 로딩 실패: ${friendlyErrMsg(err)}</span>`;
            }
        }

        let readerTtsUtterance = null;
        function stopReaderTts() {
            if ('speechSynthesis' in window) {
                window.speechSynthesis.cancel();
            }
            readerTtsUtterance = null;
            const btn = document.getElementById('btn-reader-tts');
            if (btn) {
                btn.textContent = '음성 듣기';
                btn.style.color = '#a78bfa';
                btn.style.borderColor = 'rgba(167, 139, 250, 0.4)';
            }
        }

        function toggleReaderTts() {
            if (!('speechSynthesis' in window)) {
                alert('이 브라우저는 음성 읽기(TTS)를 지원하지 않습니다.');
                return;
            }
            if (window.speechSynthesis.speaking) {
                stopReaderTts();
                return;
            }

            const raw = currentTextbookRawContent || '';
            const cleanText = raw
                .replace(/https?:\/\/\S+/g, '')
                .replace(/[#*`_~|>-]/g, ' ')
                .replace(/\s+/g, ' ')
                .trim();
            if (!cleanText) {
                alert('읽을 본문 내용이 없습니다.');
                return;
            }

            const utterance = new SpeechSynthesisUtterance(cleanText);
            utterance.lang = 'ko-KR';
            utterance.rate = 1.05;

            const voices = window.speechSynthesis.getVoices();
            const koVoice = voices.find(v => v.lang === 'ko-KR' || v.lang.startsWith('ko'));
            if (koVoice) utterance.voice = koVoice;

            const btn = document.getElementById('btn-reader-tts');
            if (btn) {
                btn.textContent = ' 낭독 정지';
                btn.style.color = '#ef4444';
                btn.style.borderColor = 'rgba(239, 68, 68, 0.5)';
            }

            utterance.onend = () => stopReaderTts();
            utterance.onerror = () => stopReaderTts();
            readerTtsUtterance = utterance;

            window.speechSynthesis.speak(utterance);
        }

        function closeTextbookReader() {
            stopReaderTts();
            document.getElementById('textbook-reader-view').style.display = 'none';
            if (textbookReaderOriginTab && textbookReaderOriginTab !== 'tab-textbooks') {
                const origin = textbookReaderOriginTab;
                const savedScrollY = textbookReaderOriginScrollY || 0;
                textbookReaderOriginTab = null;
                textbookReaderOriginScrollY = 0;
                switchTab(origin);
                setTimeout(() => {
                    window.scrollTo({ top: savedScrollY, behavior: 'smooth' });
                }, 50);
            }
        }

        let currentChabunCyclesData = [];

        function filterChabunInPage() {
            const q = (document.getElementById('chabun-search-input')?.value || '').trim().toLowerCase();
            const listEl = document.getElementById('chabun-cycles-list');
            if (!listEl) return;
            if (!currentChabunCyclesData || currentChabunCyclesData.length === 0) return;
            const filtered = q ? currentChabunCyclesData.filter(c => {
                const eText = c.entry?.text || '';
                const xText = c.exit?.text || '';
                const dir = c.direction || '';
                const cid = c.cycle_id || '';
                return (eText + ' ' + xText + ' ' + dir + ' ' + cid).toLowerCase().includes(q);
            }) : currentChabunCyclesData;
            renderChabunList(filtered);
        }

        function renderChabunList(cycles) {
            const listEl = document.getElementById('chabun-cycles-list');
            if (!listEl) return;
            if (!cycles || cycles.length === 0) {
                listEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem;">검색 조건과 일치하는 매매 사이클이 없습니다.</div>';
                return;
            }
            listEl.innerHTML = cycles.map(c => {
                const entryText = c.entry ? c.entry.text : '';
                const exitText = c.exit ? c.exit.text : '';
                const combined = (entryText + ' ' + exitText).toLowerCase();

                const isNotEntered = combined.includes('진입이 안되') || combined.includes('진입 실패') || combined.includes('체결 안') || combined.includes('받아볼만한') || combined.includes('지켜보면서');
                const isHolding = combined.includes('터치 x') || combined.includes('기준만') || combined.includes('보유 중');

                let badgeClass = 'badge';
                let badgeText = '작성자 관점 기록';
                let verifyStatus = '작성자 진술';

                if (isNotEntered) {
                    badgeClass = 'badge';
                    badgeText = '미진입 (관망/미체결)';
                    verifyStatus = '체결되지 않음 (관망)';
                } else if (isHolding) {
                    badgeClass = 'badge';
                    badgeText = '대응 중 (손절선 미도달)';
                    verifyStatus = '관찰 진행 중';
                } else if (c.result === 'PROFIT_TAKE') {
                    badgeClass = 'status-ok';
                    badgeText = '익절 진술';
                    verifyStatus = '익절 진술 확인';
                } else if (c.result === 'LOSS_CUT' || c.result === 'STOP_LOSS') {
                    badgeClass = 'status-crit';
                    badgeText = '손절 진술';
                    verifyStatus = '손절 진술 확인';
                } else {
                    badgeClass = 'badge';
                    badgeText = c.result || '관점 공유';
                    verifyStatus = '미확인';
                }

                const dirColor = c.direction === 'LONG' ? '#3b82f6' : '#ef4444';

                let chartBtn = '';
                if (c.exit && c.exit.photo) {
                    const fullPhotoPath = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료/차분남 개인매매/' + c.exit.photo;
                    chartBtn = `<button class="btn-action" style="margin-top: 8px;" onclick="openMedia('${encodeURIComponent(fullPhotoPath)}')"> 당시 실전 차트 보기</button>`;
                }

                return `
                    <div class="result-item" style="margin-bottom: 12px; border-left: 3px solid ${dirColor};">
                        <div class="result-header">
                            <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                                <span style="font-weight: 800; color: ${dirColor}; font-size: 0.95rem;">[${c.direction}]</span>
                                <span class="result-name">${escapeHtml(c.cycle_id)}</span>
                                <span class="status-pill ${badgeClass}">${badgeText}</span>
                                <span style="font-size: 0.72rem; color: #94a3b8; background: rgba(255,255,255,0.06); padding: 2px 6px; border-radius: 4px;">검증: ${verifyStatus}</span>
                            </div>
                            <span style="font-size: 0.75rem; color: var(--text-muted);">${escapeHtml(c.entry ? c.entry.date.split(' ')[0] : '')}</span>
                        </div>
                        <div style="background: rgba(0,0,0,0.25); border-radius: 8px; padding: 10px; margin: 8px 0; font-size: 0.88rem; line-height: 1.5;">
                            <div style="color: #93c5fd; font-weight: 600; margin-bottom: 4px;"> 진입 관점:</div>
                            <div style="color: var(--text-body);">${escapeHtml(c.entry ? c.entry.text : '-')}</div>
                            <div style="margin-top: 8px; color: #34d399; font-weight: 600; margin-bottom: 4px;"> 대응 및 청산:</div>
                            <div style="color: var(--text-body);">${escapeHtml(c.exit ? c.exit.text : '-')}</div>
                        </div>
                        ${chartBtn}
                    </div>
                `;
            }).join('');
        }

        async function loadChabunCycles(topic, btn) {
            if (btn) {
                document.querySelectorAll('#tab-investment .pill-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
            }
            const sInput = document.getElementById('chabun-search-input');
            if (sInput) sInput.value = '';
            const listEl = document.getElementById('chabun-cycles-list');
            listEl.innerHTML = '<div style="color: var(--text-muted); font-size: 0.9rem;">차분남 실전 사이클 데이터를 불러오는 중입니다...</div>';

            try {
                const url = topic ? `/api/investment/chabun?topic=${encodeURIComponent(topic)}&limit=187` : `/api/investment/chabun?limit=187`;
                const res = await fetch(url);
                const data = await res.json();

                currentChabunCyclesData = data.cycles || [];
                renderChabunList(currentChabunCyclesData);
            } catch (err) {
                listEl.innerHTML = `<div style="color: var(--red); font-size: 0.9rem;">사이클 로딩 오류: ${friendlyErrMsg(err)}</div>`;
            }
        }