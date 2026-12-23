function fitnessUpcoming(upcoming) {
  if (!upcoming?.exercises?.length) return '';
  return `<section class="fitness-card fitness-upcoming"><h2>다음 운동 미리보기</h2><p>${fitnessEscape(upcoming.routine_name)}</p><ol>${upcoming.exercises.map(item=>`<li><strong>${fitnessEscape(item.exercise_name)}</strong><span>${item.sets}세트 × ${item.reps}회</span></li>`).join('')}</ol><small>자유 루틴은 설정 화면에서 위에서 아래 순서대로 저장됩니다.</small></section>`;
}

function fitnessTodaySummary(data) {
  const active = data?.active_session;
  const fast = data?.fasting || {};
  const fastActive = fast.active;
  const recentSessions = data?.recent_sessions || [];
  const todaySession = recentSessions.find(s => {
    if (!s.started_at) return false;
    const d = new Date(s.started_at);
    const now = new Date();
    return d.toDateString() === now.toDateString();
  });

  // Calculate live cumulative volume for today
  let todayTotalVolume = 0;
  if (active?.sets) {
    active.sets.filter(s => s.completed && !s.pain).forEach(s => {
      todayTotalVolume += (Number(s.actual_weight || 0) * Number(s.actual_reps || 0));
    });
  } else if (todaySession?.summary?.total_volume) {
    todayTotalVolume = Number(todaySession.summary.total_volume || 0);
  }

  const shiftToday = data?.life_rpg?.shift_today || '주간';
  const cardio = data?.cardio || {};

  // Shift-based workout guidance
  let shiftColor = '#38bdf8';
  let shiftAdvice = '퇴근 후 메인 루틴';
  if (shiftToday === '야간') {
    shiftColor = '#f59e0b';
    shiftAdvice = '출근 전 가벼운 컨디셔닝 권장';
  } else if (shiftToday === '비번') {
    shiftColor = '#a78bfa';
    shiftAdvice = '숙면 우선 · 가벼운 유산소/스트레칭';
  } else if (shiftToday === '휴무') {
    shiftColor = '#10b981';
    shiftAdvice = '적극 증량 및 고강도 루틴 최적';
  }

  const healthActivity = data?.health_activity?.latest || null;
  const healthActivityText = healthActivity
    ? `자동 건강 기록 ${healthActivity.recorded_date} · 휴대전화 건강 기록${healthActivity.total_energy_kcal ? ` · 총 소모 ${Math.round(Number(healthActivity.total_energy_kcal))}kcal` : ''}${healthActivity.step_count ? ` · ${Number(healthActivity.step_count).toLocaleString()}걸음` : ''}${healthActivity.sleep_minutes ? ` · 수면 ${Math.floor(Number(healthActivity.sleep_minutes) / 60)}시간 ${Number(healthActivity.sleep_minutes) % 60}분` : ''}`
    : '자동 건강 기록 대기 중 · 삼성 헬스 나누기 설정을 확인해 주세요';
  const compound = data?.weekly_compound || {};
  const score = compound.compound_score;
  const grade = compound.compound_grade ?? '미평가';
  const hasScore = score !== null && score !== undefined && Number.isFinite(Number(score));
  const scoreLabel = hasScore ? `${score}점` : '미평가';
  const gradeColor = grade === 'S' ? '#eab308' : (grade === 'A' ? '#10b981' : (grade === 'B' ? '#38bdf8' : '#94a3b8'));

  const categories = [
    { 
      id: 'workout', 
      label: '🏋️ 근력운동', 
      count: active ? '진행 중' : (todaySession ? '완료' : '대기'), 
      sub: todayTotalVolume > 0 
        ? `오늘 누적 ${todayTotalVolume.toLocaleString()}kg` 
        : (data.program ? fitnessEscape(data.program.name) : '프로그램 미선택'), 
      color: '#38bdf8' 
    },
    { id: 'fasting', label: '⏳ 간헐적 단식', count: fastActive ? fitnessMinutes(fastActive.elapsed_minutes) : '종료 상태', sub: fastActive ? `목표 ${fastActive.plan_hours}h` : `${fast.plan_hours || 14}h 플랜`, color: fastActive ? '#34d399' : '#94a3b8' },
    { id: 'cardio', label: '🏃 러닝·유산소', count: cardio.total_distance_km ? `${cardio.total_distance_km}km` : '기록 대기', sub: cardio.total_count ? `최근 30일 ${cardio.total_count}회` : '워치 연동', color: '#fbbf24' },
    { id: 'diet', label: '🥗 영양·식단', count: (data?.diet?.logs?.length ? `${data.diet.total_protein_g}g` : '기록 전'), sub: `목표 ${data?.diet?.target_protein_g || 140}g 기준`, color: '#34d399' },
    { id: 'body', label: '⚖️ 신체 변화', count: (data?.body_metrics?.latest?.weight_kg ? `${data.body_metrics.latest.weight_kg}kg` : '기록 대기'), sub: data?.body_metrics?.moving_avg_7d_weight ? `평균 ${data.body_metrics.moving_avg_7d_weight}kg` : '실측 관리', color: '#38bdf8' },
    { id: 'recovery', label: '💤 수면·회복', count: active?.recovery?.sleep_hours ? `${active.recovery.sleep_hours}시간` : (shiftToday === '비번' || shiftToday === '야간' ? '수면 필수' : '수면 양호'), sub: active?.recovery?.fatigue ? `피로 ${active.recovery.fatigue}단계` : `${shiftToday} 연계`, color: '#a78bfa' }
  ];

  const categoryChips = [
    { id: 'all', label: '전체 보기' },
    { id: 'workout', label: '🏋️ 근력운동' },
    { id: 'cardio', label: '🏃 러닝·유산소' },
    { id: 'fasting', label: '⏳ 간헐적 단식' },
    { id: 'diet', label: '🥗 영양·식단' },
    { id: 'body', label: '⚖️ 신체 변화' },
    { id: 'recovery', label: '💤 수면·회복' }
  ].map(cat => {
    const isActive = fitnessHealthCategory === cat.id;
    return `<button type="button" class="btn-action fitness-health-filter ${isActive ? 'is-active' : ''}" onclick="setFitnessHealthCategory('${cat.id}')">${cat.label}</button>`;
  }).join('');

  return `
    <section class="fitness-card fitness-health-overview">
      <div class="fitness-card-header fitness-health-overview-header">
        <div class="fitness-card-title-row">
          <div>
            <span class="fitness-eyebrow">오늘의 우선순위</span>
            <h2>📊 오늘의 건강 현황</h2>
          </div>
          <button type="button" class="fitness-score-badge" style="--fitness-score-color:${gradeColor}" onclick="openWeeklyCompoundReportModal()" title="주간 라이프 복리 종합 점수">
            복리 ${scoreLabel} (${grade})
          </button>
        </div>
        <div class="fitness-health-overview-tools">
          <button class="btn-action fitness-report-button" onclick="openWeeklyCompoundReportModal()">📈 주간 리포트</button>
          <span class="fitness-shift-note">
            교번근무 <strong style="color: ${shiftColor};">${shiftToday}</strong> · ${shiftAdvice}
          </span>
        </div>
      </div>

      <div class="fitness-health-filters" aria-label="건강 항목 필터">
        ${categoryChips}
      </div>

      <div class="fitness-data-caption">${fitnessEscape(healthActivityText)}</div>
      <div class="fitness-health-metrics">
        ${categories.map(c => {
          const isSelected = fitnessHealthCategory === c.id;
          return `
            <button type="button" class="fitness-health-metric ${isSelected ? 'is-selected' : ''}" style="--fitness-metric-color:${c.color}" onclick="setFitnessHealthCategory(fitnessHealthCategory === '${c.id}' ? 'all' : '${c.id}')" title="클릭하여 ${c.label} 모아보기">
              <span class="fitness-health-metric-label">
                <span>${c.label}</span>
                ${isSelected ? '<span class="fitness-health-metric-selected">선택됨</span>' : ''}
              </span>
              <strong>${c.count}</strong>
              <small>${c.sub}</small>
            </button>
          `;
        }).join('')}
      </div>
    </section>
  `;
}
function fitnessDietHistogram(history, target) {
  const list = history || [];
  if (!list.length) return '';
  const maxP = Math.max(...list.map(h => h.protein_g), target || 140);
  const bars = list.map((h, i) => {
    const x = list.length > 1 ? (i / (list.length - 1)) * 130 + 15 : 80;
    const barH = Math.max(4, Math.round((h.protein_g / maxP) * 22));
    const y = 28 - barH;
    const isTargetMet = h.protein_g >= target;
    const barColor = isTargetMet ? '#34d399' : '#f43f5e';
    const dayLabel = h.date ? h.date.slice(5) : '';
    return `<rect x="${(x - 5).toFixed(1)}" y="${y}" width="10" height="${barH}" rx="2" fill="${barColor}" opacity="0.85"/>
            <text x="${x.toFixed(1)}" y="35" font-size="6" fill="#94a3b8" text-anchor="middle">${dayLabel}</text>`;
  }).join('');

  return `
    <div style="margin: 8px 0 10px; padding: 6px 10px; background: rgba(52, 211, 153, 0.04); border: 1px solid rgba(52, 211, 153, 0.15); border-radius: 8px;">
      <div style="display:flex; justify-content:space-between; font-size:0.7rem; color:#94a3b8; margin-bottom:2px;">
        <span>최근 7일 단백질 달성 히스토그램</span>
        <span style="color:#34d399; font-weight:600;">목표 ${target}g</span>
      </div>
      <svg viewBox="0 0 160 38" style="width: 100%; height: 38px; overflow: visible;" role="img" aria-label="최근 7일 단백질 달성 추이">
        <line x1="10" y1="${28 - Math.round((target / maxP) * 22)}" x2="150" y2="${28 - Math.round((target / maxP) * 22)}" stroke="rgba(255,255,255,0.2)" stroke-dasharray="2,2" stroke-width="1"/>
        ${bars}
      </svg>
    </div>
  `;
}

const DEFAULT_DIET_CHIPS = [
  { name: '닭가슴살 1팩', protein_g: 25, calories: 130, icon: '🍗' },
  { name: '프로틴 쉐이크 1스쿱', protein_g: 24, calories: 120, icon: '🥤' },
  { name: '삶은 계란 2개', protein_g: 12, calories: 140, icon: '🥚' },
  { name: '그릭 요거트 100g', protein_g: 10, calories: 90, icon: '🥣' }
];

function getCustomDietChips() {
  try {
    const raw = localStorage.getItem('hermes_custom_diet_chips');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch (e) {}
  return DEFAULT_DIET_CHIPS;
}

function saveCustomDietChips(chips) {
  try {
    localStorage.setItem('hermes_custom_diet_chips', JSON.stringify(chips));
  } catch (e) {}
}

function openCustomDietChipsModal() {
  document.getElementById('custom-diet-chips-modal')?.remove();
  const chips = getCustomDietChips();
  const isDefault = (name) => DEFAULT_DIET_CHIPS.some(d => d.name === name);

  const chipsHtml = chips.map((c, idx) => `
    <div style="display:flex; justify-content:space-between; align-items:center; background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:8px 12px; margin-bottom:6px;">
      <div>
        <strong style="font-size:0.85rem; color:#f8fafc;">${fitnessEscape(c.icon || '🍱')} ${fitnessEscape(c.name)}</strong>
        <div style="font-size:0.73rem; color:#34d399; margin-top:2px;">단백질 +${c.protein_g}g ${c.calories ? `· ${c.calories}kcal` : ''} ${isDefault(c.name) ? '<span style="color:#64748b;">(기본)</span>' : ''}</div>
      </div>
      <div style="display:flex; gap:6px;">
        ${!isDefault(c.name) ? `<button type="button" class="btn-action" style="padding:2px 8px; font-size:0.72rem; color:#fca5a5; border-color:rgba(239,68,68,0.3);" onclick="deleteCustomDietChip(${idx})">삭제</button>` : '<span style="font-size:0.7rem; color:#64748b;">고정</span>'}
      </div>
    </div>
  `).join('');

  const modalHtml = `
    <div id="custom-diet-chips-modal" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeCustomDietChipsModal()">
      <section class="fitness-program-sheet" style="max-width:440px;" role="dialog" aria-modal="true" aria-labelledby="diet-chips-title">
        <div class="fitness-sheet-heading">
          <div>
            <span class="fitness-badge">식단 퀵 칩</span>
            <h2 id="diet-chips-title">🍱 단백질 칩 관리</h2>
          </div>
          <button class="btn-action" aria-label="닫기" onclick="closeCustomDietChipsModal()">닫기</button>
        </div>
        <p style="font-size:0.8rem; color:#94a3b8; margin: 4px 0 12px;">자주 먹는 단백질 칩 목록입니다. 새 메뉴를 추가하거나 불필요한 칩을 정리하세요.</p>
        <div style="max-height:260px; overflow-y:auto; margin-bottom:12px;">
          ${chipsHtml}
        </div>
        <div class="fitness-actions" style="justify-content:space-between;">
          <button class="btn-action" style="font-size:0.75rem;" onclick="resetCustomDietChips()">기본값으로 초기화</button>
          <button class="btn-primary" onclick="closeCustomDietChipsModal(); promptAddCustomDietChip();">+ 새 칩 추가</button>
        </div>
      </section>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', modalHtml);
}

function closeCustomDietChipsModal() {
  document.getElementById('custom-diet-chips-modal')?.remove();
}

function deleteCustomDietChip(index) {
  const current = getCustomDietChips();
  if (index >= 0 && index < current.length) {
    current.splice(index, 1);
    saveCustomDietChips(current);
    openCustomDietChipsModal();
    if (fitnessData) renderFitness(fitnessData);
  }
}

function resetCustomDietChips() {
  if (!confirm('기본 단백질 칩 4종(닭가슴살, 쉐이크, 계란, 요거트)으로 초기화할까요?')) return;
  saveCustomDietChips(DEFAULT_DIET_CHIPS);
  openCustomDietChipsModal();
  if (fitnessData) renderFitness(fitnessData);
}

function promptAddCustomDietChip() {
  const name = prompt('자주 먹는 식단 이름을 입력하세요 (예: 소고기 우둔살 100g):');
  if (!name) return;
  const protStr = prompt('단백질 섭취량(g)을 입력하세요 (예: 22):');
  const prot = parseFloat(protStr);
  if (isNaN(prot) || prot <= 0) { alert('올바른 단백질 수치를 입력하세요.'); return; }
  const calStr = prompt('추정 칼로리(kcal)를 입력하세요 (선택, 없으면 엔터):');
  const cal = calStr && !isNaN(parseInt(calStr)) ? parseInt(calStr) : null;

  const current = getCustomDietChips();
  current.push({ name: name.trim(), protein_g: prot, calories: cal, icon: '🍱' });
  saveCustomDietChips(current);
  loadFitness();
}

function fitnessDietSection(data) {
  const diet = data?.diet || { total_calories: 0, total_protein_g: 0, target_protein_g: 140, logs: [], history_7d: [] };
  const hasLogs = diet.logs.length > 0;
  const proteinPct = Math.min(100, Math.round((diet.total_protein_g / diet.target_protein_g) * 100));

  const dietChips = getCustomDietChips();

  return `
    <section class="fitness-card" style="margin-top: 12px;">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <h2 style="margin:0; font-size:1.05rem; display:flex; align-items:center; gap:6px;">🥗 식단 및 단백질 영양 관리</h2>
        <div style="display:flex; gap:6px;">
          <button class="btn-action" style="padding:4px 8px; font-size:0.75rem;" onclick="openCustomDietChipsModal()">⚙️ 칩 관리</button>
          <button class="btn-action" style="padding:4px 10px; font-size:0.75rem;" onclick="promptAddDietLog()">+ 직접 입력</button>
        </div>
      </div>
      <p style="font-size:0.78rem; color:#94a3b8; margin:6px 0 10px;">근손실 방지 및 지속 가능한 건강을 위한 일일 단백질과 추정 칼로리</p>

      <!-- 식사 시간대별 1초 기록 버튼 -->
      <div style="display:flex; gap:6px; margin-bottom:8px; overflow-x:auto;">
        <span style="font-size:0.72rem; color:#94a3b8; align-self:center; white-space:nowrap;">끼니 지정:</span>
        ${['breakfast', 'lunch', 'dinner', 'snack'].map(t => {
          const isCurrent = t === getDefaultMealType();
          return `<span style="font-size:0.7rem; padding:2px 8px; border-radius:12px; background:${isCurrent ? 'rgba(52,211,153,0.18)' : 'rgba(255,255,255,0.04)'}; color:${isCurrent ? '#34d399' : '#94a3b8'}; border:1px solid ${isCurrent ? '#34d399' : 'rgba(255,255,255,0.08)'}; font-weight:${isCurrent ? '700' : 'normal'};">${getMealTypeLabel(t)} ${isCurrent ? '✓' : ''}</span>`;
        }).join('')}
      </div>

      <!-- 자주 먹는 단백질 퀵 칩 -->
      <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:12px;">
        ${dietChips.map(c => `
          <button type="button" class="btn-action" style="padding:4px 9px; font-size:0.74rem; border-color:rgba(52,211,153,0.3); color:#34d399; background:rgba(52,211,153,0.05);" onclick="quickAddDietLog('${fitnessEscape(c.name)}', ${c.protein_g}, ${c.calories || 0})" title="${getMealTypeLabel(getDefaultMealType())}에 1초 기록">${fitnessEscape(c.icon || '🍱')} ${fitnessEscape(c.name)} (+${c.protein_g}g)</button>
        `).join('')}
      </div>
      
      <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 12px; margin-bottom: 12px;">
        <div style="display:flex; justify-content:space-between; align-items:baseline; margin-bottom: 6px;">
          <span style="font-size:0.82rem; color:#94a3b8;">오늘 단백질 섭취량</span>
          <span style="font-size:1.2rem; font-weight:700; color:#34d399;">${hasLogs ? `${diet.total_protein_g}g <small style="font-size:0.75rem; color:#64748b; font-weight:normal;">/ 목표 ${diet.target_protein_g}g (${proteinPct}%)</small>` : '기록 전'}</span>
        </div>
        <div style="width:100%; height:6px; background:rgba(255,255,255,0.08); border-radius:3px; overflow:hidden; margin-bottom:8px;">
          <div style="width:${hasLogs ? proteinPct : 0}%; height:100%; background:#34d399; border-radius:3px;"></div>
        </div>
        <div style="display:flex; justify-content:space-between; font-size:0.74rem; color:#94a3b8;">
          <span>${hasLogs ? `총 추정 열량: <strong style="color:#f8fafc;">${diet.total_calories} kcal</strong>` : '섭취량 미기록'}</span>
          <span>기록 ${diet.logs.length}건</span>
        </div>
      </div>

      ${fitnessDietHistogram(diet.history_7d, diet.target_protein_g)}

      ${diet.logs.length > 0 ? `
        <div style="display:flex; flex-direction:column; gap:6px;">
          ${diet.logs.map(l => `
            <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.05); border-radius: 6px; padding: 6px 10px; font-size: 0.78rem; display: flex; justify-content: space-between; align-items: center;">
              <span><span style="font-size:0.7rem; color:#94a3b8; margin-right:4px;">${getMealTypeLabel(l.meal_type)}</span><strong>${fitnessEscape(l.meal_name || '식사')}</strong> ${l.notes ? `<small style="color:#64748b;">· ${fitnessEscape(l.notes)}</small>` : ''}</span>
              <div style="display:flex; align-items:center; gap:8px;">
                <span style="color:#34d399; font-weight:600;">${l.protein_g ? `${l.protein_g}g 단백질` : ''} ${l.calories ? `<small style="color:#94a3b8; font-weight:normal;">(${l.calories}kcal)</small>` : ''}</span>
                <button type="button" style="background:none; border:none; color:#64748b; font-size:0.85rem; cursor:pointer; padding:2px 4px;" title="식단 기록 삭제" onclick="deleteDietLogItem('${l.id}')">✕</button>
              </div>
            </div>
          `).join('')}
        </div>
      ` : '<div class="fitness-empty" style="padding:10px; font-size:0.8rem;">오늘 기록된 식사가 없습니다. [+ 식사 기록]으로 단백질을 남겨보세요.</div>'}
    </section>
  `;
}

function getDefaultMealType() {
  const hour = new Date().getHours();
  if (hour >= 5 && hour < 11) return 'breakfast';
  if (hour >= 11 && hour < 16) return 'lunch';
  if (hour >= 16 && hour < 22) return 'dinner';
  return 'snack';
}

function getMealTypeLabel(type) {
  switch (type) {
    case 'breakfast': return '🌅 아침';
    case 'lunch': return '☀️ 점심';
    case 'dinner': return '🌙 저녁';
    case 'snack': return '🥪 간식';
    default: return '🍱 식사';
  }
}

async function deleteDietLogItem(logId) {
  if (!confirm('이 식사 기록을 삭제하시겠습니까?')) return;
  try {
    await fitnessRequest('/api/fitness/diet/delete', {
      id: logId,
      request_key: fitnessRequestKey()
    });
    await loadFitness();
  } catch (err) {
    alert('식단 삭제 실패: ' + err.message);
  }
}

async function quickAddDietLog(name, protein_g, calories, mealType = null) {
  try {
    const type = mealType || getDefaultMealType();
    await fitnessRequest('/api/fitness/diet', {
      meal_name: name,
      meal_type: type,
      protein_g: protein_g,
      calories: calories,
      request_key: fitnessRequestKey()
    });
    await loadFitness();
  } catch (err) {
    alert('식단 기록 실패: ' + err.message);
  }
}

async function promptAddDietLog() {
  const defaultType = getDefaultMealType();
  const typePrompt = prompt(`식사 구분을 입력하세요 (아침 / 점심 / 저녁 / 간식, 현재 권장: ${getMealTypeLabel(defaultType)}):`, getMealTypeLabel(defaultType).slice(3));
  let meal_type = defaultType;
  if (typePrompt) {
    const tp = typePrompt.trim();
    if (tp.includes('아침')) meal_type = 'breakfast';
    else if (tp.includes('점심')) meal_type = 'lunch';
    else if (tp.includes('저녁')) meal_type = 'dinner';
    else if (tp.includes('간식')) meal_type = 'snack';
  }

  const name = prompt('식사 메뉴 또는 메모를 입력하세요 (예: 닭가슴살 샐러드, 계란 3개):');
  if (!name) return;

  const prot = prompt('단백질 섭취량(g)을 입력하세요 (예: 30):');
  const protein_g = prot && !isNaN(parseFloat(prot)) ? parseFloat(prot) : 0;

  const cal = prompt('추정 칼로리(kcal)가 있다면 입력하세요 (선택, 없으면 엔터):');
  const calories = cal && !isNaN(parseInt(cal)) ? parseInt(cal) : null;

  try {
    await fitnessRequest('/api/fitness/diet', {
      meal_name: name,
      meal_type: meal_type,
      protein_g: protein_g,
      calories: calories,
      request_key: fitnessRequestKey()
    });
    await loadFitness();
  } catch(err) {
    alert('식단 기록 실패: ' + err.message);
  }
}

function fitnessWeightSparkline(records) {
  const pts = (records || []).filter(r => Number.isFinite(Number(r.weight_kg))).map(r => ({ date: r.recorded_date, weight: Number(r.weight_kg) }));
  if (pts.length < 2) return '';
  const weights = pts.map(p => p.weight);
  const minW = Math.min(...weights);
  const maxW = Math.max(...weights);
  const range = (maxW - minW) || 1.0;
  const poly = pts.map((p, i) => {
    const x = (i / (pts.length - 1)) * 140 + 10;
    const y = 30 - ((p.weight - minW) / range) * 20;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');

  const dots = pts.map((p, i) => {
    const x = (i / (pts.length - 1)) * 140 + 10;
    const y = 30 - ((p.weight - minW) / range) * 20;
    return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.5" fill="#38bdf8"/>`;
  }).join('');

  return `
    <div style="margin: 8px 0 10px; padding: 6px 10px; background: rgba(56, 189, 248, 0.04); border: 1px solid rgba(56, 189, 248, 0.15); border-radius: 8px;">
      <div style="display:flex; justify-content:space-between; font-size:0.7rem; color:#94a3b8; margin-bottom:2px;">
        <span>체중 변화 트렌드 (${pts.length}회)</span>
        <span style="color:#38bdf8; font-weight:600;">최저 ${minW}kg · 최고 ${maxW}kg</span>
      </div>
      <svg viewBox="0 0 160 36" style="width: 100%; height: 36px; overflow: visible;" role="img" aria-label="체중 추이">
        <polyline points="${poly}" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
        ${dots}
      </svg>
    </div>
  `;
}

function fitnessCardioSparkline(sessions) {
  const pts = (sessions || []).slice(0, 8).reverse().map(s => ({ date: s.started_at, km: Number(s.distance_km || 0) }));
  if (pts.length < 2) return '';
  const maxKm = Math.max(...pts.map(p => p.km), 5.0);
  const bars = pts.map((p, i) => {
    const x = (i / (pts.length - 1)) * 130 + 15;
    const barH = Math.max(4, Math.round((p.km / maxKm) * 22));
    const y = 28 - barH;
    return `<rect x="${(x - 5).toFixed(1)}" y="${y}" width="10" height="${barH}" rx="2" fill="#fbbf24" opacity="0.85"/>
            <text x="${x.toFixed(1)}" y="34" font-size="6" fill="#94a3b8" text-anchor="middle">${p.km}k</text>`;
  }).join('');

  return `
    <div style="margin: 8px 0 10px; padding: 6px 10px; background: rgba(251, 191, 36, 0.04); border: 1px solid rgba(251, 191, 36, 0.15); border-radius: 8px;">
      <div style="display:flex; justify-content:space-between; font-size:0.7rem; color:#94a3b8; margin-bottom:2px;">
        <span>최근 러닝 거리 분포</span>
        <span style="color:#fbbf24; font-weight:600;">최대 ${maxKm.toFixed(1)}km</span>
      </div>
      <svg viewBox="0 0 160 38" style="width: 100%; height: 38px; overflow: visible;" role="img" aria-label="러닝 거리 분포">
        ${bars}
      </svg>
    </div>
  `;
}

function fitnessCardioCard(data) {
  const cardio = data?.cardio || { total_distance_km: 0, total_count: 0, recent_sessions: [] };
  const formatRunTime = seconds => seconds == null ? '측정 대기' : `${Math.floor(seconds / 60)}분 ${String(seconds % 60).padStart(2, '0')}초`;
  const personalRecords = (cardio.personal_records || []).map(record => `<div class="fitness-record-chip ${record.status === 'recorded' ? 'is-recorded' : ''}"><strong>${record.target_km}km</strong><span>${record.status === 'recorded' ? formatRunTime(record.duration_seconds) : '정확한 기록 대기'}</span></div>`).join('');
  const bestPace = cardio.best_average_pace_seconds ? `${Math.floor(cardio.best_average_pace_seconds / 60)}'${String(cardio.best_average_pace_seconds % 60).padStart(2, '0')}"` : '측정 대기';
  return `
    <section class="fitness-card fitness-data-card fitness-cardio-card">
      <div class="fitness-card-header">
        <h2>🏃 러닝 및 유산소</h2>
        <div class="fitness-card-actions">
          <button class="btn-action" onclick="openHealthImportModal()">⌚ 워치 연동</button>
          <button class="btn-action" onclick="promptAddCardio()">+ 기록</button>
        </div>
      </div>
      <p class="fitness-card-description">거리와 시간은 분리해 보존하고, 페이스는 실제 시간이 있을 때만 계산합니다.</p>
      <div class="fitness-stat-strip fitness-cardio-stat">
        <span>최근 30일 누적</span>
        <strong>${cardio.total_distance_km || 0} <small>km</small></strong>
      </div>
      <div class="fitness-data-caption">총 ${cardio.total_count || 0}회 운동 기록${cardio.incomplete_time_count ? ` · <span class="fitness-data-warning">시간 미기록 ${cardio.incomplete_time_count}건</span>` : ''}</div>
      <div class="fitness-pr-panel">
        <div class="fitness-pr-panel-header"><strong>개인 최고 기록</strong><span>최장 ${cardio.longest_distance_km != null ? `${cardio.longest_distance_km}km` : '측정 대기'} · 최고 평균 페이스 ${bestPace}</span></div>
        <div class="fitness-record-grid">${personalRecords}</div>
        <div class="fitness-pr-note">개인기록은 거리와 시간이 정확히 일치한 러닝만 반영합니다.</div>
      </div>
      ${fitnessCardioSparkline(cardio.recent_sessions)}
      ${(cardio.recent_sessions || []).slice(0, 3).map(s => `
        <div class="fitness-data-row">
          <span>${fitnessEscape(s.cardio_type === 'outdoor_run' ? '야외 러닝' : s.cardio_type === 'treadmill' ? '러닝머신' : '유산소')} · <strong>${s.distance_km}km</strong></span>
          <span class="${s.duration_status === 'missing' ? 'is-incomplete' : ''}">${s.duration_status === 'missing' ? `시간 미기록 · 페이스 제외 <button class="btn-action fitness-row-action" onclick="promptCompleteCardioDuration('${s.id}', ${s.distance_km})">시간 보완</button>` : `${Math.round(s.duration_seconds / 60)}분 ${s.pace_status === 'recorded' ? `(${Math.floor(s.avg_pace_seconds/60)}'${s.avg_pace_seconds%60}")` : '· 페이스 미기록'}`}</span>
        </div>
      `).join('') || '<div class="fitness-empty" style="padding:10px; font-size:0.8rem;">기록된 러닝이 없습니다. [+ 기록] 버튼으로 첫 러닝을 남겨보세요.</div>'}
    </section>
  `;
}

async function promptCompleteCardioDuration(recordId, distanceKm) {
  const minutes = prompt(`${distanceKm}km 러닝의 실제 운동 시간(분)을 입력하세요. 입력값은 기존 거리만 유지한 채 시간·페이스에만 반영됩니다:`);
  if (minutes === null) return;
  const durationSeconds = Math.round(Number(minutes) * 60);
  if (!Number.isFinite(durationSeconds) || durationSeconds < 1 || durationSeconds > 24 * 60 * 60) {
    alert('1분 이상 24시간 이하의 시간을 입력해 주세요.');
    return;
  }
  try {
    await fitnessRequest('/api/fitness/cardio/duration', { id: recordId, duration_seconds: durationSeconds, request_key: fitnessRequestKey() });
    await loadFitness();
  } catch (err) {
    alert(err.message);
  }
}

function fitnessBodyMetricsCard(data) {
  const metrics = data?.body_metrics || { latest: null, moving_avg_7d_weight: null, recent_records: [] };
  const latestWeight = metrics.latest?.weight_kg;
  const samples = Number(metrics.total_recorded_days || 0);

  // Goal & D-day estimation
  const goals = data?.life_rpg?.goals || [];
  const weightGoal = goals.find(g => g.category === 'health' && (g.title?.includes('체중') || g.unit === 'kg'));
  let dDayHtml = '';
  if (weightGoal && latestWeight) {
    const curW = Number(metrics.moving_avg_7d_weight || latestWeight);
    const tgtW = Number(weightGoal.target_val || 72.0);
    const diff = curW - tgtW;
    const isLoss = diff > 0;
    const diffAbs = Math.abs(diff).toFixed(1);

    // Calculate daily pace from recent records (up to last 14 days)
    const recs = (metrics.recent_records || []).filter(r => r.weight_kg != null);
    let estimatedDays = null;
    if (recs.length >= 2) {
      const first = recs[0], last = recs[recs.length - 1];
      const dDays = (new Date(last.recorded_date) - new Date(first.recorded_date)) / 864e5;
      const dWeight = Number(last.weight_kg) - Number(first.weight_kg);
      if (dDays >= 2 && Math.abs(dWeight) > 0.05) {
        const dailyRate = dWeight / dDays;
        if ((isLoss && dailyRate < 0) || (!isLoss && dailyRate > 0)) {
          estimatedDays = Math.round(Math.abs(diff / dailyRate));
        }
      }
    }

    const dDayText = estimatedDays ? (estimatedDays <= 0 ? 'D-Day 달성!' : `예상 D-${estimatedDays}일`) : (weightGoal.target_date ? `목표 ${weightGoal.target_date}` : '추세 산정 중');
    const badgeColor = diffAbs <= 0.2 ? '#10b981' : '#38bdf8';

    dDayHtml = `
      <div style="margin: 8px 0 10px; padding: 8px 12px; background: rgba(56, 189, 248, 0.06); border: 1px solid rgba(56, 189, 248, 0.2); border-radius: 8px; display: flex; justify-content: space-between; align-items: center;">
        <div>
          <span style="font-size: 0.72rem; color: #94a3b8; display: flex; align-items: center; gap: 4px;">
            🎯 목표 체중 ${tgtW}kg
            <button type="button" style="background:none; border:none; color:#38bdf8; font-size:0.7rem; cursor:pointer; padding:0 2px; text-decoration:underline;" onclick="openGoalDetail(${weightGoal.id})">수정</button>
          </span>
          <span style="font-size: 0.8rem; color: #f8fafc; font-weight: 600;">잔여 ${diffAbs}kg ${isLoss ? '감량' : '증량'}</span>
        </div>
        <div style="text-align: right;">
          <span style="display: inline-block; background: ${badgeColor}22; border: 1px solid ${badgeColor}55; color: ${badgeColor}; font-size: 0.75rem; font-weight: 800; padding: 2px 8px; border-radius: 6px;">
            ${dDayText}
          </span>
          <small style="display: block; font-size: 0.68rem; color: #94a3b8; margin-top: 2px;">${estimatedDays ? '최근 실측 추세 기반' : (diffAbs <= 0.2 ? '목표 달성 완료' : '측정 데이터 축적 중')}</small>
        </div>
      </div>
    `;
  } else if (!weightGoal) {
    dDayHtml = `
      <div style="margin: 8px 0 10px; padding: 6px 10px; background: rgba(255, 255, 255, 0.02); border: 1px dashed rgba(255, 255, 255, 0.1); border-radius: 8px; display: flex; justify-content: space-between; align-items: center; font-size: 0.75rem;">
        <span style="color: #94a3b8;">🎯 설정된 체중 목표가 없습니다.</span>
        <button type="button" class="btn-action" style="padding: 2px 7px; font-size: 0.7rem; color: #38bdf8; border-color: rgba(56, 189, 248, 0.3);" onclick="openAddGoalModal('health')">+ 목표 설정</button>
      </div>
    `;
  }

  let maDiffHtml = '';
  if (metrics.moving_avg_7d_weight && latestWeight) {
    const ma = Number(metrics.moving_avg_7d_weight);
    const lw = Number(latestWeight);
    const diff = lw - ma;
    const sign = diff > 0 ? '+' : '';
    const color = Math.abs(diff) <= 0.2 ? '#94a3b8' : (diff < 0 ? '#34d399' : '#fbbf24');
    maDiffHtml = `<span style="font-size:0.75rem; font-weight:600; color:${color}; margin-left:6px; background:rgba(255,255,255,0.05); padding:2px 6px; border-radius:6px;">이평 대비 ${sign}${diff.toFixed(1)}kg</span>`;
  }

  let bodyFatChipHtml = '';
  if (metrics.latest?.body_fat_percent && latestWeight) {
    const fatPct = Number(metrics.latest.body_fat_percent);
    const fatMass = (Number(latestWeight) * (fatPct / 100)).toFixed(1);
    const leanMass = (Number(latestWeight) - Number(fatMass)).toFixed(1);
    bodyFatChipHtml = `<div style="margin: 4px 0 8px; display: flex; gap: 6px; flex-wrap: wrap;">
      <span style="font-size: 0.72rem; padding: 2px 8px; border-radius: 12px; background: rgba(56, 189, 248, 0.1); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.2);">체지방률 ${fatPct}%</span>
      <span style="font-size: 0.72rem; padding: 2px 8px; border-radius: 12px; background: rgba(52, 211, 153, 0.1); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.2);">제지방량 ${leanMass}kg</span>
      <span style="font-size: 0.72rem; padding: 2px 8px; border-radius: 12px; background: rgba(251, 191, 36, 0.1); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.2);">체지방량 ${fatMass}kg</span>
    </div>`;
  }

  const todayStr = new Date().toISOString().slice(0, 10);
  const isRecordedToday = metrics.latest?.recorded_date === todayStr;
  const todayBadgeHtml = isRecordedToday
    ? `<span style="font-size:0.72rem; font-weight:700; color:#34d399; background:rgba(52,211,153,0.12); border:1px solid rgba(52,211,153,0.25); padding:2px 7px; border-radius:12px; display:inline-flex; align-items:center; gap:3px; cursor:pointer;" onclick="promptAddBodyMetrics()" title="클릭하여 오늘 기록 수정">오늘 기록 완료 ✅</span>`
    : `<span style="font-size:0.72rem; color:#94a3b8; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); padding:2px 7px; border-radius:12px; cursor:pointer;" onclick="promptAddBodyMetrics()" title="클릭하여 체중 기록">오늘 측정 대기 ⏳</span>`;

  return `
    <section class="fitness-card fitness-data-card fitness-body-card">
      <div class="fitness-card-header">
        <div style="display:flex; align-items:center; gap:8px;">
          <h2 style="margin:0;">⚖️ 체중 및 신체 변화</h2>
          ${todayBadgeHtml}
        </div>
        <div class="fitness-card-actions">
          <button class="btn-action" onclick="openHealthImportModal()">⌚ 워치 연동</button>
          <button class="btn-action" onclick="promptAddBodyMetrics()">+ 체중</button>
        </div>
      </div>
      <p class="fitness-card-description">${samples >= 2 ? '수분 변화에 덜 흔들리는 이동평균 분석' : '측정 기록이 쌓이면 이동평균으로 변화 추이를 보여줍니다.'}</p>
      ${dDayHtml}
      <div class="fitness-stat-strip fitness-body-stat">
        <span>${samples >= 2 ? '이동평균' : '최근 실측'}</span>
        <strong>${metrics.moving_avg_7d_weight ? `${metrics.moving_avg_7d_weight} kg` : (latestWeight ? `${latestWeight} kg` : '기록 대기')}${maDiffHtml}</strong>
      </div>
      ${bodyFatChipHtml}
      <div class="fitness-data-caption">최근 측정 ${latestWeight ? `${latestWeight}kg (${metrics.latest?.recorded_date})` : '없음'} · ${samples < 2 ? `${samples}회 측정 · 7일 평균 산정 전` : `총 ${samples}일 기록`}</div>
      ${fitnessWeightSparkline(metrics.recent_records)}
      ${(metrics.recent_records || []).slice(-3).reverse().map(r => `
        <div class="fitness-data-row">
          <span>${r.recorded_date}</span>
          <span class="fitness-body-value">${r.weight_kg}kg ${r.body_fat_percent ? `<span>(${r.body_fat_percent}%)</span>` : ''}</span>
        </div>
      `).join('') || '<div class="fitness-empty" style="padding:10px; font-size:0.8rem;">기록된 체중이 없습니다. [+ 체중] 버튼으로 첫 측정을 남겨보세요.</div>'}
    </section>
  `;
}

function fitnessCardioAndMetrics(data) {
  return `
    <div class="fitness-grid" style="margin-top: 12px;">
      ${fitnessCardioCard(data)}
      ${fitnessBodyMetricsCard(data)}
    </div>
  `;
}

function fitnessCalculatePaceString(distanceKm, minutes) {
  const dist = parseFloat(distanceKm);
  const min = parseFloat(minutes);
  if (!dist || dist <= 0 || !min || min <= 0) return null;
  const totalSeconds = min * 60;
  const paceSeconds = Math.round(totalSeconds / dist);
  const paceMin = Math.floor(paceSeconds / 60);
  const paceSec = paceSeconds % 60;
  return `${paceMin}'${String(paceSec).padStart(2, '0')}"/km`;
}

async function promptAddCardio() {
  const latestCardio = fitnessData?.cardio?.recent_sessions?.[0];
  const distDefault = latestCardio?.distance_km != null ? String(latestCardio.distance_km) : '5.0';
  const minDefault = latestCardio?.duration_seconds != null ? String(Math.round(latestCardio.duration_seconds / 60)) : '30';

  const dist = prompt(`러닝 거리를 입력하세요 (km, 최근: ${distDefault}):`, distDefault);
  if (!dist) return;
  const distance_km = parseFloat(dist);
  if (isNaN(distance_km) || distance_km <= 0) { alert('올바른 거리를 입력하세요.'); return; }

  const min = prompt(`운동 시간(분)을 입력하세요 (최근: ${minDefault}):`, minDefault);
  if (!min) return;
  const minutes = parseFloat(min);
  if (isNaN(minutes) || minutes <= 0) { alert('올바른 시간을 입력하세요.'); return; }

  const duration_seconds = Math.round(minutes * 60);
  const avg_pace_seconds = Math.round(duration_seconds / distance_km);
  const paceDisplay = fitnessCalculatePaceString(distance_km, minutes);

  try {
    await fitnessRequest('/api/fitness/cardio', {
      cardio_type: 'outdoor_run',
      distance_km: distance_km,
      duration_seconds: duration_seconds,
      avg_pace_seconds: avg_pace_seconds,
      request_key: fitnessRequestKey()
    });
    await loadFitness();
    if (paceDisplay) {
      alert(`🏃 러닝 ${distance_km}km (${minutes}분) 기록 완료!\n평균 페이스: ${paceDisplay}`);
    }
  } catch (err) {
    alert('러닝 기록 실패: ' + err.message);
  }
}


function openHealthImportModal() {
  document.getElementById('health-import-modal')?.remove();
  const html = `
    <div id="health-import-modal" class="modal" style="display:flex; align-items:center; justify-content:center; position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.75); z-index:9999; backdrop-filter:blur(4px);">
      <section class="fitness-card" style="width:90%; max-width:440px; background:#0f172a; border:1px solid rgba(255,255,255,0.15); border-radius:12px; padding:20px; box-shadow:0 20px 25px -5px rgba(0,0,0,0.5);">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
          <h2 style="margin:0; font-size:1.1rem; color:#f8fafc;">⌚ 삼성 헬스 데이터 가져오기</h2>
          <button type="button" onclick="closeHealthImportModal()" style="background:none; border:none; color:#94a3b8; font-size:1.4rem; cursor:pointer;">×</button>
        </div>
        <p style="font-size:0.82rem; color:#94a3b8; margin-bottom:14px; line-height:1.4;">
          삼성 헬스 또는 워치에서 내보낸 JSON 기록을 붙여넣으세요. 저장 전에 필수값을 검사합니다.
        </p>
        <div style="display:flex; flex-direction:column; gap:10px;">
          <label style="display:flex; flex-direction:column; gap:4px; font-size:0.82rem; color:#cbd5e1;">
            가져올 데이터 종류
            <select id="health-import-type" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:8px 10px; color:#fff;">
              <option value="body">⚖️ 체중 및 신체 계측 (Weight / Body Fat)</option>
              <option value="cardio">🏃 러닝 및 유산소 (Exercise / Running)</option>
            </select>
          </label>
          <label style="display:flex; flex-direction:column; gap:4px; font-size:0.82rem; color:#cbd5e1;">
            JSON 데이터 내용
            <textarea id="health-import-content" rows="6" placeholder='[{"date":"2026-11-15", "weight":76.4, "fat":18.2}] 또는 수치 텍스트' style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:8px 10px; color:#fff; font-family:monospace; font-size:0.75rem;"></textarea>
          </label>
        </div>
        <div id="health-import-validation" style="margin-top:12px;"></div>
        <div class="fitness-actions" style="margin-top:16px;">
          <button class="btn-primary" onclick="submitHealthImportModal()">검증하기</button>
          <button class="btn-action" onclick="closeHealthImportModal()">취소</button>
        </div>
      </section>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);
}

function closeHealthImportModal() {
  healthImportPreview = null;
  document.getElementById('health-import-modal')?.remove();
}

function healthImportNumber(value) {
  if (value === null || value === undefined || String(value).trim() === '') return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function validateHealthImportPayload(importType, content) {
  let parsed;
  try { parsed = JSON.parse(content); } catch (_) { return { errors: ['올바른 JSON 형식이 아닙니다.'], items: [] }; }
  const sourceItems = Array.isArray(parsed) ? parsed : (parsed && typeof parsed === 'object' ? [parsed] : []);
  if (!sourceItems.length) return { errors: ['가져올 JSON 객체 또는 배열이 필요합니다.'], items: [] };
  const errors = [];
  const items = [];
  sourceItems.forEach((item, index) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) { errors.push(`${index + 1}번째 항목이 객체가 아닙니다.`); return; }
    if (importType === 'body') {
      const recordedDate = String(item.date || item.recorded_date || '').trim();
      const weight = healthImportNumber(item.weight ?? item.weight_kg);
      const fat = healthImportNumber(item.fat ?? item.body_fat_percent);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(recordedDate)) errors.push(`${index + 1}번째 신체 기록에 날짜(YYYY-MM-DD)가 없습니다.`);
      if (weight === null || weight <= 0 || weight > 300) errors.push(`${index + 1}번째 신체 기록의 체중이 올바르지 않습니다.`);
      if (fat !== null && (fat < 0 || fat > 100)) errors.push(`${index + 1}번째 신체 기록의 체지방률이 올바르지 않습니다.`);
      if (/^\d{4}-\d{2}-\d{2}$/.test(recordedDate) && weight !== null && weight > 0 && weight <= 300 && (fat === null || (fat >= 0 && fat <= 100))) items.push({ recorded_date: recordedDate, weight_kg: weight, body_fat_percent: fat, source: 'samsung_health' });
    } else {
      const startedAt = String(item.started_at || item.date || item.recorded_date || '').trim();
      const distance = healthImportNumber(item.distance ?? item.distance_km);
      const duration = healthImportNumber(item.duration ?? item.duration_seconds);
      const pace = healthImportNumber(item.pace ?? item.avg_pace_seconds);
      if (!/^\d{4}-\d{2}-\d{2}/.test(startedAt)) errors.push(`${index + 1}번째 러닝 기록에 시작 날짜·시간이 없습니다.`);
      if (distance === null || distance <= 0 || distance > 1000) errors.push(`${index + 1}번째 러닝 기록의 거리가 올바르지 않습니다.`);
      if (duration === null || duration <= 0 || duration > 24 * 60 * 60) errors.push(`${index + 1}번째 러닝 기록에 실제 운동 시간이 없습니다.`);
      if (pace !== null && pace <= 0) errors.push(`${index + 1}번째 러닝 기록의 페이스가 올바르지 않습니다.`);
      if (/^\d{4}-\d{2}-\d{2}/.test(startedAt) && distance !== null && distance > 0 && distance <= 1000 && duration !== null && duration > 0 && duration <= 24 * 60 * 60 && (pace === null || pace > 0)) items.push({ cardio_type: item.type || item.cardio_type || 'outdoor_run', distance_km: distance, duration_seconds: Math.round(duration), avg_pace_seconds: pace ? Math.round(pace) : undefined, started_at: startedAt, source: 'samsung_health' });
    }
  });
  return { errors, items, total: sourceItems.length };
}

function renderHealthImportValidation(result) {
  const panel = document.getElementById('health-import-validation');
  if (!panel) return;
  if (result.errors.length) {
    panel.innerHTML = `<div style="padding:10px; border:1px solid rgba(248,113,113,.35); border-radius:8px; background:rgba(248,113,113,.07); color:#fecaca; font-size:.78rem;"><strong>저장하지 않았습니다.</strong><div style="margin-top:5px;">${result.errors.slice(0, 5).map(fitnessEscape).join('<br>')}${result.errors.length > 5 ? `<br>외 ${result.errors.length - 5}건` : ''}</div></div>`;
    return;
  }
  panel.innerHTML = `<div style="padding:10px; border:1px solid rgba(52,211,153,.32); border-radius:8px; background:rgba(52,211,153,.07); color:#d1fae5; font-size:.78rem;"><strong>${result.items.length}건이 저장 준비되었습니다.</strong><div style="margin:5px 0 9px; color:#a7f3d0;">날짜·필수 수치가 확인된 기록만 저장합니다.</div><button class="btn-action" style="padding:5px 10px; border-color:#34d399; color:#6ee7b7;" onclick="confirmHealthImportModal()">${result.items.length}건 저장하기</button></div>`;
}

function submitHealthImportModal() {
  const importType = document.getElementById('health-import-type')?.value;
  const content = document.getElementById('health-import-content')?.value.trim();
  if (!content) {
    alert('가져올 데이터 내용을 입력하거나 붙여넣어 주세요.');
    return;
  }

  const result = validateHealthImportPayload(importType, content);
  healthImportPreview = result.errors.length ? null : { importType, items: result.items };
  renderHealthImportValidation(result);
}

async function confirmHealthImportModal() {
  if (!healthImportPreview?.items?.length) return;
  const { importType, items } = healthImportPreview;
  try {
    for (const item of items) {
      await fitnessRequest(importType === 'body' ? '/api/fitness/metrics/body' : '/api/fitness/cardio', { ...item, request_key: fitnessRequestKey() });
    }
    alert(`검증된 데이터 ${items.length}건을 저장했습니다.`);
    closeHealthImportModal();
    await loadFitness();
  } catch(err) {
    alert('데이터 가져오기 실패: ' + err.message);
  }
}

async function promptAddBodyMetrics() {
  const latestWeight = fitnessData?.body_metrics?.latest?.weight_kg;
  const latestFat = fitnessData?.body_metrics?.latest?.body_fat_percent;

  const wtDefault = latestWeight != null ? String(latestWeight) : '76.4';
  const wt = prompt(`오늘의 체중을 입력하세요 (kg, 최근: ${wtDefault}):`, wtDefault);
  if (!wt) return;
  const weight_kg = parseFloat(wt);
  if (isNaN(weight_kg) || weight_kg <= 0 || weight_kg > 300) { alert('올바른 체중을 입력하세요.'); return; }

  const fatDefault = latestFat != null ? String(latestFat) : '';
  const fat = prompt(`체지방률(%)이 있다면 입력하세요 (선택, 최근: ${fatDefault || '없음'}):`, fatDefault);
  const body_fat_percent = fat && !isNaN(parseFloat(fat)) ? parseFloat(fat) : null;

  try {
    await fitnessRequest('/api/fitness/metrics/body', {
      weight_kg: weight_kg,
      body_fat_percent: body_fat_percent,
      request_key: fitnessRequestKey()
    });
    await loadFitness();
    const fatSummary = body_fat_percent != null
      ? `\n체지방률: ${body_fat_percent}% (체지방 ${(weight_kg * (body_fat_percent / 100)).toFixed(1)}kg · 제지방 ${(weight_kg * (1 - body_fat_percent / 100)).toFixed(1)}kg)`
      : '';
    alert(`⚖️ 체중 ${weight_kg}kg 기록 완료!${fatSummary}`);
  } catch (err) {
    alert('체중 기록 실패: ' + err.message);
  }
}

function closeWeeklyCompoundReportModal() {
  document.getElementById('fitness-weekly-compound-modal')?.remove();
}

function runWeeklyNextAction(action) {
  closeWeeklyCompoundReportModal();
  switchFitnessView('health');
  const categoryByAction = { recovery: 'workout', nutrition: 'diet', routine: 'fasting', exercise: 'workout' };
  setFitnessHealthCategory(categoryByAction[action] || 'all');
  window.setTimeout(() => {
    if (action === 'nutrition') {
      promptAddDietLog();
      return;
    }
    if (action === 'recovery') {
      const sleepInput = document.getElementById('fitness-sleep-hours');
      if (sleepInput) {
        sleepInput.focus();
      } else {
        alert('회복 기록은 운동을 시작한 뒤 수면·피로 입력란에서 남길 수 있습니다.');
      }
    }
  }, 0);
}

function openWeeklyCompoundReportModal() {
  const compound = fitnessData?.weekly_compound || {};
  const score = compound.compound_score;
  const grade = compound.compound_grade ?? '미평가';
  const gradeColor = grade === 'S' ? '#eab308' : (grade === 'A' ? '#10b981' : (grade === 'B' ? '#38bdf8' : '#94a3b8'));
  const scoreText = score !== null && score !== undefined && Number.isFinite(Number(score)) ? `${score}` : '미평가';
  const components = compound.assessment_components || [];
  const componentCards = components.map(item => {
    const assessed = item.status === 'evaluated';
    return `<div style="background:${assessed?'rgba(56,189,248,0.05)':'rgba(148,163,184,0.04)'}; border:1px solid ${assessed?'rgba(56,189,248,.18)':'rgba(148,163,184,.12)'}; border-radius:8px; padding:10px;"><div style="font-size:.78rem; color:#cbd5e1; display:flex; justify-content:space-between;"><strong>${fitnessEscape(item.label)}</strong><span style="color:${assessed?'#67e8f9':'#94a3b8'};">${assessed?`${item.points}/${item.max_points}점`:'미평가'}</span></div><div style="font-size:.72rem; color:#94a3b8; margin-top:5px;">${fitnessEscape(item.evidence || '')}</div></div>`;
  }).join('');
  const nextAction = compound.next_action || null;
  const nextActionCard = nextAction ? `<div style="background:rgba(16,185,129,.08); border:1px solid rgba(16,185,129,.28); border-radius:10px; padding:12px; margin:0 0 16px;"><div style="font-size:.74rem; color:#6ee7b7; font-weight:800;">오늘의 한 가지 행동</div><strong style="display:block; margin:4px 0; color:#f8fafc;">${fitnessEscape(nextAction.title)}</strong><p style="font-size:.78rem; color:#cbd5e1; margin:0 0 10px;">${fitnessEscape(nextAction.description)}</p><button class="btn-action" style="padding:5px 10px; border-color:#34d399; color:#6ee7b7;" onclick="runWeeklyNextAction('${fitnessEscape(nextAction.key)}')">${fitnessEscape(nextAction.button_label)}</button></div>` : '';

  const modalHtml = `
    <div id="fitness-weekly-compound-modal" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeWeeklyCompoundReportModal()">
      <section class="fitness-program-sheet" style="max-width:540px;" role="dialog" aria-modal="true" aria-labelledby="compound-report-title">
        <div class="fitness-sheet-heading">
          <div>
            <span class="fitness-badge" style="background:${gradeColor}; color:#0f172a; font-weight:800;">GRADE ${grade}</span>
            <h2 id="compound-report-title" style="margin-top:4px;">📊 주간 라이프 복리 종합 리포트</h2>
          </div>
          <button class="btn-action" aria-label="닫기" onclick="closeWeeklyCompoundReportModal()">닫기</button>
        </div>
        <p style="font-size:0.83rem; color:#94a3b8; margin: 4px 0 16px;">
          최근 7일간의 근력·유산소·단식·영양·체중 데이터를 결합한 복리 성장 성적표입니다.
        </p>

        <div style="background:linear-gradient(135deg, rgba(30,41,59,0.8) 0%, rgba(15,23,42,0.9) 100%); border:1px solid rgba(255,255,255,0.1); border-radius:10px; padding:16px; margin-bottom:16px; text-align:center;">
          <div style="font-size:0.82rem; color:#94a3b8;">복리 건강 종합 점수</div>
          <div style="font-size:2.4rem; font-weight:800; color:${gradeColor}; margin:4px 0;">${scoreText}<span style="font-size:1.1rem; color:#94a3b8; font-weight:400;">${scoreText==='미평가'?'':' / 100점'}</span></div>
          <div style="font-size:0.75rem; color:#cbd5e1;">평가 범위 ${compound.assessment_coverage_points ?? 0}/100점 · ${fitnessEscape(compound.assessment_note || '기록 기준으로 계산합니다.')}</div>
        </div>

        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-bottom:12px;">${componentCards || '<div class="fitness-empty">아직 평가할 기록이 없습니다.</div>'}</div>

        ${nextActionCard}

        <div style="font-size:.75rem; color:#94a3b8; margin:4px 0 8px;">원본 기록 요약</div><div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:16px;">
          <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:12px;">
            <div style="font-size:0.75rem; color:#94a3b8;">🏋️ 근력 세션</div>
            <div style="font-size:1.15rem; font-weight:700; color:#38bdf8; margin:4px 0;">${compound.strength_sessions ?? 0}회 완주</div>
            <div style="font-size:0.72rem; color:#64748b;">주간 총 볼륨 ${(compound.strength_volume_kg ?? 0).toLocaleString()}kg</div>
          </div>
          <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:12px;">
            <div style="font-size:0.75rem; color:#94a3b8;">🏃 러닝·유산소</div>
            <div style="font-size:1.15rem; font-weight:700; color:#fbbf24; margin:4px 0;">${compound.cardio_km ?? 0}km</div>
            <div style="font-size:0.72rem; color:#64748b;">${compound.cardio_count ?? 0}회 완주 (${compound.cardio_duration_minutes ?? 0}분)</div>
          </div>
          <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:12px;">
            <div style="font-size:0.75rem; color:#94a3b8;">⏳ 단식 달성일</div>
            <div style="font-size:1.15rem; font-weight:700; color:#34d399; margin:4px 0;">${compound.fasting_success_days ?? 0}일</div>
            <div style="font-size:0.72rem; color:#64748b;">10시간 이상 공복 성공</div>
          </div>
          <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:12px;">
            <div style="font-size:0.75rem; color:#94a3b8;">🥩 평균 단백질</div>
            <div style="font-size:1.15rem; font-weight:700; color:#f43f5e; margin:4px 0;">${compound.avg_protein_g ?? 0}g</div>
            <div style="font-size:0.72rem; color:#64748b;">기록 ${compound.diet_recorded_days ?? 0}일 (목표 140g)</div>
          </div>
        </div>

        <div style="background:rgba(255,255,255,0.03); border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:12px; margin-bottom:16px;">
          <div style="font-size:0.78rem; color:#94a3b8; margin-bottom:4px;">⚖️ 7일 체중 증감 추이</div>
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span style="font-size:0.85rem; color:#f8fafc;">
              시작 ${compound.start_weight ? `${compound.start_weight}kg` : '-'} → 최근 ${compound.end_weight ? `${compound.end_weight}kg` : '-'}
            </span>
            <span style="font-size:0.95rem; font-weight:700; color:${compound.weight_diff === null ? '#94a3b8' : (compound.weight_diff > 0 ? '#f43f5e' : (compound.weight_diff < 0 ? '#38bdf8' : '#34d399'))}">
              ${compound.weight_diff === null ? '변화 없음' : (compound.weight_diff > 0 ? `+${compound.weight_diff}kg` : `${compound.weight_diff}kg`)}
            </span>
          </div>
        </div>

        <div class="fitness-actions" style="margin-top:16px;">
          <button class="btn-primary" onclick="closeWeeklyCompoundReportModal()">확인</button>
        </div>
      </section>
    </div>
  `;

  document.getElementById('fitness-weekly-compound-modal')?.remove();
  document.body.insertAdjacentHTML('beforeend', modalHtml);
}

function fitnessFastingPhaseInfo(elapsedMinutes, planHours) {
  const elapsedH = (elapsedMinutes || 0) / 60;
  if (elapsedH < 4) {
    return { name: '혈당 소화기', desc: '혈당 안정화 및 인슐린 분비 감소 중', color: '#38bdf8', icon: '🍃' };
  } else if (elapsedH < 8) {
    return { name: '글리코겐 소모기', desc: '간에 저장된 글리코겐을 에너지로 전환 중', color: '#818cf8', icon: '⚡' };
  } else if (elapsedH < 12) {
    return { name: '지방 연소 시작기', desc: '체지방 분해 속도 증가 및 케톤 생성 준비', color: '#fbbf24', icon: '🔥' };
  } else if (elapsedH < 16) {
    return { name: '케토시스 & 자가포식기', desc: '본격적 지방 연소 및 세포 자가포식(오토파지) 활성화', color: '#34d399', icon: '✨' };
  } else {
    return { name: '최대 오토파지 도달기', desc: '세포 정화 및 면역 재생 극대화 구간', color: '#f472b6', icon: '🧬' };
  }
}

function fitnessFastingTimeline(history, active) {
  const list = (history || []).slice(0, 7).reverse();
  if (!list.length && !active) return '';

  const chips = list.map(item => {
    const started = new Date(item.started_at);
    const dateLabel = `${started.getMonth() + 1}/${started.getDate()}`;
    let durationH = 0;
    let isSuccess = false;
    if (item.ended_at) {
      durationH = (new Date(item.ended_at) - started) / (1000 * 3600);
      isSuccess = durationH >= (item.plan_hours || 12);
    } else {
      durationH = (new Date() - started) / (1000 * 3600);
      isSuccess = durationH >= (item.plan_hours || 12);
    }
    const color = isSuccess ? '#34d399' : '#f59e0b';
    const statusText = item.ended_at ? `${durationH.toFixed(1)}h 완주` : `${durationH.toFixed(1)}h 진행`;

    return `
      <div style="flex: 1; min-width: 48px; background: rgba(255,255,255,0.03); border: 1px solid ${color}33; border-radius: 6px; padding: 4px; text-align: center;">
        <div style="font-size: 0.65rem; color: #94a3b8;">${dateLabel}</div>
        <div style="font-size: 0.72rem; font-weight: 700; color: ${color}; margin-top: 1px;">${statusText}</div>
        <div style="height: 3px; background: ${color}; border-radius: 1.5px; margin-top: 3px; opacity: 0.8;"></div>
      </div>
    `;
  }).join('');

  return `
    <div style="margin: 10px 0 6px;">
      <div style="display:flex; justify-content:space-between; font-size:0.7rem; color:#94a3b8; margin-bottom:4px;">
        <span>최근 단식 달성 타임라인</span>
        <span style="color:#34d399; font-weight:600;">초록: 목표 달성</span>
      </div>
      <div style="display: flex; gap: 4px; overflow-x: auto; padding-bottom: 2px;">
        ${chips}
      </div>
    </div>
  `;
}

function renderFitness(data) {
  fitnessData = data;
  const root = document.getElementById('fitness-root'); if (!root) return;
  const active = data.active_session;
  const fast = data.fasting || {}; const fastActive = fast.active;
  root.innerHTML = `
    ${fitnessSubnav()}
    ${fitnessView === 'home' ? `<div class="fitness-life-home">${fitnessLifeRpgPanel(data.life_rpg)}</div>` : ''}
    ${fitnessView === 'goals' ? fitnessGoalsPanel(data.life_rpg) : ''}
    ${fitnessView === 'analysis' ? `${fitnessGrowthComparison(data)}${fitnessLongitudinalGrowth(data)}<section class="fitness-card"><h2>종목별 중량 추이</h2>${fitnessGrowth(data.growth)}</section>${fitnessCardioAndMetrics(data)}${fitnessHonorsPanel(data.life_rpg)}` : ''}
    ${fitnessView === 'health' ? fitnessTodaySummary(data) : ''}
    ${fitnessView === 'health' ? `
    <div class="fitness-health-content" style="display: flex; flex-direction: column; gap: 12px;">
      ${(fitnessHealthCategory === 'all' || fitnessHealthCategory === 'workout') ? `
        <div class="fitness-grid">
          <section class="fitness-card"><h2>오늘의 운동</h2>${data.program ? `<p><span class="fitness-badge">${fitnessEscape(data.program.name)}</span></p><p style="margin-top:8px">${active ? `${fitnessEscape(active.routine_name)} 진행 중` : '다음 운동을 시작할 준비가 됐습니다.'}</p><div class="fitness-actions">${active ? `<button class="btn-primary" onclick="completeFitnessSession('${active.id}')">운동 완료</button><button class="btn-action" onclick="abandonFitnessSession('${active.id}')">오늘 중단</button>` : '<button class="btn-primary" onclick="startFitnessSession()">오늘 운동 시작</button>'}</div>` : '<p>아래에서 프로그램을 선택해 시작하세요.</p>'}</section>
          ${active ? `
            <section class="fitness-card"><h2>오늘의 상태</h2><p>수면과 피로는 참고 기록이며, 통증이 있으면 무게 증량을 멈춥니다.</p><div class="fitness-recovery"><label>수면 시간<input id="fitness-sleep-hours" type="number" min="0" max="24" step="0.5" value="${active.recovery?.sleep_hours ?? ''}" placeholder="예: 7.5"></label><label>피로도<select id="fitness-fatigue"><option value="">선택</option>${[1,2,3,4,5].map(n=>`<option value="${n}" ${Number(active.recovery?.fatigue)===n?'selected':''}>${n} ${['매우 낮음','낮음','보통','높음','매우 높음'][n-1]}</option>`).join('')}</select></label><button class="btn-action" onclick="saveFitnessRecovery('${active.id}')">상태 저장</button></div></section>
          ` : `
            <section class="fitness-card" style="padding:12px 14px; text-align:center; background:rgba(255,255,255,0.02); border:1px dashed rgba(255,255,255,0.1); display:flex; align-items:center; justify-content:center;">
              <p style="font-size:0.83rem; color:#94a3b8; margin:0;">운동을 시작하면 세트별 중량과 반복 기록창이 열립니다.</p>
            </section>
          `}
        </div>
        ${active ? `<section class="fitness-card"><h2>${fitnessEscape(active.routine_name)}</h2>${fitnessTimerPanel()}${fitnessFocusedSets(active)}</section>` : ''}
        ${fitnessDetails('루틴 프로그램 선택', data.program ? `현재: ${data.program.name}` : '프로그램 고르기', `
          <section class="fitness-card" style="margin-top:8px;">
            <p style="font-size:0.8rem; color:#94a3b8; margin-bottom:8px;">한 번에 하나만 활성화됩니다. 이전 운동 기록은 안전하게 보존됩니다.</p>
            <div class="fitness-programs">${fitnessProgramButton('five_by_five','5×5 근력','A/B · 자동 증량')}${fitnessProgramButton('powerlifting','파워리프팅','3대 운동 중심')}${fitnessProgramButton('hypertrophy','근비대','세트·반복·부위')}${fitnessProgramButton('custom','나만의 루틴','직접 구성')}</div>
            ${active ? '' : `<div style="margin-top:12px;">${fitnessUpcoming(data.upcoming)}</div>`}
          </section>
        `)}
        ${fitnessDetails('최근 운동 이력', `최근 5회 완료 기록`, `
          <section class="fitness-card" style="margin-top:8px;">
            <div class="fitness-history">${(data.recent_sessions || []).slice(0,5).map(s => `<div class="fitness-history-row"><span>${fitnessEscape(s.routine_name)}</span><span>${s.status === 'completed' ? `완료 · ${s.summary?.completed_sets||0}세트 · ${s.summary?.total_volume||0}kg · ${s.summary?.duration_needs_review ? '운동시간 확인 필요' : (s.summary?.duration_minutes ?? '-')+'분'}` : s.status === 'abandoned' ? '중단' : '진행 중'}<br>${fitnessDate(s.completed_at || s.started_at)}</span></div>`).join('') || '<span class="fitness-empty">아직 운동 기록이 없습니다.</span>'}</div>
          </section>
        `)}
      ` : ''}

      ${(fitnessHealthCategory === 'all' || fitnessHealthCategory === 'fasting') ? `
        <div class="fitness-grid">
          <section class="fitness-card" style="grid-column: 1 / -1;">
            <h2>⏳ 간헐적 단식</h2>
            ${fastActive ? (() => {
              const phase = fitnessFastingPhaseInfo(fastActive.elapsed_minutes, fastActive.plan_hours);
              return `<div style="margin-bottom:10px;padding:8px 12px;border-radius:8px;background:rgba(255,255,255,0.03);border-left:3px solid ${phase.color}">
                <div style="display:flex;align-items:center;gap:6px;font-size:.82rem;font-weight:700;color:${phase.color}">
                  <span>${phase.icon}</span> <span>${phase.name}</span>
                </div>
                <div style="font-size:.75rem;color:#94a3b8;margin-top:2px">${phase.desc}</div>
              </div>`;
            })() : ''}
            ${fastActive ? `<p><span class="fitness-badge">진행 중</span> ${fastActive.plan_hours}시간 목표 · 경과 ${fitnessMinutes(fastActive.elapsed_minutes)}</p><p style="margin-top:8px">종료 예정 ${fitnessDate(fastActive.expected_end_at)} · 남은 ${fitnessMinutes(fastActive.remaining_minutes)}</p><p>식사 가능 시간은 종료 뒤 ${fastActive.eating_window_hours}시간입니다. 교대근무도 실제 시작 시각 기준으로 계산합니다.</p><div class="fitness-actions"><button class="btn-action" onclick="stopFitnessFast()">단식 종료</button></div>` : `<p>${fast.plan_hours || 14}:${24-(fast.plan_hours || 14)} 기준 · 식사 시간은 교대근무에 맞춰 자유롭게 시작할 수 있습니다.</p><div class="fitness-actions"><button class="btn-primary" onclick="startFitnessFast(${fast.plan_hours || 14})">${fast.plan_hours || 14}시간 단식 시작</button><button class="btn-action" onclick="chooseFitnessFast()">시간 변경</button></div>`}
            ${fitnessFastingTimeline(fast.history, fastActive)}
            <details style="margin: 10px 0 6px; padding: 8px 10px; background: rgba(255,255,255,0.02); border: 1px solid rgba(148,163,184,.12); border-radius: 8px; font-size: 0.78rem;">
              <summary style="cursor: pointer; color: #38bdf8; font-weight: 600; outline: none;">💧 단식 중 섭취 가이드 & 꿀팁</summary>
              <div style="margin-top: 8px; line-height: 1.5; color: #cbd5e1;">
                <p style="margin: 3px 0;"><strong style="color: #34d399;">권장 (0칼로리 수분)</strong>: 물, 탄산수, 블랙커피(아메리카노), 녹차, 루이보스티 등 순수 차류</p>
                <p style="margin: 3px 0;"><strong style="color: #fbbf24;">소량 허용</strong>: 소금(전해질 보충, 두통 예방), 레몬 슬라이스 한 조각</p>
                <p style="margin: 3px 0;"><strong style="color: #f87171;">주의 (단식 중단)</strong>: 우유·시럽 들어간 음료, 이온음료, 당류 함유 껌·사탕, 단백질 쉐이크</p>
              </div>
            </details>
            <div class="fitness-danger">어지럼증·저혈당 증상이나 통증이 있으면 중단하세요. 당뇨 치료제·섭식장애 병력은 의료진과 상의가 필요합니다.</div>
          </section>
        </div>
      ` : ''}

      ${(fitnessHealthCategory === 'all' || fitnessHealthCategory === 'cardio') ? `
        <div class="fitness-grid">
          ${fitnessCardioCard(data)}
        </div>
      ` : ''}

      ${(fitnessHealthCategory === 'all' || fitnessHealthCategory === 'diet') ? `
        ${fitnessDietSection(data)}
      ` : ''}

      ${(fitnessHealthCategory === 'all' || fitnessHealthCategory === 'body') ? `
        <div class="fitness-grid">
          ${fitnessBodyMetricsCard(data)}
        </div>
      ` : ''}

      ${(fitnessHealthCategory === 'recovery') ? `
        <div class="fitness-grid">
          <section class="fitness-card" style="grid-column: 1 / -1;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <h2>💤 수면 및 컨디션 회복</h2>
              <button class="btn-action" style="padding:4px 10px; font-size:0.75rem;" onclick="openWeeklyCompoundReportModal()">📊 복리 분석 보기</button>
            </div>
            <p>오늘 교번근무(${shiftToday}) 맞춤 컨디션 회복 가이드</p>
            <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 14px; margin: 12px 0;">
              <div style="font-size:0.9rem; font-weight:700; color:#a78bfa; margin-bottom:4px;">${shiftToday} 근무 권장 수면 및 피로도 관리</div>
              <p style="font-size:0.8rem; color:#cbd5e1; margin:0;">${shiftAdvice}. 교대근무자의 생체리듬 유지를 위해 일정한 수면 블록을 확보하고, 피로도가 높을 때는 증량을 건너뛰고 회복에 집중합니다.</p>
            </div>
            ${active ? `
              <div class="fitness-recovery"><label>오늘 수면 시간<input id="fitness-sleep-hours" type="number" min="0" max="24" step="0.5" value="${active.recovery?.sleep_hours ?? ''}" placeholder="예: 7.5"></label><label>오늘 피로도<select id="fitness-fatigue"><option value="">선택</option>${[1,2,3,4,5].map(n=>`<option value="${n}" ${Number(active.recovery?.fatigue)===n?'selected':''}>${n} ${['매우 낮음','낮음','보통','높음','매우 높음'][n-1]}</option>`).join('')}</select></label><button class="btn-action" onclick="saveFitnessRecovery('${active.id}')">상태 저장</button></div>
            ` : '<p style="font-size:0.8rem; color:#94a3b8;">오늘 운동 세션을 시작하면 수면 시간과 피로도를 세션에 즉시 연동하여 기록할 수 있습니다.</p>'}
          </section>
        </div>
      ` : ''}
    </div>
    ` : ''}`;
  const persistDraft = event => { const row=event.target.closest?.('.fitness-set,.fitness-current-set'); if(row)fitnessCaptureSetDraft(row.dataset.sessionId,row.dataset.setId); };
  root.oninput=persistDraft;
  root.onchange=persistDraft;
  if (fitnessView === 'home') {
    startRpgRemainingTimeTicker();
  }
}
let fitnessSyncTimer = null;
let isFitnessSyncing = false;

function fitnessSetSyncState(state, message) {
  const syncBadge = document.getElementById('rpg-sync-status-badge');
  const syncTime = document.getElementById('rpg-sync-time');
  if (!syncBadge) return;

  if (state === 'syncing') {
    syncBadge.style.background = 'rgba(56, 189, 248, 0.15)';
    syncBadge.style.borderColor = 'rgba(56, 189, 248, 0.4)';
    syncBadge.style.color = '#38bdf8';
    syncBadge.innerHTML = '<span style="display:inline-block; animation:spin 1s linear infinite;">🔄</span> 갱신 중…';
  } else if (state === 'success') {
    syncBadge.style.background = 'rgba(52, 211, 153, 0.15)';
    syncBadge.style.borderColor = 'rgba(52, 211, 153, 0.4)';
    syncBadge.style.color = '#34d399';
    syncBadge.innerHTML = '<span>⚡</span> 동기화';
    if (syncTime) {
      const now = new Date();
      syncTime.textContent = `${String(now.getHours()).padStart(2,'0')}:${String(now.getMinutes()).padStart(2,'0')}:${String(now.getSeconds()).padStart(2,'0')} 갱신`;
    }
  } else if (state === 'error') {
    syncBadge.style.background = 'rgba(239, 68, 68, 0.15)';
    syncBadge.style.borderColor = 'rgba(239, 68, 68, 0.4)';
    syncBadge.style.color = '#fca5a5';
    syncBadge.innerHTML = '<span>⚠️</span> 갱신 지연';
  }
}

async function loadFitness(silent = false) {
  const root = document.getElementById('fitness-root');
  if (!silent && root && !root.children.length) {
    root.innerHTML = '<div class="muted">운동 기록을 불러오는 중입니다…</div>';
  }

  isFitnessSyncing = true;
  fitnessSetSyncState('syncing');

  try {
    const res = await fetch('/api/fitness/dashboard', { cache: 'no-store' });
    const data = await res.json();
    renderFitness(data);
    fitnessSetSyncState('success');
  } catch (err) {
    console.warn('Dashboard sync error', err);
    fitnessSetSyncState('error');
    if (!silent && root && !root.children.length) {
      root.innerHTML = '<div class="fitness-empty">운동 기록을 불러오지 못했습니다.</div>';
    }
  } finally {
    isFitnessSyncing = false;
  }
}

// 15초 주기 자동 실시간 백그라운드 동기화 (화면 활성 시에만)
if (!fitnessSyncTimer && typeof window !== 'undefined') {
  fitnessSyncTimer = setInterval(() => {
    if (!document.hidden && !isFitnessSyncing) {
      loadFitness(true);
    }
  }, 15000);
}
function fitnessProgramTemplate(programType) {
  const names={five_by_five:'5×5 근력',powerlifting:'파워리프팅',hypertrophy:'근비대',custom:'나만의 루틴'};
  const config=programType==='powerlifting'?{routine_name:'파워리프팅',progression_mode:'linear_strength',failure_deload_pct:.1,increments:{squat:5,bench_press:2.5,deadlift:5},exercises:[{key:'squat',name:'스쿼트',sets:3,reps:5},{key:'bench_press',name:'벤치프레스',sets:3,reps:5},{key:'deadlift',name:'데드리프트',sets:1,reps:5}]}:programType==='hypertrophy'?{routine_name:'전신 근비대',progression_mode:'double_progression',increments:{squat:2.5,bench_press:2.5,lat_pulldown:2.5},exercises:[{key:'squat',name:'스쿼트',sets:3,reps:12},{key:'bench_press',name:'벤치프레스',sets:3,reps:12},{key:'lat_pulldown',name:'랫풀다운',sets:3,reps:12}]}:{routine_name:'5×5',progression_mode:'linear_strength'};
  const exercises=programType==='five_by_five'?[['squat','스쿼트',5,5],['bench_press','벤치프레스',5,5],['overhead_press','오버헤드프레스',5,5],['barbell_row','바벨로우',5,5],['deadlift','데드리프트',1,5]].map(([key,name,sets,reps])=>({key,name,sets,reps})):config.exercises.map(item=>({...item}));
  return {name:names[programType],config,exercises};
}
const fitnessExerciseCatalog={squat:'스쿼트',bench_press:'벤치프레스',deadlift:'데드리프트',barbell_row:'바벨로우',overhead_press:'오버헤드프레스',pull_up:'턱걸이',lat_pulldown:'랫풀다운',leg_press:'레그프레스'};
function closeFitnessProgramSetup(){document.getElementById('fitness-program-setup')?.remove();}
function selectFitnessProgram(programType) {
  const template=fitnessProgramTemplate(programType);
  const fields=template.exercises.map(({key,name})=>`<label>${fitnessEscape(name)}<select id="fitness-replace-${fitnessEscape(key)}"><option value="${fitnessEscape(key)}">그대로</option><option value="skip">제외</option>${Object.entries(fitnessExerciseCatalog).filter(([candidate])=>candidate!==key).map(([candidate,label])=>`<option value="${candidate}">${fitnessEscape(label)}로 대체</option>`).join('')}</select><input id="fitness-start-weight-${fitnessEscape(key)}" type="number" min="0" max="1000" step="0.5" inputmode="decimal" placeholder="시작 중량 · kg"><input id="fitness-rest-${fitnessEscape(key)}" type="number" min="30" max="900" step="15" inputmode="numeric" value="90" placeholder="휴식 · 초"><input id="fitness-note-${fitnessEscape(key)}" maxlength="200" placeholder="메모 · 선택"></label>`).join('');
  document.getElementById('fitness-program-setup')?.remove();
  document.body.insertAdjacentHTML('beforeend', `<div id="fitness-program-setup" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeFitnessProgramSetup()"><section class="fitness-program-sheet" role="dialog" aria-modal="true" aria-labelledby="fitness-program-sheet-title"><div class="fitness-sheet-heading"><div><span class="fitness-badge">${fitnessEscape(template.name)}</span><h2 id="fitness-program-sheet-title">시작 중량 설정</h2></div><button class="btn-action" aria-label="닫기" onclick="closeFitnessProgramSetup()">닫기</button></div><p>알고 있는 종목만 입력하세요. 비워 두면 첫 운동에서 직접 기록할 수 있습니다.</p><div class="fitness-start-weights">${fields}</div><div class="fitness-actions"><button class="btn-primary" onclick="saveFitnessProgramSetup('${programType}')">이 프로그램 사용</button><button class="btn-action" onclick="closeFitnessProgramSetup()">취소</button></div></section></div>`);
  document.querySelector('#fitness-program-setup input')?.focus();
}
async function saveFitnessProgramSetup(programType) {
  const template=fitnessProgramTemplate(programType), starting_weights={}, rest_seconds={}, exercise_notes={};
  const configured=[]; if(programType==='five_by_five')template.config.exercise_overrides={};
  for(const exercise of template.exercises){const chosen=document.getElementById(`fitness-replace-${exercise.key}`)?.value||exercise.key;if(chosen==='skip'){if(programType==='five_by_five')template.config.exercise_overrides[exercise.key]={enabled:false};continue;}const selected={...exercise,key:chosen,name:fitnessExerciseCatalog[chosen]||exercise.name};if(programType==='five_by_five'&&chosen!==exercise.key)template.config.exercise_overrides[exercise.key]={key:selected.key,name:selected.name};configured.push(selected);const value=document.getElementById(`fitness-start-weight-${exercise.key}`)?.value.trim()||'';if(value){const weight=Number(value);if(!Number.isFinite(weight)||weight<0||weight>1000){alert(`${selected.name}은 0~1000kg 범위로 입력해 주세요.`);return;}starting_weights[selected.key]=weight;}const rest=Number(document.getElementById(`fitness-rest-${exercise.key}`)?.value||90);if(!Number.isInteger(rest)||rest<30||rest>900){alert(`${selected.name} 휴식 시간은 30~900초로 입력해 주세요.`);return;}rest_seconds[selected.key]=rest;const note=document.getElementById(`fitness-note-${exercise.key}`)?.value.trim()||'';if(note)exercise_notes[selected.key]=note;}
  if(!configured.length){alert('운동은 한 종목 이상 남겨 주세요.');return;} if(programType!=='five_by_five')template.config.exercises=configured;
  template.config.starting_weights=starting_weights;template.config.rest_seconds=rest_seconds;template.config.exercise_notes=exercise_notes;
  try { const result=await fitnessRequest('/api/fitness/programs',{program_type:programType,name:template.name,config:template.config});closeFitnessProgramSetup();renderFitness(result); } catch(e) { alert(e.message); }
}
let fitnessCustomRowNumber = 0;
function fitnessCustomRow() {
  const id=fitnessCustomRowNumber++;
  return `<div class="fitness-custom-row" data-row="${id}"><input class="fitness-custom-exercise" list="fitness-exercise-list" placeholder="운동명" value="${id===0?'스쿼트':''}"><input class="fitness-custom-sets" type="number" min="1" max="20" inputmode="numeric" placeholder="세트" value="${id===0?'3':''}"><input class="fitness-custom-reps" type="number" min="1" max="100" inputmode="numeric" placeholder="반복" value="${id===0?'8':''}"><input class="fitness-custom-weight" type="number" min="0" max="1000" step="0.5" inputmode="decimal" placeholder="kg"><div class="fitness-custom-order"><button class="btn-action" aria-label="운동을 위로 이동" onclick="moveFitnessCustomRow(${id},-1)">위</button><button class="btn-action" aria-label="운동을 아래로 이동" onclick="moveFitnessCustomRow(${id},1)">아래</button></div><button class="btn-action" aria-label="이 운동 삭제" onclick="removeFitnessCustomRow(${id})">삭제</button></div>`;
}
function addFitnessCustomRow(){const list=document.getElementById('fitness-custom-rows');if(list)list.insertAdjacentHTML('beforeend',fitnessCustomRow());}
function moveFitnessCustomRow(id,direction){const list=document.getElementById('fitness-custom-rows'),row=list?.querySelector(`[data-row="${id}"]`);if(!list||!row)return;const rows=[...list.querySelectorAll('.fitness-custom-row')],index=rows.indexOf(row),target=rows[index+direction];if(!target)return;if(direction<0)list.insertBefore(row,target);else list.insertBefore(target,row);}
function removeFitnessCustomRow(id){const rows=document.querySelectorAll('#fitness-custom-rows .fitness-custom-row');if(rows.length<=1){alert('운동은 한 개 이상 필요합니다.');return;}document.querySelector(`#fitness-custom-rows [data-row="${id}"]`)?.remove();}
function configureCustomFitnessProgram(){
  fitnessCustomRowNumber=0; document.getElementById('fitness-program-setup')?.remove();
  document.body.insertAdjacentHTML('beforeend', `<div id="fitness-program-setup" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeFitnessProgramSetup()"><section class="fitness-program-sheet" role="dialog" aria-modal="true" aria-labelledby="fitness-custom-sheet-title"><div class="fitness-sheet-heading"><div><span class="fitness-badge">나만의 루틴</span><h2 id="fitness-custom-sheet-title">운동 직접 구성</h2></div><button class="btn-action" aria-label="닫기" onclick="closeFitnessProgramSetup()">닫기</button></div><p>운동명, 세트, 반복과 시작 중량을 정하세요. 중량은 비워 둘 수 있습니다.</p><label class="fitness-routine-name">루틴 이름<input id="fitness-custom-name" maxlength="80" value="나만의 루틴"></label><datalist id="fitness-exercise-list"><option value="스쿼트"><option value="벤치프레스"><option value="데드리프트"><option value="바벨로우"><option value="오버헤드프레스"><option value="턱걸이"><option value="랫풀다운"><option value="레그프레스"></datalist><div class="fitness-custom-head"><span>운동</span><span>세트</span><span>반복</span><span>중량</span></div><div id="fitness-custom-rows">${fitnessCustomRow()}</div><button class="btn-action fitness-add-exercise" onclick="addFitnessCustomRow()">+ 운동 추가</button><div class="fitness-actions"><button class="btn-primary" onclick="saveCustomFitnessProgram()">이 루틴 사용</button><button class="btn-action" onclick="closeFitnessProgramSetup()">취소</button></div></section></div>`);
  document.getElementById('fitness-custom-name')?.focus();
}
async function saveCustomFitnessProgram(){
  const name=document.getElementById('fitness-custom-name')?.value.trim(); if(!name){alert('루틴 이름을 입력해 주세요.');return;}
  const catalog={스쿼트:'squat',벤치프레스:'bench_press',데드리프트:'deadlift',바벨로우:'barbell_row',오버헤드프레스:'overhead_press',턱걸이:'pull_up',랫풀다운:'lat_pulldown',레그프레스:'leg_press'};
  const exercises=[], starting_weights={}, usedKeys=new Set();
  for(const row of document.querySelectorAll('#fitness-custom-rows .fitness-custom-row')){const exerciseName=row.querySelector('.fitness-custom-exercise').value.trim(),sets=Number(row.querySelector('.fitness-custom-sets').value),reps=Number(row.querySelector('.fitness-custom-reps').value),weightText=row.querySelector('.fitness-custom-weight').value.trim();if(!exerciseName||!Number.isInteger(sets)||sets<1||sets>20||!Number.isInteger(reps)||reps<1||reps>100){alert('각 운동의 이름, 세트(1~20), 반복(1~100)을 확인해 주세요.');return;}const key=catalog[exerciseName]||`custom_${exerciseName.replace(/[^가-힣a-z0-9]/gi,'_').slice(0,30)}`;if(usedKeys.has(key)){alert('같은 운동은 한 번만 추가해 주세요.');return;}usedKeys.add(key);exercises.push({key,name:exerciseName,sets,reps});if(weightText){const weight=Number(weightText);if(!Number.isFinite(weight)||weight<0||weight>1000){alert(`${exerciseName} 중량은 0~1000kg 범위로 입력해 주세요.`);return;}starting_weights[key]=weight;}}
  try{const result=await fitnessRequest('/api/fitness/programs',{program_type:'custom',name,config:{routine_name:name,progression_mode:'linear_strength',exercises,starting_weights}});closeFitnessProgramSetup();renderFitness(result);}catch(e){alert(e.message)}
}
async function startFitnessSession(){try{const result=await fitnessRequest('/api/fitness/sessions/start',{}); fitnessData.active_session=result; renderFitness(fitnessData);}catch(e){alert(e.message)}}
async function saveFitnessSet(sessionId,setId,revision,restSeconds=90){try{const weight=document.getElementById(`fitness-weight-${setId}`).value,reps=document.getElementById(`fitness-reps-${setId}`).value,rpe=document.getElementById(`fitness-rpe-${setId}`).value,pain=document.getElementById(`fitness-pain-${setId}`).checked,set=(fitnessData?.active_session?.sets||[]).find(item=>item.id===setId),previous=Number(fitnessData?.active_session?.previous_performance?.[set?.exercise_key]||0),entered=Number(weight);let confirm_unusual_weight=false;if(previous>0&&Number.isFinite(entered)&&(entered>previous*1.5||entered<previous*.5)){confirm_unusual_weight=confirm(`이전 실측 ${previous}kg과 다른 ${entered}kg을 기록할까요? 입력값이 맞다면 확인을 눌러 저장합니다.`);if(!confirm_unusual_weight)return;}const result=await fitnessRequest('/api/fitness/sets',{session_id:sessionId,set_id:setId,actual_weight:weight,actual_reps:reps,rpe,pain,outcome:'completed',expected_revision:revision,confirm_unusual_weight,request_key:fitnessRequestKey()});fitnessClearSetDraft(sessionId,setId);fitnessData.active_session=result;renderFitness(fitnessData);startFitnessRestTimer(restSeconds)}catch(e){alert(e.message)}}
async function clearFitnessSet(sessionId,setId){if(!confirm('이 세트 기록을 삭제할까요? 진행 중인 운동에서만 되돌릴 수 있습니다.'))return;try{const result=await fitnessRequest('/api/fitness/sets/clear',{session_id:sessionId,set_id:setId,request_key:fitnessRequestKey()});fitnessClearSetDraft(sessionId,setId);fitnessData.active_session=result;renderFitness(fitnessData)}catch(e){alert(e.message)}}
async function skipFitnessSet(sessionId,setId,revision){try{const result=await fitnessRequest('/api/fitness/sets',{session_id:sessionId,set_id:setId,outcome:'skipped',expected_revision:revision,request_key:fitnessRequestKey()});fitnessClearSetDraft(sessionId,setId);fitnessData.active_session=result;renderFitness(fitnessData)}catch(e){alert(e.message)}}
async function saveFitnessRecovery(sessionId){try{const sleep_hours=document.getElementById('fitness-sleep-hours').value,fatigue=document.getElementById('fitness-fatigue').value;const result=await fitnessRequest('/api/fitness/sessions/recovery',{session_id:sessionId,sleep_hours,fatigue,request_key:fitnessRequestKey()});fitnessData.active_session=result;renderFitness(fitnessData)}catch(e){alert(e.message)}}
function fitnessCompletionDelta(value, unit){const number=Number(value||0);return `${number>0?'+':''}${Number.isInteger(number)?number:number.toFixed(1)}${unit}`;}
function triggerFitnessConfetti(){
  try{
    const colors=['#38bdf8','#818cf8','#34d399','#f472b6','#fbbf24','#a78bfa'];
    const container=document.createElement('div');
    container.style.cssText='position:fixed;inset:0;pointer-events:none;z-index:99999;overflow:hidden;';
    document.body.appendChild(container);
    for(let i=0;i<40;i++){
      const el=document.createElement('div');
      const bg=colors[Math.floor(Math.random()*colors.length)];
      const size=Math.floor(Math.random()*8)+6;
      const left=Math.random()*100;
      const duration=(Math.random()*1.8+1.8).toFixed(2);
      const delay=(Math.random()*0.4).toFixed(2);
      const drift=(Math.random()*120-60).toFixed(0);
      el.style.cssText=`position:absolute;top:-20px;left:${left}%;width:${size}px;height:${size*1.3}px;background:${bg};border-radius:2px;opacity:0.95;transform:rotate(${Math.random()*360}deg);animation:fitnessConfettiFall ${duration}s cubic-bezier(0.25,1,0.5,1) ${delay}s forwards;`;
      container.appendChild(el);
    }
    if(!document.getElementById('fitness-confetti-style')){
      const style=document.createElement('style');
      style.id='fitness-confetti-style';
      style.textContent='@keyframes fitnessConfettiFall{0%{transform:translateY(0) rotate(0deg) scale(1);opacity:1;}70%{opacity:0.9;}100%{transform:translateY(105vh) rotate(720deg) scale(0.6);opacity:0;}}';
      document.head.appendChild(style);
    }
    setTimeout(()=>{container.remove();},4000);
  }catch(e){}
}

function openFitnessCompletionSummary(summary,rewards=[]){
  document.getElementById('fitness-completion-modal')?.remove();
  triggerFitnessConfetti();
  let totalVolumeDelta = 0;
  let hasPriorVolume = false;
  const rows=(summary?.exercises||[]).map(item=>{
    const current=item.current||{},previous=item.previous,delta=item.delta;
    if(delta&&typeof delta.volume==='number'){
      totalVolumeDelta+=delta.volume;
      hasPriorVolume=true;
    }
    const prior=previous?`이전 최고 ${Number(previous.max_weight||0).toFixed(1)}kg · ${Number(previous.total_reps||0)}회 · ${Number(previous.volume||0).toFixed(1)}kg`:'이전 완료 기록 없음 · 첫 기준 기록';
    const change=delta?`중량 ${fitnessCompletionDelta(delta.max_weight,'kg')} · 반복 ${fitnessCompletionDelta(delta.total_reps,'회')} · 볼륨 ${fitnessCompletionDelta(delta.volume,'kg')}`:'다음 완료 기록부터 변화가 표시됩니다.';
    const safety=item.pain?'통증 기록 · 자동 증량 보류':item.missed_reps?'반복 미달 · 다음 운동은 같은 중량':'기록 완료';
    return `<article style="padding:10px 0;border-top:1px solid rgba(148,163,184,.18)"><strong>${fitnessEscape(item.exercise_name)}</strong><p style="margin:5px 0;color:#e2e8f0">이번 최고 ${Number(current.max_weight||0).toFixed(1)}kg · ${Number(current.total_reps||0)}회 · ${Number(current.volume||0).toFixed(1)}kg</p><p style="margin:3px 0;font-size:.78rem;color:#94a3b8">${prior}</p><p style="margin:3px 0;font-size:.78rem;color:#38bdf8">${change}</p><p style="margin:3px 0;font-size:.76rem;color:${item.pain?'#fda4af':item.missed_reps?'#fcd34d':'#86efac'}">${safety}</p></article>`;
  }).join('')||'<p>완료 세트 기록을 찾지 못했습니다.</p>';
  
  const volumeDeltaBadge = hasPriorVolume
    ? `<span style="margin-left:8px;padding:2px 7px;border-radius:12px;font-size:.78rem;font-weight:600;background:${totalVolumeDelta>=0?'rgba(52,211,153,.15)':'rgba(248,113,113,.15)'};color:${totalVolumeDelta>=0?'#34d399':'#f87171'}">이전 대비 ${totalVolumeDelta>=0?'+':''}${totalVolumeDelta.toFixed(1)}kg</span>`
    : `<span style="margin-left:8px;padding:2px 7px;border-radius:12px;font-size:.78rem;color:#94a3b8;background:rgba(148,163,184,.12)">첫 완료 기준</span>`;

  const xp=rewards.reduce((sum,item)=>sum+Number(item.result?.xp_gained||0),0),coins=rewards.reduce((sum,item)=>sum+Number(item.result?.coins_gained||0),0),reward=xp||coins?`<p style="color:#fcd34d">퀘스트 보상 +${xp} XP · +${coins} 코인</p>`:'';
  
  const textSummary = [
    `[오늘의 운동 완료 요약]`,
    `총 운동량: ${Number(summary?.total_volume||0).toFixed(1)}kg ${hasPriorVolume ? `(이전 대비 ${totalVolumeDelta>=0?'+':''}${totalVolumeDelta.toFixed(1)}kg)` : ''}`,
    ...(summary?.exercises||[]).map(e => {
      const c = e.current||{};
      return `- ${e.exercise_name}: 최고 ${Number(c.max_weight||0).toFixed(1)}kg, ${c.total_reps||0}회 (${Number(c.volume||0).toFixed(1)}kg)`;
    })
  ].filter(Boolean).join('\n');

  window._fitnessLastSummaryText = textSummary;

  const copyButtonHtml = `<div style="margin-top:14px;padding-top:10px;border-top:1px solid rgba(148,163,184,.15);display:flex;gap:8px;justify-content:flex-end;align-items:center;flex-wrap:wrap">
    <span style="font-size:.76rem;color:#94a3b8;margin-right:auto">✨ 텔레그램 발송 완료</span>
    ${(!fitnessData?.fasting?.active) ? `<button class="btn-action" onclick="closeFitnessCompletionModal();startFitnessFast(${fitnessData?.fasting?.plan_hours||14})" style="font-size:.82rem;padding:6px 12px;border:1px solid rgba(52,211,153,.3);background:rgba(52,211,153,.12);color:#34d399">⏳ ${fitnessData?.fasting?.plan_hours||14}h 단식 시작</button>` : ''}
    <button class="btn-action" id="fitness-summary-copy-btn" onclick="copyFitnessCompletionSummary(this)" style="font-size:.82rem;padding:6px 12px;border:1px solid rgba(56,189,248,.3);background:rgba(56,189,248,.12);color:#38bdf8">📋 요약 텍스트 복사</button>
  </div>`;

  document.body.insertAdjacentHTML('beforeend',`<div id="fitness-completion-modal" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeFitnessCompletionModal()"><section class="fitness-program-sheet" role="dialog" aria-modal="true" aria-labelledby="fitness-completion-title" style="max-width:540px"><div class="fitness-sheet-heading"><div><span class="fitness-badge">운동 완료</span><h2 id="fitness-completion-title">오늘의 성장 기록</h2></div><button class="btn-action" onclick="closeFitnessCompletionModal()">닫기</button></div><p style="display:flex;align-items:center;flex-wrap:wrap;gap:4px">총 운동량 <strong>${Number(summary?.total_volume||0).toFixed(1)}kg</strong> ${volumeDeltaBadge} · 완료된 실제 세트 기준</p>${reward}<p style="padding:8px;border-radius:8px;background:rgba(56,189,248,.08);color:#bae6fd;font-size:.8rem">${fitnessEscape(summary?.safety_note||'완료 기록을 기준으로 다음 운동을 안내합니다.')}</p>${rows}${copyButtonHtml}</section></div>`);
}

function closeFitnessCompletionModal(){
  document.getElementById('fitness-completion-modal')?.remove();
}

function copyFitnessCompletionSummary(btn){
  const text = window._fitnessLastSummaryText || '';
  if(!text) return;
  if(navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(text).then(()=>{
      if(btn){
        const orig = btn.innerHTML;
        btn.innerHTML = '✅ 복사 완료!';
        btn.style.color = '#34d399';
        setTimeout(()=>{ btn.innerHTML = orig; btn.style.color = '#38bdf8'; }, 2000);
      }
    }).catch(()=>{
      prompt('아래 텍스트를 복사하세요:', text);
    });
  } else {
    prompt('아래 텍스트를 복사하세요:', text);
  }
}
async function completeFitnessSession(id){try{const result=await fitnessRequest('/api/fitness/sessions/complete',{session_id:id,request_key:fitnessRequestKey()});fitnessClearSessionDrafts(fitnessData?.active_session);await loadFitness();openFitnessCompletionSummary(result.completion_summary,result.quest_rewards||[])}catch(e){alert(e.message)}}
async function abandonFitnessSession(id){if(!confirm('오늘 운동을 중단 기록으로 남길까요?'))return;try{await fitnessRequest('/api/fitness/sessions/abandon',{session_id:id,reason:'사용자 중단',request_key:fitnessRequestKey()});fitnessClearSessionDrafts(fitnessData?.active_session);await loadFitness()}catch(e){alert(e.message)}}
async function startFitnessFast(hours){try{await fitnessRequest('/api/fitness/fasting/start',{plan_hours:hours});await loadFitness()}catch(e){alert(e.message)}}
async function stopFitnessFast(){try{await fitnessRequest('/api/fitness/fasting/stop',{});await loadFitness()}catch(e){alert(e.message)}}
function chooseFitnessFast(){const value=prompt('단식 시간을 입력해 주세요. 예: 12, 14, 16',fitnessData?.fasting?.plan_hours||14);if(value!==null)startFitnessFast(value)}
async function requestFitnessCoach(){const button=document.getElementById('fitness-ai-button');if(button){button.disabled=true;button.textContent='기록을 살피는 중…'}try{const result=await fitnessRequest('/api/fitness/coach',{});fitnessCoachText=result.answer;renderFitness(fitnessData)}catch(e){if(button){button.disabled=false;button.textContent='다시 시도'}}}

