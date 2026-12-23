/* --- 원문 4518-5022행: 근무 생활(출근 준비물·야간 수면·식사·운동 막대) --- */
/* 261217-123: 출근 준비물 체크, 야간 수면 계획(기상=출근 1시간 전), 식사 시간, 퇴근 후 운동을
   근무표와 함께 시각화(초록 완료 / 주황 남음 / 빨강 놓침 + 수면·식사·운동 시간 막대). */

const WL_DEF_PREP = [
  { id: 'prep_id', name: '사원증·운전면허증', scope: 'work' },
  { id: 'prep_key', name: '열쇠·무전기·손전등', scope: 'work' },
  { id: 'prep_water', name: '물·도시락·간식', scope: 'work' },
  { id: 'prep_charger', name: '충전기·보조배터리', scope: 'work' },
  { id: 'prep_night', name: '안대·귀마개·여벌옷', scope: 'night' },
  { id: 'prep_rest', name: '수분 보충·가벼운 정리', scope: 'off' }
];

let WL_LAST_AT = Date.now();
let WL_TIMER = null;
let WL_OPEN_STATE = {};

function wlStore() {
  if (!S.workLife || typeof S.workLife !== 'object') {
    S.workLife = { checks: {}, customPrep: [] };
  }
  if (!S.workLife.checks || typeof S.workLife.checks !== 'object') S.workLife.checks = {};
  if (!Array.isArray(S.workLife.customPrep)) S.workLife.customPrep = [];
  return S.workLife;
}

function wlToMin(hhmm) {
  /* 261220-S1953D: 범위 밖 시각(25:99·-1:30)은 분으로 바꾸지 않는다 */
  /* 261221-S1163A: 앞부분만 잘라 보지 않고 전체 모양·초 범위까지 검사한다 */
  if (!hhmm || typeof hhmm !== 'string') return null;
  const m = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(hhmm.trim());
  if (!m) return null;
  const h = Number(m[1]), mi = Number(m[2]), se = m[3] == null ? 0 : Number(m[3]);
  if (h > 23 || mi > 59 || se > 59) return null;
  return h * 60 + mi;
}

function wlFmtMin(m) {
  /* 261221-S1166A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
  const raw = (typeof m === 'number') ? m : (typeof m === 'string' && /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(m.trim()) ? Number(m.trim()) : NaN);
  if (!isFinite(raw)) return '--:--';
  const n = ((Math.round(raw) % 1440) + 1440) % 1440;
  return String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0');
}

function wlNowMin() {
  const n = new Date();
  return n.getHours() * 60 + n.getMinutes();
}

function wlFullStn(name) {
  if (!name) return '';
  if (name === '양산' || name === '양산역') return '양산중앙역';
  return String(name).replace(/(^|[\s·])양산(?=[\s·]|$)/g, '$1양산중앙역');
}

/* 특정 날짜의 근무 생활 데이터(단일 출처: 카드 숫자·막대·목록 모두 이 배열에서 계산) */
function buildWorkLifeData(dt) {
  const d = new Date(dt);
  d.setHours(0, 0, 0, 0);
  const dk = key(d);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const dayDiff = Math.round((d - today) / 86400000);
  const nowM = wlNowMin();

  const e = entry(d);
  const t = diaTimes(e);
  const isWork = (e.t === 'day' || e.t === 'night');
  const isNight = (e.t === 'night');
  const isRest = (e.t === 'rest');
  const st = wlStore();
  const checkedMap = st.checks[dk] || {};

  const sMin = (t && t.s) ? wlToMin(t.s) : null;
  let eMin = (t && t.e) ? wlToMin(t.e) : null;
  if (sMin !== null && eMin !== null && eMin <= sMin) eMin += 1440;

  // 1) 근무 막대
  const lanes = [];
  if (isWork && sMin !== null && eMin !== null) {
    lanes.push({
      kind: 'work',
      label: '근무',
      start: sMin,
      end: eMin,
      text: wlFmtMin(sMin) + '~' + wlFmtMin(eMin) + (isNight ? ' (익일)' : ''),
      note: shiftName(e)
    });
  } else if (isRest && eMin !== null) {
    lanes.push({
      kind: 'work',
      label: '퇴근',
      start: Math.max(0, eMin - 120),
      end: eMin,
      text: '~' + wlFmtMin(eMin) + ' 퇴근',
      note: '전날 야간'
    });
  } else {
    lanes.push({
      kind: 'work',
      label: '근무',
      start: null,
      end: null,
      text: shiftName(e),
      note: '쉬는 날'
    });
  }

  // 2) 수면 계획 (기상 = 출근 1시간 전 규칙 유지)
  let sleepStart = null, sleepEnd = null, sleepText = '', sleepSub = '';
  if (isNight && sMin !== null) {
    sleepEnd = sMin - 60;         // 출근 1시간 전 기상
    sleepStart = sleepEnd - 420;  // 7시간 수면 기준
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '기상 ' + wlFmtMin(sleepEnd) + ' (출근 1시간 전) · 낮잠 20~30분 권장';
  } else if (e.t === 'day' && sMin !== null) {
    sleepEnd = sMin - 60;         // 출근 1시간 전 기상
    sleepStart = sleepEnd - 420;  // 7시간 수면 기준
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '기상 ' + wlFmtMin(sleepEnd) + ' (출근 1시간 전)';
  } else if (isRest && eMin !== null) {
    sleepStart = (eMin % 1440) + 60;
    sleepEnd = sleepStart + 270;  // 회복 수면 4시간 30분
    sleepText = wlFmtMin(sleepStart) + '~' + wlFmtMin(sleepEnd);
    sleepSub = '퇴근 뒤 회복 수면 (4시간 30분)';
  } else {
    sleepStart = 23 * 60;
    sleepEnd = 31 * 60;
    sleepText = '23:00~07:00';
    sleepSub = '충분한 수면으로 리듬 유지';
  }
  lanes.push({
    kind: 'sleep',
    label: '수면',
    start: sleepStart,
    end: sleepEnd,
    text: sleepText,
    note: sleepSub
  });

  // 3) 식사 시간 (기존 mealWindows 단일 출처 연동)
  let mealStart = null, mealEnd = null, mealText = '', mealSub = '';
  const mw = (typeof mealWindows === 'function') ? mealWindows(d) : null;
  if (isWork && mw && mw.rows && mw.rows.length) {
    const pick = mw.rows.find(r => r.min >= 45 && r.min < 240)
      || mw.rows.find(r => r.min >= 25 && r.min < 240)
      || mw.rows[0];
    if (pick) {
      mealStart = pick.from;
      mealEnd = Math.min(pick.to, pick.from + 60);
      const pl = wlFullStn(pick.place);
      mealText = wlFmtMin(pick.from) + '~' + wlFmtMin(pick.to);
      mealSub = (pl ? pl + ' · ' : '') + pick.kind + ' (' + pick.min + '분)';
    }
  }
  if (mealStart === null) {
    if (isRest) {
      mealStart = 14 * 60; mealEnd = 15 * 60;
      mealText = '14:00~15:00';
      mealSub = '회복 수면 뒤 첫 식사';
    } else if (isWork && sMin !== null) {
      mealStart = sMin - 120; mealEnd = sMin - 75;
      mealText = wlFmtMin(mealStart) + '~' + wlFmtMin(mealEnd);
      mealSub = '출근 전 식사';
    } else {
      mealStart = 12 * 60; mealEnd = 13 * 60;
      mealText = '12:00~13:00';
      mealSub = '규칙적인 식사 시간';
    }
  }
  lanes.push({
    kind: 'meal',
    label: '식사',
    start: mealStart,
    end: mealEnd,
    text: mealText,
    note: mealSub
  });

  // 4) 퇴근 후 운동
  let exStart = null, exEnd = null, exText = '', exSub = '';
  if (e.t === 'day' && eMin !== null) {
    exStart = eMin + 45;
    exEnd = exStart + 45;
    exText = wlFmtMin(exStart) + '~' + wlFmtMin(exEnd);
    exSub = '퇴근 뒤 45분 운동 (귀가 후 시작)';
  } else if (isNight && eMin !== null) {
    const nextEnd = eMin % 1440;
    exStart = nextEnd + 360; // 퇴근 + 회복수면 뒤
    exEnd = exStart + 35;
    exText = '익일 ' + wlFmtMin(exStart) + '~' + wlFmtMin(exEnd);
    exSub = '야간 퇴근·회복 수면 뒤 가벼운 운동 35분';
  } else if (isRest) {
    exStart = 16 * 60; exEnd = 16 * 60 + 40;
    exText = '16:00~16:40';
    exSub = '회복 수면 뒤 가벼운 걷기·스트레칭';
  } else {
    exStart = 10 * 60; exEnd = 11 * 60;
    exText = '10:00~11:00';
    exSub = '쉬는 날 여유 운동 60분';
  }
  lanes.push({
    kind: 'exercise',
    label: '운동',
    start: exStart,
    end: exEnd,
    text: exText,
    note: exSub
  });

  // 5) 체크리스트 항목 생성 (수면·식사·운동만, 출근준비물 제거 261218-10152)
  const items = [];
  items.push({
    id: 'life_sleep',
    group: '수면',
    name: isNight ? '야간 수면 계획 (기상 출근 1시간 전)' : (isWork ? '출근 전 수면' : '회복·충분한 수면'),
    time: sleepText,
    deadline: (sleepEnd !== null && sleepEnd < 1440) ? sleepEnd : 1439
  });
  items.push({
    id: 'life_meal',
    group: '식사',
    name: '식사 챙기기',
    time: mealText + (mealSub ? ' · ' + mealSub : ''),
    deadline: (mealEnd !== null && mealEnd < 1440) ? mealEnd : 1439
  });
  items.push({
    id: 'life_exercise',
    group: '운동',
    name: isWork ? '퇴근 후 운동' : '오늘 운동·스트레칭',
    time: exText,
    deadline: (exEnd !== null && exEnd < 1440 && !isNight) ? exEnd : 1439
  });

  // 상태 판정 (초록 완료 / 주황 남음 / 빨강 놓침)
  items.forEach(it => {
    if (checkedMap[it.id]) {
      it.status = 'done';
    } else if (dayDiff < 0 || (dayDiff === 0 && it.deadline !== null && nowM > it.deadline)) {
      it.status = 'missed';
    } else {
      it.status = 'todo';
    }
  });

  // 정렬: 놓친 것(빨강) → 남은 것(주황) → 완료(초록)
  const ord = { missed: 0, todo: 1, done: 2 };
  items.sort((a, b) => ord[a.status] - ord[b.status]);

  // 숫자 단일 출처
  const total = items.length;
  const done = items.filter(x => x.status === 'done').length;
  const missed = items.filter(x => x.status === 'missed').length;
  const todo = items.filter(x => x.status === 'todo').length;

  return {
    dateKey: dk,
    dt: d,
    entry: e,
    lanes,
    items,
    counts: { total, done, todo, missed },
    pct: {
      done: total ? Math.round(done / total * 100) : 0,
      todo: total ? Math.round(todo / total * 100) : 0,
      missed: total ? Math.round(missed / total * 100) : 0
    }
  };
}

/* 24시간 축(00~24시) 위에 겹치지 않는 가로 막대 세그먼트 생성 */
function wlBarSegments(start, end) {
  const _wlNum=v=>(typeof v==='number'&&isFinite(v))?v:((typeof v==='string'&&/^-?\d+(\.\d+)?$/.test(v.trim()))?Number(v.trim()):NaN); /* 261221-1622C 빈문자·참값·16진·배열 막대값이 엉뚱한 시간으로 보임 방지 */
  if (!isFinite(_wlNum(start)) || !isFinite(_wlNum(end))) return [];
  start = _wlNum(start); end = _wlNum(end);
  let s = ((start % 1440) + 1440) % 1440;
  let dur = end - start;
  if (dur <= 0) dur = 60;
  if (dur > 1440) dur = 1440;
  const segs = [];
  if (s + dur <= 1440) {
    segs.push({ left: (s / 1440) * 100, width: Math.max(3, (dur / 1440) * 100) });
  } else {
    const first = 1440 - s;
    const second = dur - first;
    segs.push({ left: (s / 1440) * 100, width: Math.max(2.5, (first / 1440) * 100) });
    segs.push({ left: 0, width: Math.max(2.5, (second / 1440) * 100) });
  }
  return segs;
}

function wlStatusLabel(st) {
  if (st === 'done') return '완료';
  if (st === 'missed') return '놓침';
  return '남음';
}

function wlFreshText() {
  const d = new Date(WL_LAST_AT);
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const stale = (Date.now() - WL_LAST_AT) > 5 * 60 * 1000;
  return '마지막 갱신 ' + hh + ':' + mm + (stale ? ' · 낡음' : '');
}

/* 근무 생활 카드 HTML 생성 (홈 & 달력 상세 공용) */
function workLifeCardHTML(dt, mode) {
  const data = buildWorkLifeData(dt);
  const c = data.counts;
  const p = data.pct;
  const dk = data.dateKey;
  const detKey = (mode || 'home') + '_' + dk;
  const isOpen = (detKey in WL_OPEN_STATE) ? !!WL_OPEN_STATE[detKey] : (mode === 'sheet' || c.missed > 0);
  const isAdmin = !!(S.ui && S.ui.admin);

  // 상단 요약 배지
  let topBadge = '';
  if (c.todo > 0) {
    topBadge = '<span class="wl-bdg wl-b-todo">남음 ' + c.todo + '</span>';
  } else {
    topBadge = '<span class="wl-bdg wl-b-done">준비 완료</span>';
  }

  const progHtml = '';

  // 수면·식사·운동·근무 24시간 막대 (겹침 방지 4레인)
  const lanesHtml = '<div class="wl-lanes">'
    + '<div class="wl-axis"><span>00시</span><span>06시</span><span>12시</span><span>18시</span><span>24시</span></div>'
    + data.lanes.map(ln => {
      const segs = wlBarSegments(ln.start, ln.end);
      const bars = segs.map(sg => '<i class="wl-bar wl-k-' + ln.kind + '" style="left:' + sg.left.toFixed(1) + '%;width:' + sg.width.toFixed(1) + '%"></i>').join('');
      return '<div class="wl-lane">'
        + '<div class="wl-lh"><span class="wl-lk wl-k-' + ln.kind + '">' + esc(ln.label) + '</span>'
        + '<span class="wl-lt">' + esc(ln.text) + '</span></div>'
        + '<div class="wl-track">' + (bars || '<span class="wl-track-empty">' + esc(ln.note) + '</span>') + '</div>'
        + (ln.note && bars ? '<div class="wl-lnote">' + esc(ln.note) + '</div>' : '')
        + '</div>';
    }).join('')
    + '</div>';

  // 체크리스트 항목 (놓친 것 먼저)
  const listHtml = '<div class="wl-list">'
    + data.items.map(it => {
      const chk = it.status === 'done' ? ' checked' : '';
      return '<label class="wl-item wl-st-' + it.status + '">'
        + '<input type="checkbox" class="wl-chk" data-wl-date="' + dk + '" data-wl-id="' + esc(it.id) + '"' + chk + '>'
        + '<span class="wl-ibody">'
        + '<span class="wl-iname">' + esc(it.name) + '</span>'
        + '<span class="wl-itime">' + esc(it.group) + ' · ' + esc(it.time) + '</span>'
        + '</span>'
        + '<span class="wl-ibdg wl-b-' + it.status + '">' + wlStatusLabel(it.status) + '</span>'
        + '</label>';
    }).join('')
    + '</div>';

  // 준비물 빠른 추가 + 관리자 초기화
  const ctrlHtml = ''
    + '<div class="wl-foot">'
    + '<span class="wl-fresh" id="wlFresh_' + (mode || 'home') + '">' + wlFreshText() + '</span>'
    + '<div class="wl-fbtns">'
    + '<button type="button" class="wl-mini-btn" data-wl-refresh="1">새로고침</button>'
    + (isAdmin ? '<button type="button" class="wl-mini-btn wl-mini-dan admin-only" data-wl-reset="' + dk + '">오늘 초기화</button>' : '')
    + '</div></div>';

  return '<div class="wl-card" data-wl-card="' + (mode || 'home') + '" data-wl-date="' + dk + '">'
    + '<div class="wl-head">'
    + '<div class="wl-ttl"><b>오늘 근무 생활</b><span class="wl-sub">' + esc(shiftName(data.entry)) + ' · ' + (data.dt.getMonth() + 1) + '/' + data.dt.getDate() + '(' + WD[data.dt.getDay()] + ')</span></div>'
    + topBadge
    + '</div>'
    + progHtml
    + lanesHtml
    + '</div>';
}

function bindWorkLifeEvents(container) {
  if (!container) return;
  container.querySelectorAll('.wl-det').forEach(det => {
    const k = det.dataset.wlDet;
    const syncLbl = () => {
      const ch = det.querySelector('.wl-chev');
      if (ch) ch.textContent = det.open ? '접기' : '펼치기';
    };
    syncLbl();
    det.addEventListener('toggle', () => {
      if (k) WL_OPEN_STATE[k] = det.open;
      syncLbl();
    });
  });

  container.querySelectorAll('.wl-chk').forEach(chk => {
    chk.onchange = () => {
      const dk = chk.dataset.wlDate;
      const id = chk.dataset.wlId;
      const _wm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:'');if(!_wm||new Date(+_wm[1],+_wm[2]-1,+_wm[3]).getDate()!==+_wm[3]||typeof id!=='string'||!/^[A-Za-z0-9_-]{1,64}$/.test(id))return; /* 261221-2035E 깨진 날짜·항목이면 엉뚱한 날 체크 저장 방지 */
      const st = wlStore();
      st.checks[dk] = st.checks[dk] || {};
      st.checks[dk][id] = !!chk.checked;
      WL_LAST_AT = Date.now();
      save();
      refreshWorkLifeAll();
    };
  });

  container.querySelectorAll('[data-wl-add-btn]').forEach(btn => {
    btn.onclick = () => {
      const dk = btn.dataset.wlAddBtn;
      const _am=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:''); if(!_am||+_am[2]<1||+_am[2]>12||new Date(+_am[1],+_am[2]-1,+_am[3]).getDate()!==+_am[3])return; /* 261221-2120A 깨진 날짜면 추가·초기화 오알림 방지 */
      const inp = container.querySelector('[data-wl-add-in="' + dk + '"]');
      const val = (inp && inp.value || '').trim();
      if (!val) { toast('추가할 준비물 이름을 넣어 주세요'); return; }
      const st = wlStore();
      st.customPrep.push({ id: 'c_' + Date.now(), name: val, scope: 'work' });
      WL_LAST_AT = Date.now();
      save();
      toast('준비물을 추가했어요');
      refreshWorkLifeAll();
    };
  });

  container.querySelectorAll('[data-wl-refresh]').forEach(btn => {
    btn.onclick = () => {
      WL_LAST_AT = Date.now();
      refreshWorkLifeAll();
      toast('근무 생활 상태를 새로고침했어요');
    };
  });

  container.querySelectorAll('[data-wl-reset]').forEach(btn => {
    btn.onclick = () => {
      const dk = btn.dataset.wlReset;
      const _rm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof dk==='string'?dk:''); if(!_rm||+_rm[2]<1||+_rm[2]>12||new Date(+_rm[1],+_rm[2]-1,+_rm[3]).getDate()!==+_rm[3])return;
      const st = wlStore();
      delete st.checks[dk];
      WL_LAST_AT = Date.now();
      save();
      toast('오늘 체크를 초기화했어요');
      refreshWorkLifeAll();
    };
  });
}

function renderHomeMemo(){
  const box=document.getElementById('homeMemo'); if(!box)return;
  const dt=new Date(); dt.setHours(0,0,0,0); const k=key(dt);
  const memo=(S.memo&&S.memo[k])||{text:''};
  /* 261222-SHIFT-DIA1: 운동·수면·근무 막대는 빼고, 사업 사이 쉬는 시간만
     기존 식사 규칙(mealWindows·mealLabel)으로 밥 먹을 수 있는지 체크해 보여 준다. */
  let bar='';
  try{
    const w=(typeof mealWindows==='function')?mealWindows(dt):null;
    const rows=(w&&Array.isArray(w.rows))?w.rows.filter(r=>r&&r.min>=10):[];
    if(rows.length){
      const f=t=>{const m=((Math.round(t)%1440)+1440)%1440;return String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');};
      bar='<div class="restwins"><div class="rw-h">사업 사이 쉬는 시간</div>'
        +rows.map(r=>{
          const _et=(typeof entry==='function'?(entry(dt)||{}).t:''); const _isN=_et==='night'||_et==='rest';
          const L=(typeof mealLabel==='function')?mealLabel(r,_isN):{cls:'',txt:''};
          const can=L.cls==='good'?'🍚 밥 가능':(L.cls==='warn'?'🍚 '+L.txt:(r.min>=240?(_isN?'취침·대기':'🍚 밥 가능'):'밥 어려움'));
          return '<div class="rw-row"><span class="rw-t">'+f(r.from)+'~'+f(r.to)+'</span>'
            +'<span class="rw-p">'+esc((r.place||'')+(r.kind?' · '+r.kind:''))+'</span>'
            +'<span class="rw-m">'+r.min+'분 · '+can+'</span></div>';
        }).join('')+'</div>';
    }
  }catch(e){}
  box.innerHTML='<div class="home-memo hp-card"><div class="hm-row"><b>📝 오늘 메모</b><small>달력 날짜 메모와 같아요</small></div>'
    +'<textarea id="homeMemoText" rows="2" maxlength="90" placeholder="간단히 적어 두세요">'+esc(memo.text||'')+'</textarea>'
    +'<div class="hm-row" style="margin-top:8px"><small>'+k+'</small><button type="button" class="btn pri" id="homeMemoSave" style="width:auto;padding:7px 14px">저장</button></div>'+bar+'</div>';
  const b=document.getElementById('homeMemoSave');
  if(b)b.onclick=()=>{
    /* 261220-S2225A: 칸이 없으면 기존 메모를 건드리지 않고 중단, memo 모양이 깨졌으면 빈 객체로 복구 */
    const el=document.getElementById('homeMemoText');
    if(!el||typeof el.value!=='string'){toast('메모 칸을 찾지 못해 저장하지 않았어요');return;}
    const t=el.value.split('\n').slice(0,3).join('\n');
    if(!S.memo||typeof S.memo!=='object'||Array.isArray(S.memo))S.memo={};
    if(t.trim())S.memo[k]={text:t,color:(S.memo[k]&&S.memo[k].color)||''}; else delete S.memo[k];
    save();renderCal();toast('메모를 저장했어요');
  };
  const hb=document.querySelector('nav button[data-p="home"] .wl-nav-dot'); if(hb)hb.remove();
}
function renderWorkLifeHome(){renderHomeMemo();}
function updateWorkLifeNavBadge(){const b=document.querySelector('nav button[data-p="home"] .wl-nav-dot');if(b)b.remove();}
function refreshWorkLifeAll(){renderHomeMemo();}

/* 관리자 모드 적용 (일반 화면에서 관리자 전용 설정 숨김) */
function applyAdminMode() {
  const on = !!(S.ui && S.ui.admin);
  document.documentElement.setAttribute('data-admin', on ? '1' : '0');
  const chk = document.getElementById('uiAdminMode');
  if (chk) chk.checked = on;
  const note = document.getElementById('adminModeNote');
  if (note) note.textContent = on
    ? '관리자 모드가 켜져 있어요. 백업·복원, 엑셀 가져오기, 초기화 메뉴가 보여요.'
    : '기본은 꺼짐이에요. 켜면 백업·복원, 엑셀 가져오기, 초기화 메뉴가 나타나요.';
}

function initWorkLifeAuto() {
  applyAdminMode();
  const chk = document.getElementById('uiAdminMode');
  if (chk && !chk.dataset.bound) {
    chk.dataset.bound = '1';
    chk.onchange = () => {
      S.ui = S.ui || {};
      S.ui.admin = !!chk.checked;
      save();
      applyAdminMode();
      refreshWorkLifeAll();
      toast(S.ui.admin ? '관리자 모드를 켰어요' : '관리자 모드를 껐어요');
    };
  }
  if (!WL_TIMER) {
    WL_TIMER = setInterval(() => {
      // 입력 중이면 덮어쓰지 않음
      const act = document.activeElement;
      if (act && act.classList && act.classList.contains('wl-add-in')) return;
      WL_LAST_AT = Date.now();
      refreshWorkLifeAll();
    }, 30000);
  }
  window.addEventListener('storage', ev => {
    if (ev.key === LSKEY) {
      try { load(); } catch (e) {}
      WL_LAST_AT = Date.now();
      applyAdminMode();
      refreshWorkLifeAll();
    }
  });
}
window.addEventListener('load', () => setTimeout(() => { initWorkLifeAuto(); renderWorkLifeHome(); }, 150));
/* @@SH-SLICE-END@@ */
