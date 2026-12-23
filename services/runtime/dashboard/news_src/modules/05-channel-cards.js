/* 261212-123: 4대 채널 신뢰도 배지 — 적중률 DB(/api/investment/channel-accuracy)만 근거로 씁니다. */
const TRACKED_CHANNELS = [{ label: "자산제곱", source: "assets_x2" }, { label: "지텐", source: "Ten_level" }, { label: "차분남", source: "chavoonnam" }, { label: "코봉", source: "cobong_edu" }];
let _channelConf = null;
function _chConfNum(v){ if(typeof v==='number'&&isFinite(v)) return v; if(typeof v==='string'&&/^-?\d+(\.\d+)?$/.test(v.trim())) return Number(v.trim()); return null; } /* 261221-1456B 16진·지수 신뢰도가 엉뚱한 값으로 보임 방지, 수집 실행 아님 */ /* 261220-2312B 참거짓·배열·빈 신뢰도 방지 */
let _channelConfPromise = null;
function loadChannelConfidence(){ // 261220-1922B
    if (_channelConfPromise) return _channelConfPromise;
    if (typeof fetch !== 'function') { _channelConf = {}; _channelConfPromise = Promise.resolve({}); return _channelConfPromise; }
    var _pf; try { _pf = fetch('/api/investment/channel-accuracy', {cache:'no-store'}); } catch (e) { _channelConf = {}; _channelConfPromise = Promise.resolve({}); return _channelConfPromise; } /* 261220-2041B */
    _channelConfPromise = Promise.resolve(_pf)
        .then(function(r){ return r.json(); })
        .then(function(d){
            var map = {};
            if (d && d.ok && d.summary){
                TRACKED_CHANNELS.forEach(function(c){
                    var row = d.summary[c.label]; // 261220-1922B
                    if (!row || typeof row !== 'object' || row.confidence === null || row.confidence === undefined) return;
                    var _win = (row.windows && typeof row.windows === 'object') ? row.windows : {};
                    var w30 = (_win['30'] && typeof _win['30'] === 'object') ? _win['30'] : {};
                    var w7 = (_win['7'] && typeof _win['7'] === 'object') ? _win['7'] : {};
                    var _conf = _chConfNum(row.confidence); if (_conf === null) return; /* 261220-2312B */ /* 261220-2343B 깨진 신뢰도가 배지에 NaN으로 찍힘 방지 */
                    var sample = Math.max(0, Math.floor(Math.max(_chConfNum(w30.judged) || 0, _chConfNum(w7.judged) || 0))); /* 261220-2312B 표본수 부풀림 방지 */ /* 261220-2343B */
                    map[c.source] = { label: c.label, confidence: Math.max(0, Math.min(100, Math.round(_conf * 10) / 10)), sample: sample }; /* 261220-2343B */
                });
            }
            _channelConf = map;
            if(!(d && d.ok && d.summary)) _channelConfPromise = null; // 261220-2320B 빈 응답도 다시 조회 가능하게
            return map;
        })
        .catch(function(){ _channelConf = {}; _channelConfPromise = null; return {}; }); // 261220-2320B 실패를 캐시하지 않아 다음 호출에 다시 조회
    return _channelConfPromise;
}
function channelConfidence(source){
    try { if (typeof source !== 'string' || !source.trim() || !_channelConf) return null; var _k=source.trim().toLowerCase(); var _hit=Object.keys(_channelConf).find(function(k){ return typeof k==='string' && k.trim().toLowerCase()===_k; }); return (_hit?_channelConf[_hit]:null) || null; } catch (e) { return null; } /* 261221-1314B 출처값 대소문자 달라도 신뢰도 배지, 수집 실행 아님 */ /* 261220-2312B */
}
/* 4대 채널 필터 필 — 뉴스 피드의 '채널' 선택과 같은 값을 씁니다(새 필터를 만들지 않음). */
function ensureWorldSectorOption(){ // 261220-1922B
    if (typeof document === 'undefined' || !document || typeof document.getElementById !== 'function') return;
    var select = null; try { select = document.getElementById('news-sector'); } catch (e) { return; } /* 261220-2041B */
    try { if (!select || (typeof select.querySelector === 'function' && select.querySelector('option[value="world"]'))) return; } catch (e) { return; }
    if (typeof document.createElement !== 'function' || typeof select.appendChild !== 'function') return;
    try { var opt = document.createElement('option'); if (!opt) return; opt.value = 'world'; opt.textContent = '세계·정치'; select.appendChild(opt); } catch (e) {}
}
function installChannelPills(){ // 261220-1922B
    try { ensureWorldSectorOption(); } catch (e) {} /* 261220-2041B */
    if (typeof document === 'undefined' || !document || typeof document.querySelector !== 'function' || typeof document.getElementById !== 'function' || typeof document.createElement !== 'function') return;
    var controls = null, select = null; try { controls = document.querySelector('.news-controls'); select = document.getElementById('news-channel'); } catch (e) { return; } /* 261220-2041B */
    try { if (!controls || !controls.parentNode || typeof controls.parentNode.insertBefore !== 'function' || !select || document.getElementById('channel-pill-bar')) return; } catch (e) { return; }
    var bar = null; try { bar = document.createElement('div'); } catch (e) { return; } if (!bar) return;
    try { bar.id = 'channel-pill-bar'; bar.className = 'news-sector-quick-bar'; } catch (e) {} /* 261220-2041B */
    try { if (bar.style) bar.style.cssText = 'display:flex; gap:6px; overflow-x:auto; padding:2px 0 8px; margin-bottom:6px; scrollbar-width:none;'; } catch (e) {}
    try { bar.innerHTML = '<span style="font-size:0.78rem; color:var(--text-muted); align-self:center; margin-right:2px;">4대 채널</span>'
        + '<button type="button" class="pill-btn active" data-channel-pill="all" style="padding:5px 12px; font-size:0.8rem; white-space:nowrap;">전체</button>'
        + TRACKED_CHANNELS.map(function(c){
            return '<button type="button" class="pill-btn" data-channel-pill="' + c.source + '" style="padding:5px 12px; font-size:0.8rem; white-space:nowrap;">' + c.label + '</button>';
        }).join(''); } catch (e) { return; }
    try { controls.parentNode.insertBefore(bar, controls.nextSibling); } catch (e) { return; } /* 261220-2041B */
    try { if (typeof bar.addEventListener === 'function') bar.addEventListener('click', function(ev){ try { // 261220-2041B
        var btn = (ev && ev.target && typeof ev.target.closest === 'function') ? ev.target.closest('[data-channel-pill]') : null;
        if (!btn || typeof btn.getAttribute !== 'function') return;
        var val = btn.getAttribute('data-channel-pill');
        try { select.value = val; if (select.value !== val) select.value = 'all'; } catch (e) {} /* 261220-2041B */
        try { if (typeof bar.querySelectorAll === 'function') bar.querySelectorAll('[data-channel-pill]').forEach(function(b){ try { if (b && b.classList && typeof b.classList.toggle === 'function') b.classList.toggle('active', b === btn); } catch (e) {} }); } catch (e) {}
        try { if (typeof resetNewsFeed === 'function') { var _r = resetNewsFeed(); if (_r && typeof _r.catch === 'function') _r.catch(function(){}); } } catch (e) {}
        } catch (e) {} }); } catch (e) {} /* 261220-2041B */
    try { if (typeof select.addEventListener === 'function') select.addEventListener('change', function(){ try { // 261220-2041B
        if (typeof bar.querySelectorAll !== 'function') return;
        bar.querySelectorAll('[data-channel-pill]').forEach(function(b){ try {
            if (b && b.classList && typeof b.classList.toggle === 'function' && typeof b.getAttribute === 'function') { const _pv=String(b.getAttribute('data-channel-pill')||'').trim(); const _sv=(typeof select.value==='string')?select.value.trim():''; b.classList.toggle('active', _pv===_sv || (_pv.toLowerCase()==='all' && _sv.toLowerCase()==='all')); } /* 261221-0119B 공백·ALL 대문자여도 선택 표시 유지, 수집 실행 아님 */
        } catch (e) {} });
    } catch (e) {} }); } catch (e) {}
}

function _ncEsc(v){ return String((typeof v==='string'||typeof v==='number')?v:'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); } /* 261220-2012B */ /* 261221-1351B 참값·배열·덩어리가 true·오브젝트 글자로 보이는 것 방지 */
function _ncSafe(v){ if(typeof v!=='string'&&typeof v!=='number') return ''; try{ return (typeof safe==='function')?safe(v):_ncEsc(v); }catch(e){ return _ncEsc(v); } } /* 261221-1351B */
function _ncCall(fn,fallback){ try{ return (typeof fn==='function')?fn():fallback; }catch(e){ return fallback; } }
function _ncGet(o,k,fb){ try{ var v=o?o[k]:undefined; return v===undefined?fb:v; }catch(e){ return fb; } } /* 261220-2129B */
function _ncStr(v){ try{ return (typeof v==='string'||typeof v==='number')?String(v):''; }catch(e){ return ''; } } /* 261221-1351B */
function newsCard(item){ // 261220-1922B
    if (!item || typeof item !== 'object' || Array.isArray(item)) item = {};
    const _title=_ncGet(item,'title','');
    const url=_ncCall(function(){ return (typeof newsUrl==='function')?newsUrl(_ncGet(item,'url','')):''; },'');
    const cleanedTitle = _ncStr(_ncCall(function(){ return (typeof cleanNewsTitle==='function')?cleanNewsTitle(_title):(_title || '제목 없는 수집 자료'); }, _title || '제목 없는 수집 자료')) || '제목 없는 수집 자료';
    const _topics=_ncCall(function(){ return (typeof getKnowledgeTopics==='function')?getKnowledgeTopics(cleanedTitle):[]; },[]);
    const topics=Array.isArray(_topics) ? _topics.filter(tp => tp && typeof tp === 'object') : [];
    const _tickers=_ncGet(item,'tickers',[]);
    const itemTickers = (Array.isArray(_tickers) ? _tickers : []).map(t => _ncStr(t).trim().toUpperCase()).filter(Boolean); /* 261221-0010B 공백·소문자 관심종목도 맞춤 */
    const titleLower = cleanedTitle.toLowerCase();
    const _wl=_ncCall(function(){ return (typeof cachedWatchlist!=='undefined')?cachedWatchlist:null; },null);
    const _wlN=((Array.isArray(_wl) && _wl.length) ? _wl.filter(x => typeof x === 'string').map(x=>x.trim().toUpperCase()).filter(Boolean) : []); const wl = _wlN.length ? _wlN : ['NVDA', 'SPY', 'QQQ', 'BTC']; /* 261220-2012B */

    const matchedWatchlist = []; const _matchedBase = new Set(); /* 261221-0028B 같은 종목 겹침 방지 */
    for (const targetTicker of wl) {
        const cleanT = targetTicker.replace('.KS','').replace('.KQ','').replace('-USD','');
        // 1. 직접 티커 매칭
        if (itemTickers.includes(targetTicker) || itemTickers.includes(cleanT)) {
            if (!matchedWatchlist.includes(targetTicker) && !_matchedBase.has(cleanT)) { matchedWatchlist.push(targetTicker); _matchedBase.add(cleanT); } /* 261221-0028B */
            continue;
        }
        // 2. 한글 회사명 및 키워드 매칭
        const _al = _ncCall(function(){ return (typeof TICKER_NAME_MAP !== 'undefined' && TICKER_NAME_MAP) ? (TICKER_NAME_MAP[targetTicker] || TICKER_NAME_MAP[cleanT]) : null; },null); // 261220-1922B
        const aliases = Array.isArray(_al) ? _al.filter(a => typeof a === 'string' && a.trim()).map(a=>a.trim().toLowerCase()) : [cleanT.toLowerCase()];
        if (aliases.some(alias => titleLower.includes(alias))) {
            if (!matchedWatchlist.includes(targetTicker) && !_matchedBase.has(cleanT)) { matchedWatchlist.push(targetTicker); _matchedBase.add(cleanT); } /* 261221-0028B */
        }
    }

    const isWatchlistMatched = matchedWatchlist.length > 0;
    const watchBadge = isWatchlistMatched 
        ? `<span class="badge" style="background: rgba(245, 158, 11, 0.2); color: #fbbf24; border: 1px solid #f59e0b; font-weight: 700;">관심 종목 (${_ncSafe(matchedWatchlist.join(', '))})</span>` 
        : '';
    const cardBorder = isWatchlistMatched ? 'border-left: 3px solid #f59e0b;' : '';

    const conf = _ncCall(function(){ return channelConfidence(_ncGet(item,'source','')); },null);
    const confBadge = conf
        ? `<span class="badge" title="채널이 종목을 언급한 뒤 7일·30일 종가로 채점한 실제 적중률입니다. 판정 건수가 적으면 흔들립니다." style="background: rgba(56,189,248,0.14); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.35); font-weight: 700;">신뢰도 ${_ncSafe(_ncGet(conf,'confidence',''))}%${_ncGet(conf,'sample','') ? ` · 판정 ${_ncSafe(_ncGet(conf,'sample',''))}건` : ''}</span>`
        : '';
    const _ch=_ncGet(item,'channel_name',''); const channelDisplay = _ncSafe(((typeof _ch==='string'||typeof _ch==='number')&&String(_ch).trim())?String(_ch).trim():'미확인'); /* 261221-1402B 참값·덩어리 채널명은 미확인으로 */
    const _id=_ncGet(item,'id',''), _sector=_ncGet(item,'sector_label',''), _summary=_ncGet(item,'summary',''), _reason=_ncGet(item,'importance_reason',''), _pub=_ncGet(item,'published_at',''), _col=_ncGet(item,'collected_at',''), _dupRaw=_ncGet(item,'duplicate_count',0), _dup=((typeof _dupRaw==='number'&&Number.isInteger(_dupRaw)&&_dupRaw>=0)?_dupRaw:((typeof _dupRaw==='string'&&/^\d+$/.test(_dupRaw.trim()))?Number(_dupRaw.trim()):0)); /* 261221-1510B 16진·지수·배열 동일본문 건수가 엉뚱하게 보임 방지, 수집 실행 아님 */ const _dupX=0, _group=_ncGet(item,'group_key','');

    return `
        <article class="news-feed-card" id="news-${_ncSafe(_id)}" style="${cardBorder}">
            <div class="news-meta">
                <span class="news-sector-pill">${_ncSafe(_sector)}</span>
                <span style="color:#60a5fa;font-weight:600;">${channelDisplay}</span>
                ${confBadge}
                ${watchBadge}
            </div>
            <h2 class="news-title">
                ${url?`<a href="${_ncSafe(url)}" target="_blank" rel="noopener noreferrer">${_ncSafe(cleanedTitle)}</a>`:_ncSafe(cleanedTitle)}
            </h2>
            ${_ncCall(function(){ return (typeof renderNewsSummary==='function')?renderNewsSummary(_summary, cleanedTitle):''; },'')}
            ${_reason?`<p class="news-reason"><span class="news-label">주목 기준</span>${_ncSafe(_reason)}</p>`:''}
            <div class="news-meta news-timestamp">
                <span>발표 ${_pub?_ncCall(function(){ return (typeof newsWhen==='function')?newsWhen(_pub,_col):'미확인'; },'미확인'):'미확인'}</span>
                <span>수집 ${_ncCall(function(){ return (typeof localTime==='function')?localTime(_col):'미확인'; },'미확인')}</span>
            </div>
            <div class="news-links">
                ${url?`<a class="btn-action btn-origin" href="${_ncSafe(url)}" target="_blank" rel="noopener noreferrer">원문 열기 ↗</a>`:'<span class="muted">원문 링크 미확인</span>'}
                ${(function(){ var _ts=_ncCall(function(){ return (typeof newsChartTickers==='function')?newsChartTickers(item):[]; },[]); return (Array.isArray(_ts)?_ts:[]).map(t=>`<button class="btn-action" data-news-ticker="${_ncSafe(t)}">${_ncSafe(t)} 차트</button>`).join(''); })()}
                ${topics.map(tp=>`<button class="btn-action" data-news-study="${_ncSafe(_ncGet(tp,'query',''))}">${_ncSafe(_ncGet(tp,'label',''))}</button>`).join('')}
                ${_dup>1?`<details><summary>동일 본문 ${_ncSafe(_dup)}건 · 출처 보기</summary><button class="btn-action" data-news-group="${_ncSafe(_group)}">관련 원문 불러오기</button><div class="news-group-items"></div></details>`:''}
            </div>
        </article>
    `;
}

function updateChannelDropdown(channels){ // 261220-1922B
    if (typeof document === 'undefined' || !document || typeof document.getElementById !== 'function') return;
    let select = null; try { select = document.getElementById('news-channel'); } catch (e) { return; } /* 261220-2041B */
    try { if (!select || !Array.isArray(channels) || (select.dataset && select.dataset.loaded)) return; } catch (e) { return; }
    let currentVal = 'all'; try { currentVal = select.value; } catch (e) {}
    try { const _seenCh=new Set(); select.innerHTML = '<option value="all">전체 채널</option>' + channels.filter(c => c && typeof c === 'object' && !Array.isArray(c)).map(c => {
        const _src=(typeof c.source==='string')?c.source.trim():''; const _k=_src.toLowerCase(); if(!_src||_k==='all'||_seenCh.has(_k)) return ''; _seenCh.add(_k); /* 261221-0101B 출처 공백·중복·ALL 겹친 선택지 방지, 수집 실행 아님 */
        const label = (typeof c.name==='string'&&c.name.trim()) ? c.name.trim() : '미확인 채널';
        return `<option value="${_ncSafe(_src)}">${_ncSafe(label)}</option>`;
    }).join(''); } catch (e) { return; }
    try { select.value = currentVal; } catch (e) {} /* 261220-2041B */
    try { if (select.dataset) select.dataset.loaded = 'true'; } catch (e) {}
}
/* 261220-1922B */
