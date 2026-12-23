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
