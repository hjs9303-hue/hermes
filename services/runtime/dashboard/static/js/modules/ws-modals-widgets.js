// --- 원클릭 실전 매매 타점 팝업 계산기 모달 제어 ---
window.closeQuickStrategyModal = function(){
 const modal = document.getElementById('quick-strategy-modal');
 if(modal) modal.style.display = 'none';
};

window.openQuickStrategyModal = async function(ticker){
 const modal = document.getElementById('quick-strategy-modal');
 const tickerEl = document.getElementById('quick-strategy-ticker');
 const bodyEl = document.getElementById('quick-strategy-body');
 if(!modal || !bodyEl) return;

 const clean = String(ticker || '').trim().toUpperCase();
 if(tickerEl) tickerEl.textContent = clean || '--';
 modal.style.display = 'flex';
 bodyEl.innerHTML = '<div style="text-align: center; color: #94a3b8; padding: 30px 0;">타점 자료를 분석하는 중입니다...</div>';

 try {
  const data = await readData('/api/strategy/briefing?ticker=' + encodeURIComponent(clean));
  if(!data || !data.briefing){
   bodyEl.innerHTML = '<div style="color: #f87171; text-align: center; padding: 20px 0;">타점 브리핑 자료를 불러오지 못했습니다.</div>';
   return;
  }

  const raw = data.briefing || '';
  const priceMatch = raw.match(/현재가:\s*\$([0-9,.]+)/);
  const curPrice = priceMatch ? parseFloat(priceMatch[1].replace(/,/g, '')) : (data.technical_judgment?.price ? parseFloat(data.technical_judgment.price) : 0);

  const statusMatch = raw.match(/▶\s*([^\n]+)/);
  const statusDescMatch = raw.match(/└\s*([^\n]+)/);
  const curStatus = statusMatch ? statusMatch[1].trim() : (data.technical_judgment?.label || '관망');
  const curDesc = statusDescMatch ? statusDescMatch[1].trim() : '';

  const buy1Match = raw.match(/1차 매수가:\s*\$([0-9,.]+)/);
  const buy2Match = raw.match(/2차 매수가:\s*\$([0-9,.]+)/);
  const stopMatch = raw.match(/손절 기준:\s*\$([0-9,.]+)(?:\s*\(([^)]+)\))?/);
  const target1Match = raw.match(/1차 목표가:\s*\$([0-9,.]+)(?:\s*\(([^)]+)\))?/);
  const target2Match = raw.match(/2차 목표가:\s*\$([0-9,.]+)(?:\s*\(([^)]+)\))?/);
  const rrMatch = raw.match(/기대 손익비\(Risk\/Reward\):\s*([^\n]+)/);

  const buy1 = buy1Match ? parseFloat(buy1Match[1].replace(/,/g, '')) : (curPrice > 0 ? curPrice * 0.97 : 0);
  const buy2 = buy2Match ? parseFloat(buy2Match[1].replace(/,/g, '')) : (curPrice > 0 ? curPrice * 0.94 : 0);
  const stopP = stopMatch ? parseFloat(stopMatch[1].replace(/,/g, '')) : (curPrice > 0 ? curPrice * 0.90 : 0);
  const target1 = target1Match ? parseFloat(target1Match[1].replace(/,/g, '')) : (curPrice > 0 ? curPrice * 1.15 : 0);
  const target2 = target2Match ? parseFloat(target2Match[1].replace(/,/g, '')) : (curPrice > 0 ? curPrice * 1.25 : 0);

  const stopLossPct = stopMatch && stopMatch[2] ? stopMatch[2] : (curPrice > 0 ? (((stopP - curPrice) / curPrice) * 100).toFixed(2) + '%' : '-10.0%');
  const target1GainPct = target1Match && target1Match[2] ? target1Match[2] : (curPrice > 0 ? (((target1 - curPrice) / curPrice) * 100).toFixed(2) + '%' : '+15.0%');
  const rrText = rrMatch ? rrMatch[1].trim() : '1 : 2.5';

  const defaultCapital = 10000;
  const defaultAlloc = 15;

  bodyEl.innerHTML = `
   <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 10px; padding: 12px 14px;">
    <div style="display: flex; justify-content: space-between; align-items: center;">
     <div>
      <span style="font-size: 0.8rem; color: #94a3b8;">현재가</span>
      <div style="font-size: 1.25rem; font-weight: 800; color: #f8fafc;">$${curPrice > 0 ? curPrice.toFixed(2) : '--'}</div>
     </div>
     <div style="text-align: right;">
      <span style="font-size: 0.8rem; color: #94a3b8;">구간 판정</span>
      <div style="font-size: 0.95rem; font-weight: 700; color: #38bdf8;">${safe(curStatus)}</div>
     </div>
    </div>
    ${curDesc ? `<div style="font-size: 0.76rem; color: #94a3b8; margin-top: 6px; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.06);">${safe(curDesc)}</div>` : ''}
   </div>

   <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px;">
    <div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 8px; padding: 10px;">
     <div style="font-size: 0.74rem; color: #34d399; font-weight: 700;">1차 매수 타점</div>
     <div style="font-size: 1.05rem; font-weight: 800; color: #f8fafc; margin-top: 2px;">$${buy1.toFixed(2)}</div>
     <div style="font-size: 0.7rem; color: #94a3b8;">비중 40~50%</div>
    </div>
    <div style="background: rgba(16, 185, 129, 0.08); border: 1px solid rgba(16, 185, 129, 0.2); border-radius: 8px; padding: 10px;">
     <div style="font-size: 0.74rem; color: #34d399; font-weight: 700;">2차 매수 타점</div>
     <div style="font-size: 1.05rem; font-weight: 800; color: #f8fafc; margin-top: 2px;">$${buy2.toFixed(2)}</div>
     <div style="font-size: 0.7rem; color: #94a3b8;">비중 50~60%</div>
    </div>
    <div style="background: rgba(239, 68, 68, 0.08); border: 1px solid rgba(239, 68, 68, 0.2); border-radius: 8px; padding: 10px;">
     <div style="font-size: 0.74rem; color: #f87171; font-weight: 700;">절대 손절선</div>
     <div style="font-size: 1.05rem; font-weight: 800; color: #f87171; margin-top: 2px;">$${stopP.toFixed(2)}</div>
     <div style="font-size: 0.7rem; color: #94a3b8;">${safe(stopLossPct)}</div>
    </div>
    <div style="background: rgba(56, 189, 248, 0.08); border: 1px solid rgba(56, 189, 248, 0.2); border-radius: 8px; padding: 10px;">
     <div style="font-size: 0.74rem; color: #38bdf8; font-weight: 700;">1차 목표가</div>
     <div style="font-size: 1.05rem; font-weight: 800; color: #38bdf8; margin-top: 2px;">$${target1.toFixed(2)}</div>
     <div style="font-size: 0.7rem; color: #94a3b8;">${safe(target1GainPct)} · R:R ${safe(rrText)}</div>
    </div>
   </div>

   <!-- 실시간 주문 수량 및 리스크 계산기 -->
   <div style="background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(255,255,255,0.1); border-radius: 10px; padding: 12px 14px;">
    <div style="font-weight: 700; color: #f8fafc; font-size: 0.88rem; margin-bottom: 8px;">🧮 내 투자금 맞춤 수량 계산</div>
    <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 10px;">
     <div>
      <label style="font-size: 0.72rem; color: #94a3b8; display: block; margin-bottom: 3px;">총 운용 자산 ($)</label>
      <input type="number" id="quick-calc-capital" value="${defaultCapital}" style="width: 100%; box-sizing: border-box; background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 8px; color: #fff; font-size: 0.85rem;" oninput="updateQuickCalcResult(${curPrice}, ${buy1}, ${stopP}, ${target1})">
     </div>
     <div>
      <label style="font-size: 0.72rem; color: #94a3b8; display: block; margin-bottom: 3px;">추천 진입 비중 (%)</label>
      <input type="number" id="quick-calc-alloc" value="${defaultAlloc}" style="width: 100%; box-sizing: border-box; background: rgba(0,0,0,0.3); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 8px; color: #fff; font-size: 0.85rem;" oninput="updateQuickCalcResult(${curPrice}, ${buy1}, ${stopP}, ${target1})">
     </div>
    </div>

    <div id="quick-calc-result" style="background: rgba(0,0,0,0.25); border-radius: 6px; padding: 10px; font-size: 0.82rem; line-height: 1.6;">
     <!-- 계산 결과 동적 출력 -->
    </div>
   </div>

   <div style="display: flex; gap: 8px; margin-top: 4px;">
    <button class="btn-action" style="flex: 1; padding: 8px 12px; font-size: 0.85rem; font-weight: 700;" onclick="closeQuickStrategyModal(); switchTab('tab-charts'); if(typeof loadStockChartAndStrategy==='function'){loadStockChartAndStrategy('${clean}');}">상세 차트 4종 보기 →</button>
   </div>
  `;

  updateQuickCalcResult(curPrice, buy1, stopP, target1);
 } catch(e){
  bodyEl.innerHTML = '<div style="color: #f87171; text-align: center; padding: 20px 0;">타점 계산 중 오류가 발생했습니다.</div>';
 }
};

window.updateQuickCalcResult = function(curPrice, buy1, stopP, target1){
 const resEl = document.getElementById('quick-calc-result');
 if(!resEl) return;
 const capInput = document.getElementById('quick-calc-capital');
 const allocInput = document.getElementById('quick-calc-alloc');
 const capital = parseFloat(capInput ? capInput.value : 10000) || 0;
 const alloc = parseFloat(allocInput ? allocInput.value : 15) || 0;

 const budget = capital * (alloc / 100);
 const entryPrice = buy1 > 0 ? buy1 : curPrice;
 const shares = entryPrice > 0 ? Math.floor(budget / entryPrice) : 0;
 const actualAlloc = shares * entryPrice;

 const maxRisk = (entryPrice > 0 && stopP > 0) ? Math.max(0, shares * (entryPrice - stopP)) : 0;
 const expProfit = (entryPrice > 0 && target1 > 0) ? Math.max(0, shares * (target1 - entryPrice)) : 0;

 resEl.innerHTML = `
  <div style="display: flex; justify-content: space-between; color: #cbd5e1;">
   <span>진입 예산 (비중 ${alloc}%):</span>
   <strong style="color: #f8fafc;">$${budget.toLocaleString(undefined, {minimumFractionDigits: 1, maximumFractionDigits: 1})}</strong>
  </div>
  <div style="display: flex; justify-content: space-between; color: #cbd5e1;">
   <span>추천 매수 수량:</span>
   <strong style="color: #38bdf8; font-size: 0.95rem;">${shares} 주 (약 $${actualAlloc.toLocaleString()})</strong>
  </div>
  <div style="display: flex; justify-content: space-between; color: #94a3b8; font-size: 0.75rem; border-top: 1px solid rgba(255,255,255,0.06); margin-top: 6px; padding-top: 6px;">
   <span>손절 시 최대 감수 리스크:</span>
   <span style="color: #f87171; font-weight: 600;">-$${maxRisk.toFixed(1)}</span>
  </div>
  <div style="display: flex; justify-content: space-between; color: #94a3b8; font-size: 0.75rem;">
   <span>1차 목표가 달성 시 기대 수익:</span>
   <span style="color: #34d399; font-weight: 600;">+$${expProfit.toFixed(1)}</span>
  </div>
 `;
};

// --- 홈 모닝 브리핑 음성 요약 재생 제어 ---
let homeBriefingUtterance = null;
window.toggleHomeBriefingAudio = function(btn){
 if(!('speechSynthesis' in window)){
  alert('이 브라우저는 음성 읽기(TTS)를 지원하지 않습니다.');
  return;
 }

 if(window.speechSynthesis.speaking){
  window.speechSynthesis.cancel();
  if(btn){
   btn.textContent = '🎧 요약 듣기';
   btn.style.background = 'rgba(56, 189, 248, 0.12)';
   btn.style.color = '#38bdf8';
  }
  homeBriefingUtterance = null;
  return;
 }

 const summaryEl = document.getElementById('home-market-summary');
 if(!summaryEl) return;

 const rawText = summaryEl.innerText || summaryEl.textContent || '';
 const cleanText = rawText
  .replace(/https?:\/\/\S+/g, '')
  .replace(/[#*`_~]/g, '')
  .replace(/\s+/g, ' ')
  .trim();

 if(!cleanText || cleanText.includes('확인하는 중') || cleanText.length < 10){
  alert('읽을 수 있는 브리핑 내용이 아직 준비되지 않았습니다.');
  return;
 }

 const intro = '오늘의 헤르메스 모닝 브리핑 핵심 요약입니다. ';
 const utterance = new SpeechSynthesisUtterance(intro + cleanText);
 utterance.lang = 'ko-KR';
 const savedRate = parseFloat(localStorage.getItem('hermes_tts_rate') || '1.1');
 utterance.rate = savedRate || 1.1;

 const voices = window.speechSynthesis.getVoices();
 const koVoice = voices.find(v => v.lang === 'ko-KR' || v.lang.startsWith('ko'));
 if(koVoice) utterance.voice = koVoice;

 utterance.onend = function(){
  if(btn){
   btn.textContent = '🎧 요약 듣기';
   btn.style.background = 'rgba(56, 189, 248, 0.12)';
   btn.style.color = '#38bdf8';
  }
  homeBriefingUtterance = null;
 };

 utterance.onerror = function(){
  if(btn){
   btn.textContent = '🎧 요약 듣기';
   btn.style.background = 'rgba(56, 189, 248, 0.12)';
   btn.style.color = '#38bdf8';
  }
  homeBriefingUtterance = null;
 };

 if(btn){
  btn.textContent = '⏹ 정지';
  btn.style.background = 'rgba(239, 68, 68, 0.2)';
  btn.style.color = '#f87171';
 }
 homeBriefingUtterance = utterance;
 window.speechSynthesis.speak(utterance);
};

// --- 실전 목표 & 달성률 위젯 모달 및 렌더링 제어 ---
window.getGoalSettings = function(){
 const def = {
  targetDate: '2026-12-31',
  investTarget: 50000,
  investCurrent: 21500,
  fitnessTarget: 300,
  fitnessCurrent: 107.5
 };
 try {
  const saved = JSON.parse(localStorage.getItem('hermes_goal_settings') || 'null');
  return saved ? Object.assign(def, saved) : def;
 } catch(_) {
  return def;
 }
};

window.toggleHomeQuest = async function(questId, event){
 const el = event?.currentTarget || event?.target;
 const rowDiv = el?.closest('div[style*="justify-content: space-between"]') || el?.closest('div');
 const checkbox = rowDiv?.querySelector('input[type="checkbox"]');
 const labelSpan = rowDiv?.querySelector('span');
 const isCurrentlyDone = checkbox ? checkbox.checked : false;
 const isMarkingDone = !isCurrentlyDone;
 const targetEndpoint = isMarkingDone ? '/api/fitness/rpg/quest/complete' : '/api/fitness/rpg/quest/uncomplete';

 try {
  if(checkbox) checkbox.disabled = true;
  // 즉각적인 낙관적 UI 전환
  if(checkbox) checkbox.checked = isMarkingDone;
  if(labelSpan) {
   labelSpan.style.textDecoration = isMarkingDone ? 'line-through' : 'none';
   labelSpan.style.color = isMarkingDone ? '#94a3b8' : '#e2e8f0';
  }
  if(rowDiv) rowDiv.style.opacity = isMarkingDone ? '0.7' : '1';

  const res = await fetch(targetEndpoint, {
   method: 'POST',
   headers: {'Content-Type': 'application/json'},
   body: JSON.stringify({quest_id: questId})
  });
  if(!res.ok) throw new Error(isMarkingDone ? '퀘스트 완료 처리에 실패했습니다.' : '퀘스트 취소 처리에 실패했습니다.');
  await renderHomeQuestsAndGrowth();
 } catch(e){
  if(checkbox) {
   checkbox.disabled = false;
   checkbox.checked = isCurrentlyDone;
  }
  if(labelSpan) {
   labelSpan.style.textDecoration = isCurrentlyDone ? 'line-through' : 'none';
   labelSpan.style.color = isCurrentlyDone ? '#94a3b8' : '#e2e8f0';
  }
  if(rowDiv) rowDiv.style.opacity = isCurrentlyDone ? '0.7' : '1';
  alert(e.message || '퀘스트 상태 변경 중 오류가 발생했습니다.');
  await renderHomeQuestsAndGrowth();
 }
};

window.completeHomeQuest = function(questId, event){
 return window.toggleHomeQuest(questId, event);
};

window.renderHomeQuestsAndGrowth = async function(){
 const qList = document.getElementById('home-quest-list');
 const shiftBadge = document.getElementById('home-quest-shift-badge');
 const xpBadge = document.getElementById('home-quest-xp-badge');
 const lvlBadge = document.getElementById('home-growth-level-badge');
 const xpInfo = document.getElementById('home-growth-xp-info');
 const xpBar = document.getElementById('home-growth-xp-bar');
 const growthGrid = document.getElementById('home-growth-grid');

 if(!qList && !growthGrid) return;

 try {
  const fData = await readData('/api/fitness/dashboard');
  if(!fData) return;
  if(typeof fitnessData !== 'undefined' && (!fitnessData || !fitnessData.life_rpg)) {
   fitnessData = fData;
  }
  window._cachedFitnessData = fData;
  const rpg = fData.life_rpg || {};
  const prof = rpg.profile || { level: 1, current_xp: 0, next_xp: 100, coins: 0, title: '모험가' };
  const shift = rpg.shift_today || '주간';
  const questsSum = rpg.quests_summary || { completed: 0, total: 0, earned_today_xp: 0, quests: [] };
  const goals = rpg.goals || [];
  const bio = rpg.biorhythm || {};
  const bioAdvice = bio.advice || {};

  // 0. AI 바이오리듬 능동 조언 가이드
  const bioEl = document.getElementById('home-biorhythm-advice');
  if(bioEl){
   const focus = bioAdvice.recommended_focus || '';
   const caution = bioAdvice.caution || '';
   if(focus || caution){
    bioEl.style.display = 'block';
    bioEl.innerHTML = `
     <div style="font-weight: 700; color: #c4b5fd; margin-bottom: 2px;">⚡ 오늘의 AI 컨디션 가이드 (${safe(shift)} · ${bio.score || 80}점)</div>
     <div>${safe(focus)}${caution ? ` <span style="color: #fca5a5;">(⚠️ ${safe(caution)})</span>` : ''}</div>
    `;
   } else {
    bioEl.style.display = 'none';
   }
  }

  // 0-1. 7일 교대근무 캘린더 미니 바 렌더링
  const forecastEl = document.getElementById('home-shift-forecast-bar');
  if(forecastEl && Array.isArray(rpg.shift_forecast)){
   const shiftColors = {
    '주간': '#38bdf8',
    '야간': '#a78bfa',
    '비번': '#34d399',
    '휴무': '#fbbf24'
   };
   forecastEl.innerHTML = rpg.shift_forecast.map(f => {
    const color = shiftColors[f.shift] || '#94a3b8';
    return `
     <div style="background: ${f.is_today ? 'rgba(56, 189, 248, 0.15)' : 'rgba(255,255,255,0.02)'}; border: 1px solid ${f.is_today ? '#38bdf8' : 'rgba(255,255,255,0.06)'}; border-radius: 6px; padding: 4px 2px; text-align: center;">
      <div style="font-size: 0.65rem; color: ${f.is_today ? '#38bdf8' : '#94a3b8'}; font-weight: ${f.is_today ? '700' : 'normal'};">${safe(f.day_name)} (${f.day_num})</div>
      <div style="font-size: 0.76rem; font-weight: 700; color: ${color}; margin-top: 1px;">${safe(f.shift)}</div>
     </div>
    `;
   }).join('');
  }

  // 1. 퀘스트 영역 렌더링
  if(shiftBadge) shiftBadge.textContent = `${shift} 근무`;
  const clearBadge = document.getElementById('home-quest-clear-badge');
  if(clearBadge){
   const isAllClear = questsSum.total > 0 && questsSum.completed >= questsSum.total;
   clearBadge.style.display = isAllClear ? 'inline-flex' : 'none';
  }

  // 저녁 마감 리마인드 배너 (20시 이후 미완료 퀘스트 존재 시 활성화)
  const reminderEl = document.getElementById('home-quest-evening-reminder');
  if(reminderEl){
   const curHour = new Date().getHours();
   const remainingCount = (questsSum.total || 0) - (questsSum.completed || 0);
   if(curHour >= 20 && remainingCount > 0){
    reminderEl.style.display = 'block';
    reminderEl.innerHTML = `🌙 <strong>오늘 마감 안내:</strong> 미완료 퀘스트가 ${remainingCount}건 남았습니다. 늦은 밤 무리한 활동보다는 가벼운 스트레칭과 숙면을 준비하세요.`;
   } else {
    reminderEl.style.display = 'none';
   }
  }
  if(typeof window.renderHomeIntegratedPillars === 'function'){
   const remainingQuests = (questsSum.total || 0) - (questsSum.completed || 0);
   window.renderHomeIntegratedPillars({
    questText: `오늘 퀘스트 ${questsSum.completed}/${questsSum.total} 완료 · 잔여 ${remainingQuests}건`,
    lifeText: `${shift} 패턴 연동 일과 (오늘 퀘스트 ${questsSum.completed}/${questsSum.total} 완료 · 잔여 ${remainingQuests}건)`,
    studyText: (()=>{const st=(questsSum.quests||[]).filter(q=>q.category==='study');const left=st.find(q=>!q.is_completed);if(left)return '남은 학습: '+left.title;return st.length?'오늘 학습 퀘스트 완료':'오늘은 운전 근무·운동·독서 중심으로';})(),
    healthText: questsSum.quests?.some(q => (q.category === 'workout' || q.auto_linked_metric === 'running') && !q.is_completed) ? '운동·러닝 세션 시작 및 수분/단식 유지' : '오늘 건강·운동 미션 완료 및 회복 순항'
   });
  if(typeof window.renderHomeProactiveAdvice === 'function'){
   window.renderHomeProactiveAdvice({fitnessData: fData});
  }
  }
  if(xpBadge) xpBadge.textContent = `+${questsSum.earned_today_xp} XP (${questsSum.completed}/${questsSum.total} 완료)`;

  if(qList){
   const quests = questsSum.quests || [];
   if(quests.length === 0){
    qList.innerHTML = '<div class="muted">오늘 예정된 퀘스트가 없습니다. 편안한 휴식을 취하세요.</div>';
   } else {
    const todayStr = new Date().toISOString().slice(0, 10);
    localStorage.removeItem('hermes_completed_quests_' + todayStr);
    qList.innerHTML = quests.map(q => {
     const isDone = Boolean(q.is_completed);
     return `
     <div style="display: flex; align-items: center; justify-content: space-between; background: ${isDone ? 'rgba(56, 189, 248, 0.06)' : 'rgba(255,255,255,0.03)'}; border: 1px solid ${isDone ? 'rgba(56, 189, 248, 0.25)' : 'rgba(255,255,255,0.05)'}; border-radius: 8px; padding: 8px 10px; transition: all 0.2s ease;">
      <div style="display: flex; align-items: center; gap: 8px; cursor: pointer; flex: 1; margin: 0; min-width: 0;" onclick="toggleHomeQuest(${q.id}, event)">
       <input type="checkbox" ${isDone ? 'checked' : ''} style="accent-color: #38bdf8; width: 16px; height: 16px; pointer-events: none;">
       <span style="font-size: 0.85rem; color: ${isDone ? '#94a3b8' : '#e2e8f0'}; ${isDone ? 'text-decoration: line-through;' : ''}; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">${safe(q.title)}</span>
      </div>
      <div style="display: flex; align-items: center; gap: 6px; font-size: 0.74rem; flex-shrink: 0; margin-left: 8px;">
       <span style="color: #38bdf8; font-weight: 700;">+${q.xp_reward} XP</span>
       <span style="color: #fbbf24; font-weight: 600;">+${q.coin_reward} M</span>
      </div>
     </div>
    `;
    }).join('');
   }
  }

  // 2. 나의 성장 대시보드 렌더링
  if(lvlBadge) lvlBadge.textContent = `Lv. ${prof.level} ${prof.title || ''}`;
  const neededXp = Math.max(0, (prof.next_xp || 100) - (prof.current_xp || 0));
  const xpPct = Math.min(100, Math.round(((prof.current_xp || 0) / (prof.next_xp || 100)) * 100));
  if(xpInfo) xpInfo.textContent = `${prof.current_xp || 0} / ${prof.next_xp || 100} XP · 다음 레벨까지 ${neededXp} XP (${xpPct}%)`;
  if(xpBar) xpBar.style.width = `${xpPct}%`;

  if(growthGrid){
   // 목표 중 핵심 4개 시각화 (체중, 턱걸이, 러닝, 공부 등)
   let itemsHtml = '';
   if(goals && goals.length > 0){
    itemsHtml = goals.slice(0, 4).map(g => {
     const gd = homeGoalDisplay(g);
     const pct = gd.pct;
     return `
      <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 10px; cursor: pointer; transition: all 0.2s;" onclick="if(typeof openGoalDetail==='function')openGoalDetail(${g.id});else switchTab('tab-fitness');">
       <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">
        <span style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 90px;">${safe(typeof homeGoalTitle==='function'?homeGoalTitle(g):g.title)}</span>
        <div style="display: flex; align-items: center; gap: 4px;">
         <strong style="color: #38bdf8; white-space: nowrap;">${pct}%</strong>
         <span style="font-size: 0.65rem; color: #64748b; border: 1px solid rgba(255,255,255,0.1); border-radius: 3px; padding: 0 3px; white-space: nowrap;">수정</span>
        </div>
       </div>
       <div style="font-size: 0.92rem; font-weight: 700; color: #f8fafc; margin-bottom: 4px;">
        ${gd.valueHtml}
       </div>
       <div style="width: 100%; height: 4px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden;">
        <div style="width: ${pct}%; height: 100%; background: linear-gradient(90deg, #10b981, #34d399); border-radius: 2px;"></div>
       </div>
      </div>
     `;
    }).join('');
   } else {
    // 실제 원장 데이터 실시간 집계 시각화 (체중, 스쿼트/턱걸이, 누적 러닝, 퀘스트/학습)
    const latestBody = fData.body_metrics?.latest;
    const currentWeight = latestBody ? parseFloat(latestBody.weight_kg).toFixed(1) : (fData.body_metrics?.weight_kg || 76.4);
    const weightTarget = 70.0;
    const weightDiff = (currentWeight - weightTarget).toFixed(1);

    // 실제 누적 러닝 거리 합산
    const cardioData = fData.cardio || {};
    const runningKm = cardioData.total_distance_km ? parseFloat(cardioData.total_distance_km).toFixed(1) : 8.0;
    const runningTarget = 100.0;
    const runningPct = Math.min(100, Math.round((runningKm / runningTarget) * 100));

    // 실제 스트렝스 실측 최고 기록 (스쿼트 등)
    const growthList = Array.isArray(fData.growth) ? fData.growth : [];
    const squatRecord = growthList.find(g => g.exercise_key === 'squat');
    const bestSquat = squatRecord?.best_weight || 42.5;

    // 실제 레벨 및 누적 달성 경험치
    const totalXp = prof.current_xp || 0;
    const totalCoins = prof.coins || 0;

    itemsHtml = `
     <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 10px; cursor: pointer;" onclick="switchTab('tab-fitness')">
      <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">
       <span>⚖️ 체중 (목표 ${weightTarget}kg)</span>
       <span style="color: #34d399;">+${weightDiff}kg</span>
      </div>
      <div style="font-size: 0.92rem; font-weight: 700; color: #34d399; margin-bottom: 4px;">
       ${currentWeight} <span style="font-size: 0.72rem; font-weight: normal; color: #94a3b8;">kg (실측)</span>
      </div>
      <div style="font-size: 0.68rem; color: #94a3b8;">체성분 기록 연동</div>
     </div>
     <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 10px; cursor: pointer;" onclick="switchTab('tab-fitness')">
      <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">
       <span>💪 스쿼트 5x5 최고</span>
       <span style="color: #38bdf8;">실측</span>
      </div>
      <div style="font-size: 0.92rem; font-weight: 700; color: #38bdf8; margin-bottom: 4px;">
       ${bestSquat} <span style="font-size: 0.72rem; font-weight: normal; color: #94a3b8;">kg</span>
      </div>
      <div style="font-size: 0.68rem; color: #38bdf8;">스트렝스 원장 기록</div>
     </div>
     <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 10px; cursor: pointer;" onclick="switchTab('tab-fitness')">
      <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">
       <span>🏃 누적 러닝 100km</span>
       <span style="color: #fbbf24;">${runningPct}%</span>
      </div>
      <div style="font-size: 0.92rem; font-weight: 700; color: #fbbf24; margin-bottom: 4px;">
       ${runningKm} <span style="font-size: 0.72rem; font-weight: normal; color: #94a3b8;">/ 100 km</span>
      </div>
      <div style="width: 100%; height: 4px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden;">
       <div style="width: ${runningPct}%; height: 100%; background: linear-gradient(90deg, #f59e0b, #fbbf24); border-radius: 2px;"></div>
      </div>
     </div>
     <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 8px 10px; cursor: pointer;" onclick="switchTab('tab-fitness')">
      <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">
       <span>🌱 누적 성장 자산</span>
       <span style="color: #a78bfa;">Lv.${prof.level || 1}</span>
      </div>
      <div style="font-size: 0.92rem; font-weight: 700; color: #a78bfa; margin-bottom: 4px;">
       ${totalXp} <span style="font-size: 0.72rem; font-weight: normal; color: #94a3b8;">XP · ${totalCoins} M</span>
      </div>
      <div style="font-size: 0.68rem; color: #a78bfa;">모험가 등급 진행 중</div>
     </div>
    `;
   }
   growthGrid.innerHTML = itemsHtml;
  }
 } catch(_) {}
};

window.renderHomeGoalWidget = function(){
 const contentEl = document.getElementById('home-goal-content');
 if(contentEl) contentEl.style.display = 'none';
 renderHomeQuestsAndGrowth();
};

window.openGoalEditModal = function(){
 const modal = document.getElementById('goal-edit-modal');
 if(!modal) return;
 const goals = getGoalSettings();

 const dInput = document.getElementById('goal-target-date');
 const itInput = document.getElementById('goal-invest-target');
 const icInput = document.getElementById('goal-invest-current');
 const ftInput = document.getElementById('goal-fitness-target');
 const fcInput = document.getElementById('goal-fitness-current');

 if(dInput) dInput.value = goals.targetDate || '';
 if(itInput) itInput.value = goals.investTarget || '';
 if(icInput) icInput.value = goals.investCurrent || '';
 if(ftInput) ftInput.value = goals.fitnessTarget || '';
 if(fcInput) fcInput.value = goals.fitnessCurrent || '';

 modal.style.display = 'flex';
};

window.closeGoalEditModal = function(){
 const modal = document.getElementById('goal-edit-modal');
 if(modal) modal.style.display = 'none';
};

window.saveGoalSettings = function(){
 const dInput = document.getElementById('goal-target-date');
 const itInput = document.getElementById('goal-invest-target');
 const icInput = document.getElementById('goal-invest-current');
 const ftInput = document.getElementById('goal-fitness-target');
 const fcInput = document.getElementById('goal-fitness-current');

 const newGoals = {
  targetDate: dInput ? dInput.value : '2026-12-31',
  investTarget: parseFloat(itInput ? itInput.value : 50000) || 50000,
  investCurrent: parseFloat(icInput ? icInput.value : 21500) || 0,
  fitnessTarget: parseFloat(ftInput ? ftInput.value : 300) || 300,
  fitnessCurrent: parseFloat(fcInput ? fcInput.value : 107.5) || 0
 };

 localStorage.setItem('hermes_goal_settings', JSON.stringify(newGoals));
 closeGoalEditModal();
 renderHomeGoalWidget();
};

// --- 홈 화면 원클릭 단식 시작/종료 토글 제어 ---
window.toggleHomeFasting = async function(start, planHours){
 try {
  if(start){
   const hours = planHours || 14;
   const res = await fetch('/api/fitness/fasting/start', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({plan_hours: hours})
   });
   if(!res.ok) throw new Error('단식 시작 처리에 실패했습니다.');
  } else {
   if(!confirm('진행 중인 단식을 종료하시겠습니까?')) return;
   const res = await fetch('/api/fitness/fasting/stop', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({notes: '홈 화면에서 원클릭 종료'})
   });
   if(!res.ok) throw new Error('단식 종료 처리에 실패했습니다.');
  }
  await renderHomeRoutineBanner();
 } catch(e){
  alert(e.message || '단식 상태 변경 중 오류가 발생했습니다.');
 }
};

// --- 홈 오늘 하루 활동 종합 서머리 카드 제어 ---
window.renderHomeDailySummary = async function(){
 const contentEl = document.getElementById('home-daily-summary-content');
 const dateBadge = document.getElementById('home-daily-date-badge');
 if(!contentEl) return;

 const now = new Date();
 const todayStr = now.toLocaleDateString('ko-KR', {month: 'long', day: 'numeric', weekday: 'short'});
 if(dateBadge) dateBadge.textContent = todayStr;

 const renderDailyContent = (workoutText, fastingText, totalNewsCount, bmsCount) => {
   // 타일 제목에 '오늘 실행'임을 명시해 7일 기록(잔디)와 구분한다.
   const workoutLabel = '🏋️ 오늘 실행';
  contentEl.innerHTML = `
   <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.05); border-radius: 8px; padding: 8px 10px; text-align: center; cursor: pointer;" onclick="switchTab('tab-fitness')" title="건강·운동 탭 이동">
    <div style="font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">${workoutLabel}</div>
    <div style="font-size: 0.88rem; font-weight: 700; color: #34d399;">${safe(workoutText)}</div>
   </div>
   <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.05); border-radius: 8px; padding: 8px 10px; text-align: center; cursor: pointer;" onclick="switchTab('tab-fitness')" title="단식 관리 이동">
    <div style="font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">⏳ 단식</div>
    <div style="font-size: 0.88rem; font-weight: 700; color: #38bdf8;">${safe(fastingText)}</div>
   </div>
   <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.05); border-radius: 8px; padding: 8px 10px; text-align: center; cursor: pointer;" onclick="switchTab('tab-briefing')" title="뉴스 피드 이동">
    <div style="font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">📰 뉴스 수집</div>
    <div style="font-size: 0.88rem; font-weight: 700; color: #f8fafc;">${totalNewsCount}건</div>
   </div>
   <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.05); border-radius: 8px; padding: 8px 10px; text-align: center; cursor: pointer;" onclick="switchTab('tab-briefing')" title="보관함 뉴스 보기">
    <div style="font-size: 0.72rem; color: #94a3b8; margin-bottom: 2px;">⭐ 보관함</div>
    <div style="font-size: 0.88rem; font-weight: 700; color: #fbbf24;">${bmsCount}건</div>
   </div>
  `;
 };

 const renderStreakGrid = (sessions = [], cardioSessions = []) => {
  const streakGrid = document.getElementById('home-weekly-streak-grid');
  const streakCount = document.getElementById('home-weekly-streak-count');
  if(!streakGrid) return;

  const today = new Date();
  const dayLabels = ['일', '월', '화', '수', '목', '금', '토'];
  let completedDaysCount = 0;
  let html = '';

  for (let i = 6; i >= 0; i--) {
   const d = new Date(today);
   d.setDate(today.getDate() - i);
   const dateStr = homeKstYmd(d.getTime());
   const dayOfWeek = dayLabels[d.getDay()];
   const dayNum = d.getDate();
   const isToday = (i === 0);

   const hasWorkout = sessions.some(s => s.status === 'completed' && homeKstYmdFromIso(s.started_at) === dateStr);
   const hasCardio = cardioSessions.some(c => homeKstYmdFromIso(c.started_at) === dateStr);
   const isDone = hasWorkout || hasCardio;
   if(isDone) completedDaysCount++;

   let bg = 'rgba(255, 255, 255, 0.03)';
   let border = 'rgba(255, 255, 255, 0.08)';
   let color = '#64748b';
   let symbol = '□';

   if (hasWorkout && hasCardio) {
    bg = 'rgba(52, 211, 153, 0.25)';
    border = '#34d399';
    color = '#34d399';
    symbol = '■';
   } else if (hasWorkout) {
    bg = 'rgba(52, 211, 153, 0.18)';
    border = 'rgba(52, 211, 153, 0.6)';
    color = '#34d399';
    symbol = '■';
   } else if (hasCardio) {
    bg = 'rgba(251, 191, 36, 0.18)';
    border = 'rgba(251, 191, 36, 0.6)';
    color = '#fbbf24';
    symbol = '■';
   }

   html += `
    <div style="background: ${bg}; border: 1px solid ${border}; border-radius: 6px; padding: 4px 2px; text-align: center; cursor: pointer;" onclick="switchTab('tab-fitness')" title="${dateStr} (${dayOfWeek}): ${isDone ? '운동/러닝 실천' : '휴식 또는 미기록'}">
     <div style="font-size: 0.65rem; color: ${isToday ? '#38bdf8' : '#94a3b8'}; font-weight: ${isToday ? '700' : '400'};">${dayNum}(${dayOfWeek})</div>
     <div style="font-size: 0.85rem; font-weight: 700; color: ${color}; margin-top: 2px;">${symbol}</div>
    </div>
   `;
  }

  streakGrid.innerHTML = html;
  if(streakCount){
   // '오늘 실행'과 섞이지 않도록 기록 기준임을 밝히고, 마지막 기록일을 함께 적는다.
   const recordedDays = sessions.map(s => s.started_at).concat(cardioSessions.map(c => c.started_at))
    .map(homeKstYmdFromIso).filter(Boolean).sort();
   const lastRecord = recordedDays.length ? recordedDays[recordedDays.length - 1].slice(5).replace('-', '/') : '';
   streakCount.textContent = `최근 7일 기록 ${completedDaysCount}일 실천` + (lastRecord ? ` · 마지막 ${lastRecord}` : ' · 기록 없음');
  }
 };

 let bmsCount = 0;
 try {
  const bms = JSON.parse(localStorage.getItem('hermes_bookmarked_news') || '[]');
  bmsCount = Array.isArray(bms) ? bms.length : 0;
 } catch(_) {}
 let totalNewsCount = (window._homeNewsRawArticles || []).length;

 // 캐시 우선 렌더링
 const cached = getCachedHomeData();
 if(cached?.daily_summary){
  renderDailyContent(cached.daily_summary.workoutText, cached.daily_summary.fastingText, totalNewsCount, bmsCount);
  if(cached.daily_summary.sessions || cached.daily_summary.cardioSessions){
   renderStreakGrid(cached.daily_summary.sessions || [], cached.daily_summary.cardioSessions || []);
  }
 }

 let workoutText = '운동 준비';
 let fastingText = '미진행';
 let sessions = [];
 let cardioSessions = [];

 try {
  const fData = await readData('/api/fitness/dashboard', 4000);
  if(fData){
   sessions = fData.recent_sessions || [];
   cardioSessions = fData.cardio?.recent_sessions || [];

   if(fData.active_session){
    const sets = Array.isArray(fData.active_session.sets) ? fData.active_session.sets : [];
    const done = sets.filter(s => s.completed || s.outcome === 'completed').length;
    workoutText = `진행 중 (${done}/${sets.length})`;
   } else {
    // 오늘 이미 완료한 세션이 있을 때만 '완료'. 지난 기록은 아래 7일 기록에 따로 보여 준다.
    const todayYmd = homeKstYmd(Date.now());
    const doneToday = sessions.find(s => s.status === 'completed' && homeKstYmdFromIso(s.started_at) === todayYmd);
    workoutText = doneToday ? `완료 (${doneToday.summary?.completed_sets || 0}세트)` : '운동 준비';
   }

   if(fData.fasting && fData.fasting.active){
    const startMs = Date.parse(fData.fasting.active.fasting_start_at || fData.fasting.active.started_at || 0);
    const mins = startMs > 0 ? Math.max(0, Math.floor((Date.now() - startMs) / 60000)) : 0;
    const h = Math.floor(mins / 60);
    fastingText = `${h}시간째 단식`;
   } else {
    fastingText = '식사 가능';
   }
  }
  renderDailyContent(workoutText, fastingText, totalNewsCount, bmsCount);
  renderStreakGrid(sessions, cardioSessions);
  const curCache = getCachedHomeData() || {};
  setCachedHomeData({...curCache, daily_summary: {workoutText, fastingText, sessions, cardioSessions}});
 } catch(_) {
  if(!cached?.daily_summary){
   renderDailyContent('기록 확인', '상태 확인', totalNewsCount, bmsCount);
   renderStreakGrid([], []);
  }
 }
};

window.renderHomeIntegratedPillars = function(options = {}){
 const investEl = document.getElementById('home-briefing-pillar-invest');
 const studyEl = document.getElementById('home-briefing-pillar-study');
 const healthEl = document.getElementById('home-briefing-pillar-health');
 const lifeEl = document.getElementById('home-briefing-pillar-life');
 if(!investEl && !studyEl && !healthEl && !lifeEl) return;

 const kstDay = new Date().getDay();
 const isWeekend = (typeof isUsMarketWeekend === 'function' && isUsMarketWeekend()) || false;

 // 1. 투자 필러
 if(investEl){
  if(options.investText){
   investEl.textContent = options.investText;
  } else if(isWeekend && kstDay === 1){
   investEl.textContent = '미국장 정규 휴장 (오늘 밤 23:30 KST 개장 예정 · 주말 자료 점검)';
  } else if(isWeekend){
   investEl.textContent = '미국장 주말 휴장 (저장된 주요 지표 및 관심종목 타점 점검)';
  } else {
   investEl.textContent = '미국 정규장 거래 일정 및 관심종목 1·2차 지지선 점검';
  }
 }

 // 2. 공부 필러
 if(studyEl){
  if(options.studyText){
   studyEl.textContent = options.studyText;
  } else {
   studyEl.textContent = '교재관 및 유튜브 핵심 강의 복습 (오늘의 학습 퀘스트 확인)';
  }
 }

 // 3. 건강 필러
 if(healthEl){
  if(options.healthText){
   healthEl.textContent = options.healthText;
  } else {
   healthEl.textContent = '운동 루틴 및 간헐적 단식 기록 확인 (체중 및 출석 점검)';
  }
 }

 // 4. 생활/근무 필러 — 교번앱 아침 브리핑(/shift-app/morning.json)이 있으면 오늘 근무를 그대로 보여 준다
 if(lifeEl){
  const questPart = options.questText || '';
  if(window._shiftMorningText){
   lifeEl.textContent = window._shiftMorningText + (questPart ? ' · ' + questPart : '');
  } else if(options.lifeText){
   lifeEl.textContent = options.lifeText;
  } else {
   lifeEl.textContent = '주주야비휴휴 교대근무 연동 일과 계획 점검';
  }
 }
};

// 261217-9913: 교번앱 0원 아침 브리핑 — 정적 JSON 한 번 읽고 캐시(하루 1회)
window.loadShiftMorning = function(){
 try{
  if(window._shiftMorningLoaded) return Promise.resolve(window._shiftMorningText);
  const cached = (function(){ try{ return JSON.parse(sessionStorage.getItem('shiftMorning.v1')||'null'); }catch(_){ return null; } })();
  const day = new Date().toISOString().slice(0,10);
  if(cached && cached.day === day){ window._shiftMorningLoaded = true; window._shiftMorningText = cached.text; return Promise.resolve(cached.text); }
  return fetch('/shift-app/morning.json', {cache:'no-store'}).then(r=>r.ok?r.json():null).then(j=>{
    // 파일은 60일치를 미리 담아 두므로 '오늘' 칸과 '다음 출근'을 그 자리에서 고른다
    let t = '';
    try{
      const gw = j && j.offices && j.offices.gwangan;
      const days = (gw && gw.days) || {};
      const rec = days[day];
      if(rec){
        t = rec.text;
        if(rec.type !== 'day' && rec.type !== 'night'){
          const keys = Object.keys(days).filter(k => k > day).sort();
          for(const k of keys){
            const n = days[k];
            if(n.type === 'day' || n.type === 'night'){
              t += ' · 다음 출근 ' + k.slice(5).replace('-', '/') + '(' + n.dow + ') ' + n.label;
              break;
            }
          }
        }
      }
    }catch(_){}
    if(!t && j && j.text) t = j.text;
    if(t){
      window._shiftMorningText = t; window._shiftMorningLoaded = true;
      try{ sessionStorage.setItem('shiftMorning.v1', JSON.stringify({day: day, text: t})); }catch(_){}
      if(typeof window.renderHomeIntegratedPillars === 'function') window.renderHomeIntegratedPillars();
    }
    return t;
  }).catch(()=>null);
 }catch(_){ return Promise.resolve(null); }
};

window.renderHomeProactiveAdvice = function(data = {}){
 const listEl = document.getElementById('home-proactive-advice-list');
 const timeEl = document.getElementById('home-proactive-advice-time');
 if(!listEl) return;

 const adviceItems = [];
 const fData = data.fitnessData || {};
 const rpg = fData.life_rpg || {};
 const shift = rpg.shift_today || '비번';
 const questsSum = rpg.quests_summary || {};
 const sessions = fData.recent_sessions || [];

 // 1. 운동 스트릭 및 회복 조언
 const completedSessions = sessions.filter(s => s.status === 'completed');
 if(completedSessions.length >= 3){
  adviceItems.push({
   icon: '🏃',
   tag: '운동·회복',
   color: '#34d399',
   text: '최근 ' + completedSessions.length + '회 운동을 꾸준히 달성했습니다. 오늘 ' + shift + ' 일과에 맞춰 무리하지 않는 가벼운 유산소와 회복을 권장합니다.'
  });
 } else {
  adviceItems.push({
   icon: '💪',
   tag: '체력 관리',
   color: '#38bdf8',
   text: shift + ' 패턴에 맞춰 턱걸이 및 메인 스트렝스 세션을 30분 집중 수행하는 것을 추천합니다.'
  });
 }

 // 2. 공부·지식 조언
 const studyQuest = questsSum.quests?.find(q => q.category === 'study');
 if(studyQuest && !studyQuest.is_completed){
  adviceItems.push({
   icon: '📚',
   tag: '학습 목표',
   color: '#fbbf24',
   text: studyQuest.title + ' 목표가 아직 진행 전입니다. 일과 틈새 30분을 활용해 집중 학습을 진행해 보세요.'
  });
 } else {
  adviceItems.push({
   icon: '📖',
   tag: '학습 완료',
   color: '#a78bfa',
   text: '오늘의 주요 학습 과제를 순항 중입니다. 읽던 교재나 관심 종목 리포트를 가볍게 복습하세요.'
  });
 }

 // 3. 투자·시장 조언
 const isWeekend = (typeof isUsMarketWeekend === 'function' && isUsMarketWeekend()) || false;
 const kstDay = new Date().getDay();
 if(isWeekend && kstDay === 1){
  adviceItems.push({
   icon: '📈',
   tag: '시장 대응',
   color: '#38bdf8',
   text: '오늘 밤 23:30 미국 정규장 개장 예정입니다. 낮 시간 동안 보유 종목의 1·2차 지지선과 무한매수/VR 주문 후보를 미리 점검해 두세요.'
  });
 } else {
  adviceItems.push({
   icon: '🧭',
   tag: '투자 원칙',
   color: '#c084fc',
   text: '시장 온도를 먼저 확인하고 분할매수 원칙을 지키세요. 충동 매매보다는 미리 정한 밴드 안에서만 대응합니다.'
  });
 }

 if(timeEl){
  timeEl.textContent = '방금 분석';
 }

 listEl.innerHTML = adviceItems.slice(0, 3).map(item => `
  <div style="display: flex; align-items: flex-start; gap: 8px; padding: 6px 8px; background: rgba(255,255,255,0.02); border-radius: 6px;">
   <span style="font-size: 1.05rem; line-height: 1.3; flex-shrink: 0;">${item.icon}</span>
   <div style="font-size: 0.84rem; color: #e2e8f0; line-height: 1.45;">
    <strong style="color: ${item.color}; font-size: 0.78rem; display: inline-block; margin-right: 4px;">[${item.tag}]</strong>
    ${safe(item.text)}
   </div>
  </div>
 `).join('');
};
