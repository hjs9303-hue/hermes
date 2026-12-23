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
