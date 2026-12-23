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

