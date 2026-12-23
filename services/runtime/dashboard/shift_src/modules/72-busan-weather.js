/* --- 원문 3391-3747행: 부산 실시간 바람·기상·근무 주의 카드(Open-Meteo) --- */
/* 261218-9964: Open-Meteo 실시간 부산 바람·강수·기온·특보 판정 독립 모듈 (바로가기 금지) */
(function(){
  const BWX_CACHE_PFX = 'bwx.v1.';
  const BWX_TTL_MS = 15 * 60 * 1000;
  const BWX_PLACES = {
    bujeon:  { label: '부산('+(PLACE_CFG.defFrom||PLACE_DEFAULTS.defFrom)+String.fromCharCode(41), lat: PLACE_CFG.wxLat, lon: PLACE_CFG.wxLon },
    gwangan: { label: stnLabel('gwangan'), lat: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).gwangan[0], lon: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).gwangan[1] },
    hopo:    { label: stnLabel('hopo'), lat: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).hopo[0], lon: (PLACE_CFG.wxPlaces||PLACE_DEFAULTS.wxPlaces).hopo[1] }
  };
  let _bwxPlace = null;
  let _bwxData = null;
  let _bwxLoading = false;
  let _bwxErr = false;
  /* 261221-S1164A: 빈값·불리언·배열은 숫자로 바꾸지 않는다 */
  function bwxRawNum(x){ if(typeof x==='number')return x; if(typeof x!=='string')return NaN; const s=x.trim(); return /^-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s)?Number(s):NaN; }
  function bwxNum(x, fallback){ const n=bwxRawNum(x); return isFinite(n)?n:(fallback==null?0:fallback); }
  function bwxObj(x){ return !!x&&typeof x==='object'&&!Array.isArray(x)?x:{}; }
  function bwxProb(x){ const n=bwxRawNum(x); return isFinite(n)?Math.max(0,Math.min(100,Math.round(n))):null; }
  function bwxFmt1(x){ return Math.max(0,Math.min(999,bwxNum(x,0))).toFixed(1); }
  function bwxTemp(x){ const n=bwxRawNum(x); return isFinite(n)?Math.round(Math.max(-60,Math.min(60,n)))+'°':'—'; }

  function bwxDefaultPlace(){
    try{
      if(typeof S !== 'undefined' && S && S.office){
        /* 261221-S0745A: 사업소값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
        const _off = (typeof S.office === 'string') ? S.office.trim().toLowerCase() : S.office;
        if(_off === 'hopo') return 'hopo';
        if(_off === 'gwangan') return 'gwangan';
      }
    }catch(e){}
    return 'gwangan'; /* 261220-HQ662: 광안 기본값 */
  }

  function bwxInjectStyle(){
    if(document.getElementById('bwxStyle')) return;
    const st = document.createElement('style');
    st.id = 'bwxStyle';
    st.textContent = [
      '.bwx-card{margin:12px 16px 0;border-radius:18px;background:var(--card);border:1px solid var(--line);padding:13px 14px;color:var(--ink);box-sizing:border-box}',
      '.bwx-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}',
      '.bwx-title{display:flex;align-items:center;gap:6px;font-size:13px;font-weight:800;letter-spacing:-.2px}',
      '.bwx-places{display:flex;align-items:center;gap:4px}',
      '.bwx-pbtn{border:1px solid var(--line);background:var(--bg-soft);color:var(--ink-2);font-size:11px;font-weight:600;padding:3px 8px;border-radius:999px;cursor:pointer;line-height:1.3}',
      '.bwx-pbtn.on{background:var(--accent);color:var(--on-accent,#fff);border-color:var(--accent)}',
      '.bwx-right{display:flex;align-items:center;gap:6px;margin-left:auto}',
      '.bwx-badge{font-size:11px;font-weight:700;padding:3px 8px;border-radius:999px;background:var(--bg-soft);border:1px solid var(--line);color:var(--ink-2);white-space:nowrap}',
      '.bwx-badge.ok{background:#edf7f1;color:#1d6b45;border-color:#bfe3ce}',
      '.bwx-badge.warn{background:#fdf5e9;color:#8a5a19;border-color:#e8c796}',
      '.bwx-badge.danger{background:#fdecec;color:#a32626;border-color:#f0b4b4}',
      'html[data-theme="dark"] .bwx-badge.ok{background:#1b3326;color:#8ee0b4;border-color:#2d5740}',
      'html[data-theme="dark"] .bwx-badge.warn{background:#3a2d1b;color:#f0c37e;border-color:#5e4829}',
      'html[data-theme="dark"] .bwx-badge.danger{background:#3d1f1f;color:#f29b9b;border-color:#693232}',
      '.bwx-ref{border:1px solid var(--line);background:var(--bg-soft);color:var(--ink-2);width:26px;height:26px;border-radius:999px;font-size:13px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;padding:0}',
      '.bwx-main{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-top:10px}',
      '.bwx-tempbox{display:flex;align-items:center;gap:8px;min-width:0}',
      '.bwx-ico{font-size:28px;line-height:1;flex:none}',
      '.bwx-temp{font-size:25px;font-weight:800;letter-spacing:-.8px;line-height:1.05}',
      '.bwx-desc{font-size:12px;color:var(--ink-2);font-weight:600;margin-top:2px}',
      '.bwx-time{font-size:11px;color:var(--ink-3);text-align:right;white-space:nowrap}',
      '.bwx-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:10px}',
      '.bwx-cell{background:var(--bg-soft);border:1px solid var(--line-soft,var(--line));border-radius:11px;padding:7px 8px;min-width:0}',
      '.bwx-clbl{font-size:10.5px;color:var(--ink-3);font-weight:600}',
      '.bwx-cval{font-size:12.5px;font-weight:800;color:var(--ink);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.bwx-csub{font-size:10.5px;color:var(--ink-2);margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
      '.bwx-caution{margin-top:9px;padding:8px 10px;border-radius:11px;font-size:12px;line-height:1.45;font-weight:600;background:var(--bg-soft);border:1px solid var(--line);color:var(--ink-2)}',
      '.bwx-caution.warn{background:#fdf5e9;border-color:#e8c796;color:#7d5014}',
      '.bwx-caution.danger{background:#fdecec;border-color:#f0b4b4;color:#992222}',
      'html[data-theme="dark"] .bwx-caution.warn{background:#3a2d1b;border-color:#5e4829;color:#f0c37e}',
      'html[data-theme="dark"] .bwx-caution.danger{background:#3d1f1f;border-color:#693232;color:#f29b9b}',
      '.bwx-fc{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin-top:8px}',
      '.bwx-fci{display:flex;flex-direction:column;gap:2px;padding:6px 8px;border-radius:9px;background:var(--bg-soft);font-size:10.5px;color:var(--ink-2);min-width:0}',
      '.bwx-fci-top{display:flex;align-items:center;justify-content:space-between;width:100%;font-size:11px}',
      '.bwx-fci-top b{color:var(--ink);font-weight:800}'
    ].join('\n');
    document.head.appendChild(st);
  }

  function bwxEnsureCard(){
    const home = document.getElementById('pane-home');
    if(!home) return null;
    let card = document.getElementById('busanWxCard');
    if(!card){
      card = document.createElement('div');
      card.id = 'busanWxCard';
      card.className = 'bwx-card';
      card.setAttribute('aria-live', 'polite');
      home.appendChild(card);   /* 261219-916: 출근 정보가 최상단, 기상은 아래로 */
    }
    return card;
  }

  function bwxWindDir(deg){
    const n = bwxRawNum(deg);
    if(!isFinite(n)) return '';
    const dirs = ['북풍','북동풍','동풍','남동풍','남풍','남서풍','서풍','북서풍'];
    const norm = ((n % 360) + 360) % 360;
    return dirs[Math.round(norm / 45) % 8];
  }

  function bwxCodeInfo(code, precip){
    const c = bwxNum(code, 0);
    if(c >= 95) return { ico: '⛈️', txt: '천둥·번개' };
    if((c >= 71 && c <= 77) || c === 85 || c === 86) return { ico: '❄️', txt: '눈' };
    if((c >= 61 && c <= 67) || (c >= 80 && c <= 82)) return { ico: '🌧️', txt: '비' };
    if(c >= 51 && c <= 57) return { ico: '🌦️', txt: '이슬비' };
    if(c === 45 || c === 48) return { ico: '🌫️', txt: '안개' };
    if(c === 3) return { ico: '☁️', txt: '흐림' };
    if(c === 1 || c === 2) return { ico: '⛅', txt: '구름 조금' };
    if(bwxNum(precip,0) > 0) return { ico: '🌦️', txt: '약한 비' };
    return { ico: '☀️', txt: '맑음' };
  }

  function bwxAlertLevel(cur, prob){
    cur = bwxObj(cur); prob = bwxProb(prob);
    const wind = Math.max(0,bwxNum(cur.wind_speed_10m,0));
    const gusts = Math.max(0,bwxNum(cur.wind_gusts_10m,0));
    const precip = Math.max(0,bwxNum(cur.precipitation,0));
    const temp = cur.temperature_2m==null?NaN:bwxNum(cur.temperature_2m,NaN);
    const app = cur.apparent_temperature==null?NaN:bwxNum(cur.apparent_temperature,NaN);
    const code = bwxNum(cur.weather_code,0);

    const alerts = [];
    let level = 'ok';

    if(gusts >= 26 || wind >= 21){
      alerts.push('강풍경보급');
      level = 'danger';
    }else if(gusts >= 20 || wind >= 14){
      alerts.push('강풍주의보급');
      level = 'danger';
    }else if(gusts >= 14 || wind >= 9){
      alerts.push('강풍 주의');
      if(level === 'ok') level = 'warn';
    }

    if(code >= 95){
      alerts.push('뇌우 주의');
      level = 'danger';
    }
    if(precip >= 30){
      alerts.push('호우주의보급');
      level = 'danger';
    }else if(precip >= 1 || (prob != null && prob >= 60)){
      alerts.push('비·우산 필요');
      if(level === 'ok') level = 'warn';
    }
    if((code >= 71 && code <= 77) || code === 85 || code === 86){
      alerts.push('눈·결빙 주의');
      if(level === 'ok') level = 'warn';
    }
    if(!isNaN(temp)){
      if(temp <= -12){ alerts.push('한파 주의'); level = 'danger'; }
      else if(temp >= 33){ alerts.push('폭염 주의'); level = 'danger'; }
      else if(!isNaN(app) && app <= -5 && level === 'ok'){ alerts.push('체감 추위'); level = 'warn'; }
    }

    return {
      level: level,
      badge: alerts.length ? alerts[0] : '특보 없음 · 평온',
      summary: alerts.length ? alerts.join(' · ') : '특보 없음'
    };
  }

  function bwxWorkNote(cur, prob, alert){
    let shiftTxt = '';
    try{
      if(typeof entry === 'function'){
        const e = entry(new Date());
        if(e && e.t === 'night') shiftTxt = '오늘 야간 근무 · ';
        else if(e && e.t === 'day') shiftTxt = '오늘 주간 근무 · ';
        else if(e && e.t === 'rest') shiftTxt = '비번 퇴근길 · ';
      }
    }catch(e){}

    cur = bwxObj(cur); prob = bwxProb(prob); alert = bwxObj(alert);
    const wind = Math.max(0,bwxNum(cur.wind_speed_10m,0));
    const gusts = Math.max(0,bwxNum(cur.wind_gusts_10m,0));
    const precip = Math.max(0,bwxNum(cur.precipitation,0));
    const app = cur.apparent_temperature==null?NaN:bwxNum(cur.apparent_temperature,NaN);
    const code = bwxNum(cur.weather_code,0);

    if(gusts >= 20 || wind >= 14){
      return shiftTxt + '강한 바람이 불어요. 지상 구간·승강장 돌풍과 시설물 안전에 각별히 유의하세요.';
    }
    if(code >= 95){
      return shiftTxt + '천둥·번개 가능 구간이에요. 야외 이동 시 안전에 주의하세요.';
    }
    if((code >= 71 && code <= 77) || code === 85 || code === 86){
      return shiftTxt + '눈·노면 미끄럼이 우려돼요. 평소보다 10분 일찍 출발하세요.';
    }
    if(precip >= 1 || (prob != null && prob >= 60)){
      return shiftTxt + '비 소식이 있어요. 우산을 챙기고 도보 이동 여유를 5~10분 더 잡으세요.';
    }
    if(gusts >= 14 || wind >= 9){
      return shiftTxt + '바람이 다소 강해요. 지상 역사와 출퇴근길 돌풍에 유의하세요.';
    }
    if(!isNaN(app) && app <= 2){
      return shiftTxt + '체감 온도가 낮아요. 새벽·야간 교대 시 겉옷으로 보온을 챙기세요.';
    }
    if(alert.level === 'ok'){
      return shiftTxt + '바람·강수 특이사항 없이 안정적이에요. 안전하게 근무·이동하세요.';
    }
    return shiftTxt + '기상 변화를 확인하며 여유 있게 이동하세요.';
  }

  function bwxCurrentHourIndex(hourly){
    if(!hourly || !Array.isArray(hourly.time)) return -1;
    const d = new Date();
    const pad = n => String(n).padStart(2, '0');
    const k = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':00';
    return hourly.time.indexOf(k);
  }

  function bwxRender(){
    bwxInjectStyle();
    const card = bwxEnsureCard();
    if(!card) return;
    if(!_bwxPlace) _bwxPlace = bwxDefaultPlace();

    const placeButtons = Object.keys(BWX_PLACES).map(k =>
      '<button type="button" class="bwx-pbtn' + (k === _bwxPlace ? ' on' : '') + '" data-bwx-place="' + k + '">' + BWX_PLACES[k].label.replace('부산(', '').replace(')', '') + '</button>'
    ).join('');

    if(_bwxLoading && !_bwxData){
      card.innerHTML = '<div class="bwx-head"><div class="bwx-title">🌬️ 부산 실시간 기상</div><div class="bwx-places">' + placeButtons + '</div></div>'
        + '<div class="bwx-caution" style="margin-top:10px">부산 바람·기온·강수 정보를 불러오는 중이에요…</div>';
      bwxBindEvents(card);
      return;
    }

    if(_bwxErr || !_bwxData || !_bwxData.current){
      card.innerHTML = '<div class="bwx-head"><div class="bwx-title">🌬️ 부산 실시간 기상</div><div class="bwx-right"><div class="bwx-places">' + placeButtons + '</div><button type="button" class="bwx-ref" id="bwxRefBtn" title="새로고침">↻</button></div></div>'
        + '<div class="bwx-caution warn" style="margin-top:10px">부산 기상 정보를 불러오지 못했어요. 잠시 후 다시 눌러 주세요.</div>';
      bwxBindEvents(card);
      return;
    }

    const cur = _bwxData.current;
    const h = _bwxData.hourly || {};
    const hIdx = bwxCurrentHourIndex(h);
    const curProb = bwxProb((hIdx >= 0 && Array.isArray(h.precipitation_probability)) ? h.precipitation_probability[hIdx] : null);
    const info = bwxCodeInfo(cur.weather_code, cur.precipitation);
    const alert = bwxAlertLevel(cur, curProb);
    const wDir = bwxWindDir(cur.wind_direction_10m);
    const windMs = bwxFmt1(cur.wind_speed_10m);
    const gustMs = bwxFmt1(cur.wind_gusts_10m);
    const tempTxt = bwxTemp(cur.temperature_2m);
    const appTxt = bwxTemp(cur.apparent_temperature);
    const precTxt = bwxNum(cur.precipitation,0) > 0 ? bwxFmt1(cur.precipitation) + 'mm' : '0mm';
    const probTxt = curProb != null ? curProb + '%' : '—';

    const _updRaw = _bwxData.at ? new Date(_bwxData.at) : new Date(); const upd = isNaN(_updRaw.getTime()) ? new Date() : _updRaw;
    const updTxt = String(upd.getHours()).padStart(2, '0') + ':' + String(upd.getMinutes()).padStart(2, '0') + ' 기준';

    let fcHtml = '';
    if(hIdx >= 0 && Array.isArray(h.time)){
      const steps = [3, 6, 9];
      const items = steps.map(off => {
        const idx = hIdx + off;
        if(typeof h.time[idx] !== 'string') return '';
        const hh = h.time[idx].slice(11, 13) + '시';
        const fCode = Array.isArray(h.weather_code) ? h.weather_code[idx] : 0;
        const fPrec = Array.isArray(h.precipitation) ? h.precipitation[idx] : 0;
        const fProb = bwxProb(Array.isArray(h.precipitation_probability) ? h.precipitation_probability[idx] : null) || 0;
        const fTemp = Array.isArray(h.temperature_2m) ? bwxTemp(h.temperature_2m[idx]).replace('°','') : '—';
        const fWind = Array.isArray(h.wind_speed_10m) ? bwxFmt1(h.wind_speed_10m[idx]) : '—';
        const fIco = bwxCodeInfo(fCode, fPrec).ico;
        return '<div class="bwx-fci"><div class="bwx-fci-top"><span>' + hh + ' ' + fIco + '</span><b>' + fTemp + '°</b></div><span>' + fWind + 'm/s · ' + fProb + '%</span></div>';
      }).filter(Boolean);
      if(items.length) fcHtml = '<div class="bwx-fc">' + items.join('') + '</div>';
    }

    card.innerHTML = ''
      + '<div class="bwx-head">'
      + '  <div class="bwx-title">🌬️ 부산 기상</div>'
      + '  <div class="bwx-places">' + placeButtons + '</div>'
      + '  <div class="bwx-right">'
      + '    <span class="bwx-badge ' + alert.level + '">' + alert.badge + '</span>'
      + '    <button type="button" class="bwx-ref" id="bwxRefBtn" aria-label="기상 새로고침" title="새로고침">↻</button>'
      + '  </div>'
      + '</div>'
      + '<div class="bwx-main">'
      + '  <div class="bwx-tempbox">'
      + '    <span class="bwx-ico">' + info.ico + '</span>'
      + '    <div>'
      + '      <div class="bwx-temp">' + tempTxt + ' <span style="font-size:13px;font-weight:600;color:var(--ink-2)">체감 ' + appTxt + '</span></div>'
      + '      <div class="bwx-desc">' + BWX_PLACES[_bwxPlace].label + ' · ' + info.txt + '</div>'
      + '    </div>'
      + '  </div>'
      + '  <div class="bwx-time">Open-Meteo<br>' + updTxt + '</div>'
      + '</div>'
      + '<div class="bwx-grid">'
      + '  <div class="bwx-cell"><div class="bwx-clbl">바람</div><div class="bwx-cval">' + (wDir ? wDir + ' ' : '') + windMs + 'm/s</div><div class="bwx-csub">순간 ' + gustMs + 'm/s</div></div>'
      + '  <div class="bwx-cell"><div class="bwx-clbl">강수</div><div class="bwx-cval">' + precTxt + '</div><div class="bwx-csub">확률 ' + probTxt + '</div></div>'
      + '  <div class="bwx-cell"><div class="bwx-clbl">특보 판정</div><div class="bwx-cval">' + alert.summary + '</div><div class="bwx-csub">' + (alert.level === 'ok' ? '정상 근무 권장' : '주의 확인 필요') + '</div></div>'
      + '</div>'
      + '<div class="bwx-caution ' + (alert.level === 'ok' ? '' : alert.level) + '">' + bwxWorkNote(cur, curProb, alert) + '</div>'
      + fcHtml;

    bwxBindEvents(card);
  }

  function bwxBindEvents(card){
    card.querySelectorAll('[data-bwx-place]').forEach(btn => {
      btn.onclick = () => {
        const p = btn.getAttribute('data-bwx-place');
        if(p && BWX_PLACES[p] && p !== _bwxPlace){
          _bwxPlace = p;
          bwxLoad(false);
        }
      };
    });
    const ref = document.getElementById('bwxRefBtn');
    if(ref){
      ref.onclick = () => bwxLoad(true);
    }
  }

  async function bwxLoad(force){
    if(!_bwxPlace) _bwxPlace = bwxDefaultPlace();
    const cacheKey = BWX_CACHE_PFX + _bwxPlace;
    if(!force){
      try{
        const raw = JSON.parse(localStorage.getItem(cacheKey) || 'null');
        if(raw && raw.current && typeof raw.current==='object' && !Array.isArray(raw.current)){
          /* 261220-HQ662: 저장된 날씨 먼저 보여주고 오래됐으면 뒤에서 갱신 */
          _bwxData = raw;
          _bwxErr = false;
          bwxRender();
          const _bwxAge=(typeof raw.at==='number'&&isFinite(raw.at))?Date.now()-raw.at:-1;
          if(_bwxAge>=0 && _bwxAge < BWX_TTL_MS) return; /* 261220-2398: 미래 저장시각은 신선한 캐시로 보지 않음 */
        }
      }catch(e){}
    }
    _bwxLoading = true;
    _bwxErr = false;
    bwxRender();
    const coords = BWX_PLACES[_bwxPlace] || BWX_PLACES.bujeon;
    const url = 'https://api.open-meteo.com/v1/forecast?latitude=' + coords.lat
      + '&longitude=' + coords.lon
      + '&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,wind_gusts_10m,wind_direction_10m'
      + '&hourly=temperature_2m,precipitation,precipitation_probability,weather_code,wind_speed_10m,wind_gusts_10m'
      + '&wind_speed_unit=ms&timezone=Asia%2FSeoul&forecast_days=2';
    try{
      const r = await fetch(url, { cache: 'no-store' });
      if(!r.ok) throw new Error('http ' + r.status);
      const j = await r.json();
      if(!j || !j.current) throw new Error('invalid');
      _bwxData = { at: Date.now(), current: j.current, hourly: j.hourly };
      _bwxErr = false;
      try{ localStorage.setItem(cacheKey, JSON.stringify(_bwxData)); }catch(e){}
    }catch(e){
      _bwxErr = !_bwxData;
    }finally{
      _bwxLoading = false;
      bwxRender();
    }
  }

  function bwxInit(){
    bwxInjectStyle();
    bwxEnsureCard();
    bwxLoad(false);
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', bwxInit);
  }else{
    setTimeout(bwxInit, 0);
  }
  setInterval(() => bwxLoad(true), BWX_TTL_MS);
})();
/* @@SH-SLICE-END@@ */
