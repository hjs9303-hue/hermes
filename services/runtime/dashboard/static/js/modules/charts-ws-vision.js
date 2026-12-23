// ----------------------------------------------------
// AI 차트 비전 스크리너 (Chart Vision Scanner) 연동
// ----------------------------------------------------
let selectedVisionFile = null;
let currentVisionResultRaw = '';

function setVisionPresetQuestion(question) {
 const input = document.getElementById('vision-question-input');
 if (input) {
  input.value = question;
  input.focus();
 }
}

function handleVisionImageSelected(event) {
 const file = event.target.files?.[0];
 if (!file) return;
 if (!file.type.startsWith('image/')) {
  alert('이미지 파일(PNG, JPG, WEBP 등)만 업로드할 수 있습니다.');
  return;
 }
 selectedVisionFile = file;
 const reader = new FileReader();
 reader.onload = function(e) {
  document.getElementById('vision-preview-img').src = e.target.result;
  document.getElementById('vision-preview-name').textContent = file.name;
  document.getElementById('vision-preview-size').textContent = (file.size / 1024).toFixed(1) + ' KB';
  document.getElementById('vision-dropzone-prompt').style.display = 'none';
  document.getElementById('vision-preview-box').style.display = 'flex';
  const runBtn = document.getElementById('btn-run-vision');
  if (runBtn) runBtn.disabled = false;
 };
 reader.readAsDataURL(file);
}

function resetVisionUpload() {
 selectedVisionFile = null;
 currentVisionResultRaw = '';
 const fileInput = document.getElementById('vision-file-input');
 if (fileInput) fileInput.value = '';
 document.getElementById('vision-dropzone-prompt').style.display = 'block';
 document.getElementById('vision-preview-box').style.display = 'none';
 const runBtn = document.getElementById('btn-run-vision');
 if (runBtn) runBtn.disabled = true;
 const resultContainer = document.getElementById('vision-result-container');
 if (resultContainer) resultContainer.style.display = 'none';
}

async function runVisionDiagnosis() {
 if (!selectedVisionFile) return;
 const runBtn = document.getElementById('btn-run-vision');
 const resultContainer = document.getElementById('vision-result-container');
 const resultContent = document.getElementById('vision-result-content');
 const questionInput = document.getElementById('vision-question-input');

 if (runBtn) {
  runBtn.disabled = true;
  runBtn.textContent = '진단 중… (약 10~20초)';
 }
 if (resultContainer) resultContainer.style.display = 'block';
 if (resultContent) resultContent.textContent = '차트 이미지를 분석하고 지지·저항 및 실전 대응 3원칙을 도출하는 중입니다...';

 try {
  const formData = new FormData();
  formData.append('image', selectedVisionFile);
  formData.append('question', questionInput?.value || '');
  // 업로드 사진은 현재 화면에서 보던 종목과 무관할 수 있다. 사용자가
  // 사진 종목을 명시하지 않은 상태에서는 기본 화면 종목으로 수치 엔진을
  // 결합하지 않아 서로 다른 자산의 가격이 한 진단에 섞이지 않게 한다.
  formData.append('ticker', '');

  const res = await fetch('/api/chart/vision_analyze', {
   method: 'POST',
   body: formData
  });

  const data = await res.json();
  if (!res.ok || data.error) {
   throw new Error(data.error || '비전 분석 서버 오류');
  }

  currentVisionResultRaw = data.diagnosis || '';
  if (resultContent) {
   resultContent.innerHTML = formatVisionDiagnosisCards(currentVisionResultRaw);
  }

  // 진단 결과에서 종목/티커 자동 감지 및 원클릭 바로가기 버튼 노출
  renderDetectedTickerLink(currentVisionResultRaw);
 } catch (err) {
  if (resultContent) {
   resultContent.innerHTML = `<span style="color:var(--red);">진단 실패: ${safe(err.message)}</span>`;
  }
  const linkBox = document.getElementById('vision-ticker-link-container');
  if (linkBox) linkBox.style.display = 'none';
 } finally {
  if (runBtn) {
   runBtn.disabled = false;
   runBtn.textContent = '🔍 진단 실행';
  }
 }
}

let detectedVisionTicker = '';

function formatVisionDiagnosisCards(rawText) {
 if (!rawText) return '';
 
 const sectionIcons = {
  '종목': '📌',
  '주기': '📌',
  '캔들': '🕯️',
  '이평': '🕯️',
  '지지': '🎯',
  '저항': '🎯',
  '실전': '🛡️',
  '대응': '🛡️',
  '원칙': '🛡️'
 };

 const lines = rawText.split('\n');
 let cards = [];
 let currentTitle = '';
 let currentLines = [];

 function pushCurrent() {
  if (!currentTitle && currentLines.length === 0) return;
  let icon = '📊';
  for (const k in sectionIcons) {
   if (currentTitle.includes(k)) {
    icon = sectionIcons[k];
    break;
   }
  }

  const isTradePlan = currentTitle.includes('실전') || currentTitle.includes('대응');
  const cardBorder = isTradePlan ? 'rgba(59, 130, 246, 0.4)' : 'rgba(255, 255, 255, 0.08)';
  const cardBg = isTradePlan ? 'rgba(30, 41, 59, 0.85)' : 'rgba(15, 23, 42, 0.6)';
  const titleColor = isTradePlan ? '#60a5fa' : '#93c5fd';

  const bodyHtml = currentLines.map(l => {
   let safeLine = safe(l)
    .replace(/\*\*(.*?)\*\*/g, '<strong style="color:#f8fafc;">$1</strong>');
   
   // 타점/익절/손절 하이라이트
   safeLine = safeLine
    .replace(/(진입[^:]*[:：]?\s*)([^\s,]+)/g, '$1<span style="color:#34d399; font-weight:700;">$2</span>')
    .replace(/(익절|목표[^:]*[:：]?\s*)([^\s,]+)/g, '$1<span style="color:#38bdf8; font-weight:700;">$2</span>')
    .replace(/(손절[^:]*[:：]?\s*)([^\s,]+)/g, '$1<span style="color:#f87171; font-weight:700;">$2</span>');

   return `<div style="margin-bottom: 3px; line-height: 1.55;">${safeLine}</div>`;
  }).join('');

  cards.push(`
   <div style="background: ${cardBg}; border: 1px solid ${cardBorder}; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px;">
    <div style="font-weight: 700; font-size: 0.86rem; color: ${titleColor}; margin-bottom: 6px; display: flex; align-items: center; gap: 5px;">
     <span>${icon}</span>
     <span>${safe(currentTitle || '핵심 브리핑')}</span>
    </div>
    <div style="font-size: 0.84rem; color: #cbd5e1;">
     ${bodyHtml}
    </div>
   </div>
  `);
  currentTitle = '';
  currentLines = [];
 }

 for (const line of lines) {
  const trimmed = line.trim();
  const headingMatch = trimmed.match(/^(?:[1-4]\.\s*|#+\s*)(.+)$/);
  if (headingMatch && (headingMatch[1].includes('종목') || headingMatch[1].includes('캔들') || headingMatch[1].includes('지지') || headingMatch[1].includes('실전') || headingMatch[1].includes('내용') || headingMatch[1].includes('요약'))) {
   pushCurrent();
   currentTitle = headingMatch[1];
  } else if (trimmed) {
   currentLines.push(trimmed);
  }
 }
 pushCurrent();

 return cards.join('') || rawText.replace(/\n/g, '<br>');
}
window.formatVisionDiagnosisCards = formatVisionDiagnosisCards;

function renderDetectedTickerLink(rawText) {
 const linkBox = document.getElementById('vision-ticker-link-container');
 const label = document.getElementById('vision-detected-ticker-label');
 const rechartBox = document.getElementById('vision-reinterpreted-chart-box');
 detectedVisionTicker = '';
 if (!linkBox || !label || !rawText) {
  if (linkBox) linkBox.style.display = 'none';
  if (rechartBox) rechartBox.style.display = 'none';
  return;
 }

 // 종목/주기 영역에서 티커 추출 (예: 000660.KS, 005930, BTC-USD, NVDA, TSLA 등)
 const match = rawText.match(/([A-Z0-9^][A-Z0-9.^=\-]{0,19}\.(?:KS|KQ)|[A-Z]{1,5}-USD|\b[A-Z]{2,6}\b|\b\d{6}\b)/);
 if (match && match[1]) {
  let tk = match[1].toUpperCase();
  if (/^\d{6}$/.test(tk)) tk += '.KS';
  detectedVisionTicker = tk;
  label.textContent = tk;
  linkBox.style.display = 'flex';
  // 새로 정밀하게 그린 차트 자동 로드 및 미리보기
  loadReinterpretedChart(tk);
 } else {
  linkBox.style.display = 'none';
  if (rechartBox) rechartBox.style.display = 'none';
 }
}

async function loadReinterpretedChart(ticker) {
 const rechartBox = document.getElementById('vision-reinterpreted-chart-box');
 const imgEl = document.getElementById('vision-reinterpreted-img');
 const linkEl = document.getElementById('vision-reinterpreted-link');
 const badgeEl = document.getElementById('vision-reinterpreted-badge');
 if (!rechartBox || !imgEl || !ticker) return;

 try {
  const data = await readData('/api/charts/artifacts?ticker=' + encodeURIComponent(ticker));
  const arts = data.artifacts || {};
  // 1시간봉/4시간봉/일봉 중 가장 최신 정본 차트 이미지 선택
  const item = arts['4h'] || arts['daily'] || arts['weekly'];
  if (item && item.path) {
   const url = '/api/media?path=' + encodeURIComponent(item.path);
   imgEl.src = url;
   if (linkEl) linkEl.href = url;
   if (badgeEl) badgeEl.textContent = `${ticker} 헤르메스 정본 캔들차트`;
   rechartBox.style.display = 'block';
  } else {
   rechartBox.style.display = 'none';
  }
 } catch(e) {
  rechartBox.style.display = 'none';
 }
}
window.loadReinterpretedChart = loadReinterpretedChart;

function jumpToDetectedTicker() {
 if (!detectedVisionTicker) return;
 const input = document.getElementById('chart-ticker-input');
 if (input) input.value = detectedVisionTicker;
 loadStockChartAndStrategy(detectedVisionTicker);
 const targetCard = document.getElementById('chart-favorites-container') || document.querySelector('.card');
 if (targetCard) {
  targetCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
 }
}
window.jumpToDetectedTicker = jumpToDetectedTicker;

function copyVisionResult() {
 const raw = currentVisionResultRaw;
 if (!raw) {
  alert('복사할 진단 결과가 없습니다.');
  return;
 }
 const btn = document.getElementById('btn-copy-vision');
 const onSuccess = () => {
  if (btn) {
   const original = btn.textContent;
   btn.textContent = '✅ 복사 완료';
   setTimeout(() => { btn.textContent = original; }, 2000);
  }
 };
 if (navigator.clipboard && window.isSecureContext) {
  navigator.clipboard.writeText(raw).then(onSuccess).catch(() => {
   if (typeof fallbackCopy === 'function') fallbackCopy(raw, btn, onSuccess);
   else alert('클립보드 권한이 없어 복사할 수 없습니다.');
  });
 } else if (typeof fallbackCopy === 'function') {
  fallbackCopy(raw, btn, onSuccess);
 } else {
  alert('클립보드 복사를 지원하지 않는 환경입니다.');
 }
}
window.copyVisionResult = copyVisionResult;
window.sendVisionToTelegram = sendVisionToTelegram;
window.copyStrategyBriefing = copyStrategyBriefing;
window.sendStrategyToTelegram = sendStrategyToTelegram;

async function sendVisionToTelegram() {
 if (!currentVisionResultRaw) return;
 const button = document.getElementById('btn-tg-vision');
 const ticker = currentChartTicker('차트');
 if (button) {
  button.disabled = true;
  button.textContent = '전송 중…';
 }
 try {
  const res = await fetch('/api/strategy/send_telegram', {
   method: 'POST',
   headers: { 'Content-Type': 'application/json' },
   body: JSON.stringify({
    ticker: ticker,
    text: `[AI 차트 비전 정밀 진단]\n\n${currentVisionResultRaw}`,
    send_pdf: false
   })
  });
  const data = await res.json();
  if (!res.ok || !data.ok) throw new Error(data.error || '전송 실패');
  if (button) {
   button.textContent = '✅ 전송 완료';
   setTimeout(() => {
    button.textContent = '📲 텔레그램 전송';
    button.disabled = false;
   }, 2500);
  }
 } catch (e) {
  if (button) {
   button.textContent = '전송 실패';
   setTimeout(() => {
    button.textContent = '📲 텔레그램 전송';
    button.disabled = false;
   }, 2000);
  }
  alert('텔레그램 전송 실패: ' + e.message);
 }
}

// 드래그 앤 드롭 지원
document.addEventListener('DOMContentLoaded', () => {
 const dropzone = document.getElementById('vision-dropzone');
 if (!dropzone) return;
 ['dragenter', 'dragover'].forEach(eventName => {
  dropzone.addEventListener(eventName, (e) => {
   e.preventDefault();
   e.stopPropagation();
   dropzone.style.borderColor = 'var(--accent)';
   dropzone.style.background = 'rgba(59, 130, 246, 0.1)';
  }, false);
 });
 ['dragleave', 'drop'].forEach(eventName => {
  dropzone.addEventListener(eventName, (e) => {
   e.preventDefault();
   e.stopPropagation();
   dropzone.style.borderColor = 'var(--border)';
   dropzone.style.background = 'rgba(0,0,0,0.15)';
  }, false);
 });
 dropzone.addEventListener('drop', (e) => {
  const dt = e.dataTransfer;
  const files = dt.files;
  if (files && files.length > 0) {
   handleVisionImageSelected({ target: { files: files } });
  }
 }, false);
});

// ----------------------------------------------------
// 최근 조회 종목 히스토리 자동 보존 및 복원 (LocalStorage)
// ----------------------------------------------------
// 최근 조회 종목 히스토리 자동 보존 및 복원 (LocalStorage)
// ----------------------------------------------------
const TICKER_HISTORY_KEY = 'hermes_recent_tickers_v1';

function getTickerHistory() {
 try {
  const raw = localStorage.getItem(TICKER_HISTORY_KEY);
  return raw ? JSON.parse(raw) : [];
 } catch (e) {
  return [];
 }
}

function saveTickerToHistory(ticker) {
 if (!ticker || typeof ticker !== 'string') return;
 const t = ticker.trim().toUpperCase();
 try {
  let hist = getTickerHistory().filter(item => item !== t);
  hist.unshift(t);
  if (hist.length > 8) hist = hist.slice(0, 8);
  localStorage.setItem(TICKER_HISTORY_KEY, JSON.stringify(hist));
  renderTickerHistory();
 } catch (e) {}
}

function clearTickerHistory() {
 try {
  localStorage.removeItem(TICKER_HISTORY_KEY);
  renderTickerHistory();
 } catch (e) {}
}
window.clearTickerHistory = clearTickerHistory;

// ----------------------------------------------------
// 최근 조회 종목 및 즐겨찾기 세그먼트 토글 탭
// ----------------------------------------------------
let currentChartTickerTab = 'favorites';

function switchChartTickerTab(tab) {
 currentChartTickerTab = tab;
 const btnFav = document.getElementById('chart-tab-toggle-fav');
 const btnHist = document.getElementById('chart-tab-toggle-hist');
 const favContainer = document.getElementById('chart-favorites-container');
 const histContainer = document.getElementById('chart-history-container');
 const clearBtn = document.getElementById('chart-history-clear-btn');

 if (tab === 'favorites') {
  if (btnFav) {
   btnFav.style.background = 'var(--accent)';
   btnFav.style.color = '#fff';
   btnFav.style.borderColor = 'rgba(255,255,255,0.2)';
   btnFav.style.fontWeight = '700';
  }
  if (btnHist) {
   btnHist.style.background = 'rgba(255,255,255,0.05)';
   btnHist.style.color = '#94a3b8';
   btnHist.style.borderColor = 'rgba(255,255,255,0.1)';
   btnHist.style.fontWeight = '600';
  }
  if (favContainer) favContainer.style.display = 'block';
  if (histContainer) histContainer.style.display = 'none';
  if (clearBtn) clearBtn.style.display = 'none';
 } else {
  if (btnHist) {
   btnHist.style.background = 'var(--accent)';
   btnHist.style.color = '#fff';
   btnHist.style.borderColor = 'rgba(255,255,255,0.2)';
   btnHist.style.fontWeight = '700';
  }
  if (btnFav) {
   btnFav.style.background = 'rgba(255,255,255,0.05)';
   btnFav.style.color = '#94a3b8';
   btnFav.style.borderColor = 'rgba(255,255,255,0.1)';
   btnFav.style.fontWeight = '600';
  }
  if (favContainer) favContainer.style.display = 'none';
  if (histContainer) histContainer.style.display = 'block';
  if (clearBtn) clearBtn.style.display = 'inline-block';
 }
}
window.switchChartTickerTab = switchChartTickerTab;

async function renderTickerHistory() {
 const pillsHost = document.getElementById('chart-history-pills');
 const count = document.getElementById('chart-history-count');
 if (!pillsHost) return;
 const hist = getTickerHistory();
 if (!hist || hist.length === 0) {
  pillsHost.innerHTML = '<span style="color:var(--text-muted);font-size:0.85rem;padding:6px 0;">최근 조회한 종목이 없습니다.</span>';
  if (count) count.textContent = '(0)';
  return;
 }
 if (count) count.textContent = `(${hist.length})`;
 const currentTicker = currentChartTicker('');
 
 let catalog = [];
 try { catalog = await getSymbolCatalog(); } catch (e) {}

 pillsHost.innerHTML = hist.map(tk => {
  const activeClass = (tk === currentTicker) ? 'active' : '';
  const item = catalog.find(x => x.ticker === tk);
  const displayName = item?.name || tk;
  return `<button type="button" class="pill-btn ${activeClass}" style="padding: 4px 10px; font-size: 0.8rem;" onclick="loadStockChartAndStrategy('${safe(tk)}', this)">${safe(displayName)}</button>`;
 }).join('');
}

// ----------------------------------------------------
// 주요 관심 종목(즐겨찾기) 사용자 지정 및 동적 관리
// ----------------------------------------------------
const CHART_FAVORITES_KEY = 'hermes_chart_favorites_v1';
const DEFAULT_FAVORITES = ['BTC-USD', 'NVDA', 'AAPL', 'MSFT', 'TQQQ', '005930.KS'];

function getChartFavorites() {
 try {
  const raw = localStorage.getItem(CHART_FAVORITES_KEY);
  if (raw) {
   const parsed = JSON.parse(raw);
   if (Array.isArray(parsed) && parsed.length > 0) return parsed;
  }
 } catch (e) {}
 return [...DEFAULT_FAVORITES];
}

function saveChartFavorites(list) {
 try {
  localStorage.setItem(CHART_FAVORITES_KEY, JSON.stringify(list));
 } catch (e) {}
 renderFavoritePills();
 updateFavoriteButtonUI();
}

function isChartFavorite(ticker) {
 if (!ticker) return false;
 const t = ticker.trim().toUpperCase();
 return getChartFavorites().includes(t);
}

function navigateFavoriteTicker(direction) {
 const favs = getChartFavorites();
 if (!favs || favs.length <= 1) return;
 const currentTicker = currentChartTicker('').toUpperCase();
 let idx = favs.indexOf(currentTicker);
 if (idx === -1) {
  idx = 0;
 } else {
  idx = (idx + direction + favs.length) % favs.length;
 }
 const nextTicker = favs[idx];
 if (nextTicker && nextTicker !== currentTicker) {
  renderChartWorkspace(nextTicker);
 }
}

function toggleChartFavorite(ticker) {
 if (!ticker) return;
 const t = ticker.trim().toUpperCase();
 let favs = getChartFavorites();
 if (favs.includes(t)) {
  favs = favs.filter(item => item !== t);
 } else {
  favs.push(t);
 }
 saveChartFavorites(favs);
}

function favoriteButtonMarkup(ticker) {
 const isFav = isChartFavorite(ticker);
 const btnText = isFav ? '⭐ 즐겨찾기' : '☆ 즐겨찾기';
 const btnStyle = isFav 
  ? 'padding: 6px 12px; font-size: 0.85rem; font-weight: 600; border-radius: 8px; border: 1px solid #fbbf24; background: rgba(251, 191, 36, 0.15); color: #fbbf24; cursor: pointer;'
  : 'padding: 6px 12px; font-size: 0.85rem; font-weight: 600; border-radius: 8px; border: 1px solid var(--border); background: var(--bg-card); color: var(--text-sub); cursor: pointer;';
 return `<button type="button" id="btn-toggle-favorite" class="btn-action" style="${btnStyle}" onclick="toggleChartFavorite('${safe(ticker)}')">${btnText}</button>`;
}

function updateFavoriteButtonUI() {
 const btn = document.getElementById('btn-toggle-favorite');
 const targetBadge = document.getElementById('chart-target-badge');
 if (!btn || !targetBadge) return;
 const currentTicker = currentChartTicker('');
 const isFav = isChartFavorite(currentTicker);
 btn.textContent = isFav ? '⭐ 즐겨찾기' : '☆ 즐겨찾기';
 btn.style.borderColor = isFav ? '#fbbf24' : 'var(--border)';
 btn.style.background = isFav ? 'rgba(251, 191, 36, 0.15)' : 'var(--bg-card)';
 btn.style.color = isFav ? '#fbbf24' : 'var(--text-sub)';
}

async function renderFavoritePills() {
 const host = document.getElementById('chart-quick-pills');
 if (!host) return;
 const favs = getChartFavorites();
 const count = document.getElementById('chart-favorites-count');
 if (count) count.textContent = `(${favs.length})`;
 if (!favs.length) {
  host.innerHTML = '<span style="color:var(--text-muted);font-size:0.85rem;padding:6px 0;">등록된 즐겨찾기가 없습니다.</span>';
  return;
 }
 const currentTicker = currentChartTicker('');
 
 let catalog = [];
 try { catalog = await getSymbolCatalog(); } catch (e) {}
 
 host.innerHTML = favs.map(tk => {
  const activeClass = (tk === currentTicker) ? 'active' : '';
  const item = catalog.find(x => x.ticker === tk);
  const displayName = item?.name || tk;
  
  const clean = tk.replace('-USD', '').replace('.KS', '').replace('.KQ', '');
  const localLogo = LOCAL_LOGOS[tk] || LOCAL_LOGOS[clean];
  const logoHtml = localLogo 
   ? `<img src="${localLogo}" alt="${safe(tk)}" style="width:16px;height:16px;vertical-align:-2px;margin-right:5px;border-radius:4px;display:inline-block;" onerror="this.style.display='none'">` 
   : '';
  
  return `<button class="pill-btn ${activeClass}" onclick="loadStockChartAndStrategy('${safe(tk)}', this)">${logoHtml}${safe(displayName)}</button>`;
 }).join('');
}

async function retryCompanyProfile(ticker){
 const box=document.getElementById('company-profile-box');
 const st=document.getElementById('company-profile-status');
 if(box)box.innerHTML='<div style="display:flex;align-items:center;gap:8px;color:#93c5fd;font-size:0.9rem;"><span style="animation:spin 1s linear infinite;">⏳</span> 기업 공시와 사업 모델을 정밀 재분석하는 중입니다…</div>';
 if(st)st.textContent='재조회 중';
 try{
  const cacheKey='hermes_company_'+ticker;
  try{ globalThis.sessionStorage?.removeItem(cacheKey); }catch(_){}
  const data=await readData('/api/company/profile?ticker='+encodeURIComponent(ticker), 40000);
  if(box)box.innerHTML=companyProfileMarkup(data.profile);
  if(st)st.textContent=data.profile?.is_company?'기업 공부':'상품 설명';
  try{ globalThis.sessionStorage?.setItem(cacheKey, JSON.stringify(data)); }catch(_){}
 }catch(e){
  if(st)st.textContent='조회 실패';
  if(box)box.innerHTML=`<div style="display:flex;flex-direction:column;gap:10px;align-items:flex-start;padding:6px 0;">
   <div style="color:var(--text-muted);font-size:0.9rem;">기업 정보를 불러오지 못했습니다. (응답 대기 시간 초과 또는 네트워크 지연)</div>
   <button class="pill-btn" onclick="retryCompanyProfile('${safe(ticker)}')" style="display:inline-flex;align-items:center;gap:6px;padding:6px 14px;font-size:0.85rem;background:rgba(59,130,246,0.15);border:1px solid rgba(59,130,246,0.3);color:#60a5fa;border-radius:6px;cursor:pointer;">
    <span>🔄</span> 다시 조회
   </button>
  </div>`;
 }
}

// 페이지 진입 시 히스토리 렌더링 및 마지막 조회 종목 자동 복원
document.addEventListener('DOMContentLoaded', () => {
 renderFavoritePills();
 renderTickerHistory();
 const hist = getTickerHistory();
 if (hist.length > 0 && hist[0] !== 'BTC-USD') {
  const lastTicker = hist[0];
  if (currentChartTicker('') === 'BTC-USD') {
   renderChartWorkspace(lastTicker);
  }
 }
});

function toggleHistoryComparison(timestamp) {
  const historyList = window._currentChartHistory || [];
  const frames = ['weekly', 'daily', '4h'];
  const pdfLink = document.getElementById('history-report-pdf-link');
  const stanceBadge = document.getElementById('history-stance-badge');
  const returnBadge = document.getElementById('history-price-return');
  
  if (!timestamp) {
    frames.forEach(key => {
      const container = document.getElementById('container-' + key);
      const pastBox = document.getElementById('past-box-' + key);
      if (container) container.style.gridTemplateColumns = '1fr';
      if (pastBox) pastBox.style.display = 'none';
      document.querySelectorAll('#frame-' + key + ' .chart-view-label').forEach(el => el.style.display = 'none');
    });
    if (pdfLink) pdfLink.style.display = 'none';
    if (stanceBadge) stanceBadge.style.display = 'none';
    if (returnBadge) returnBadge.style.display = 'none';
    return;
  }
  
  const targetHistory = historyList.find(h => h.timestamp === timestamp);
  if (!targetHistory) return;

  // 과거 투자 판단 스탠스 배지 표시
  if (stanceBadge) {
    const decArt = targetHistory.artifacts ? targetHistory.artifacts['decision'] : null;
    const decData = decArt ? (decArt.data || {}) : null;
    if (decData && decData.state) {
      stanceBadge.textContent = '당시: ' + decData.state;
      stanceBadge.style.display = 'inline-flex';
      if (decData.state === '매수 차단') {
        stanceBadge.style.background = 'rgba(239,68,68,0.18)';
        stanceBadge.style.borderColor = 'rgba(239,68,68,0.4)';
        stanceBadge.style.color = '#f87171';
      } else if (decData.state === '진입 조건 충족') {
        stanceBadge.style.background = 'rgba(16,185,129,0.18)';
        stanceBadge.style.borderColor = 'rgba(16,185,129,0.4)';
        stanceBadge.style.color = '#34d399';
      } else {
        stanceBadge.style.background = 'rgba(245,158,11,0.18)';
        stanceBadge.style.borderColor = 'rgba(245,158,11,0.4)';
        stanceBadge.style.color = '#fbbf24';
      }
    } else {
      stanceBadge.style.display = 'none';
    }
  }
  
  if (pdfLink) {
    const reportArt = targetHistory.artifacts ? targetHistory.artifacts['report'] : null;
    if (reportArt && reportArt.path) {
      pdfLink.href = '/api/media?path=' + encodeURIComponent(reportArt.path) + (reportArt.mtime ? '&v=' + encodeURIComponent(reportArt.mtime) : '');
      pdfLink.style.display = 'inline-flex';
    } else {
      pdfLink.style.display = 'none';
    }
  }

  // 과거 기준가 대비 현재 등락률(수익률) 및 경과 기간 계산
  if (returnBadge) {
    const decArt = targetHistory.artifacts ? targetHistory.artifacts['decision'] : null;
    const pastPrice = decArt?.data?.key_prices?.current;
    const currentPrice = window._currentChartArtifacts?.decision?.data?.key_prices?.current;
    
    if (pastPrice && currentPrice) {
      const diff = currentPrice - pastPrice;
      const rate = (diff / pastPrice) * 100;
      const sign = rate >= 0 ? '+' : '';
      const color = rate >= 0 ? '#34d399' : '#f87171';
      const bg = rate >= 0 ? 'rgba(16,185,129,0.15)' : 'rgba(239,68,68,0.15)';
      const border = rate >= 0 ? 'rgba(16,185,129,0.35)' : 'rgba(239,68,68,0.35)';
      
      let daysNotice = '';
      if (decArt?.data?.data_as_of) {
        const pastDate = new Date(decArt.data.data_as_of);
        if (!isNaN(pastDate.getTime())) {
          const diffDays = Math.max(0, Math.round((Date.now() - pastDate.getTime()) / (1000 * 3600 * 24)));
          if (diffDays > 0) daysNotice = ' (' + diffDays + '일 경과)';
        }
      }
      
      returnBadge.innerHTML = `<span style="color:var(--text-muted);font-weight:normal;">당시 대비</span> <strong style="color:${color};">${sign}${rate.toFixed(2)}%</strong>${daysNotice}`;
      returnBadge.style.background = bg;
      returnBadge.style.borderColor = border;
      returnBadge.style.display = 'inline-flex';
    } else {
      returnBadge.style.display = 'none';
    }
  }
  
  frames.forEach(key => {
    const container = document.getElementById('container-' + key);
    const pastBox = document.getElementById('past-box-' + key);
    const pastImg = document.getElementById('past-chart-img-' + key);
    const pastTitle = document.getElementById('past-chart-title-' + key);
    const pastTime = document.getElementById('past-chart-time-' + key);
    const pastClick = document.getElementById('past-chart-click-' + key);
    
    const art = targetHistory.artifacts ? targetHistory.artifacts[key] : null;
    if (art && pastBox && pastImg) {
      if (container) container.style.gridTemplateColumns = '1fr 1fr';
      pastBox.style.display = 'block';
      const pastUrl = '/api/media?path=' + encodeURIComponent(art.path) + (art.mtime ? '&v=' + encodeURIComponent(art.mtime) : '');
      pastImg.src = pastUrl;
      if (pastTitle) pastTitle.textContent = '과거 차트 (' + targetHistory.label + ')';
      if (pastTime) pastTime.textContent = (art.size ? Math.round(art.size / 1024) + ' KB' : '');
      if (pastClick) pastClick.onclick = () => openMedia(encodeURIComponent(art.path));
      document.querySelectorAll('#frame-' + key + ' .chart-view-label').forEach(el => el.style.display = 'block');
    } else if (pastBox) {
      if (container) container.style.gridTemplateColumns = '1fr';
      pastBox.style.display = 'none';
    }
  });
}
window.toggleHistoryComparison = toggleHistoryComparison;
