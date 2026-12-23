/* ==========================================================
 * HERMES LIFE RPG MODULE
 * ========================================================== */

let activeGrowthMetric = 'weight';

function fitnessSelectGrowthMetric(metricKey) {
  activeGrowthMetric = metricKey;
  const container = document.getElementById('rpg-growth-chart-container');
  if (!container || !fitnessData?.life_rpg?.growth_history) return;
  container.innerHTML = fitnessRenderGrowthTrendChart(fitnessData.life_rpg.growth_history, activeGrowthMetric);
  // Update button active styling
  document.querySelectorAll('.rpg-growth-btn').forEach(btn => {
    const isCurrent = btn.getAttribute('data-metric') === metricKey;
    btn.style.background = isCurrent ? 'rgba(167, 139, 250, 0.25)' : 'rgba(255, 255, 255, 0.04)';
    btn.style.borderColor = isCurrent ? '#a78bfa' : 'rgba(255, 255, 255, 0.08)';
    btn.style.color = isCurrent ? '#f1f5f9' : '#94a3b8';
    btn.style.fontWeight = isCurrent ? '700' : '500';
  });
}

/* 기록이 한 달치뿐이면 '6개월'이라고 적지 않는다(261212-79). */
function fitnessTrendLabel(history) {
  const months = new Set((Array.isArray(history) ? history : []).map(p => String(p.date || p.month || '').slice(0, 7)).filter(Boolean));
  const n = months.size;
  if (n <= 1) return '이번 달 추세';
  if (n < 6) return n + '개월 추세';
  return '6개월 추세';
}
function fitnessRenderGrowthTrendChart(history, metricKey) {
  if (!history || !history.length) {
    return '<div style="font-size:0.75rem; color:#64748b; padding:12px; text-align:center;">성장 기록 데이터가 없습니다.</div>';
  }

  const configs = {
    weight: { label: '체중', unit: 'kg', color: '#38bdf8', lowerIsBetter: true },
    pullup_reps: { label: '턱걸이', unit: '개', color: '#34d399', lowerIsBetter: false },
    running_5k_mins: { label: '5km 러닝', unit: '분', color: '#fbbf24', lowerIsBetter: true },
    monthly_study_hours: { label: '월간 공부', unit: 'h', color: '#a78bfa', lowerIsBetter: false },
    invest_principal_krw: { label: '투자 원금', unit: '만', color: '#f472b6', lowerIsBetter: false },
    cumulative_books: { label: '누적 독서', unit: '권', color: '#2dd4bf', lowerIsBetter: false }
  };

  const cfg = configs[metricKey] || configs.weight;
  const values = history.map(h => {
    const n = Number(h[metricKey]);
    return Number.isFinite(n) ? n : 0;
  });
  const dates = history.map(h => (h.date || '').slice(5, 7) + '월');
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const range = (maxVal - minVal) || 1;

  const w = 320, h = 110, padX = 28, padTop = 22, padBottom = 24;
  const chartW = w - padX * 2;
  const chartH = h - padTop - padBottom;

  const stepDenom = values.length > 1 ? (values.length - 1) : 1;
  const points = values.map((val, idx) => {
    const x = padX + (idx / stepDenom) * chartW;
    const y = padTop + chartH - ((val - minVal) / range) * chartH;
    return { x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10, val, date: dates[idx] };
  });

  const polylinePts = points.map(p => `${p.x},${p.y}`).join(' ');
  const firstP = points[0];
  const lastP = points[points.length - 1];
  const totalChange = Math.round((lastP.val - firstP.val) * 10) / 10;
  const changeColor = cfg.lowerIsBetter ? (totalChange <= 0 ? '#34d399' : '#f87171') : (totalChange >= 0 ? '#34d399' : '#f87171');
  const changeSign = totalChange > 0 ? '+' : '';

  return `
    <div style="background: rgba(0,0,0,0.25); border-radius: 8px; padding: 10px 10px 8px;">
      <div style="display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 6px; padding: 0 4px;">
        <span style="font-size: 0.74rem; color: #94a3b8;">${fitnessTrendLabel(history)} (${firstP.date} ~ ${lastP.date})</span>
        <span style="font-size: 0.78rem; font-weight: 700; color: ${changeColor};">
          ${changeSign}${totalChange} ${cfg.unit} (${cfg.lowerIsBetter && totalChange <= 0 ? '개선' : !cfg.lowerIsBetter && totalChange >= 0 ? '성장' : '변화'})
        </span>
      </div>
      <svg viewBox="0 0 ${w} ${h}" style="width: 100%; height: auto; display: block; overflow: visible;">
        <!-- 가이드라인 -->
        <line x1="${padX}" y1="${padTop}" x2="${w - padX}" y2="${padTop}" stroke="rgba(255,255,255,0.06)" stroke-dasharray="2 2" />
        <line x1="${padX}" y1="${padTop + chartH}" x2="${w - padX}" y2="${padTop + chartH}" stroke="rgba(255,255,255,0.06)" />
        
        <!-- 데이터 꺾은선 -->
        <polyline fill="none" stroke="${cfg.color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polylinePts}" />
        
        <!-- 점 및 데이터 라벨 -->
        ${points.map((p, idx) => `
          <circle cx="${p.x}" cy="${p.y}" r="${idx === 0 || idx === points.length - 1 ? 4 : 2.5}" fill="${idx === points.length - 1 ? '#ffffff' : cfg.color}" stroke="${cfg.color}" stroke-width="1.5" />
          <text x="${p.x}" y="${p.y - 8}" font-size="9" fill="#e2e8f0" font-weight="${idx === points.length - 1 ? '700' : '500'}" text-anchor="middle">${p.val}${idx === points.length - 1 ? cfg.unit : ''}</text>
          <text x="${p.x}" y="${h - 4}" font-size="8" fill="#94a3b8" text-anchor="middle">${p.date}</text>
        `).join('')}
      </svg>
    </div>
  `;
}

function fitnessRenderRadarChart(stats) {
  if (!stats) return '';
  const keys = ['strength', 'endurance', 'intellect', 'wealth', 'recovery', 'routine'];
  const labels = keys.map(k => stats[k]?.name || k);
  const vals = keys.map(k => Math.min(100, Math.max(0, Number(stats[k]?.val || 50))));

  const cx = 160, cy = 110, r = 68;
  const numAxes = keys.length;
  const angleStep = (2 * Math.PI) / numAxes;

  // Background concentric polygons (level 25%, 50%, 75%, 100%)
  const gridLevels = [0.25, 0.5, 0.75, 1.0];
  const gridPolys = gridLevels.map(lvl => {
    const pts = [];
    for (let i = 0; i < numAxes; i++) {
      const angle = i * angleStep - Math.PI / 2;
      const x = cx + r * lvl * Math.cos(angle);
      const y = cy + r * lvl * Math.sin(angle);
      pts.push(`${Math.round(x*10)/10},${Math.round(y*10)/10}`);
    }
    return pts.join(' ');
  });

  // Data polygon points
  const dataPts = [];
  const vertexPoints = [];
  for (let i = 0; i < numAxes; i++) {
    const angle = i * angleStep - Math.PI / 2;
    const norm = vals[i] / 100.0;
    const x = cx + r * norm * Math.cos(angle);
    const y = cy + r * norm * Math.sin(angle);
    const ptStr = `${Math.round(x*10)/10},${Math.round(y*10)/10}`;
    dataPts.push(ptStr);
    vertexPoints.push({ x, y, val: vals[i], key: keys[i], name: labels[i] });
  }

  // Label coordinates with safe margins
  const labelCoords = [];
  for (let i = 0; i < numAxes; i++) {
    const angle = i * angleStep - Math.PI / 2;
    const lx = cx + (r + 26) * Math.cos(angle);
    const ly = cy + (r + 18) * Math.sin(angle);
    labelCoords.push({ x: lx, y: ly, label: labels[i], val: vals[i], angle });
  }

  return `
    <div style="background: rgba(0,0,0,0.25); border: 1px solid rgba(139, 92, 246, 0.25); border-radius: 12px; padding: 14px 16px; margin-bottom: 14px; display: flex; flex-direction: column; align-items: center;">
      <div style="width: 100%; display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
        <span style="font-size: 0.8rem; font-weight: 700; color: #c4b5fd; display: flex; align-items: center; gap: 6px;">
          <span>🕸️</span> 모험가 6대 능력치 레이더 (STATUS)
        </span>
        <span style="font-size: 0.74rem; color: #a78bfa; font-weight: 600;">종합 전투력: ${Math.round(vals.reduce((a, b) => a + b, 0) / 6)}pt</span>
      </div>
      <svg viewBox="0 0 320 220" style="width: 100%; max-width: 330px; height: auto; display: block; overflow: visible;">
        <!-- 배경 그리드 폴리곤 -->
        ${gridPolys.map((pts, i) => `
          <polygon points="${pts}" fill="${i === 3 ? 'rgba(139, 92, 246, 0.05)' : 'none'}" stroke="rgba(255, 255, 255, 0.08)" stroke-width="1" />
        `).join('')}

        <!-- 방사형 축 선 -->
        ${Array.from({length: numAxes}).map((_, i) => {
          const angle = i * angleStep - Math.PI / 2;
          const ax = cx + r * Math.cos(angle);
          const ay = cy + r * Math.sin(angle);
          return `<line x1="${cx}" y1="${cy}" x2="${ax}" y2="${ay}" stroke="rgba(255,255,255,0.08)" stroke-width="1" />`;
        }).join('')}

        <!-- 플레이어 능력치 영역 폴리곤 -->
        <polygon class="rpg-radar-polygon" points="${dataPts.join(' ')}" fill="rgba(167, 139, 250, 0.35)" stroke="#a78bfa" stroke-width="2.2" stroke-linejoin="round" />

        <!-- 꼭짓점 마커 및 호버/터치 툴팁 -->
        ${vertexPoints.map(p => `
          <circle cx="${p.x}" cy="${p.y}" r="3.5" fill="#ffffff" stroke="#8b5cf6" stroke-width="1.8" style="cursor: pointer;">
            <title>${p.name}: ${p.val}점 (${stats[p.key]?.desc || ''})</title>
          </circle>
        `).join('')}

        <!-- 지표 텍스트 라벨 (글자 크기 9px, 안잘리는 여백 확보) -->
        ${labelCoords.map(l => `
          <text x="${l.x}" y="${l.y}" font-size="9" fill="#e2e8f0" font-weight="600" text-anchor="middle" dominant-baseline="middle" style="cursor: pointer;">
            <title>${l.label}: ${l.val}점</title>
            ${l.label.split('(')[0]} <tspan fill="#a78bfa" font-size="8.5" font-weight="700">${l.val}</tspan>
          </text>
        `).join('')}
      </svg>
      <!-- 지표별 상세 근거 서브 텍스트 (모바일 3열 반응형 패딩) -->
      <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px 12px; width: 100%; margin-top: 10px; padding-top: 10px; border-top: 1px dashed rgba(255,255,255,0.08); font-size: 0.72rem; color: #94a3b8;">
        ${keys.map(k => `
          <div style="display: flex; justify-content: space-between; align-items: center; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
            <span style="color: #cbd5e1;">${(stats[k]?.name || k).split('(')[0]}</span>
            <span style="color: #a78bfa; font-weight: 700;">${stats[k]?.desc || stats[k]?.val}</span>
          </div>
        `).join('')}
      </div>
    </div>
  `;
}

function fitnessLifeRpgPanel(rpg) {
  if (!rpg) return '';
  const prof = rpg.profile || { level: 1, current_xp: 0, next_xp: 1000, coins: 0, title: '모험가' };
  const xpPct = Math.min(Math.round((prof.current_xp / (prof.next_xp || 1000)) * 100), 100);
  const shift = rpg.shift_today || '주간';
  const bio = rpg.biorhythm || { shift: shift, score: 80, advice: {} };
  const bioAdvice = bio.advice || {};
  const questsSum = rpg.quests_summary || { completed: 0, total: 0, earned_today_xp: 0, quests: [] };
  const goals = rpg.goals || [];
  const completedGoals = rpg.completed_goals || [];
  const achievements = rpg.achievements || [];
  const shopItems = rpg.shop_items || [];
  const inventoryCoupons = rpg.inventory_coupons || [];
  const comp = rpg.comparison || { title: '과거와 비교', metrics: [] };

  return `
    <section id="fitness-life-rpg-card" class="fitness-card" style="grid-column: 1 / -1; background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 50%, #0f172a 100%); border: 1px solid rgba(139, 92, 246, 0.3); border-radius: 14px; padding: 14px 12px; margin-bottom: 12px; box-shadow: 0 8px 24px rgba(0,0,0,0.4); transition: all 0.3s ease;">
      <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid rgba(255,255,255,0.08); padding-bottom: 10px; margin-bottom: 12px; gap: 8px; flex-wrap: wrap;">
        <div style="display: flex; align-items: center; gap: 8px; min-width: 0;">
          <span style="font-size: 1.25rem; line-height: 1;">⚔️</span>
          <div>
            <div style="font-size: 0.68rem; letter-spacing: 0.05em; color: #a78bfa; font-weight: 700; line-height: 1.1;">HERMES · LIFE RPG</div>
            <div style="font-size: 1.02rem; font-weight: 800; color: #f8fafc; line-height: 1.2; margin-top: 1px;">Lv. ${prof.level} <span style="font-size: 0.85rem; font-weight: 600; color: #c4b5fd;">${fitnessEscape(prof.title)}</span></div>
          </div>
        </div>
        <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
          <div style="display: flex; align-items: center; gap: 4px; background: rgba(15, 23, 42, 0.6); padding: 2px 6px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.06);">
            <span id="rpg-sync-status-badge" style="font-size: 0.66rem; font-weight: 600; padding: 2px 6px; border-radius: 4px; background: rgba(52, 211, 153, 0.15); border: 1px solid rgba(52, 211, 153, 0.35); color: #34d399; display: inline-flex; align-items: center; gap: 3px; white-space: nowrap;">
              <span>⚡</span> 동기화
            </span>
            <span id="rpg-sync-time" style="font-size: 0.62rem; color: #94a3b8; white-space: nowrap;">방금 전</span>
            <button class="btn-action" style="font-size: 0.65rem; padding: 2px 5px; line-height: 1; border-color: rgba(56, 189, 248, 0.4); color: #38bdf8;" title="지금 즉시 데이터 갱신" onclick="loadFitness()">🔄</button>
          </div>
          <span class="fitness-badge" style="background: rgba(139, 92, 246, 0.2); color: #c4b5fd; border: 1px solid rgba(139, 92, 246, 0.4); font-size: 0.68rem; padding: 3px 7px; border-radius: 6px; white-space: nowrap;">${shift} 근무</span>
          <div style="background: rgba(245, 158, 11, 0.15); border: 1px solid rgba(245, 158, 11, 0.3); border-radius: 6px; padding: 2px 7px; color: #fbbf24; font-weight: 700; font-size: 0.78rem; display: inline-flex; align-items: center; gap: 3px; white-space: nowrap;">
            <span>✨</span><span>${prof.coins.toLocaleString()} M</span>
          </div>
        </div>
      </div>

      <!-- XP Bar -->
      <div style="margin-bottom: 12px;">
        <div style="display: flex; justify-content: space-between; font-size: 0.72rem; color: #94a3b8; margin-bottom: 4px;">
          <span>경험치 진행도</span>
          <span><strong>${prof.current_xp}</strong> / ${prof.next_xp} XP (${xpPct}%) · 다음 레벨까지 ${prof.next_xp - prof.current_xp} XP</span>
        </div>
        <div style="width: 100%; height: 7px; background: rgba(255,255,255,0.06); border-radius: 4px; overflow: hidden;">
          <div class="rpg-shimmer-bar" style="width: ${xpPct}%; height: 100%; background: linear-gradient(90deg, #8b5cf6, #38bdf8); border-radius: 4px; transition: width 0.3s ease;"></div>
        </div>
      </div>

      <!-- 1초 원클릭 퀵 체크인 바 (Quick Check-in) -->
      <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 12px; padding: 8px 10px; margin-bottom: 12px;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
          <span style="font-size: 0.74rem; font-weight: 700; color: #f1f5f9; display: flex; align-items: center; gap: 5px;">
            <span>⚡</span> 1초 원터치 퀵 체크인
          </span>
          <span style="font-size: 0.66rem; color: #94a3b8;">터치 즉시 기록 & 보상 적립</span>
        </div>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(95px, 1fr)); gap: 6px;">
          <button class="btn-action rpg-quick-btn" style="font-size: 0.74rem; padding: 7px 4px; display: flex; flex-direction: column; align-items: center; gap: 3px; border-color: rgba(56, 189, 248, 0.3); color: #e2e8f0; background: rgba(56, 189, 248, 0.05);" onclick="fitnessQuickCheckin('water', event)">
            <span style="font-size: 1.05rem;">💧</span>
            <span>물 1잔 (+250ml)</span>
          </button>
          <button class="btn-action rpg-quick-btn" style="font-size: 0.74rem; padding: 7px 4px; display: flex; flex-direction: column; align-items: center; gap: 3px; border-color: rgba(167, 139, 250, 0.3); color: #e2e8f0; background: rgba(167, 139, 250, 0.05);" onclick="fitnessQuickCheckin('weight', event)">
            <span style="font-size: 1.05rem;">⚖️</span>
            <span>체중 기록</span>
          </button>
          <button class="btn-action rpg-quick-btn" style="font-size: 0.74rem; padding: 7px 4px; display: flex; flex-direction: column; align-items: center; gap: 3px; border-color: rgba(52, 211, 153, 0.3); color: #e2e8f0; background: rgba(52, 211, 153, 0.05);" onclick="fitnessQuickCheckin('pullup', event)">
            <span style="font-size: 1.05rem;">💪</span>
            <span>턱걸이 (+1세트)</span>
          </button>
          <button class="btn-action rpg-quick-btn" style="font-size: 0.74rem; padding: 7px 4px; display: flex; flex-direction: column; align-items: center; gap: 3px; border-color: rgba(251, 191, 36, 0.3); color: #e2e8f0; background: rgba(251, 191, 36, 0.05);" onclick="fitnessQuickCheckin('reading', event)">
            <span style="font-size: 1.05rem;">📖</span>
            <span>독서 15쪽</span>
          </button>
          <button class="btn-action rpg-quick-btn" style="font-size: 0.74rem; padding: 7px 4px; display: flex; flex-direction: column; align-items: center; gap: 3px; border-color: rgba(244, 114, 182, 0.3); color: #e2e8f0; background: rgba(244, 114, 182, 0.05);" onclick="fitnessQuickCheckin('pill', event)">
            <span style="font-size: 1.05rem;">💊</span>
            <span>영양제 섭취</span>
          </button>
        </div>
      </div>

      <!-- Hexagonal Radar Stats -->
      ${rpg.radar_stats ? fitnessRenderRadarChart(rpg.radar_stats) : ''}

      <!-- Biorhythm Condition Banner -->
      <div style="background: rgba(139, 92, 246, 0.08); border: 1px solid rgba(139, 92, 246, 0.25); border-radius: 10px; padding: 10px 14px; margin-bottom: 14px; display: flex; flex-direction: column; gap: 6px;">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <div style="display: flex; align-items: center; gap: 6px;">
            <span style="font-size: 0.95rem;">⚡</span>
            <strong style="color: #f1f5f9; font-size: 0.86rem;">바이오리듬 컨디션</strong>
            <span style="font-size: 0.72rem; color: #a78bfa; background: rgba(139, 92, 246, 0.15); padding: 1px 6px; border-radius: 4px;">${fitnessEscape(bioAdvice.mode || (shift + ' 모드'))}</span>
          </div>
          <div style="display: flex; align-items: center; gap: 6px;">
            <span style="display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: ${bio.score >= 85 ? '#34d399' : bio.score >= 75 ? '#38bdf8' : '#fbbf24'}; box-shadow: 0 0 8px ${bio.score >= 85 ? '#34d399' : bio.score >= 75 ? '#38bdf8' : '#fbbf24'}; animation: hermesPulse 2.4s infinite ease-in-out;"></span>
            <span style="font-size: 0.84rem; font-weight: 700; color: ${bio.score >= 85 ? '#34d399' : bio.score >= 75 ? '#38bdf8' : '#fbbf24'};">${bio.score}점</span>
          </div>
        </div>
        <div style="font-size: 0.76rem; color: #cbd5e1; line-height: 1.4;">
          ${fitnessEscape(bioAdvice.recommended_focus || '컨디션에 맞추어 무리하지 않고 일정한 루틴을 유지하세요.')}
        </div>
        <div style="display: flex; flex-wrap: wrap; gap: 10px; font-size: 0.7rem; color: #94a3b8; border-top: 1px dashed rgba(255,255,255,0.08); padding-top: 5px;">
          <span>💤 권장 수면: <strong style="color: #e2e8f0;">${fitnessEscape(bioAdvice.optimal_sleep_start || '-')}</strong></span>
          <span>💧 수분: <strong style="color: #e2e8f0;">${fitnessEscape(bioAdvice.hydration_target || '1.8L')}</strong></span>
          ${bio.recorded_sleep ? `<span>실측 수면: <strong style="color: #a78bfa;">${bio.recorded_sleep}h</strong></span>` : ''}
          ${bio.recorded_fatigue ? `<span>피로도: <strong style="color: #a78bfa;">${bio.recorded_fatigue}/5</strong></span>` : ''}
          <span>⚠️ 주의: <span style="color: #fca5a5;">${fitnessEscape(bioAdvice.caution || '-')}</span></span>
        </div>
      </div>

      <!-- 2-Column Split: Daily Quests & Goals -->
      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 14px; margin-bottom: 16px;">
        
        <!-- 오늘의 퀘스트 & 주간 도전 퀘스트 -->
        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 14px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
            <strong style="color: #f1f5f9; font-size: 0.94rem; display: flex; align-items: center; gap: 6px;">
              <span>🎯</span> 일일 & 주간 퀘스트
              ${questsSum.completed >= questsSum.total && questsSum.total > 0 ? `
                <span class="rpg-stamp-badge" style="font-size: 0.68rem; font-weight: 800; padding: 2px 7px; border-radius: 6px; background: rgba(245, 158, 11, 0.2); border: 1px solid #fbbf24; color: #fde047; box-shadow: 0 0 10px rgba(251, 191, 36, 0.4);">
                  👑 ALL CLEAR
                </span>
              ` : ''}
            </strong>
            <span style="font-size: 0.74rem; color: #38bdf8; font-weight: 700;">+${questsSum.earned_today_xp} XP (${questsSum.completed} / ${questsSum.total} 완료)</span>
          </div>

          <!-- 일간 & 주간 남은 시간 시각화 타이머 바 -->
          <div style="background: rgba(15, 23, 42, 0.45); border: 1px solid rgba(255,255,255,0.06); border-radius: 8px; padding: 7px 10px; margin-bottom: 10px; display: flex; flex-direction: column; gap: 6px;">
            <div>
              <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.68rem; margin-bottom: 3px;">
                <span style="color: #94a3b8; display: flex; align-items: center; gap: 4px;">
                  <span>☀️</span> 오늘 마감까지: <strong id="rpg-day-remain-text" style="color: #38bdf8;">계산 중...</strong>
                </span>
                <span id="rpg-day-pct-text" style="color: #64748b;">0%</span>
              </div>
              <div style="width: 100%; height: 4px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden;">
                <div id="rpg-day-remain-bar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #38bdf8, #818cf8); border-radius: 2px; transition: width 0.4s ease;"></div>
              </div>
            </div>
            <div>
              <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.68rem; margin-bottom: 3px;">
                <span style="color: #94a3b8; display: flex; align-items: center; gap: 4px;">
                  <span>🗓️</span> 이번 주 마감까지: <strong id="rpg-week-remain-text" style="color: #a78bfa;">계산 중...</strong>
                </span>
                <span id="rpg-week-pct-text" style="color: #64748b;">0%</span>
              </div>
              <div style="width: 100%; height: 4px; background: rgba(255,255,255,0.06); border-radius: 2px; overflow: hidden;">
                <div id="rpg-week-remain-bar" style="width: 0%; height: 100%; background: linear-gradient(90deg, #a78bfa, #f43f5e); border-radius: 2px; transition: width 0.4s ease;"></div>
              </div>
            </div>
          </div>
          
          <!-- 일일 퀘스트 목록 -->
          <div style="display: flex; flex-direction: column; gap: 7px; margin-bottom: 12px;">
            ${questsSum.quests.map(q => `
              <div style="display: flex; align-items: center; justify-content: space-between; background: ${q.is_completed ? 'rgba(56, 189, 248, 0.06)' : 'rgba(255,255,255,0.03)'}; border: 1px solid ${q.is_completed ? 'rgba(56, 189, 248, 0.25)' : 'rgba(255,255,255,0.05)'}; border-radius: 8px; padding: 8px 10px; transition: all 0.35s ease; ${q.is_completed ? 'transform: translateX(4px); opacity: 0.75;' : ''}">
                <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; flex: 1; margin: 0;">
                  <input type="checkbox" ${q.is_completed ? 'checked' : ''} onchange="fitnessCompleteQuest(${q.id}, event)" style="accent-color: #38bdf8; width: 16px; height: 16px; transition: transform 0.2s ease;">
                  <span style="font-size: 0.84rem; color: ${q.is_completed ? '#94a3b8' : '#e2e8f0'}; ${q.is_completed ? 'text-decoration: line-through;' : ''}">${fitnessEscape(q.title)}</span>
                </label>
                <div style="display: flex; align-items: center; gap: 6px; font-size: 0.74rem;">
                  <span style="color: #38bdf8; font-weight: 700;">+${q.xp_reward} XP</span>
                  <span style="color: #fbbf24; font-weight: 600;">+${q.coin_reward} M</span>
                </div>
              </div>
            `).join('')}
          </div>

          <!-- 주간 도전 퀘스트 -->
          ${(questsSum.weekly_quests && questsSum.weekly_quests.length) ? `
            <div style="border-top: 1px solid rgba(255,255,255,0.08); padding-top: 10px;">
              <div style="font-size: 0.78rem; font-weight: 700; color: #a78bfa; margin-bottom: 8px; display: flex; align-items: center; justify-content: space-between;">
                <div style="display: flex; align-items: center; gap: 4px;">
                  <span>⚔️</span> 주간 도전 과제 (대형 보너스)
                </div>
                <span style="font-size: 0.68rem; color: #94a3b8;">원클릭 진척도 갱신</span>
              </div>
              <div style="display: flex; flex-direction: column; gap: 6px;">
                ${questsSum.weekly_quests.map(w => {
                  const targetNum = w.target_count || (w.title.includes('5시간') ? 5 : (w.title.includes('3회') || w.title.includes('3편')) ? 3 : 1);
                  const currentNum = w.is_completed ? targetNum : Math.min(targetNum, (w.current_count || 0));
                  const pct = Math.min(100, Math.round((currentNum / targetNum) * 100));
                  return `
                  <div style="background: ${w.is_completed ? 'rgba(167, 139, 250, 0.08)' : 'rgba(255,255,255,0.02)'}; border: 1px solid ${w.is_completed ? 'rgba(167, 139, 250, 0.3)' : 'rgba(255,255,255,0.05)'}; border-radius: 8px; padding: 7px 10px; transition: all 0.35s ease; ${w.is_completed ? 'transform: translateX(4px); opacity: 0.75;' : ''}">
                    <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 4px;">
                      <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; flex: 1; margin: 0;">
                        <input type="checkbox" ${w.is_completed ? 'checked' : ''} onchange="fitnessCompleteQuest(${w.id}, event)" style="accent-color: #a78bfa; width: 15px; height: 15px;">
                        <span style="font-size: 0.82rem; font-weight: 600; color: ${w.is_completed ? '#94a3b8' : '#e2e8f0'}; ${w.is_completed ? 'text-decoration: line-through;' : ''}">${fitnessEscape(w.title)}</span>
                      </label>
                      <div style="display: flex; align-items: center; gap: 6px; font-size: 0.72rem;">
                        <span style="color: #c4b5fd; font-weight: 700;">+${w.xp_reward} XP</span>
                        <span style="color: #fbbf24; font-weight: 600;">+${w.coin_reward} M</span>
                      </div>
                    </div>
                    <div style="display: flex; align-items: center; gap: 8px; font-size: 0.68rem; color: #94a3b8;">
                      <div style="flex: 1; height: 5px; background: rgba(255,255,255,0.06); border-radius: 3px; overflow: hidden;">
                        <div style="width: ${pct}%; height: 100%; background: linear-gradient(90deg, #a78bfa, #38bdf8); border-radius: 3px; transition: width 0.4s ease;"></div>
                      </div>
                      <span id="rpg-quest-val-${w.id}" style="font-weight: 600; color: ${w.is_completed ? '#34d399' : '#cbd5e1'}; transition: all 0.3s ease;">${currentNum} / ${targetNum} (${pct}%)</span>
                      ${!w.is_completed && targetNum > 1 ? `
                        <div style="display: flex; align-items: center; gap: 3px; margin-left: 2px;">
                          <button class="btn-action" style="font-size: 0.62rem; padding: 1px 5px; border-color: rgba(248, 113, 113, 0.3); color: #fca5a5;" title="1회 감소" onclick="fitnessStepQuest(${w.id}, -1, event)">-1</button>
                          <button class="btn-action" style="font-size: 0.62rem; padding: 1px 6px; border-color: rgba(167, 139, 250, 0.4); color: #c4b5fd; font-weight: 700;" title="1회 추가 달성" onclick="fitnessStepQuest(${w.id}, 1, event)">+1회</button>
                        </div>
                      ` : ''}
                    </div>
                  </div>
                `;}).join('')}
              </div>
            </div>
          ` : ''}
        </div>

      </div>

      <!-- Past Comparison & Shop Grid -->
      <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(310px, 1fr)); gap: 14px;">
        
        <!-- 과거의 나와 비교 -->
        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 14px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
            <strong style="color: #f1f5f9; font-size: 0.94rem; display: flex; align-items: center; gap: 6px;">
              <span>📈</span> ${fitnessEscape(comp.title)}
            </strong>
            <span style="font-size: 0.72rem; color: #a78bfa; font-weight: 600;">${fitnessTrendLabel(rpg.growth_history)}</span>
          </div>

          <!-- 지표별 인터랙티브 탭 버튼 -->
          <div style="display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 10px;">
            <button class="rpg-growth-btn btn-action" data-metric="weight" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'weight' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('weight')">체중</button>
            <button class="rpg-growth-btn btn-action" data-metric="pullup_reps" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'pullup_reps' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('pullup_reps')">턱걸이</button>
            <button class="rpg-growth-btn btn-action" data-metric="running_5k_mins" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'running_5k_mins' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('running_5k_mins')">5km러닝</button>
            <button class="rpg-growth-btn btn-action" data-metric="monthly_study_hours" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'monthly_study_hours' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('monthly_study_hours')">공부</button>
            <button class="rpg-growth-btn btn-action" data-metric="invest_principal_krw" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'invest_principal_krw' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('invest_principal_krw')">투자원금</button>
            <button class="rpg-growth-btn btn-action" data-metric="cumulative_books" style="font-size: 0.7rem; padding: 2px 7px; ${activeGrowthMetric === 'cumulative_books' ? 'background: rgba(167, 139, 250, 0.25); border-color: #a78bfa; color: #f1f5f9; font-weight: 700;' : 'background: rgba(255,255,255,0.04); border-color: rgba(255,255,255,0.08); color: #94a3b8;'}" onclick="fitnessSelectGrowthMetric('cumulative_books')">독서</button>
          </div>

          <!-- 시각화 SVG 그래프 컨테이너 -->
          <div id="rpg-growth-chart-container" style="margin-bottom: 12px;">
            ${fitnessRenderGrowthTrendChart(rpg.growth_history || [], activeGrowthMetric)}
          </div>

          <!-- 지표 요약 리스트 -->
          <div style="display: flex; flex-direction: column; gap: 7px; border-top: 1px dashed rgba(255,255,255,0.08); padding-top: 10px;">
            ${comp.metrics.map(m => `
              <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.82rem; padding: 6px 8px; background: rgba(255,255,255,0.02); border-radius: 6px;">
                <span style="color: #94a3b8;">${fitnessEscape(m.name)}</span>
                <span style="color: #cbd5e1;">${fitnessEscape(m.past)} → <strong>${fitnessEscape(m.current)}</strong></span>
                <span style="color: #34d399; font-weight: 700;">${fitnessEscape(m.diff)}</span>
              </div>
            `).join('')}
          </div>
        </div>

        <!-- 보상은 기록 탭에서 (261212-79: 기본 화면 스크롤 축소) -->
        <div style="background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06); border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 8px;">
          <strong style="color: #f1f5f9; font-size: 0.94rem; display: flex; align-items: center; gap: 6px;">
            <span>🎁</span> 보상 상점
          </strong>
          <div style="font-size: 0.8rem; color: #94a3b8; line-height: 1.5;">보상 ${shopItems.length}개 중 쓸 만한 것만 기록 탭에 모아 두었습니다. 보유 ${prof.coins.toLocaleString()} M.</div>
          <button class="btn-action" style="align-self: flex-start; font-size: 0.76rem; padding: 4px 10px; border-color: rgba(245, 158, 11, 0.45); color: #fbbf24;" onclick="switchFitnessView('analysis')">보상 상점·쿠폰함 열기 →</button>
        </div>
      </div>

      <!-- AI 성장 코치 한 줄 브리핑 -->
      <div style="margin-top: 14px; background: linear-gradient(90deg, rgba(56, 189, 248, 0.08) 0%, rgba(139, 92, 246, 0.08) 100%); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 10px; padding: 12px 14px; display: flex; align-items: center; justify-content: space-between; gap: 12px;">
        <div style="display: flex; align-items: center; gap: 10px;">
          <span style="font-size: 1.4rem;">🤖</span>
          <div>
            <div style="font-size: 0.74rem; font-weight: 700; color: #38bdf8; letter-spacing: 0.04em;">AI 성장 코치 한 줄 조언</div>
            <div style="font-size: 0.84rem; color: #f1f5f9; margin-top: 2px;">
              ${rpg.shift_today === '야간' 
                ? '야간 근무 시기에는 고중량 증량보다 충분한 수분 섭취와 비번 날의 수면 회복에 집중하는 것이 장기 성장의 핵심입니다.'
                : (rpg.shift_today === '비번' || rpg.shift_today === '휴무')
                ? '회복 주기입니다. 가벼운 유산소 러닝과 전공 공부에 1시간을 투자하면 주간 퀘스트를 수월하게 완결할 수 있습니다.'
                : '주간 근무일입니다. 퇴근 후 정해진 헬스 루틴과 15쪽 독서를 마치면 오늘 퀘스트를 모두 완수할 수 있습니다.'}
            </div>
          </div>
        </div>
        <button class="btn-action" style="font-size: 0.72rem; padding: 4px 8px; flex-shrink: 0; border-color: rgba(56, 189, 248, 0.4); color: #38bdf8;" onclick="loadFitness()">조언 갱신</button>
      </div>

    </section>
  `;
}

function fitnessShowRewardFx(btnEl, xp, coins) {
  try {
    const fx = document.createElement('div');
    fx.style.position = 'fixed';
    fx.style.zIndex = '9999';
    fx.style.pointerEvents = 'none';
    fx.style.fontWeight = '800';
    fx.style.fontSize = '0.92rem';
    fx.style.color = '#38bdf8';
    fx.style.textShadow = '0 2px 8px rgba(0,0,0,0.8), 0 0 12px rgba(56,189,248,0.6)';
    fx.style.transition = 'all 0.9s cubic-bezier(0.1, 0.8, 0.2, 1)';
    fx.innerHTML = `✨ +${xp} XP <span style="color:#fbbf24; margin-left:4px;">+${coins} M</span>`;

    let originX = window.innerWidth / 2;
    let originY = window.innerHeight * 0.4;

    if (btnEl) {
      const rect = btnEl.getBoundingClientRect();
      originX = rect.left + rect.width / 2;
      originY = rect.top;
      fx.style.left = `${originX - 40}px`;
      fx.style.top = `${originY - 10}px`;
    } else {
      fx.style.left = '50%';
      fx.style.top = '40%';
      fx.style.transform = 'translate(-50%, -50%)';
    }

    document.body.appendChild(fx);

    requestAnimationFrame(() => {
      fx.style.transform = 'translateY(-36px) scale(1.15)';
      fx.style.opacity = '0';
    });

    // 축하 컬러 팡파르 마이크로 파티클 생성 (6개)
    const colors = ['#38bdf8', '#a78bfa', '#fbbf24', '#34d399', '#f43f5e', '#ffffff'];
    for (let i = 0; i < 6; i++) {
      const p = document.createElement('div');
      p.style.position = 'fixed';
      p.style.zIndex = '9998';
      p.style.pointerEvents = 'none';
      p.style.width = '6px';
      p.style.height = '6px';
      p.style.borderRadius = i % 2 === 0 ? '50%' : '2px';
      p.style.backgroundColor = colors[i % colors.length];
      p.style.left = `${originX}px`;
      p.style.top = `${originY}px`;
      p.style.transition = 'all 0.65s cubic-bezier(0.2, 0.9, 0.3, 1)';
      document.body.appendChild(p);

      const angle = (i * (360 / 6) + Math.random() * 25) * (Math.PI / 180);
      const dist = 28 + Math.random() * 22;
      const tx = Math.cos(angle) * dist;
      const ty = Math.sin(angle) * dist - 12;

      requestAnimationFrame(() => {
        p.style.transform = `translate(${tx}px, ${ty}px) scale(0)`;
        p.style.opacity = '0';
      });

      setTimeout(() => p.remove(), 700);
    }

    setTimeout(() => fx.remove(), 950);
  } catch (e) {
    console.warn('Reward FX skipped', e);
  }
}

async function fitnessCompleteQuest(questId, event) {
  const triggerEl = event?.target;
  const labelEl = triggerEl?.closest('label');
  const checkbox = labelEl?.querySelector('input[type="checkbox"]');
  const isMarkingDone = checkbox ? checkbox.checked : true;
  const endpoint = isMarkingDone ? '/api/fitness/rpg/quest/complete' : '/api/fitness/rpg/quest/uncomplete';

  try {
    const res = await fitnessRequest(endpoint, { quest_id: questId });
    if (res.status === 'success') {
      if (isMarkingDone) {
        fitnessShowRewardFx(triggerEl, res.xp_gained || 50, res.coins_gained || 10);
        if (res.leveled_up) {
          fitnessShowToast(`👑 <strong>LEVEL UP!</strong> Lv. ${res.level} 달성! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'levelup');
        } else {
          fitnessShowToast(`✨ 퀘스트 완료! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'success');
        }
      } else {
        fitnessShowToast(`↩️ 퀘스트 취소 완료 (XP/코인 원상 복구)`, 'info');
      }
      setTimeout(() => loadFitness(), 400);
    } else {
      fitnessShowToast(res.message || (isMarkingDone ? '퀘스트를 완료하지 못했습니다.' : '퀘스트를 취소하지 못했습니다.'), 'error');
      if (checkbox) checkbox.checked = !isMarkingDone;
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
    if (checkbox) checkbox.checked = !isMarkingDone;
  }
}

async function fitnessStepQuest(questId, step, event) {
  const triggerEl = event?.target;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/quest/step', { quest_id: questId, step: step });
    if (res.status === 'success') {
      fitnessShowRewardFx(triggerEl, res.xp_gained || 50, res.coins_gained || 10);
      if (res.leveled_up) {
        fitnessShowToast(`👑 <strong>LEVEL UP!</strong> Lv. ${res.level} 달성! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'levelup');
      } else {
        fitnessShowToast(`🎉 주간 과제 완수! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'success');
      }
      setTimeout(() => loadFitness(), 400);
    } else if (res.status === 'progress_updated') {
      const valEl = document.getElementById(`rpg-quest-val-${questId}`);
      if (valEl) {
        valEl.classList.remove('rpg-pop-active');
        void valEl.offsetWidth;
        valEl.classList.add('rpg-pop-active');
      }
      fitnessShowToast(`🎯 진척도 반영: ${res.current_count} / ${res.target_count} 회`, 'info');
      setTimeout(() => loadFitness(), 300);
    } else {
      fitnessShowToast(res.message || '진척도를 반영하지 못했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

async function fitnessPurchaseShopItem(itemId, event) {
  const triggerEl = event?.target;
  if (!confirm('이 보상을 교환하시겠습니까? 마일리지가 차감됩니다.')) return;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/shop/purchase', { item_id: itemId });
    if (res.status === 'success') {
      fitnessShowRewardFx(triggerEl, 0, -res.cost_coins || 0);

      // 상점에서 인벤토리로 골드 코인이 날아가는 듯한 미니 비주얼 연출
      const invBox = document.getElementById('rpg-inventory-box');
      if (invBox) {
        invBox.style.boxShadow = '0 0 16px rgba(251, 191, 36, 0.6)';
        invBox.style.borderColor = '#fbbf24';
        setTimeout(() => {
          invBox.style.boxShadow = '';
          invBox.style.borderColor = '';
        }, 1200);
      }

      fitnessShowToast(`🎁 [${fitnessEscape(res.item_name)}] 교환 완료! 쿠폰함에 보관되었습니다.`, 'success');
      setTimeout(() => loadFitness(), 450);
    } else {
      fitnessShowToast(res.message || '교환하지 못했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

async function fitnessUseCoupon(purchaseId) {
  if (!confirm('이 보상을 사용하시겠습니까?')) return;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/coupon/use', { purchase_id: purchaseId });
    if (res.status === 'success') {
      fitnessShowToast(`🎟️ [${fitnessEscape(res.item_name || '보상')}] 쿠폰 사용 완료! 고생하셨습니다.`, 'success');
      setTimeout(() => loadFitness(), 400);
    } else {
      fitnessShowToast(res.message || '쿠폰 사용에 실패했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

async function fitnessUnuseCoupon(purchaseId) {
  if (!confirm('이 보상의 사용을 취소하고 다시 보유 상태로 되돌리시겠습니까?')) return;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/coupon/unuse', { purchase_id: purchaseId });
    if (res.status === 'success') {
      fitnessShowToast(`↩️ [${fitnessEscape(res.item_name || '보상')}] 쿠폰 사용이 취소되어 다시 보관되었습니다.`, 'info');
      setTimeout(() => loadFitness(), 400);
    } else {
      fitnessShowToast(res.message || '쿠폰 사용 취소에 실패했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}


function openCreateGoalModal() {
  document.getElementById('life-goal-modal')?.remove();
  const html = `
    <div id="life-goal-modal" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeCreateGoalModal()">
      <section class="fitness-program-sheet" role="dialog" aria-modal="true" style="max-width: 440px;">
        <div class="fitness-sheet-heading">
          <div>
            <span class="fitness-badge" style="background: rgba(139, 92, 246, 0.2); color: #c4b5fd;">HERMES LIFE</span>
            <h2>새로운 성장 목표 만들기</h2>
          </div>
          <button class="btn-action" onclick="closeCreateGoalModal()">닫기</button>
        </div>
        <p style="font-size: 0.8rem; color: #94a3b8; margin-bottom: 14px;">수치와 기한을 정해 나만의 도전 목표를 등록합니다.</p>
        <div style="display: flex; flex-direction: column; gap: 10px;">
          <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
            목표 이름
            <input id="life-goal-title" type="text" placeholder="예: 목표 체중 70kg, 턱걸이 15개" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff;">
          </label>
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px;">
            <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
              성장 영역
              <select id="life-goal-category" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff;">
                <option value="health">❤️ 건강</option>
                <option value="workout">💪 운동</option>
                <option value="study">🎓 공부</option>
                <option value="invest">💰 자산</option>
                <option value="book">📚 독서</option>
                <option value="life">🏡 생활</option>
              </select>
            </label>
            <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
              단위
              <input id="life-goal-unit" type="text" placeholder="kg, 개, km, 쪽, 시간" value="kg" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff;">
            </label>
          </div>
          <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 6px;">
            <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem; color: #cbd5e1;">
              시작 수치
              <input id="life-goal-start" type="number" step="0.1" value="0" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 8px; color: #fff;">
            </label>
            <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem; color: #cbd5e1;">
              현재 수치
              <input id="life-goal-current" type="number" step="0.1" value="0" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 8px; color: #fff;">
            </label>
            <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem; color: #cbd5e1;">
              목표 수치
              <input id="life-goal-target" type="number" step="0.1" value="100" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 6px 8px; color: #fff;">
            </label>
          </div>
          <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
            목표 기한
            <input id="life-goal-date" type="date" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff;">
          </label>
          <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
            진행 데이터 출처
            <select id="life-goal-source" onchange="fitnessGoalTrackingSourceChanged()" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff;">
              <option value="manual">직접 입력</option>
              <option value="body_weight">건강 탭의 체중 기록</option>
              <option value="running_distance">러닝 기록의 누적 거리</option>
              <option value="exercise_squat">근력운동의 스쿼트 최고 중량</option>
              <option value="exercise_bench_press">근력운동의 벤치프레스 최고 중량</option>
              <option value="exercise_deadlift">근력운동의 데드리프트 최고 중량</option>
              <option value="exercise_pull_up">근력운동의 턱걸이 최고 반복</option>
            </select>
            <small id="life-goal-source-help" style="color:#94a3b8;">직접 입력한 현재 수치를 사용합니다.</small>
          </label>
          <label style="display: flex; flex-direction: column; gap: 4px; font-size: 0.82rem; color: #cbd5e1;">
            목표 각오 / 메모 (단기 성취가 아닌 장기 지향점 등)
            <textarea id="life-goal-memo" rows="2" placeholder="예: 매월 적립 지속, 단기 등락에 일희일비하지 않는 장기 복리" style="background: rgba(15,23,42,0.8); border: 1px solid rgba(255,255,255,0.15); border-radius: 6px; padding: 8px 10px; color: #fff; font-size: 0.8rem; resize: vertical;"></textarea>
          </label>
        </div>
        <div class="fitness-actions" style="margin-top: 16px;">
          <button class="btn-primary" onclick="submitCreateGoalModal()">목표 등록하기</button>
          <button class="btn-action" onclick="closeCreateGoalModal()">취소</button>
        </div>
      </section>
    </div>
  `;
  document.body.insertAdjacentHTML('beforeend', html);
  document.getElementById('life-goal-title')?.focus();
}

function closeCreateGoalModal() {
  document.getElementById('life-goal-modal')?.remove();
}

function closeGoalDetail() { document.getElementById('life-goal-detail')?.remove(); }

function openGoalDetail(goalId) {
  const gList = (fitnessData?.life_rpg?.goals || window._cachedFitnessData?.life_rpg?.goals || []);
  const goal = gList.find(item => Number(item.id) === Number(goalId));
  if (!goal) return;
  document.getElementById('life-goal-detail')?.remove();
  const current = Number(goal.current_val), target = Number(goal.target_val), start = Number(goal.start_val);
  const remaining = target >= start ? Math.max(0, Math.round((target - current) * 100) / 100) : Math.max(0, Math.round((current - target) * 100) / 100);
  const stages = [
    { name: '시작 및 입문', pct: 10 },
    { name: '성장 단계 1', pct: 25 },
    { name: '성장 단계 2', pct: 50 },
    { name: '성장 단계 3', pct: 75 },
    { name: '최종 목표 달성', pct: 100 }
  ];
  const milestones = stages.map(st => {
    const value = Math.round((start + (target - start) * st.pct / 100) * 100) / 100;
    const isMet = Number(goal.progress_pct) >= st.pct;
    return `<li style="display:flex; justify-content:space-between; align-items:center; padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.04); color:${isMet ? '#34d399' : '#94a3b8'};">
      <span>${isMet ? '✅' : '⚪'} <strong>${st.name}</strong> (${st.pct}%)</span>
      <span>${value}${fitnessEscape(goal.unit)}</span>
    </li>`;
  }).join('');
  const sourceRecordedAt = goal.source_recorded_at ? fitnessDate(goal.source_recorded_at) : '실제 기록 없음';
  const sourceSummary = goal.source_record_summary || (goal.auto_tracked ? '실제 기록 자동 연동' : '직접 입력');
  const html = `<div id="life-goal-detail" class="fitness-sheet-backdrop" role="presentation" onclick="if(event.target===this)closeGoalDetail()">
    <section class="fitness-program-sheet" role="dialog" aria-modal="true" style="max-width:480px;">
      <div class="fitness-sheet-heading">
        <div>
          <span class="fitness-badge" style="background:rgba(56,189,248,0.2); color:#38bdf8;">장기 목표 · 성장 여정</span>
          <h2 style="margin-top:4px;">🎯 ${fitnessEscape(goal.title)}</h2>
        </div>
        <button class="btn-action" onclick="closeGoalDetail()">닫기</button>
      </div>

      <div style="display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin:14px 0; background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.06); border-radius:8px; padding:12px; text-align:center;">
        <div>
          <small style="color:#94a3b8;">현재 수치</small>
          <strong style="display:block; font-size:1.25rem; color:#f8fafc; margin-top:2px;">${current} <span style="font-size:0.8rem; font-weight:normal; color:#94a3b8;">/ ${target}${fitnessEscape(goal.unit)}</span></strong>
        </div>
        <div>
          <small style="color:#94a3b8;">남은 격차</small>
          <strong style="display:block; font-size:1.25rem; color:#38bdf8; margin-top:2px;">${remaining}${fitnessEscape(goal.unit)}</strong>
        </div>
        <div>
          <small style="color:#94a3b8;">달성률</small>
          <strong style="display:block; font-size:1.25rem; color:#a78bfa; margin-top:2px;">${goal.progress_pct}%</strong>
        </div>
      </div>

      <div style="background:rgba(56,189,248,0.06); border:1px solid rgba(56,189,248,0.2); border-radius:6px; padding:8px 10px; margin-bottom:14px; font-size:0.75rem; color:#bae6fd;">
        <div>⚡ 데이터 출처: <strong>${fitnessEscape(goal.source_label || '직접 입력')}</strong></div>
        <div style="margin-top:4px; color:#94a3b8;">${fitnessEscape(sourceSummary)} · 마지막 반영 ${fitnessEscape(sourceRecordedAt)}</div>
      </div>

      <div style="border-top:1px solid rgba(255,255,255,0.08); padding-top:12px; margin-bottom:14px;">
        <strong style="font-size:0.88rem; color:#f1f5f9; display:flex; align-items:center; gap:6px; margin-bottom:8px;">
          <span>🗺️</span> 성장 여정 마일스톤
        </strong>
        <ul style="list-style:none; padding:0; margin:0; font-size:0.8rem;">
          ${milestones}
        </ul>
      </div>

      <div style="background:rgba(245,158,11,0.08); border:1px solid rgba(245,158,11,0.25); border-radius:8px; padding:10px 12px; margin-bottom:14px; display:flex; justify-content:space-around; text-align:center;">
        <div>
          <small style="color:#fbbf24;">성장 경험치</small>
          <strong style="display:block; font-size:1.15rem; color:#f8fafc; margin-top:2px;">+${goal.reward_xp || 500} XP</strong>
        </div>
        <div style="border-left:1px dashed rgba(245,158,11,0.3); padding-left:16px;">
          <small style="color:#fbbf24;">보상 코인</small>
          <strong style="display:block; font-size:1.15rem; color:#f8fafc; margin-top:2px;">+${goal.reward_coins || 250} 🪙</strong>
        </div>
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px;">
        <label style="font-size:0.8rem; color:#cbd5e1;">현재 수치 ${goal.auto_tracked ? '<span style="font-size:0.68rem; color:#38bdf8;">(자동 연동)</span>' : ''}
          <input id="goal-detail-current" type="number" min="0" max="1000000" step="0.1" value="${current}" ${goal.auto_tracked ? 'disabled' : ''} style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px;">
        </label>
        <label style="font-size:0.8rem; color:#cbd5e1;">목표 수치
          <input id="goal-detail-target" type="number" min="0" max="1000000" step="0.1" value="${target}" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px;">
        </label>
      </div>
      <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:8px;">
        <label style="font-size:0.8rem; color:#cbd5e1;">단위
          <input id="goal-detail-unit" maxlength="20" value="${fitnessEscape(goal.unit || '')}" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px;">
        </label>
        <label style="font-size:0.8rem; color:#cbd5e1;">기한
          <input id="goal-detail-date" type="date" value="${fitnessEscape(goal.target_date || '')}" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px;">
        </label>
      </div>
      <label style="display:block; margin-top:8px; font-size:0.8rem; color:#cbd5e1;">목표 이름
        <input id="goal-detail-title" maxlength="120" value="${fitnessEscape(goal.title)}" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px;">
      </label>
      <label style="display:block; margin-top:8px; font-size:0.8rem; color:#cbd5e1;">메모 및 각오
        <textarea id="goal-detail-memo" rows="2" style="background:rgba(15,23,42,0.8); border:1px solid rgba(255,255,255,0.15); border-radius:6px; padding:6px 8px; color:#fff; width:100%; margin-top:4px; font-size:0.8rem;">${fitnessEscape(goal.memo || '')}</textarea>
      </label>
      <div class="fitness-actions" style="margin-top:14px; display:flex; justify-content:space-between; align-items:center;">
        <button class="btn-primary" onclick="saveGoalDetail(${goal.id})">설정 저장</button>
        <div style="display:flex; align-items:center; gap:6px;">
          <button class="btn-action" style="color:#f87171; border-color:rgba(239,68,68,0.35);" onclick="deleteGoalItem(${goal.id}, '${fitnessEscape(goal.title)}')">목표 삭제</button>
          <button class="btn-action" onclick="closeGoalDetail()">취소</button>
        </div>
      </div>
    </section>
  </div>`;
  document.body.insertAdjacentHTML('beforeend', html);
}

async function deleteGoalItem(goalId, title) {
  if (!confirm(`'${title}' 목표를 정말 삭제하시겠습니까?`)) return;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals/delete', { goal_id: goalId });
    if (res.status !== 'success') throw new Error(res.message || '삭제하지 못했습니다.');
    closeGoalDetail();
    await loadFitness();
    if (typeof window.renderHomeQuestsAndGrowth === 'function') {
      await window.renderHomeQuestsAndGrowth();
    }
    fitnessShowToast(`🗑️ '${title}' 목표를 삭제했습니다.`, 'info');
  } catch(e) {
    alert(e.message);
  }
}

async function saveGoalDetail(goalId) {
  const gList = (fitnessData?.life_rpg?.goals || window._cachedFitnessData?.life_rpg?.goals || []);
  const goal = gList.find(item => Number(item.id) === Number(goalId));
  if (!goal) return;
  const target_val = Number(document.getElementById('goal-detail-target')?.value);
  if (!Number.isFinite(target_val) || target_val < 0) { alert('목표 수치를 확인해 주세요.'); return; }
  const current_val = document.getElementById('goal-detail-current')?.value;
  const unit = document.getElementById('goal-detail-unit')?.value.trim() || goal.unit;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals/edit', {
      goal_id: goalId,
      title: document.getElementById('goal-detail-title')?.value.trim(),
      category: goal.category,
      unit: unit,
      current_val: current_val !== undefined ? Number(current_val) : undefined,
      target_val,
      target_date: document.getElementById('goal-detail-date')?.value || '',
      memo: document.getElementById('goal-detail-memo')?.value.trim() || ''
    });
    if (res.status !== 'success') throw new Error(res.message || '저장하지 못했습니다.');
    closeGoalDetail();
    await loadFitness();
    if (typeof window.renderHomeQuestsAndGrowth === 'function') {
      await window.renderHomeQuestsAndGrowth();
    }
    fitnessShowToast('목표 설정을 저장했습니다.', 'success');
  } catch (e) { alert(e.message); }
}

function fitnessGoalTrackingSourceChanged() {
  const source = document.getElementById('life-goal-source')?.value || 'manual';
  const automatic = source !== 'manual';
  const units = {body_weight:'kg',running_distance:'km',exercise_squat:'kg',exercise_bench_press:'kg',exercise_deadlift:'kg',exercise_pull_up:'개'};
  const unit = document.getElementById('life-goal-unit');
  if (automatic && unit && units[source]) unit.value = units[source];
  for (const id of ['life-goal-start', 'life-goal-current']) {
    const input = document.getElementById(id);
    if (input) input.disabled = automatic;
  }
  const help = document.getElementById('life-goal-source-help');
  if (help) help.textContent = automatic
    ? '시작값과 현재값은 실제 기록에서 자동으로 가져옵니다.'
    : '직접 입력한 현재 수치를 사용합니다.';
}

async function quickEditGoalMemo(goalId, title, currentMemo) {
  const newMemo = prompt(`[${title}]\n목표 각오 및 장기 메모를 입력해 주세요:`, currentMemo || '');
  if (newMemo === null) return;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals/memo', {
      goal_id: goalId,
      memo: newMemo
    });
    if (res.status === 'success') {
      fitnessShowToast(`📝 [${title}] 메모가 저장되었습니다.`, 'success');
      await loadFitness();
    } else {
      fitnessShowToast(res.message || '메모 저장에 실패했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

async function submitCreateGoalModal() {
  const title = document.getElementById('life-goal-title')?.value.trim();
  if (!title) {
    alert('목표 이름을 입력해 주세요.');
    return;
  }
  const category = document.getElementById('life-goal-category')?.value || 'health';
  const tracking_source = document.getElementById('life-goal-source')?.value || 'manual';
  const unit = document.getElementById('life-goal-unit')?.value.trim() || '';
  const start_val = parseFloat(document.getElementById('life-goal-start')?.value || 0);
  const current_val = parseFloat(document.getElementById('life-goal-current')?.value || start_val);
  const target_val = parseFloat(document.getElementById('life-goal-target')?.value || 0);
  const target_date = document.getElementById('life-goal-date')?.value || '';
  const memo = document.getElementById('life-goal-memo')?.value.trim() || '';

  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals', {
      title, category, unit, start_val, current_val, target_val, target_date, memo, tracking_source
    });
    if (res.status === 'success') {
      closeCreateGoalModal();
      await loadFitness();
    } else {
      alert(res.message || '목표를 등록하지 못했습니다.');
    }
  } catch(e) {
    alert(e.message);
  }
}


async function fitnessQuickCheckin(type, event) {
  const triggerEl = event?.currentTarget || event?.target;
  try {
    let val = null;
    if (type === 'weight') {
      const input = prompt('오늘 측정한 체중(kg)을 입력해 주세요:', fitnessData?.body_metrics?.latest?.weight_kg || '74.0');
      if (!input) return;
      val = parseFloat(input);
      if (isNaN(val) || val <= 20 || val >= 300) {
        alert('올바른 체중 범위를 입력해 주세요.');
        return;
      }
    }

    const res = await fitnessRequest('/api/fitness/rpg/quick-checkin', { type, val });
    if (res.status === 'success') {
      fitnessShowRewardFx(triggerEl, res.xp_gained || 20, res.coins_gained || 10);
      
      const labels = {
        water: '💧 수분 250ml 섭취',
        weight: `⚖️ 체중 ${val}kg 기록`,
        pullup: '💪 턱걸이 1세트 완료',
        reading: '📖 독서 15쪽 완독',
        pill: '💊 영양제 복용 완료'
      };
      const label = labels[type] || '체크인 완료';
      const questMsg = res.auto_quests && res.auto_quests.length > 0 ? ` (퀘스트 ${res.auto_quests.length}건 달성!)` : '';
      
      if (res.leveled_up) {
        fitnessShowToast(`👑 <strong>LEVEL UP!</strong> Lv. ${res.level} 달성! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'levelup');
      } else {
        fitnessShowToast(`${label}! (+${res.xp_gained} XP, +${res.coins_gained} M)${questMsg}`, 'success');
      }
      setTimeout(() => loadFitness(), 400);
    } else {
      fitnessShowToast(res.error || '체크인 처리에 실패했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

function fitnessShowToast(message, type = 'info') {
  try {
    let container = document.getElementById('fitness-toast-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'fitness-toast-container';
      container.style.cssText = 'position:fixed; top:20px; right:20px; z-index:99999; display:flex; flex-direction:column; gap:8px; pointer-events:none; max-width:320px; width:calc(100% - 40px);';
      document.body.appendChild(container);
    }

    const toast = document.createElement('div');
    const isSuccess = type === 'success';
    const isLevelUp = type === 'levelup';
    const bg = isLevelUp 
      ? 'linear-gradient(135deg, rgba(139,92,246,0.95), rgba(56,189,248,0.95))'
      : isSuccess 
        ? 'rgba(15, 23, 42, 0.95)'
        : 'rgba(30, 41, 59, 0.95)';
    const border = isLevelUp 
      ? '1px solid rgba(255,255,255,0.4)' 
      : isSuccess 
        ? '1px solid rgba(52, 211, 153, 0.4)' 
        : '1px solid rgba(255,255,255,0.15)';

    toast.style.cssText = `background:${bg}; border:${border}; border-radius:10px; padding:10px 14px; color:#f8fafc; font-size:0.82rem; font-weight:600; box-shadow:0 8px 24px rgba(0,0,0,0.5); backdrop-filter:blur(8px); transform:translateX(50px); opacity:0; transition:all 0.25s ease-out; display:flex; align-items:center; gap:8px; line-height:1.4;`;
    toast.innerHTML = message;

    container.appendChild(toast);
    requestAnimationFrame(() => {
      toast.style.transform = 'translateX(0)';
      toast.style.opacity = '1';
    });

    if (isLevelUp) {
      const rpgCard = document.getElementById('fitness-life-rpg-card');
      if (rpgCard) {
        rpgCard.classList.remove('rpg-card-levelup');
        void rpgCard.offsetWidth; // trigger reflow
        rpgCard.classList.add('rpg-card-levelup');
        setTimeout(() => rpgCard.classList.remove('rpg-card-levelup'), 2300);
      }
    }

    setTimeout(() => {
      toast.style.transform = 'translateY(-12px)';
      toast.style.opacity = '0';
      setTimeout(() => toast.remove(), 250);
    }, 2800);
  } catch (e) {
    console.warn('Toast failed', e);
  }
}

async function stepUpdateGoalProgress(goalId, title, currentVal, delta, unit) {
  const newVal = Math.max(0, Math.round((Number(currentVal) + Number(delta)) * 10) / 10);
  fitnessLastUpdatedGoalId = goalId;
  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals/update', { goal_id: goalId, current_val: newVal });
    if (res.status === 'success') {
      if (res.is_completed) {
        fitnessShowToast(`🎉 [${fitnessEscape(title)}] 목표 달성 완료! (+${res.xp_gained} XP, +${res.coins_gained} M)`, 'levelup');
      } else {
        const sign = delta > 0 ? `+${delta}` : `${delta}`;
        fitnessShowToast(`🎯 ${fitnessEscape(title)}: ${newVal}${unit} (${sign})`, 'success');
      }
      await loadFitness();
      setTimeout(() => {
        fitnessLastUpdatedGoalId = null;
      }, 1500);
    } else {
      fitnessShowToast(res.message || '업데이트에 실패했습니다.', 'error');
    }
  } catch(e) {
    fitnessShowToast(e.message, 'error');
  }
}

async function quickUpdateGoalProgress(goalId, title, currentVal, unit) {
  const newValStr = prompt(`[${title}] 현재 수치를 입력해 주세요 (단위: ${unit}):`, currentVal);
  if (newValStr === null) return;
  const newVal = parseFloat(newValStr);
  if (isNaN(newVal)) {
    alert('올바른 숫자를 입력해 주세요.');
    return;
  }
  try {
    const res = await fitnessRequest('/api/fitness/rpg/goals/update', { goal_id: goalId, current_val: newVal });
    if (res.status === 'success') {
      if (res.is_completed) {
        alert(`🎉 축하합니다! [${title}] 목표를 달성했습니다! (+${res.xp_gained} XP, +${res.coins_gained} M)`);
      }
      await loadFitness();
    } else {
      alert(res.message || '업데이트에 실패했습니다.');
    }
  } catch(e) {
    alert(e.message);
  }
}

// 일간 / 주간 남은 시간 동적 계산 및 시각화 게이지 갱신
let fitnessRpgTimeTicker = null;
function updateRpgRemainingTime() {
  const now = new Date();
  
  // 1. 일간 마감 (오늘 자정 23:59:59까지)
  const endOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 23, 59, 59, 999);
  const startOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0, 0);
  const dayTotalMs = endOfDay - startOfDay;
  const dayRemainMs = Math.max(0, endOfDay - now);
  const dayElapsedMs = dayTotalMs - dayRemainMs;
  const dayRemainHours = Math.floor(dayRemainMs / (1000 * 60 * 60));
  const dayRemainMins = Math.floor((dayRemainMs % (1000 * 60 * 60)) / (1000 * 60));
  const dayRemainSecs = Math.floor((dayRemainMs % (1000 * 60)) / 1000);
  const dayProgressPct = Math.min(100, Math.round((dayElapsedMs / dayTotalMs) * 100));

  const dayTextEl = document.getElementById('rpg-day-remain-text');
  const dayPctEl = document.getElementById('rpg-day-pct-text');
  const dayBarEl = document.getElementById('rpg-day-remain-bar');

  if (dayTextEl) {
    dayTextEl.textContent = `${dayRemainHours}시간 ${dayRemainMins}분 ${dayRemainSecs}초 남음`;
  }
  if (dayPctEl) {
    dayPctEl.textContent = `${dayProgressPct}% 경과`;
  }
  if (dayBarEl) {
    dayBarEl.style.width = `${dayProgressPct}%`;
  }

  // 2. 주간 마감 (이번 주 일요일 23:59:59까지, 월요일 시작 기준)
  const dayOfWeek = now.getDay(); // 0(일) ~ 6(토)
  const daysUntilSunday = (7 - dayOfWeek) % 7;
  const endOfWeek = new Date(now.getFullYear(), now.getMonth(), now.getDate() + daysUntilSunday, 23, 59, 59, 999);
  const startOfWeek = new Date(endOfWeek.getTime() - (7 * 24 * 60 * 60 * 1000) + 1);
  const weekTotalMs = endOfWeek - startOfWeek;
  const weekRemainMs = Math.max(0, endOfWeek - now);
  const weekElapsedMs = weekTotalMs - weekRemainMs;
  const weekRemainDays = Math.floor(weekRemainMs / (1000 * 60 * 60 * 24));
  const weekRemainHours = Math.floor((weekRemainMs % (1000 * 60 * 60 * 24)) / (1000 * 60 * 60));
  const weekRemainMins = Math.floor((weekRemainMs % (1000 * 60 * 60)) / (1000 * 60));
  const weekProgressPct = Math.min(100, Math.round((weekElapsedMs / weekTotalMs) * 100));

  const weekTextEl = document.getElementById('rpg-week-remain-text');
  const weekPctEl = document.getElementById('rpg-week-pct-text');
  const weekBarEl = document.getElementById('rpg-week-remain-bar');

  if (weekTextEl) {
    weekTextEl.textContent = `${weekRemainDays}일 ${weekRemainHours}시간 ${weekRemainMins}분 남음`;
  }
  if (weekPctEl) {
    weekPctEl.textContent = `${weekProgressPct}% 경과`;
  }
  if (weekBarEl) {
    weekBarEl.style.width = `${weekProgressPct}%`;
  }
}

function startRpgRemainingTimeTicker() {
  if (fitnessRpgTimeTicker) clearInterval(fitnessRpgTimeTicker);
  updateRpgRemainingTime();
  fitnessRpgTimeTicker = setInterval(updateRpgRemainingTime, 1000);
}
