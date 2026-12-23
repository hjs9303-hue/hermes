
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
