let newsCursor=null,newsSnapshot=null,newsBusy=false,newsDone=false,newsGeneration=0,newsInitialized=false;
const newsSeen=new Set();

const KNOWLEDGE_TOPICS = [
    { kw: '금리', label: '금리 교재', query: '금리' },
    { kw: 'FOMC', label: 'FOMC 교재', query: 'FOMC' },
    { kw: '연준', label: '연준 교재', query: '연준' },
    { kw: '환율', label: '환율 교재', query: '환율' },
    { kw: '다이버전스', label: '다이버전스 교재', query: '다이버전스' },
    { kw: 'RSI', label: 'RSI 교재', query: 'RSI' },
    { kw: '비트코인', label: '비트코인 교재', query: '비트코인' },
    { kw: '반도체', label: '반도체 교재', query: '반도체' },
    { kw: '내부자', label: '내부자 공시 교재', query: '내부자' }
];

/* 261220-2432 분야 선택·알약: 값 읽기/순회/새로고침 약속 거절이 동기로 던져도 화면이 죽지 않게 격리 */
function _nfSectorTrim(v) {
    try { if (typeof v === 'string') return v.trim(); } catch (e) {}
    return '';
}

/* 261221-434 분야값 대소문자·공백 정규화: 옵션 목록에서 실제 option value 를 찾는다(없으면 '') */
function _nfSectorOption(v) {
    try {
        var s = _nfSectorTrim(v); if (!s) return '';
        var low = s.toLowerCase();
        if (typeof document === 'undefined' || !document || typeof document.getElementById !== 'function') return low;
        var sel = document.getElementById('news-sector');
        if (!sel || !sel.options || typeof sel.options.length !== 'number') return low;
        for (var i = 0; i < sel.options.length; i++) {
            var o = sel.options[i];
            if (o && typeof o.value === 'string' && o.value.trim().toLowerCase() === low) return o.value.trim();
        }
        return '';
    } catch (e) { return ''; }
}

function getKnowledgeTopics(title) {
    if (typeof title !== 'string' || !title) return [];
    const topics = Array.isArray(KNOWLEDGE_TOPICS) ? KNOWLEDGE_TOPICS : [];
    const matched = []; const _labels = []; /* 261220-2051B */
    for (const t of topics) {
        try {
            const _kw = (t && typeof t.kw === 'string') ? t.kw : ''; const _hit = /^[A-Za-z0-9]+$/.test(_kw) ? new RegExp('(^|[^A-Za-z0-9])' + _kw + '([^A-Za-z0-9]|$)', 'i').test(title) : (_kw && title.toLowerCase().includes(_kw.toLowerCase())); /* 261220-2347B 영문 키워드는 단어 경계로만 */
            if (t && _kw && _hit && !_labels.includes(t.label)) { /* 261220-2262B 영문 대소문자 무관 */
                matched.push(t); _labels.push(t.label);
                if (matched.length >= 2) break;
            }
        } catch(e) {}
    }
    return matched;
}

function selectNewsSector(sector) {
    try { /* 261220-2432 동기 던짐 격리 */
        let sec = _nfSectorTrim(sector) || 'all';
        let _opt = '';
        try { _opt = _nfSectorOption(sec); } catch(e) { _opt = ''; } /* 261221-434 ALL·US·KR 대문자·공백도 실제 분야 값으로 */
        try { sec = _opt || 'all'; } catch(e) { sec = 'all'; } /* 261221-434·0055B 모르는 값은 전체로 — 분야 칸 빈칸·알약 0개 방지, 수집 실행 아님 */
        try { if (typeof document !== 'undefined' && document && typeof document.getElementById === 'function') {
            const select = document.getElementById('news-sector');
            if (select && _opt) select.value = _opt; /* 261221-434 모르는 값이면 기존 표시 유지(분야 칸 빈칸 방지) */
        } } catch(e) {} /* 261220-2051B */
        try { updateSectorPills(sec); } catch(e) {}
        try { if (typeof resetNewsFeed === 'function') { const _r = resetNewsFeed(); if (_r && typeof _r.then === 'function' && typeof _r.catch === 'function') _r.catch(function(){}); } } catch(e) {} /* 261220-2432 거절 약속·동기 던짐 모두 격리 */
    } catch(e) {} /* 261220-2432 */
}

function updateSectorPills(selectedSector) {
    try { /* 261220-2432 동기 던짐 격리 */
        if (typeof document === 'undefined' || !document || typeof document.querySelectorAll !== 'function') return; /* 261220-2051B */
        let current = _nfSectorTrim(selectedSector); /* 261220-2262B */
        if (!current) {
            try { if (typeof document.getElementById === 'function') {
                const sel = document.getElementById('news-sector');
                if (sel && typeof sel.value === 'string' && sel.value.trim()) current = sel.value.trim();
            } } catch(e) {} /* 261220-2051B·2262B */
        }
        try { if (!current || current.toLowerCase() === 'all') current = 'all'; } catch(e) { current = 'all'; } /* 261221-0055B */
        let btns = null; try { btns = document.querySelectorAll('[data-sector-pill]'); } catch(e) { return; }
        if (!btns || typeof btns.forEach !== 'function') return;
        try { btns.forEach(btn => {
            try { if (btn && btn.classList && typeof btn.classList.toggle === 'function') { const _pv=(btn.dataset&&typeof btn.dataset.sectorPill==='string')?btn.dataset.sectorPill.trim():''; btn.classList.toggle('active', !!(_pv&&(_pv.toLowerCase()===current.toLowerCase() /* 261221-0504B 분야 대소문자 달라도 현재 표시, 수집 실행 아님 */))); } } catch(e) {} /* 261221-0143B 분야 알약 공백 있어도 현재 분야 표시, 수집 실행 아님 */
        }); } catch(e) {}
    } catch(e) {} /* 261220-2432 */
}
/* 261220-1927B: 보기방식 값·버튼 모양 방어 */
function _newsModeEl(id){
    if(typeof document==='undefined'||!document||typeof document.getElementById!=='function') return null;
    try{ return document.getElementById(id)||null; }catch(e){ return null; }
}
function _newsModeToggle(el,on){ /* 261220-1955B */
    try{ if(el&&el.classList&&typeof el.classList.toggle==='function') el.classList.toggle('active',!!on); }catch(e){}
}
function _newsModeCall(fn){ try{ if(typeof fn==='function'){ const _r=fn(); if(_r&&typeof _r.catch==='function') _r.catch(function(){}); } }catch(e){} } /* 261220-2155B 비동기 거부 격리 */
function _newsModeHidden(el,v){ try{ if(el) el.hidden=!!v; }catch(e){} } /* 261220-2036B */
function showNewsMode(mode, el){
    const _mr=(typeof mode==='string')?mode.trim().toLowerCase():''; if(!['feed','brief','digest'].includes(_mr)) return; const m=_mr; /* 261221-1930D 모르는 보기방식은 현재 화면 유지, 수집 실행 아님 */ /* 261220-2259B 공백·대소문자 정규화 */
    const feedEl=_newsModeEl('news-feed');
    const briefEl=_newsModeEl('daily-briefing-panel');
    const digestEl=_newsModeEl('channel-digest-panel');
    _newsModeHidden(feedEl,m!=='feed'); _newsModeHidden(briefEl,m!=='brief'); _newsModeHidden(digestEl,m!=='digest'); /* 261220-2036B */
    _newsModeToggle(_newsModeEl('btn-mode-feed'),m==='feed');
    _newsModeToggle(_newsModeEl('btn-mode-digest'),m==='digest');
    _newsModeToggle(_newsModeEl('btn-mode-brief'),m==='brief');
    if(m==='feed'&&(typeof newsInitialized==='undefined'||!newsInitialized)){
        _newsModeCall(typeof resetNewsFeed==='function'?resetNewsFeed:null);
    }
    if(m==='brief') _newsModeCall(typeof loadBriefing==='function'?loadBriefing:null);
    if(m==='digest') _newsModeCall(typeof loadChannelDigest==='function'?loadChannelDigest:null);
}
let digestFiltersLoaded = false;
function triggerChannelDigest(){
    const dateEl=_newsModeEl('digest-date-select');
    const chEl=_newsModeEl('digest-channel-select');
    let dateVal='',chVal='all'; try{ dateVal=(dateEl&&typeof dateEl.value==='string')?dateEl.value.trim():''; var _dm=/^(\d{4})-(\d{2})-(\d{2})$/.exec(dateVal); if(dateVal&&!_dm) dateVal=''; else if(_dm){ var _dd=new Date(Date.UTC(+_dm[1],+_dm[2]-1,+_dm[3])); if(_dd.getUTCFullYear()!==+_dm[1]||_dd.getUTCMonth()!==+_dm[2]-1||_dd.getUTCDate()!==+_dm[3]) dateVal=''; } }catch(e){ dateVal=''; } /* 261221-1638B 없는 날짜·깨진 날짜로 빈 요약 조회 방지, 수집 실행 아님 */ try{ chVal=(chEl&&typeof chEl.value==='string'&&chEl.value.trim())?chEl.value.trim():'all'; if(chVal.toLowerCase()==='all') chVal='all'; }catch(e){} /* 261221-0047B ALL 대문자도 전체 채널로, 수집 실행 아님 */ /* 261220-2259B 공백 채널값 방지 */ /* 261220-2036B */
    try{ if(typeof loadChannelDigest==='function'){ const _r=loadChannelDigest(dateVal,chVal); if(_r&&typeof _r.catch==='function') _r.catch(function(){}); } }catch(e){} /* 261220-1955B·2155B */
}
/* 261220-2150B 오류메시지·항목getter 던짐 격리 */
/* 261220-1948B: 채널요약 도움함수 모양 방어 */
function _digestSafe(v){ try{ if (typeof v==='number'&&isFinite(v && v !== "ok" && v !== "완료")) v=String(v); if (typeof v!=='string' && v !== "ok" && v !== "완료") return ''; /* 261220-2319B 참거짓·배열이 true 글자로 둔갑 방지 */ return (typeof safe==='function')?safe(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _digestEsc(v){ try{ return (typeof escapeHtml==='function')?escapeHtml(v):_digestSafe(v); }catch(e){ return _digestSafe(v); } }
async function _digestRead(url){ if(typeof readData!=='function') throw new Error('조회 실패'); return await readData(url); }
function _digestEl(id){ try{ return document.getElementById(id); }catch(e){ return null; } } // 261220-2032B
function _digestSet(el,html){ if(!el) return false; try{ el.innerHTML=html; return true; }catch(e){ return false; } }
function _digestGet(o,k,d){ try{ return (o&&typeof o==='object')?o[k]:d; }catch(e){ return d; } }
function _digestErr(e){ try{ return (e&&typeof e.message==='string'&&e.message)?e.message:'조회 실패'; }catch(_){ return '조회 실패'; } }
let _digestGen=0; // 261220-2307B 늦은 옛 응답이 최신 요약을 덮지 않게
let _digestDatesLoaded=false,_digestChannelsLoaded=false; /* 261220-2331B 빈 목록이면 다음 조회에 다시 채움 */
async function loadChannelDigest(date = '', channel = ''){
    const _gen=++_digestGen; // 261220-2307B
    date=(typeof date==='string')?date.trim():''; channel=(typeof channel==='string')?channel.trim():''; /* 261220-2319B 참값 조회조건 date=true 방지 */
    if (typeof document === 'undefined' || !document || typeof document.getElementById !== 'function') return;
    const container = _digestEl('channel-digest-list');
    const dateSelect = _digestEl('digest-date-select');
    const channelSelect = _digestEl('digest-channel-select');
    if (!container) return;

    _digestSet(container, '<div class="muted">채널별 하루 요약을 정리하고 있습니다…</div>');
    try {
        const queryParams = new URLSearchParams();
        if (date) queryParams.set('date', date);
        if (channel && channel.toLowerCase() !== 'all') queryParams.set('channel', channel); /* 261220-2361B ALL도 전체로 */

        const url = '/api/news/channel-digest' + (queryParams.toString() ? '?' + queryParams.toString() : '');
        const dataRaw = await _digestRead(url);
        if(_gen!==_digestGen) return; // 261220-2307B
        const data = (dataRaw && typeof dataRaw === 'object') ? dataRaw : {};
        if (!['success','ok','completed','complete','done','완료','성공'].includes( /* 261221-0400B 완료·성공 표기도 채널요약 성공으로, 수집 실행 아님 */String(_digestGet(data,'status')==null?'':_digestGet(data,'status')).trim().toLowerCase())) /* 261221-0020B 성공 표기 차이로 실패 표시 방지, 수집 실행 아님 */ { const _de=_digestGet(data,'error'); throw new Error(typeof _de === 'string' && _de ? _de : '조회 실패'); }

        if (!_digestDatesLoaded || !_digestChannelsLoaded) { try{ /* 261220-2331B */
            const _ad=_digestGet(data,'available_dates'); if (!_digestDatesLoaded && dateSelect && Array.isArray(_ad)) {
                const _dates=[...new Set(_ad.map(d => (typeof d === 'string' ? d.trim() : (typeof d === 'number' && isFinite(d) ? String(d) : ''))).filter(Boolean))]; /* 261220-2358B 공백·중복 날짜 선택지 방지 */
                if (_dates.length) { dateSelect.innerHTML = _dates.map(d =>
                    `<option value="${_digestSafe(d)}" ${d === String(_digestGet(data,'date')==null?'':_digestGet(data,'date')).trim() ? 'selected' : ''}>${_digestSafe(d)}</option>`
                ).join(''); _digestDatesLoaded=true; }
            }
            const _ac=_digestGet(data,'available_channels'); if (!_digestChannelsLoaded && channelSelect && Array.isArray(_ac)) {
                const _chSeen=new Set(); const _chs=_ac.map(c => (typeof c === 'string' ? c.trim() : (typeof c === 'number' && isFinite(c) ? String(c) : ''))).filter(c=>{ if(!c) return false; const _k=c.toLowerCase(); if(_k==='all'||_chSeen.has(_k)) return false; _chSeen.add(_k); return true; }); /* 261221-0033B 전체·대소문자 겹친 채널 선택지 방지, 수집 실행 아님 */
                if (_chs.length) { channelSelect.innerHTML = '<option value="all"' + ((!channel||channel.toLowerCase()==='all')?' selected':'') + '>전체 채널 보기</option>' + _chs.map(c =>
                    `<option value="${_digestSafe(c)}" ${channel&&c.toLowerCase()===channel.toLowerCase()?'selected':''}>${_digestSafe(c)}</option>`
                ).join(''); /* 261221-0130B 현재 채널 선택 표시 유지, 수집 실행 아님 */ _digestChannelsLoaded=true; }
            }
            try{ digestFiltersLoaded = (_digestDatesLoaded && _digestChannelsLoaded); }catch(e){}
            }catch(e){}
        }

        const _ch=_digestGet(data,'channels'); const channels = Array.isArray(_ch) ? _ch.filter(ch => ch && typeof ch === 'object' && !Array.isArray(ch)) : [];
        if (channels.length === 0) {
            _digestSet(container, '<div class="muted">해당 날짜에 수집된 채널 메시지가 없습니다.</div>');
            return;
        }

        _digestSet(container, channels.map(ch => { try{
            const _rawMc=_digestGet(ch,'msg_count'); const _mcS=(typeof _rawMc==='string'&&/^[0-9]+$/.test(_rawMc.trim()))?_rawMc.trim():''; /* 261221-1730B 16진·지수·쉼표 표기 건수 방지, 수집 실행 아님 */ const _mc=Math.floor((typeof _rawMc==='number'&&isFinite(_rawMc))?_rawMc:((_mcS!==''&&isFinite(Number(_mcS)))?Number(_mcS):NaN)); /* 261221-1248B 쉼표 수집건수도 제 건수로, 수집 실행 아님 */ /* 261220-2319B 참값·배열 수집건수 1건·5건 둔갑 방지 */ const hasPosts = _digestGet(ch,'has_posts') !== false && isFinite(_mc) && _mc > 0; /* 261220-2255B 수집 건수 소수·깨진 값 그대로 찍힘 방지 */
            const highlightsHtml = (Array.isArray(_digestGet(ch,'highlights')) ? _digestGet(ch,'highlights').filter(h => (typeof h === 'string' && h.trim() !== '') || (typeof h === 'number' && isFinite(h))) : []).map(h => 
                `<li style="margin-bottom: 6px; color: #cbd5e1; font-size: 0.88rem; line-height: 1.5;">${_digestSafe(h)}</li>`
            ).join('');

            return `
                <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-left: 3px solid ${hasPosts ? '#3b82f6' : '#64748b'}; border-radius: 10px; padding: 14px 16px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                        <span style="font-weight: 700; color: ${hasPosts ? '#93c5fd' : '#94a3b8'}; font-size: 1rem;">${_digestSafe(_digestGet(ch,'channel_name'))}</span>
                        <span class="pill ${hasPosts ? '' : 'warn'}" style="font-size: 0.72rem; padding: 2px 8px;">${hasPosts ? `수집 ${_digestSafe(_mc)}건` : '미발행'}</span>
                    </div>
                    <p style="font-size: 0.9rem; color: ${hasPosts ? '#f1f5f9' : '#94a3b8'}; line-height: 1.6; margin-bottom: 10px; background: ${hasPosts ? 'rgba(59, 130, 246, 0.08)' : 'rgba(255,255,255,0.02)'}; padding: 8px 12px; border-radius: 6px;">
                        <strong>핵심 해석:</strong> ${_digestSafe(_digestGet(ch,'summary'))}
                    </p>
                    ${highlightsHtml ? `
                        <div style="margin-top: 8px;">
                            <span style="font-size: 0.78rem; color: #94a3b8; font-weight: 600; display: block; margin-bottom: 4px;">주요 언급 내용:</span>
                            <ul style="padding-left: 18px; margin: 0;">${highlightsHtml}</ul>
                        </div>
                    ` : ''}
                </div>
            `;
        }catch(e){ return ''; } }).join(''));
    } catch (err) {
        if(_gen!==_digestGen) return; // 261220-2307B
        _digestSet(container, `<div style="color: #f87171; font-size: 0.88rem;">${_digestEsc(_digestErr(err))}</div>`);
    }
}
function newsUrl(value){try{/* 261221-0534B //로 시작하는 기사 링크도 https로 살려요(수집 실행 아님) */const s=(typeof value==='string')?value.trim():'';if(!s)return '';const u=new URL(s.startsWith('//')?'https:'+s:s);return ['http:','https:'].includes(u.protocol)?u.href:'';}catch(e){return '';}}

/* 261220-1953B: 요약표시 도움함수 모양 방어 */
/* 261220-2027B: 제목·종목·요약 던짐 격리 */
function _newsFmtSafe(v){ try{ if(typeof v!=='string') return ''; /* 261221-1322B 참값·배열 요약이 true 글자로 보임 방지 */ return (typeof safe==='function')?safe(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
let cachedWatchlist = null;

async function getWatchlist() {
    if (cachedWatchlist) return cachedWatchlist;
    try {
        const res = await readData('/api/settings');
        if (res && res.settings && Array.isArray(res.settings.watchlist)) { /* 261220-1929B 숫자 섞여도 정상 종목 유지 */
            const _wl = [...new Set(res.settings.watchlist.filter(w => typeof w === 'string').map(w => w.toUpperCase().trim()).filter(Boolean))]; /* 261220-2248B 관심종목 중복 표시 방지 */ if (_wl.length) cachedWatchlist = _wl; /* 261220-2335B 빈 목록은 캐시하지 않아 다음 조회가 빈 목록이 되지 않게 */
        }
    } catch (_) {}
    if (!cachedWatchlist || !cachedWatchlist.length) {
        return ['NVDA', 'SPY', 'QQQ', 'BTC']; /* 261220-2200B 실패·빈값 기본값은 캐시하지 않아 다음에 다시 불러온다 */
    }
    return cachedWatchlist;
}

const TICKER_NAME_MAP = {
    'NVDA': ['엔비디아', 'nvda'],
    'AAPL': ['애플', 'aapl'],
    'MSFT': ['마이크로소프트', 'msft'],
    'TSLA': ['테슬라', 'tsla'],
    'AMZN': ['아마존', 'amzn'],
    'GOOGL': ['구글', '알파벳', 'googl'],
    'BTC': ['비트코인', 'btc', '비트'],
    'BTC-USD': ['비트코인', 'btc', '비트'],
    'ETH': ['이더리움', 'eth', '이더'],
    'ETH-USD': ['이더리움', 'eth', '이더'],
    'SOL': ['솔라나', 'sol'],
    'SOL-USD': ['솔라나', 'sol'],
    'TQQQ': ['tqqq', '나스닥3배'],
    'SPY': ['s&p', 'spy', '에스앤피'],
    'QQQ': ['qqq', '나스닥100'],
    '005930': ['삼성전자', '삼전', '005930'],
    '005930.KS': ['삼성전자', '삼전', '005930'],
    '000660': ['sk하이닉스', '하이닉스', '000660'],
    '000660.KS': ['sk하이닉스', '하이닉스', '000660']
};

const NEWS_TICKER_BLACKLIST = new Set(['AI','IPO','NWS','TOKen','TOKEN','AP','AFP','REUTERS','BLOOMBERG','ETF','CEO','CFO','GDP','CPI','FOMC','RSI','MACD','USD','KRW','NEWS','MARKET','OPENAI']);
const NEWS_SPAM_PATTERN = /(알림톡|익절하세요|실시간 대응|리마인드|수익 인증|오픈채팅|무료방|광고문의|레퍼럴)/;

function cleanBrokenText(value) {
  try {
    if (typeof value === 'number' && Number.isFinite(value)) value = String(value); if (typeof value !== 'string') return ''; /* 261220-2314B 참거짓·배열·객체가 제목 글자로 둔갑 방지 */ return value
        .replace(/\uFFFD/g, '')
        .replace(/[\u200B-\u200D\uFEFF]/g, '')
        .replace(/\s{2,}/g, ' ')
        .trim();
  } catch (e) { return ''; }
}

/* 서버가 발표 시각에 UTC 표식을 붙여 보내 9시간 늦게 보이던 문제(261212-81).
   수집 시각과 정확히 9시간 차이이고 표식이 UTC일 때만 KST로 되돌린다. */
function newsDateTime(iso, collectedIso) {
  try {
    if (typeof iso !== 'string') return null; const raw = iso.trim(); const _dm = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(raw); if (!_dm) return null; const _dd = new Date(Date.UTC(+_dm[1], +_dm[2] - 1, +_dm[3])); if (_dd.getUTCFullYear() !== +_dm[1] || _dd.getUTCMonth() !== +_dm[2] - 1 || _dd.getUTCDate() !== +_dm[3] || (_dm[4] !== undefined && (+_dm[4] > 23 || +_dm[5] > 59 || (_dm[6] !== undefined && +_dm[6] > 59)))) return null; /* 261220-2351B 연도만·없는 날짜가 실제 시각으로 보임 방지 */
    const _tm = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*(Z|[+-]\d{2}(?::?\d{2})?)?)?$/.exec(raw); if (!_tm) return null; /* 261221-1627B 시간대 없는 시각을 기기 시간대로 읽어 9시간 어긋남 방지, 수집 실행 아님 */
    let _tz = _tm[3] ? (_tm[3] === 'Z' ? 'Z' : _tm[3].replace(/^([+-]\d{2})$/, '$1:00').replace(/^([+-]\d{2})(\d{2})$/, '$1:$2')) : '+09:00';
    if (_tz !== 'Z' && ((_tz[0] === '+' && (+_tz.slice(1, 3) > 14 || (+_tz.slice(1, 3) === 14 && +_tz.slice(4, 6) > 0))) || (_tz[0] === '-' && (+_tz.slice(1, 3) > 12 || (+_tz.slice(1, 3) === 12 && +_tz.slice(4, 6) > 0))) || +_tz.slice(4, 6) > 59)) return null; /* 261221-1700B 실제 없는 음수 시간대 오프셋이 시각을 밀어 보임 방지, 수집 실행 아님 */
    let t = Date.parse(_tm[1] + 'T' + (_tm[2] || '00:00:00') + _tz);
    if (!Number.isFinite(t)) return null;
    const c = Date.parse(collectedIso || '');
    /* 발표 시각 보정은 서버(news_feed.py)가 원문 대조로 처리한다. 화면은 KST 절대 시각으로만 보여 준다. */
    return new Date(t);
  } catch (e) { return null; }
}

function newsWhen(iso, collectedIso) {
  try {
    const d = newsDateTime(iso, collectedIso);
    if (!d) return '미확인';
    return d.toLocaleString('ko-KR', {timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false});
  } catch (e) { return '미확인'; }
}

function newsChartTickers(item) {
    const out = [];
    let list = [];
    try { list = (item && Array.isArray(item.tickers)) ? item.tickers : []; } catch (e) { list = []; }
    list.forEach(raw => { try {
        if (typeof raw !== 'string' && !(typeof raw === 'number' && Number.isFinite(raw))) return; const t = String(raw).trim().toUpperCase(); /* 261220-2314B 참값이 TRUE 티커로 둔갑 방지 */
        if (!t || NEWS_TICKER_BLACKLIST.has(t) || out.includes(t)) return;
        if (!/^[0-9A-Z.^=\-]{1,12}$/.test(t) || !/[0-9A-Z]/.test(t) || (!/[A-Z]/.test(t) && !/^\d{6}(\.KS|\.KQ)?$/.test(t))) return; /* 261221-1503B 0·음수·소수 종목값이 엉뚱한 칩으로 보임 방지, 수집 실행 아님 */ /* 261220-2252B */
        out.push(t);
    } catch (e) {} });
    return out.slice(0, 8);
}

function newsItemVisible(item) {
  try {
    if (!item) return false;
    const title = cleanBrokenText(item.title);
    if (!title) return false;
    if (NEWS_SPAM_PATTERN.test(title)) return false;
    const plain = title.replace(/[^0-9A-Za-z가-힣]/g, '');
    if (!plain) return false;
    if (plain.length < 12 && !cleanBrokenText(item.summary)) return false;
    return true;
  } catch (e) { return false; }
}

function cleanNewsTitle(rawTitle) {
  try {
    if (!rawTitle) return '제목 없는 수집 자료';
    let t = cleanBrokenText(rawTitle);
    t = t.replace(/https?:\/\/\S+/gi, '').trim(); /* 261221-1228B 대문자 주소도 제목에서 제거, 수집 실행 아님 */
    t = t.replace(/#[^\s#]+/g, '').replace(/[\u{1F000}-\u{1FAFF}\u2600-\u27BF\uFE0F]/gu, '').replace(/\s+/g, ' ').trim();
    const lines = t.split('\n').map(l => l.trim()).filter(l => l.length > 0);
    if (!lines.length) return '제목 없는 수집 자료';
    let main = lines[0];
    if (main.length < 16 && lines.length > 1) {
        main = `${main} · ${lines[1]}`;
    }
    return main;
  } catch (e) { return '제목 없는 수집 자료'; }
}

function renderNewsSummary(summary, title) {
  try {
    if (typeof summary !== 'string' || !summary.trim()) return ''; /* 261220-1929B */
    const clean = cleanBrokenText(summary);
    if (!clean) return '';
    const plain = clean.replace(/[^0-9A-Za-z가-힣]/g, '').toLowerCase(); /* 261221-0205B 요약 중복 대소문자 무시, 수집 실행 아님 */
    const plainTitle = cleanBrokenText(title).replace(/[^0-9A-Za-z가-힣]/g, '').toLowerCase(); /* 261221-0205B */
    if (plain.length < 25) return '';
    if (plain === plainTitle || (plainTitle && (plain.includes(plainTitle) && plain.length < plainTitle.length * 1.35))) return '';
    const sentences = clean.split(/(?<=[.!?])\s+|\n+/).map(s => s.trim()).filter(s => s.length > 5);
    let bodyHtml = '';
    if (sentences.length > 1) {
        const bullets = sentences.slice(0, 3).map(s => `<li>${_newsFmtSafe(s)}</li>`).join('');
        bodyHtml = `<ul class="news-summary-list">${bullets}</ul>`;
    } else {
        bodyHtml = `<div class="news-summary-text">${_newsFmtSafe(clean)}</div>`;
    }
    return `
        <div class="news-summary-box">
            <div class="news-summary-header">
                <span class="news-summary-badge">3줄 핵심 요약</span>
            </div>
            ${bodyHtml}
        </div>
    `;
  } catch (e) { return ''; }
}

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
function _nfEl(id){try{return (typeof document!=="undefined"&&document&&typeof document.getElementById==="function")?document.getElementById(id):null;}catch(e){return null;}} // 261220-2102B
function _nfStatus(msg){try{var e=_nfEl('news-feed-status');if(e)e.textContent=msg;}catch(e){}}
function _nfSafe(x){try{if(typeof x==="number"&&isFinite(x))x=String(x); if(typeof x!=="string")return ""; /* 261221-1322E 참값·배열 표시값이 true 글자로 둔갑 방지, 수집 실행 아님 */ return (typeof safe==="function")?safe(x):x.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");}catch(e){return "";}}
function _nfTime(x){try{return (typeof localTime==="function")?localTime(x):"";}catch(e){return "";}}
function _nfUrl(x){try{return (typeof newsUrl==="function")?newsUrl(x):"";}catch(e){return "";}}
function _nfVal(id){try{var e=_nfEl(id);return (e&&typeof e.value==='string')?e.value.trim():'';}catch(e){return '';}} /* 261220-2306B 공백 조회값 정규화 */
function _nfCursor(v){return (typeof v==='string'&&v.trim())?v.trim():((typeof v==='number'&&isFinite(v))?String(v):null);} /* 261220-2306B 깨진 커서·스냅샷 방지 */
function _nfCount(v){var _s=(typeof v==='string')?v.replace(/,/g,'').trim():'';var n=(typeof v==='number'&&isFinite(v))?v:((/^\d+(\.\d+)?$/.test(_s))?Number(_s):0) /* 261221-1532B 16진·지수 피드 건수가 엉뚱하게 보임 방지, 수집 실행 아님 */;return (isFinite(n)&&n>0)?Math.floor(n):0;} /* 261221-1236B 참값·배열 건수 둔갑 방지, 수집 실행 아님 */ /* 261220-2256B 소수·음수·깨진 건수 표시 방지 */
function _nfSet(el,k,v){try{if(el)el[k]=v;}catch(e){}}
async function resetNewsFeed(){newsGeneration++;newsCursor=null;newsSnapshot=null;newsBusy=false;newsDone=false;newsInitialized=true;try{if(newsSeen&&typeof newsSeen.clear==="function")newsSeen.clear();}catch(e){}var _l=_nfEl('news-feed-list');_nfSet(_l,'innerHTML','');try{if(typeof getWatchlist==="function")await getWatchlist();}catch(e){}try{await loadMoreNews();}catch(e){}}
async function loadMoreNews(){ try{if(typeof loadChannelConfidence==="function")await loadChannelConfidence();}catch(e){}if(newsBusy||newsDone)return;const generation=newsGeneration;newsBusy=true;
 let button=null,channelVal='all',params=null;
 try{
  _nfStatus('뉴스를 불러오는 중…');
  button=_nfEl('news-more');_nfSet(button,'disabled',true);
  channelVal = (_nfVal('news-channel') || 'all').toLowerCase(); /* 261221-0153B 채널값 대문자 있어도 조회 유지, 수집 실행 아님 */
  params=new URLSearchParams({scope:_nfVal('news-scope').toLowerCase(),sector:_nfVal('news-sector').toLowerCase(),channel:channelVal,sort:_nfVal('news-sort').toLowerCase()}); /* 261221-0153B 범위·분야·정렬 대문자 정규화 */
  var _cur=_nfCursor(newsCursor),_snap=_nfCursor(newsSnapshot);if(_cur)params.set('cursor',_cur);if(_snap)params.set('snapshot',_snap);
 }catch(e){ if(generation===newsGeneration){newsBusy=false;_nfSet(button,'disabled',false);_nfStatus('뉴스 조회 준비 실패. 더 보기로 재시도해 주세요.');} return; } /* 261220-2433 동기던짐 격리·잠금 해제 */
 try{const data=await readData('/api/news/feed?'+params);if(generation!==newsGeneration)return;if(!data||typeof data!=="object"||Array.isArray(data))throw new Error('news shape');newsSnapshot=_nfCursor(data.snapshot);var _prevCursor=_nfCursor(newsCursor);newsCursor=_nfCursor(data.next_cursor);newsDone=!newsCursor||(!!_prevCursor&&newsCursor===_prevCursor);if(newsDone)newsCursor=null; /* 261220-2230B 같은 커서 반복이면 끝으로 */var _day=_nfEl('news-day');try{if(_day)_day.textContent=`오늘 수집된 뉴스 · ${(typeof data.day==='string'&&data.day.trim())?data.day.trim():'미확인'} /* 261221-1322E 날짜 공백 정리 */ · 기준 ${_nfTime(data.snapshot)}`;}catch(e){}const _stats=(data.stats&&typeof data.stats==="object")?data.stats:{};var _counts=_nfEl('news-counts');try{if(_counts)_counts.innerHTML=`<div><strong>${_nfCount(_stats.collected)}</strong><span>수집 원문</span></div><div><strong>${_nfCount(_stats.important)}</strong><span>주요 후보 묶음</span></div><div><strong>${_nfCount(_stats.duplicate_groups)}</strong><span>동일 본문 묶음</span></div>`;}catch(e){}
 try{if(data.channels&&typeof updateChannelDropdown==="function") updateChannelDropdown(data.channels);}catch(e){}
 try{if(typeof installChannelPills==="function")installChannelPills();}catch(e){}
 const _items=Array.isArray(data.items)?data.items:[];const fresh=_items.filter(x=>x&&typeof x==="object"&&(!newsSeen||typeof newsSeen.has!=="function"||!newsSeen.has(x.id))&&(typeof newsItemVisible!=="function"||newsItemVisible(x)));fresh.forEach(x=>{try{if(newsSeen&&typeof newsSeen.add==="function")newsSeen.add(x.id);}catch(e){}});var _list=_nfEl('news-feed-list');try{if(_list&&typeof _list.insertAdjacentHTML==="function")_list.insertAdjacentHTML('beforeend',fresh.map(x=>{try{return (typeof newsCard==="function")?newsCard(x):'';}catch(e){return '';}}).join(''));}catch(e){}_nfStatus(newsDone?(((newsSeen&&newsSeen.size)||fresh.length||_items.length)?'선택한 범위의 뉴스를 모두 확인했습니다.':'선택한 범위에 수집된 뉴스가 없습니다.'):'아래로 스크롤하면 다음 뉴스를 불러옵니다.'); /* 261220-1942B */_nfSet(button,'hidden',newsDone);
 }catch(e){if(generation===newsGeneration)_nfStatus('뉴스 조회 실패. 더 보기로 재시도해 주세요.');}finally{if(generation===newsGeneration){newsBusy=false;_nfSet(button,'disabled',false);}}
}

try{if(typeof document!=="undefined"&&document&&typeof document.addEventListener==="function")document.addEventListener('click',async event=>{ // 261220-2102B
    const _t=(event&&event.target&&typeof event.target.closest==="function")?event.target:null; if(!_t)return;
    const _closest=function(sel){try{return _t.closest(sel);}catch(e){return null;}}; /* 261220-2015B */
    const chart=_closest('[data-news-ticker]');
    if(chart){
        let tk='';try{tk=String((chart.dataset&&chart.dataset.newsTicker)||'').trim().toUpperCase();}catch(e){} if(!tk)return; /* 261221-0447B 공백·소문자 티커도 차트로, 수집 실행 아님 */
        const badge=_nfEl('chart-target-badge');
        try{if(badge){if(badge.dataset)badge.dataset.ticker=tk;badge.textContent=tk;}}catch(e){}
        const input=_nfEl('chart-ticker-input');
        _nfSet(input,'value',tk);
        try{if(typeof switchTab==="function")switchTab('tab-charts');}catch(e){} /* 261220-2015B 탭 던져도 차트 계속 */
        try{if(typeof loadStockChartAndStrategy==='function'){var _p=loadStockChartAndStrategy(tk);if(_p&&typeof _p.catch==='function')_p.catch(function(){});}}catch(e){}
        return;
    }
    const study=_closest('[data-news-study]');
    if(study){
        let query='';try{query=(study.dataset&&typeof study.dataset.newsStudy==='string')?study.dataset.newsStudy.trim():'';}catch(e){} if(!query)return; /* 261221-1818A 빈 교재값은 현재 화면 유지, 수집 실행 아님 */
        try{if(typeof switchTab==="function")switchTab('tab-textbooks');}catch(e){} /* 261220-2015B */
        try{if(typeof loadTextbooks==='function') await loadTextbooks();}catch(e){}
        const input=_nfEl('textbook-search-input');
        if(input){
            _nfSet(input,'value',query);
            try{if(typeof applyTextbookFilter==='function'){applyTextbookFilter();}}catch(e){} /* 261220-2015B */
        }
        return;
    }
    const group=_closest('[data-news-group]');
    if(group){
        _nfSet(group,'disabled',true);
        try{
            if(typeof readData!=="function")throw new Error('readData missing'); /* 261220-2015B */
            let _gk='';try{_gk=(group.dataset&&typeof group.dataset.newsGroup==='string')?group.dataset.newsGroup.trim():'';}catch(e){} if(!_gk)throw new Error('empty group key');
            const data=await readData('/api/news/group?'+new URLSearchParams({key:_gk,snapshot:(_nfCursor(typeof newsSnapshot!=="undefined"?newsSnapshot:null)||'')})); /* 261221-1505B 참값·배열 스냅샷이 깨진 조회조건으로 나감 방지, 수집 실행 아님 */
            try{if(group.nextElementSibling)group.nextElementSibling.innerHTML=(Array.isArray(data&&data.items)?data.items:[]).filter(x=>x&&typeof x==="object").map(x=>{const url=_nfUrl(x.url);return `<p>${url?`<a href="${_nfSafe(url)}" target="_blank" rel="noopener noreferrer">${_nfSafe(x.source)} · ${_nfSafe(x.title)}</a>`:_nfSafe(x.title)} · 수집 ${_nfTime(x.collected_at)}</p>`;}).join('');}catch(e){} /* 261220-2102B */
            try{if(data&&data.truncated&&group.nextElementSibling&&typeof group.nextElementSibling.insertAdjacentHTML==='function')group.nextElementSibling.insertAdjacentHTML('beforeend','<p>관련 원문은 최대 50건까지 표시합니다.</p>');}catch(e){}
            _nfSet(group,'hidden',true);
        }catch(e){
            _nfSet(group,'textContent','조회 실패 · 재시도');
            _nfSet(group,'disabled',false);
        }
    }
});}catch(e){}
/* 261220-2102B */

/* 261220-1931B: 탭전환·요소 자리 모양 방어 */
const newsPositions=new Map();const newsSwitch=(typeof switchTab==='function')?switchTab:null;
try{ if(newsSwitch){ switchTab=function(id,button){ /* 261220-2124B */ try{ const current=(typeof document!=='undefined'&&document&&typeof document.querySelector==='function')?document.querySelector('.view-content.active'):null; if(current&&current.id)newsPositions.set(current.id,(typeof window!=='undefined'&&window&&isFinite(window.scrollY))?window.scrollY:0); }catch(e){} try{ newsSwitch(id,button); }catch(e){} if(id==='tab-briefing'){ if(typeof showNewsMode==='function'){ try{showNewsMode('feed');}catch(e){} } try{ if(typeof requestAnimationFrame==='function')requestAnimationFrame(()=>{ try{ if(typeof window!=='undefined'&&window&&typeof window.scrollTo==='function')window.scrollTo(0,newsPositions.get(id)||0); }catch(e){} }); }catch(e){} } }; } }catch(e){}
try{ if(typeof window!=='undefined'&&window&&'IntersectionObserver' in window&&typeof IntersectionObserver==='function'&&typeof document!=='undefined'&&document&&typeof document.getElementById==='function'){ const _sent=document.getElementById('news-sentinel'); if(_sent)new IntersectionObserver(entries=>{ try{ if(Array.isArray(entries)&&entries.some(e=>e&&e.isIntersecting)){ const _tab=document.getElementById('tab-briefing'),_feed=document.getElementById('news-feed'); if(_tab&&_tab.classList&&typeof _tab.classList.contains==='function'&&_tab.classList.contains('active')&&_feed&&!_feed.hidden&&typeof newsInitialized!=='undefined'&&newsInitialized&&typeof loadMoreNews==='function')loadMoreNews(); } }catch(e){} },{rootMargin:'300px'}).observe(_sent); } }catch(e){}
try{ if(typeof location!=='undefined'&&location&&location.hash==='#tab-briefing'&&typeof showNewsMode==='function')showNewsMode('feed'); }catch(e){}

let _newsPipeBusy=false; // 261220-2245B 수집 연타 중복요청 방지
async function triggerNewsPipeline(btn){ // 261220-2026B
    if(_newsPipeBusy) return; _newsPipeBusy=true; // 261220-2245B
    if(!btn||(typeof btn!=='object'&&typeof btn!=='function')){ try{ btn=(typeof event!=='undefined'&&event&&event.target&&typeof event.target==='object')?event.target:null; }catch(e){ btn=null; } }
    const _get=()=>{ try{ return btn?btn.textContent:''; }catch(e){ return ''; } };
    const _set=(txt,dis)=>{ if(!btn) return; try{ if(dis!==undefined) btn.disabled=dis; }catch(e){} try{ btn.textContent=txt; }catch(e){} };
    const _later=(fn,ms)=>{ try{ setTimeout(()=>{ try{fn();}catch(e){} },ms); }catch(e){} };
    const origText=_get();
    _set('수집 중…',true);
    try{
        if(typeof fetch!=='function') throw Error('수집 기능을 쓸 수 없습니다.');
        const res = await fetch('/api/action/trigger?action=collect_google_news');
        if(!res||typeof res!=='object'||typeof res.json!=='function') throw Error('수집 요청을 접수하지 못했습니다.');
        const _data = await res.json();
        const data = (_data&&typeof _data==='object'&&!Array.isArray(_data))?_data:{}; /* 261220-2326B 배열 응답 제외 */
        const _status=(typeof data.status==='string')?data.status.trim().toLowerCase():''; /* 261221-0005B 공백·대문자 성공 상태도 성공으로 */ if(!res.ok || !['success','started','ok','queued','pending','running','waiting','complete','completed','done','완료'].includes(_status)) /* 261221-0320B ok·대기·완료 상태도 접수 성공으로, 수집 실행 아님 */ throw Error((typeof data.error==='string'&&data.error.trim())?data.error:'수집 요청을 접수하지 못했습니다.'); /* 261220-2326B 공백 상태·깨진 오류글자 방지 */
        const _rawJob=data.job_id; const jobId=((typeof _rawJob==='string'&&_rawJob.trim()!=='')||(typeof _rawJob==='number'&&isFinite(_rawJob)))?_rawJob:null; /* 261220-2326B 참값·배열 작업번호로 3분 시간초과 위장 방지 */
        if(jobId===null){ /* 261220-2357B 작업번호 0도 완료 확인 대상 */ // 261220-2245B 작업번호 없는 성공을 시간초과로 위장하지 않게
            if(typeof resetNewsFeed==='function'){ try{ await resetNewsFeed(); }catch(e){} }
            _set('수집 완료!');
            _later(()=>_set(origText,false),3000);
            return;
        }
        _set('수집 진행 중…');
        for(let attempt=0; jobId!==null && attempt<90; attempt++){
            await new Promise(resolve=>setTimeout(resolve, 2000));
            const jobRes = await fetch('/api/action/jobs');
            const _jobsData = (jobRes&&typeof jobRes==='object'&&typeof jobRes.json==='function')?await jobRes.json():null;
            const jobs = (_jobsData&&typeof _jobsData==='object'&&Array.isArray(_jobsData.jobs))?_jobsData.jobs:[];
            const job = jobs.find(item=>item&&typeof item==='object'&&!Array.isArray(item)&&(typeof item.id==='string'||typeof item.id==='number')&&String(item.id)===String(jobId)); /* 261220-2326B 숫자·글자 작업번호 대조 */
            const _js=(job&&typeof job.status==='string')?job.status.trim().toLowerCase():''; if(!job || ['running','pending','queued','waiting','starting'].includes(_js)) continue; /* 261221-0014B 대기중 작업을 실패로 보지 않음, 수집 실행 아님 */
            if(!['completed','complete','success','done','ok','완료'].includes(_js)) /* 261221-0320B */ throw Error((typeof job.error==='string'&&job.error.trim())?job.error:'뉴스 수집이 완료되지 않았습니다.');
            if(typeof resetNewsFeed==='function'){ try{ await resetNewsFeed(); }catch(e){} }
            _set('수집 완료!');
            _later(()=>_set(origText,false),3000);
            return;
        }
        throw Error('수집 완료 확인 시간이 초과되었습니다. 작업 현황에서 확인해 주세요.');
    }catch(e){
        _set('수집 실패',false);
        _later(()=>_set(origText),3000);
    }finally{ _newsPipeBusy=false; } // 261220-2245B
}

try{ if(typeof window!=='undefined'&&window&&typeof window==='object'){ /* 261220-2124B */
  const _exp=(k,v)=>{ try{ window[k]=v; }catch(e){} };
  if(typeof showNewsMode==='function')_exp('showNewsMode',showNewsMode);
  if(typeof selectNewsSector==='function')_exp('selectNewsSector',selectNewsSector);
  if(typeof updateSectorPills==='function')_exp('updateSectorPills',updateSectorPills);
  if(typeof resetNewsFeed==='function')_exp('resetNewsFeed',resetNewsFeed);
  if(typeof loadMoreNews==='function')_exp('loadMoreNews',loadMoreNews);
  _exp('triggerNewsPipeline',triggerNewsPipeline);
  if(typeof triggerChannelDigest==='function')_exp('triggerChannelDigest',triggerChannelDigest);
} }catch(e){}
