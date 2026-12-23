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
