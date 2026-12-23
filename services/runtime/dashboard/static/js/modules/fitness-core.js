/* Global only because the legacy dashboard uses inline event handlers. */
let fitnessData = null;
let fitnessCoachText = '';
let fitnessRestEndsAt = 0;
let fitnessRestTimer = null;
let healthImportPreview = null;
const FITNESS_VIEW_KEY = 'hermes_fitness_last_view_v1';
const FITNESS_HEALTH_CAT_KEY = 'hermes_fitness_health_cat_v1';
function getInitialFitnessView() {
  try {
    const saved = localStorage.getItem(FITNESS_VIEW_KEY);
    if (saved === 'honors') return 'analysis';
    if (['home', 'goals', 'health', 'analysis'].includes(saved)) return saved;
  } catch (_) {}
  return 'home';
}
function getInitialHealthCategory() {
  try {
    const saved = localStorage.getItem(FITNESS_HEALTH_CAT_KEY);
    if (['all', 'workout', 'cardio', 'fasting', 'diet', 'body', 'recovery'].includes(saved)) return saved;
  } catch (_) {}
  return 'all';
}
let fitnessView = getInitialFitnessView();
let fitnessHealthCategory = getInitialHealthCategory();
function setFitnessHealthCategory(cat) {
  fitnessHealthCategory = cat;
  try { localStorage.setItem(FITNESS_HEALTH_CAT_KEY, cat); } catch (_) {}
  if (fitnessData) renderFitness(fitnessData);
}
let fitnessLastUpdatedGoalId = null;
const fitnessEscape = (value) => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const fitnessDate = value => value ? new Date(value).toLocaleString('ko-KR', {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}) : '-';
const fitnessMinutes = value => `${Math.floor(Math.max(0,value||0)/60)}시간 ${Math.max(0,value||0)%60}분`;
const fitnessRequestKey = () => (globalThis.crypto?.randomUUID?.() || `fitness-${Date.now()}-${Math.random().toString(36).slice(2)}`);
const fitnessSetDraftKey = (sessionId,setId) => `hermes-fitness-set-draft:${sessionId}:${setId}`;
const fitnessIsMobile = () => Boolean(window.matchMedia?.('(max-width: 600px)').matches);
function fitnessDetails(title, description, content) {
  return `<details class="fitness-mobile-details" ${fitnessIsMobile() ? '' : 'open'}><summary><span><strong>${title}</strong><small>${description}</small></span><span class="fitness-details-chevron" aria-hidden="true">⌄</span></summary><div class="fitness-details-content">${content}</div></details>`;
}
function fitnessReadSetDraft(sessionId,setId){try{return JSON.parse(localStorage.getItem(fitnessSetDraftKey(sessionId,setId))||'{}')}catch(_){return {}}}
function fitnessWriteSetDraft(sessionId,setId,value){try{localStorage.setItem(fitnessSetDraftKey(sessionId,setId),JSON.stringify(value))}catch(_){}}
function fitnessClearSetDraft(sessionId,setId){try{localStorage.removeItem(fitnessSetDraftKey(sessionId,setId))}catch(_){}}
function fitnessCaptureSetDraft(sessionId,setId){const weight=document.getElementById(`fitness-weight-${setId}`),reps=document.getElementById(`fitness-reps-${setId}`),rpe=document.getElementById(`fitness-rpe-${setId}`),pain=document.getElementById(`fitness-pain-${setId}`);if(!weight||!reps||!rpe||!pain)return;fitnessWriteSetDraft(sessionId,setId,{actual_weight:weight.value,actual_reps:reps.value,rpe:rpe.value,pain:pain.checked});}
function fitnessClearSessionDrafts(session){for(const set of session?.sets||[])fitnessClearSetDraft(session.id,set.id);}
async function fitnessRequest(url, body) {
  const response = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || '저장하지 못했습니다.');
  return data;
}
function fitnessProgramButton(type, title, description) {
  const active = fitnessData?.program?.program_type === type;
  return `<button class="fitness-program ${active ? 'active':''}" onclick="${type === 'custom' ? 'configureCustomFitnessProgram()' : `selectFitnessProgram('${type}')`}"><strong>${title}</strong><br><small>${description}</small></button>`;
}
function fitnessRestSeconds() { return Math.max(0, Math.ceil((fitnessRestEndsAt - Date.now()) / 1000)); }

const FITNESS_TIMER_SOUND_KEY = 'hermes_fitness_timer_sound_v1';
const FITNESS_TIMER_VIBE_KEY = 'hermes_fitness_timer_vibe_v1';
const FITNESS_TIMER_DEFAULT_KEY = 'hermes_fitness_timer_default_sec_v1';
function getFitnessDefaultRestSeconds() {
  try {
    const saved = localStorage.getItem(FITNESS_TIMER_DEFAULT_KEY);
    const num = parseInt(saved, 10);
    if ([60, 90, 120, 180].includes(num)) return num;
  } catch (_) {}
  return 90;
}
function setFitnessDefaultRestSeconds(sec) {
  try { localStorage.setItem(FITNESS_TIMER_DEFAULT_KEY, String(sec)); } catch (_) {}
  if (fitnessData) renderFitness(fitnessData);
}
function isFitnessTimerSoundEnabled() {
  try { return localStorage.getItem(FITNESS_TIMER_SOUND_KEY) !== 'false'; } catch (_) { return true; }
}
function isFitnessTimerVibeEnabled() {
  try { return localStorage.getItem(FITNESS_TIMER_VIBE_KEY) !== 'false'; } catch (_) { return true; }
}
function toggleFitnessTimerSound() {
  const current = isFitnessTimerSoundEnabled();
  try { localStorage.setItem(FITNESS_TIMER_SOUND_KEY, String(!current)); } catch (_) {}
  const btn = document.getElementById('fitness-timer-sound-btn');
  if (btn) {
    btn.textContent = !current ? '🔔 소리 켬' : '🔕 소리 끔';
    btn.style.color = !current ? '#38bdf8' : '#94a3b8';
  }
}
function toggleFitnessTimerVibe() {
  const current = isFitnessTimerVibeEnabled();
  try { localStorage.setItem(FITNESS_TIMER_VIBE_KEY, String(!current)); } catch (_) {}
  const btn = document.getElementById('fitness-timer-vibe-btn');
  if (btn) {
    btn.textContent = !current ? '📳 진동 켬' : '📴 진동 끔';
    btn.style.color = !current ? '#38bdf8' : '#94a3b8';
  }
}

function fitnessNotifyRestFinished() {
  if (isFitnessTimerVibeEnabled()) {
    try {
      if ('vibrate' in navigator) {
        navigator.vibrate([200, 100, 200]);
      }
    } catch(_) {}
  }
  if (isFitnessTimerSoundEnabled()) {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      gain.gain.setValueAtTime(0.15, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.4);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.4);
    } catch(_) {}
  }
}

function renderFitnessRestTimer() {
  const el = document.getElementById('fitness-rest-timer');
  if (!el) return;
  const remaining = fitnessRestSeconds();
  el.textContent = remaining ? `휴식 ${Math.floor(remaining/60)}:${String(remaining%60).padStart(2,'0')}` : '휴식 완료! 다음 세트 시작';
  if (!remaining && fitnessRestTimer) {
    clearInterval(fitnessRestTimer);
    fitnessRestTimer = null;
    fitnessNotifyRestFinished();
  }
}
function startFitnessRestTimer(seconds=90) { fitnessRestEndsAt=Date.now()+seconds*1000; if(fitnessRestTimer)clearInterval(fitnessRestTimer); fitnessRestTimer=setInterval(renderFitnessRestTimer,250); renderFitnessRestTimer(); }
function fitnessTimerPanel() {
  const soundOn = isFitnessTimerSoundEnabled();
  const vibeOn = isFitnessTimerVibeEnabled();
  const defaultSec = getFitnessDefaultRestSeconds();
  const timerOptions = [
    { sec: 60, label: '1분' },
    { sec: 90, label: '1분 30초' },
    { sec: 120, label: '2분' },
    { sec: 180, label: '3분' }
  ];

  return `
    <div class="fitness-rest">
      <div style="display:flex; justify-content:space-between; align-items:center; width:100%; margin-bottom:4px;">
        <strong id="fitness-rest-timer">${fitnessRestSeconds() ? '휴식 중' : '휴식 준비'}</strong>
        <div style="display:flex; gap:6px;">
          <button id="fitness-timer-sound-btn" type="button" class="btn-action" style="padding:2px 7px; font-size:0.7rem; border-color:rgba(255,255,255,0.15); color:${soundOn ? '#38bdf8' : '#94a3b8'};" onclick="toggleFitnessTimerSound()">${soundOn ? '🔔 소리 켬' : '🔕 소리 끔'}</button>
          <button id="fitness-timer-vibe-btn" type="button" class="btn-action" style="padding:2px 7px; font-size:0.7rem; border-color:rgba(255,255,255,0.15); color:${vibeOn ? '#38bdf8' : '#94a3b8'};" onclick="toggleFitnessTimerVibe()">${vibeOn ? '📳 진동 켬' : '📴 진동 끔'}</button>
        </div>
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:4px; gap:4px; flex-wrap:wrap;">
        <div class="fitness-actions" style="margin:0; gap:4px;">
          ${timerOptions.map(opt => `
            <button class="btn-action" style="padding:3px 8px; font-size:0.75rem; ${defaultSec === opt.sec ? 'border-color:#38bdf8; color:#38bdf8; font-weight:700;' : ''}" onclick="startFitnessRestTimer(${opt.sec})">${opt.label}${defaultSec === opt.sec ? ' (기본)' : ''}</button>
          `).join('')}
        </div>
        <div style="display:flex; align-items:center; gap:4px;">
          <span style="font-size:0.68rem; color:#64748b;">기본 설정:</span>
          ${[60, 90, 120, 180].map(s => `
            <button type="button" style="background:none; border:none; padding:1px 3px; font-size:0.68rem; cursor:pointer; color:${defaultSec === s ? '#38bdf8' : '#64748b'}; font-weight:${defaultSec === s ? 'bold' : 'normal'}; text-decoration:${defaultSec === s ? 'underline' : 'none'};" onclick="setFitnessDefaultRestSeconds(${s})">${s}초</button>
          `).join('')}
        </div>
      </div>
    </div>
  `;
}
function switchFitnessView(view){
  fitnessView = view;
  try { localStorage.setItem(FITNESS_VIEW_KEY, view); } catch (_) {}
  if (fitnessData) renderFitness(fitnessData);
}
function fitnessSubnav(){const items=[['home','☀️','오늘'],['health','🏋️','운동'],['goals','🎯','목표'],['analysis','📊','기록']];return `<nav class="fitness-subnav" aria-label="성장 메뉴">${items.map(([id,icon,label])=>`<button class="${fitnessView===id?'active':''}" onclick="switchFitnessView('${id}')"><span>${icon}</span>${label}</button>`).join('')}</nav>`;}
/* 제목에 적힌 숫자와 실제 목표값이 어긋나면 실제 값으로 맞춰 보여 준다(261212-79). */
function fitnessGoalTitle(g){
  let t=String(g?.title||'');
  const target=Number(g?.target_val);
  if(!Number.isFinite(target)||target<=0)return t;
  if(g?.tracking_source==='body_weight') t=t.replace(/\d+(?:\.\d+)?\s*kg/i, target+'kg');
  return t;
}
/* 같은 실측 기록을 보는 목표가 겹치면 마감이 가까운 하나만 남긴다. */
function fitnessVisibleGoals(goals){
  const seen={},out=[];
  (goals||[]).forEach(g=>{
    const key=(g.tracking_source&&g.tracking_source!=='manual')?(g.tracking_source+':'+(g.unit||'')):('id:'+g.id);
    if(!seen[key]){seen[key]=g;out.push(g);return;}
    const prev=seen[key];
    if(String(g.target_date||'9999')<String(prev.target_date||'9999')){
      out[out.indexOf(prev)]=g;seen[key]=g;
    }
  });
  return out;
}
function fitnessGoalsPanel(rpg){const allGoals=rpg?.goals||[];const goals=fitnessVisibleGoals(allGoals);const hidden=allGoals.length-goals.length;return `<section class="fitness-card"><h2>🎯 진행 중인 목표</h2><p>목표를 작게 나누고, 목표를 누르면 세부 계획과 성장 여정을 확인합니다.${hidden>0?` 같은 기록을 보는 목표 ${hidden}개는 마감이 가까운 하나로 합쳐 보여 줍니다.`:''}</p><div class="fitness-goal-list">${goals.map(g=>`<div class="fitness-goal" style="cursor:pointer;" onclick="openGoalDetail(${g.id})"><strong>${fitnessEscape(fitnessGoalTitle(g))}</strong><span>${g.progress_pct}% · ${g.current_val}${fitnessEscape(g.unit)} / ${g.target_val}${fitnessEscape(g.unit)}</span><i><b style="width:${Math.max(0,Math.min(100,g.progress_pct||0))}%"></b></i><small>${fitnessEscape(g.source_label||'직접 입력')} · 보상 +${g.reward_xp} XP · ${g.reward_coins} 코인</small></div>`).join('')||'<div class="fitness-empty">진행 중인 목표가 없습니다.</div>'}</div></section>`;}
function fitnessHonorsPanel(rpg){const achievements=(rpg?.achievements||[]).filter(a=>a.is_unlocked).slice(0,6),items=(rpg?.shop_items||[]).slice(0,5),coupons=(rpg?.inventory_coupons||[]);return `<section class="fitness-card"><h2>🏆 최근 획득 업적</h2><div class="fitness-honors">${achievements.map(a=>`<div><b>${a.icon}</b><strong>${fitnessEscape(a.title)}</strong><small>${fitnessEscape(a.description)}</small></div>`).join('')||'<span class="fitness-empty">첫 업적을 향해 퀘스트를 수행해 보세요.</span>'}</div></section><section class="fitness-card"><h2>🎁 보상 상점</h2><p>쓸 만한 보상 5개만 보여 줍니다. 쿠폰함은 아래에 있습니다.</p><div class="fitness-honors">${items.map(i=>`<div><strong>${fitnessEscape(i.name)}</strong><small>${i.cost_coins} 코인</small><button class="btn-action" onclick="fitnessPurchaseShopItem(${i.id})">교환</button></div>`).join('')}</div></section>${coupons.length?`<section class="fitness-card"><h2>🎟️ 보유 쿠폰함 (${coupons.filter(c=>!c.is_used).length}개 사용 가능)</h2><div style="display:flex;flex-direction:column;gap:6px;">${coupons.map(c=>`<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 10px;border:1px solid rgba(245,158,11,.22);border-radius:8px;background:${c.is_used?'rgba(255,255,255,.02)':'rgba(245,158,11,.07)'};"><span style="font-size:.82rem;color:${c.is_used?'#64748b':'#fef08a'};${c.is_used?'text-decoration:line-through;':''}">${fitnessEscape(c.item_name)}</span>${c.is_used?`<button class="btn-action" style="font-size:.7rem;padding:2px 8px;" onclick="fitnessUnuseCoupon(${c.id})">사용 취소</button>`:`<button class="btn-action" style="font-size:.7rem;padding:2px 8px;border-color:rgba(245,158,11,.45);color:#fef08a;" onclick="fitnessUseCoupon(${c.id})">사용하기</button>`}</div>`).join('')}</div></section>`:''}`;}

function fitnessGrowthComparison(data) {
  const growth = data?.growth || [];
  const bodyMetrics = data?.body_metrics || {};
  const cardio = data?.cardio || {};

  // Calculate 3-lift total (Squat + Bench Press + Deadlift)
  let squatBest = 0, benchBest = 0, deadliftBest = 0;
  growth.forEach(item => {
    const key = (item.exercise_key || '').toLowerCase();
    const name = (item.exercise_name || '').toLowerCase();
    const w = parseFloat(item.best_weight || 0);
    if (key.includes('squat') || name.includes('스쿼트')) squatBest = Math.max(squatBest, w);
    if (key.includes('bench') || name.includes('벤치')) benchBest = Math.max(benchBest, w);
    if (key.includes('dead') || name.includes('데드')) deadliftBest = Math.max(deadliftBest, w);
  });
  const bigThreeMeasured = squatBest > 0 && benchBest > 0 && deadliftBest > 0;
  const bigThreeTotal = bigThreeMeasured ? squatBest + benchBest + deadliftBest : 0;

  const currentWeight = bodyMetrics.latest?.weight_kg || '-';
  const movingAvgWeight = bodyMetrics.moving_avg_7d_weight || '-';
  const weightSampleCount = Number(bodyMetrics.total_recorded_days || 0);
  const weightDate = bodyMetrics.latest?.recorded_date || '';
  const weightAgeDays = weightDate ? Math.floor((Date.now() - new Date(weightDate + 'T00:00:00+09:00').getTime()) / 86400000) : null;
  const weightDateNote = weightDate ? ` · ${weightDate} 측정${weightAgeDays > 7 ? ` (${weightAgeDays}일 전 자료예요. 새로 재면 갱신돼요)` : ''}` : '';
  const totalRunKm = cardio.total_distance_km || 0;
  const runCount = cardio.total_count || 0;

  return `
    <section class="fitness-card" style="margin-bottom: 12px; background: linear-gradient(135deg, rgba(15, 23, 42, 0.9) 0%, rgba(30, 41, 59, 0.8) 100%); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 12px; padding: 16px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 12px;">
        <h2 style="margin:0; font-size:1.05rem; display:flex; align-items:center; gap:6px;">📈 나의 장기 성장 종합 리포트</h2>
        <span style="font-size:0.75rem; color:#94a3b8;">복리 축적 분석</span>
      </div>
      <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px;">
        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 12px;">
          <div style="font-size:0.74rem; color:#94a3b8; margin-bottom:4px;">🏋️ 3대 운동 합계 최고</div>
          <div style="font-size:1.3rem; font-weight:700; color:#38bdf8;">${bigThreeMeasured ? `${bigThreeTotal} kg` : '측정 대기'}</div>
          <div style="font-size:0.7rem; color:#64748b; margin-top:2px;">${bigThreeMeasured ? `스쿼트 ${squatBest} · 벤치 ${benchBest} · 데드 ${deadliftBest}` : `미측정: ${[!squatBest&&'스쿼트',!benchBest&&'벤치',!deadliftBest&&'데드'].filter(Boolean).join(' · ')}`}</div>
        </div>

        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 12px;">
          <div style="font-size:0.74rem; color:#94a3b8; margin-bottom:4px;">⚖️ 현재 체중 ${weightSampleCount >= 2 ? '(이동평균)' : '(최근 실측)'}</div>
          <div style="font-size:1.3rem; font-weight:700; color:#34d399;">${movingAvgWeight !== '-' ? `${movingAvgWeight} kg` : (currentWeight !== '-' ? `${currentWeight} kg` : '측정 대기')}</div>
          <div style="font-size:0.7rem; color:#64748b; margin-top:2px;">${weightSampleCount >= 2 ? `최근 실측 ${currentWeight} kg · ${weightSampleCount}회 측정` : `${weightSampleCount}회 측정 · 7일 평균 산정 전`}${weightDateNote}</div>
        </div>

        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 12px;">
          <div style="font-size:0.74rem; color:#94a3b8; margin-bottom:4px;">🏃 러닝 누적 거리</div>
          <div style="font-size:1.3rem; font-weight:700; color:#fbbf24;">${totalRunKm > 0 ? `${totalRunKm} km` : '기록 대기'}</div>
          <div style="font-size:0.7rem; color:#64748b; margin-top:2px;">누적 ${runCount}회 완주</div>
        </div>
      </div>
    </section>
  `;
}

function fitnessGrowth(rows) {
  if (!rows?.length) return '<span class="fitness-empty">완료한 운동이 쌓이면 종목별 중량과 운동량 추이가 표시됩니다.</span>';
  return rows.map(row => {
    const pts = (row.points || []).filter(p => Number.isFinite(Number(p.weight)));
    const weights = pts.map(p => Number(p.weight));
    if (!pts.length) return '';
    const minW = Math.min(...weights, row.best_weight || 0);
    const maxW = Math.max(...weights, row.best_weight || 1);
    const range = (maxW - minW) || (maxW * 0.2) || 1;
    const line = pts.map((p, i) => {
      const x = pts.length > 1 ? (i / (pts.length - 1)) * 140 + 10 : 75;
      const y = 30 - ((p.weight - minW) / range) * 22;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(' ');

    const circles = pts.map((p, i) => {
      const x = pts.length > 1 ? (i / (pts.length - 1)) * 140 + 10 : 75;
      const y = 30 - ((p.weight - minW) / range) * 22;
      return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3" fill="#38bdf8"/>`;
    }).join('');

    return `
      <div class="fitness-growth" style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; display: flex; align-items: center; justify-content: space-between; gap: 10px;">
        <div>
          <strong style="color: #f8fafc; font-size: 0.92rem;">${fitnessEscape(row.exercise_name)}</strong>
          <div style="font-size: 0.74rem; color: #94a3b8; margin-top: 2px;">
            최고 <span style="color: #38bdf8; font-weight: 700;">${row.best_weight}kg</span> · 최근 ${row.latest_weight}kg · 총 ${row.session_count}회
          </div>
        </div>
        <div style="width: 140px; height: 34px; flex-shrink: 0;">
          <svg viewBox="0 0 160 36" style="width: 100%; height: 100%; overflow: visible;" role="img" aria-label="${fitnessEscape(row.exercise_name)} 중량 추이">
            <polyline points="${line}" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
            ${circles}
          </svg>
        </div>
      </div>
    `;
  }).join('');
}

function fitnessLongitudinalGrowth(data) {
  const journey = data?.growth_journey || {};
  const cards = journey.cards || [];
  if (!cards.length) return `<section class="fitness-card"><h2>과거의 나와 비교</h2><p class="fitness-empty">첫 체중·운동·러닝 기록이 쌓이면 실제 시작값을 기준으로 변화를 보여줍니다.</p></section>`;
  const dateOnly = value => value ? String(value).slice(0, 10) : '-';
  const valueText = (value, unit) => `${Number(value).toLocaleString('ko-KR', {maximumFractionDigits: 2})}${unit}`;
  const cardHtml = cards.map(card => {
    const compared = card.status === 'compared' && card.change !== null && card.change !== undefined;
    const change = Number(card.change || 0);
    const changeText = compared ? `${change > 0 ? '+' : ''}${valueText(change, card.unit)}` : '변화 측정 대기';
    const color = !compared ? '#94a3b8' : (card.key === 'body_weight' ? (change <= 0 ? '#34d399' : '#f87171') : '#38bdf8');
    return `<div style="background:rgba(255,255,255,.02); border:1px solid rgba(255,255,255,.08); border-radius:9px; padding:11px;"><strong style="display:block; color:#f8fafc; font-size:.88rem;">${fitnessEscape(card.label)}</strong><div style="font-size:.72rem; color:#94a3b8; margin:4px 0;">${dateOnly(card.baseline_at)} ${valueText(card.baseline_value, card.unit)} → ${dateOnly(card.current_at)} ${valueText(card.current_value, card.unit)}</div><div style="font-size:1rem; color:${color}; font-weight:800;">${changeText}</div><small style="display:block; color:#64748b; margin-top:4px;">${fitnessEscape(card.source)}</small></div>`;
  }).join('');
  const note = journey.has_comparison ? '시작값과 최신 실측을 비교합니다. 통증이 있는 세트는 제외합니다.' : '현재는 시작 기록 단계입니다. 같은 항목의 다음 실측부터 변화량을 계산합니다.';
  return `<section class="fitness-card"><h2>과거의 나와 비교</h2><p style="font-size:.78rem; color:#94a3b8;">${note}</p><div style="display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:8px;">${cardHtml}</div></section>`;
}

function fitnessCalendarStreak(data) {
  const sessions = data?.recent_sessions || [];
  const cardioSessions = data?.cardio?.recent_sessions || [];
  const fast = data?.fasting || {};

  // Build a map of dates with activities for the last 14 days
  const days = [];
  const today = new Date();

  for (let i = 13; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(today.getDate() - i);
    const dateStr = d.toISOString().split('T')[0];
    const dayLabel = d.getDate();
    const dayOfWeek = ['일', '월', '화', '수', '목', '금', '토'][d.getDay()];

    // Check activities on this date
    const hasWorkout = sessions.some(s => s.status === 'completed' && s.started_at && s.started_at.startsWith(dateStr));
    const hasCardio = cardioSessions.some(c => c.started_at && c.started_at.startsWith(dateStr));

    days.push({
      dateStr,
      dayLabel,
      dayOfWeek,
      isToday: i === 0,
      hasWorkout,
      hasCardio,
    });
  }

  const completedWorkoutCount = sessions.filter(s => s.status === 'completed').length;
  const completedCardioCount = cardioSessions.length;

  return `
    <section class="fitness-card" style="margin-bottom: 12px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 10px;">
        <h2 style="margin:0; font-size:1.05rem; display:flex; align-items:center; gap:6px;">📅 최근 14일 건강 활동 스트릭</h2>
        <span style="font-size:0.75rem; color:#94a3b8;">근력 ${completedWorkoutCount}회 · 러닝 ${completedCardioCount}회 완료</span>
      </div>
      <p style="font-size:0.78rem; color:#94a3b8; margin-bottom:12px;">완료한 운동과 러닝이 날짜별로 잔디와 배지로 기록됩니다.</p>
      <div style="display:grid; grid-template-columns: repeat(14, 1fr); gap: 4px; text-align: center; overflow-x: auto; padding-bottom: 4px;">
        ${days.map(d => {
          let bg = 'rgba(255,255,255,0.03)';
          let border = 'rgba(255,255,255,0.08)';
          let badge = '';

          if (d.hasWorkout && d.hasCardio) {
            bg = 'rgba(56, 189, 248, 0.25)';
            border = '#38bdf8';
            badge = '🏋️🏃';
          } else if (d.hasWorkout) {
            bg = 'rgba(56, 189, 248, 0.18)';
            border = 'rgba(56, 189, 248, 0.5)';
            badge = '🏋️';
          } else if (d.hasCardio) {
            bg = 'rgba(251, 191, 36, 0.18)';
            border = 'rgba(251, 191, 36, 0.5)';
            badge = '🏃';
          }

          return `
            <div style="background: ${bg}; border: 1px solid ${d.isToday ? '#38bdf8' : border}; border-radius: 6px; padding: 6px 2px; min-width: 20px;">
              <div style="font-size: 0.65rem; color: ${d.isToday ? '#38bdf8' : '#64748b'}; font-weight: ${d.isToday ? '700' : 'normal'};">${d.dayOfWeek}</div>
              <div style="font-size: 0.8rem; font-weight: 700; color: #f8fafc; margin: 2px 0;">${d.dayLabel}</div>
              <div style="font-size: 0.65rem; min-height: 14px; line-height: 1;">${badge}</div>
            </div>
          `;
        }).join('')}
      </div>
    </section>
  `;
}

function fitnessWeekly(weekly){return `<section class="fitness-card"><h2>최근 7일</h2><p>완료 ${weekly?.completed_sessions||0}회</p><div class="fitness-history">${(weekly?.areas||[]).map(x=>`<div class="fitness-history-row"><span>${fitnessEscape(x.area)}</span><span>${x.volume}kg</span></div>`).join('')||'<span class="fitness-empty">완료 기록이 쌓이면 부위별 볼륨이 표시됩니다.</span>'}</div></section>`;}
function fitnessSets(session) {
  if (!session) return '<div class="fitness-empty">오늘 운동을 시작하면 세트별 실제 중량과 반복 수를 남길 수 있습니다.</div>';
  const grouped = {};
  const sessionConfig=session.template_snapshot?.config || {}, restSeconds=sessionConfig.rest_seconds || {}, exerciseNotes=sessionConfig.exercise_notes || {};
  session.sets.forEach(set => (grouped[set.exercise_name] ||= []).push(set));
  return Object.entries(grouped).map(([name, sets]) => `<div><strong>${fitnessEscape(name)}</strong>${sets.map(set => { const target=Number(set.target_weight||0), draft=set.completed?{}:fitnessReadSetDraft(session.id,set.id), shownWeight=draft.actual_weight ?? set.actual_weight ?? (target>0 ? target : ''), shownReps=draft.actual_reps ?? set.actual_reps ?? set.target_reps ?? 0, shownRpe=draft.rpe ?? set.rpe ?? '', shownPain=draft.pain ?? set.pain, rest=Math.min(900,Math.max(30,Number(restSeconds[set.exercise_key])||90)), note=exerciseNotes[set.exercise_key] ? `<small class="fitness-exercise-note">${fitnessEscape(exerciseNotes[set.exercise_key])}</small>` : ''; return `<div class="fitness-set ${set.completed?'done':''}" data-session-id="${session.id}" data-set-id="${set.id}"><span>${set.set_number}세트 · ${target>0 ? `목표 ${target}kg` : '시작 중량 입력'} × ${set.target_reps}${set.outcome === 'skipped' ? ' · 건너뜀' : ''}${note}</span><input id="fitness-weight-${set.id}" type="number" min="0" step="0.5" value="${shownWeight}" placeholder="kg" aria-label="실제 중량"><input id="fitness-reps-${set.id}" type="number" min="0" max="100" value="${shownReps}" aria-label="실제 반복"><label class="fitness-rpe">RPE<input id="fitness-rpe-${set.id}" type="number" min="1" max="10" step="0.5" value="${shownRpe}" aria-label="운동 난이도 RPE"></label><label class="fitness-pain"><input id="fitness-pain-${set.id}" type="checkbox" ${shownPain?'checked':''}> 통증</label><button class="btn-action" onclick="saveFitnessSet('${session.id}','${set.id}',${set.revision},${rest})">${set.completed?'수정':'기록'}</button>${set.completed ? `<button class="btn-action" onclick="clearFitnessSet('${session.id}','${set.id}')">기록 삭제</button>` : ''}<button class="btn-action" onclick="skipFitnessSet('${session.id}','${set.id}',${set.revision})">건너뜀</button></div>`; }).join('')}</div>`).join('');
}
function setQuickWorkoutInput(setId, deltaWeight = 0, targetReps = null) {
  const wtInput = document.getElementById(`fitness-weight-${setId}`);
  const repsInput = document.getElementById(`fitness-reps-${setId}`);
  if (wtInput && deltaWeight !== 0) {
    const current = parseFloat(wtInput.value) || 0;
    const next = Math.max(0, current + deltaWeight);
    wtInput.value = next;
    wtInput.dispatchEvent(new Event('input', { bubbles: true }));
  }
  if (repsInput && targetReps !== null) {
    repsInput.value = targetReps;
    repsInput.dispatchEvent(new Event('input', { bubbles: true }));
  }
}

function fitnessFocusedSets(session) {
  if (!session) return '<div class="fitness-empty">오늘 운동을 시작하면 현재 세트만 크게 표시됩니다.</div>';
  const pending = (session.sets || []).find(set => !set.completed && set.outcome !== 'skipped');
  const staleHours = session.started_at ? (Date.now() - new Date(session.started_at).getTime()) / 36e5 : 0;
  const staleNote = staleHours > 8 ? `<div class="fitness-stale-session">이 운동은 ${fitnessDate(session.started_at)}에 시작되었습니다. 실제 운동시간으로 계산하지 않으며, 이어서 기록하거나 중단으로 남길 수 있습니다.</div>` : '';
  if (!pending) return `${staleNote}<div class="fitness-empty">모든 세트를 기록했습니다. 위의 운동 완료를 눌러 마무리하세요.</div>`;
  const config = session.template_snapshot?.config || {};
  const configRest = Number(config.rest_seconds?.[pending.exercise_key]);
  const userDefaultRest = getFitnessDefaultRestSeconds();
  const rest = Math.min(900, Math.max(30, configRest || userDefaultRest || 90));
  const previousWeight = Number(session.previous_performance?.[pending.exercise_key] || 0);
  const draft = fitnessReadSetDraft(session.id, pending.id), target = Number(pending.target_weight || 0);
  const weight = draft.actual_weight ?? pending.actual_weight ?? (target > 0 ? target : ''), reps = draft.actual_reps ?? pending.actual_reps ?? pending.target_reps ?? 0, rpe = draft.rpe ?? pending.rpe ?? '', pain = Boolean(draft.pain ?? pending.pain);
  const total = (session.sets || []).filter(set => set.exercise_key === pending.exercise_key).length;
  const done = (session.sets || []).filter(set => set.exercise_key === pending.exercise_key && (set.completed || set.outcome === 'skipped')).length;
  const plan = (session.sets || []).map(set => `<li>${fitnessEscape(set.exercise_name)} ${set.set_number}세트 ${set.completed ? '✓' : set.outcome === 'skipped' ? '건너뜀' : '대기'}</li>`).join('');
  const previousText = previousWeight > 0 ? `이전 실측 ${previousWeight}kg × ${pending.target_reps}회` : '이전 실측 기록 없음';
  const legacyPlanNote = previousWeight > target && target > 0 ? `<small class="fitness-legacy-plan">이전 실측보다 낮은 옛 계획값입니다. 다음 새 세션부터는 자동 증량값이 적용됩니다.</small>` : '';
  const diffWeight = (previousWeight > 0 && target > 0) ? (target - previousWeight) : 0;
  const diffSign = diffWeight > 0 ? `+${diffWeight}kg` : (diffWeight < 0 ? `${diffWeight}kg` : '유지');
  const prevVolume = (previousWeight > 0 && pending.target_reps) ? (previousWeight * pending.target_reps * total) : 0;
  const planVolume = (target > 0 && pending.target_reps) ? (target * pending.target_reps * total) : 0;
  const volumeComparisonHtml = (prevVolume > 0 || planVolume > 0) ? `
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; margin:8px 0 12px; background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:8px 10px; font-size:0.75rem;">
      <div>
        <span style="color:#94a3b8; display:block; font-size:0.7rem;">이전 총 운동량</span>
        <strong style="color:#cbd5e1; font-size:0.95rem;">${prevVolume > 0 ? `${prevVolume.toLocaleString()}kg` : '-'}</strong>
      </div>
      <div>
        <span style="color:#38bdf8; display:block; font-size:0.7rem;">이번 계획 총 운동량</span>
        <strong style="color:#38bdf8; font-size:0.95rem;">${planVolume > 0 ? `${planVolume.toLocaleString()}kg` : '-'}</strong>
      </div>
    </div>
  ` : '';

  const quickAdjustHtml = `
    <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin: 4px 0 10px; flex-wrap:wrap;">
      <div style="display:flex; gap:4px;">
        <button type="button" class="btn-action" style="padding:2px 7px; font-size:0.72rem; border-color:rgba(255,255,255,0.15);" onclick="setQuickWorkoutInput('${pending.id}', -2.5)">-2.5k</button>
        <button type="button" class="btn-action" style="padding:2px 7px; font-size:0.72rem; border-color:rgba(255,255,255,0.15);" onclick="setQuickWorkoutInput('${pending.id}', +2.5)">+2.5k</button>
        <button type="button" class="btn-action" style="padding:2px 7px; font-size:0.72rem; border-color:rgba(255,255,255,0.15);" onclick="setQuickWorkoutInput('${pending.id}', +5.0)">+5k</button>
      </div>
      <div style="display:flex; gap:4px;">
        <button type="button" class="btn-action" style="padding:2px 8px; font-size:0.72rem; border-color:rgba(56,189,248,0.3); color:#38bdf8;" onclick="setQuickWorkoutInput('${pending.id}', 0, ${pending.target_reps || 5})">${pending.target_reps || 5}회 완주</button>
        <button type="button" class="btn-action" style="padding:2px 7px; font-size:0.72rem; border-color:rgba(255,255,255,0.15);" onclick="setQuickWorkoutInput('${pending.id}', 0, Math.max(0, (parseInt(document.getElementById('fitness-reps-${pending.id}')?.value)||5)-1))">-1회</button>
      </div>
    </div>
  `;

  return `${staleNote}<section class="fitness-current-set" data-session-id="${session.id}" data-set-id="${pending.id}"><span class="fitness-badge">현재 미션 · ${done + 1}/${total}세트</span><h3>${fitnessEscape(pending.exercise_name)} <small>${previousText} · 이번 목표 ${target > 0 ? `${target}kg (${diffSign})` : '입력 필요'}</small>${legacyPlanNote}</h3>${volumeComparisonHtml}<div class="fitness-current-inputs"><label>중량 (kg)<input id="fitness-weight-${pending.id}" type="number" min="0" step="0.5" inputmode="decimal" value="${weight}"></label><label>반복 횟수<input id="fitness-reps-${pending.id}" type="number" min="0" max="100" inputmode="numeric" value="${reps}"></label><label>난이도 RPE<input id="fitness-rpe-${pending.id}" type="number" min="1" max="10" step="0.5" inputmode="decimal" value="${rpe}"></label></div>${quickAdjustHtml}<label class="fitness-pain"><input id="fitness-pain-${pending.id}" type="checkbox" ${pain ? 'checked' : ''}> 통증이 있습니다</label><div class="fitness-actions"><button class="btn-primary" onclick="saveFitnessSet('${session.id}','${pending.id}',${pending.revision},${rest})">세트 기록 · 휴식 ${Math.round(rest/60)}분</button><button class="btn-action" onclick="skipFitnessSet('${session.id}','${pending.id}',${pending.revision})">이번 세트 건너뛰기</button></div></section><details class="fitness-session-plan"><summary>전체 운동 순서 보기</summary><ol>${plan}</ol></details>`;
}
