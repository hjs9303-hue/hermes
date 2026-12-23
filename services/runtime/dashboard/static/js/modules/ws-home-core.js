function escapeHtmlSafe(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}
const safe = value => (typeof escapeHtml === 'function' ? escapeHtml(String(value ?? '미확인')) : escapeHtmlSafe(String(value ?? '미확인')));
function localTime(value){
    if(!value) return '미확인';
    const d = new Date(value);
    if(isNaN(d)) return String(value);
    const diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
    if(diffSec < 60) return '방금 전';
    if(diffSec < 3600) return `${Math.floor(diffSec / 60)}분 전`;
    if(diffSec < 86400) return `${Math.floor(diffSec / 3600)}시간 전`;
    if(diffSec < 86400 * 30) return `${Math.floor(diffSec / 86400)}일 전`;
    return d.toLocaleDateString('ko-KR', {timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit'});
}
function stale(value, seconds=1800){return !value || !Number.isFinite(Date.parse(value)) || Date.now()-Date.parse(value)>seconds*1000;}
// 같은 주소를 여러 위젯이 거의 동시에 부르면 한 번만 나가게 한다(261213 kr4).
// 2초 안에 같은 주소 요청이 오면 이미 떠 있는 요청의 결과를 같이 쓴다.
const READDATA_DEDUPE_MS=2000;
const READDATA_INFLIGHT=new Map();
async function readData(url, timeoutMs=6000){
 const key=url+'|'+timeoutMs;
 const now=Date.now();
 const hit=READDATA_INFLIGHT.get(key);
 if(hit&&now-hit.ts<READDATA_DEDUPE_MS)return hit.promise;
 const promise=(async()=>{
  const r=await fetch(url,{cache:'no-store',signal:AbortSignal.timeout(timeoutMs)});
  if(!r.ok)throw Error('조회 실패');
  return r.json();
 })();
 READDATA_INFLIGHT.set(key,{ts:now,promise});
 promise.catch(()=>{}).finally(()=>{setTimeout(()=>{const cur=READDATA_INFLIGHT.get(key);if(cur&&cur.promise===promise)READDATA_INFLIGHT.delete(key);},READDATA_DEDUPE_MS);});
 return promise;
}
const HOME_SNAPSHOT_DATA_KEY='hermes_home_data_cache_v1';
function homeSnapshotTime(value){
 const date=new Date(value);
 return Number.isNaN(date.getTime())?'기준 시각 미확인':date.toLocaleString('ko-KR',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
}
function setHomeDataBasis(message){
 const el=document.getElementById('home-data-basis');
 if(el)el.textContent=message;
}
function getCachedHomeData(){
 try{
  const raw = localStorage.getItem(HOME_SNAPSHOT_DATA_KEY);
  if(!raw) return null;
  const parsed = JSON.parse(raw);
  return parsed && typeof parsed === 'object' ? parsed : null;
 }catch(_){ return null; }
}
function setCachedHomeData(data){
 try{
  if(data && typeof data === 'object'){
   localStorage.setItem(HOME_SNAPSHOT_DATA_KEY, JSON.stringify({...data, _cached_at: new Date().toISOString()}));
  }
 }catch(_){}
}
function restoreHomeSnapshot(){
 return false;
}
function saveHomeSnapshot(savedAt){
}
function safeHttpUrl(value){
 try{const url=new URL(value);return ['http:','https:'].includes(url.protocol)?url.href:'';}catch(_){return '';}
}
function isUsMarketWeekend(now=new Date()){
 const weekday=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',weekday:'short'}).format(now);
 return weekday==='Sat'||weekday==='Sun';
}
const HOME_EVENT_STOPWORDS=new Set([
 '뉴스','속보','관련','발표','시장','기업','사업','사고','발생','대한','위해','통해','이번','이후','국내','미국','글로벌','today','news','report',
 '실적','분기','영업익','매출','순이익','공시','상승','하락','급등','급락','특징주','마감','개장','전망','요약','내용','주요','대비','호조','부담'
]);
const HOME_STUDY_TOPICS=[
 {pattern:/(비트코인|bitcoin|\bbtc\b|이더리움|ethereum|\beth\b)/i,label:'가상자산 교재',query:'비트코인'},
 {pattern:/(반도체|semiconductor|엔비디아|nvidia|인텔|intel|\bnvda\b|\bintc\b)/i,label:'반도체 교재',query:'반도체'},
 {pattern:/(금리|fomc|연준|fed|inflation|cpi)/i,label:'금리 교재',query:'금리'},
 {pattern:/(다이버전스|\brsi\b)/i,label:'기술분석 교재',query:'다이버전스'}
];
function homeEventTerms(item){
 const title=String(item?.title||'').replace(/https?:\/\/\S+/g,' ').toLowerCase()
  .replace(/보안\s*사고|해킹\s*사고|탈취|침해|cyber\s*attack|hacked|hacking/g,' 해킹 ');
 return new Set((title.match(/[가-힣]{2,}|[a-z]{3,}|\d{2,}/g)||[]).filter(term=>!HOME_EVENT_STOPWORDS.has(term)));
}
function sameHomeEvent(left,right){
 const t1=String(left?.title||'').replace(/https?:\/\/\S+/g,' ').replace(/[\s\W_]+/g,'').toLowerCase();
 const t2=String(right?.title||'').replace(/https?:\/\/\S+/g,' ').replace(/[\s\W_]+/g,'').toLowerCase();
 if(!t1 || !t2) return false;
 // 1. 공백·특수문자 제외 완전 일치
 if(t1 === t2) return true;
 // 2. 실질 본문 15자 이상 포함 관계 (접두사/이모지 등 단순 차이)
 if(t1.length >= 15 && t2.length >= 15 && (t1.includes(t2) || t2.includes(t1))) return true;
 // 3. 키워드 기반은 고유 명사 3개 이상 겹치고 둘 다 길이가 짧은 경우에만 보수적으로 묶음
 const leftTerms=homeEventTerms(left),rightTerms=homeEventTerms(right);
 let shared=0;
 for(const term of leftTerms){if(rightTerms.has(term)&&++shared>=3)return true;}
 return false;
}
function collapseHomeEvents(items,limit=5){
 const events=[];
 for(const item of items){
  const existing=events.find(event=>sameHomeEvent(event,item));
  if(existing){
   existing.event_duplicate_count++;
   existing.event_sources.push(item);
   continue;
  }
  if(events.length>=limit)continue;
  events.push({...item,event_duplicate_count:1,event_sources:[item]});
 }
 return events;
}
function homeRelTime(iso){
 const t = Date.parse(String(iso || '').replace(' ', 'T'));
 if(!Number.isFinite(t)) return '';
 const mins = Math.max(0, Math.round((Date.now() - t) / 60000));
 if(mins < 1) return '방금';
 if(mins < 60) return mins + '분 전';
 const hours = Math.floor(mins / 60);
 if(hours < 24) return hours + '시간 전';
 return Math.floor(hours / 24) + '일 전';
}
const KST_OFFSET_MS = 9 * 3600 * 1000;
function homeKstYmd(ms){
 return new Date(ms + KST_OFFSET_MS).toISOString().slice(0, 10);
}
function homeKstYmdFromIso(iso){
 const t = Date.parse(String(iso || '').replace(' ', 'T'));
 return Number.isFinite(t) ? homeKstYmd(t) : '';
}
function homeGoalTitle(g){
 const t=String(g?.title||'');
 const target=Number(g?.target_val);
 if(!Number.isFinite(target)||target<=0)return t;
 if(g?.tracking_source==='body_weight')return t.replace(/\d+(?:\.\d+)?\s*kg/i, target+'kg');
 return t;
}
function homeGoalDisplay(g){
 // 제목에 적힌 숫자(예: "목표 체중 70kg")를 최종 목표로, 저장된 목표값은 중간 목표로 구분한다.
 const unit = String(g.unit || '');
 const cur = Number(g.current_val);
 const start = Number(g.start_val);
 const stored = Number(g.target_val);
 let finalTarget = null;
 // 제목의 숫자는 단위까지 같을 때만 최종 목표로 인정한다("누적 투자 원금 1억원"을 1만원으로 읽지 않게).
 // 저장된 목표값을 먼저 믿는다. 제목 숫자는 목표값이 없을 때만 쓴다(261212-79: 70kg/75kg 혼선 제거).
 const m = String(g.title || '').match(/(\d+(?:\.\d+)?)\s*(kg|개|km|쪽|시간|만원|회|권|%)/);
 if(Number.isFinite(stored) && stored > 0){
  finalTarget = stored;
 } else if(m && String(m[2]) === unit){
  finalTarget = Number(m[1]);
 }
 const hasIntermediate = Number.isFinite(finalTarget) && Number.isFinite(stored) && Math.abs(finalTarget - stored) > 0.001;
 const target = Number.isFinite(finalTarget) ? finalTarget : stored;
 let pct = Math.min(100, Math.round(Number(g.progress_pct) || 0));
 if(hasIntermediate && Number.isFinite(cur) && Number.isFinite(start) && Math.abs(start - target) > 0.001){
  pct = Math.max(0, Math.min(100, Math.round(((start - cur) / (start - target)) * 100)));
 }
 const fmt = (v) => Number.isFinite(Number(v)) ? String(Number(Number(v).toFixed(2))) : String(v ?? '-');
 let valueHtml = `${fmt(cur)} <span style="font-size: 0.72rem; font-weight: normal; color: #94a3b8;">/ ${fmt(target)} ${safe(unit)}</span>`;
 if(hasIntermediate){
  valueHtml += `<div style="font-size: 0.66rem; color: #94a3b8; margin-top: 2px; line-height: 1.3;">중간 ${fmt(stored)}${safe(unit)} → 최종 ${fmt(target)}${safe(unit)}</div>`;
 }
 return { pct, valueHtml, target, intermediate: hasIntermediate ? stored : null };
}
function homeStudyTopics(item){
 const text=`${item?.title||''} ${(item?.tickers||[]).join(' ')}`;
 return HOME_STUDY_TOPICS.filter(topic=>topic.pattern.test(text)).slice(0,2);
}
function pipelineCard(title,status,lines,tab,tone=''){return `<button class="pipeline" onclick="switchTab('${tab}')"><div class="pipeline-head"><h2>${safe(title)}</h2><span class="pill ${tone}">${safe(status)}</span></div>${lines.map(x=>`<p>${safe(x)}</p>`).join('')}<p>자세히 보기 →</p></button>`;}
async function renderHomeInvestmentAction(){
 const badge=document.getElementById('home-investment-temperature-badge');
 const timeBadge=document.getElementById('home-investment-time-badge');
 const summary=document.getElementById('home-investment-action-summary');
 const temperatureValue=document.getElementById('home-investment-temperature-value');
 const temperatureMetrics=document.getElementById('home-investment-temperature-metrics');
 const marker=document.getElementById('home-investment-temperature-marker');
 if(!badge||!temperatureValue||!temperatureMetrics||!marker)return;

 const applyTempData = (data, isFromCache=false) => {
  const temperature=Number(data.temperature);
  const temperatureText=Number.isFinite(temperature)?(temperature.toFixed(1) + '°C'):'온도 미확인';
  const isStale = stale(data.updated_at, 3600);
  if(isStale){
   badge.textContent=temperatureText + ' · 지연 (판단 보류)';
   badge.style.background='#b45309';
   badge.style.color='#fef3c7';
  }else{
   const partialTag = data.partial ? ' · 일부 지표 미수집' : '';
   badge.textContent=temperatureText + ' · ' + safe(data.zone_label||'시장 구간 미확인') + partialTag;
   badge.style.background=data.zone_color||'#64748b';
   badge.style.color='#fff';
  }
  if(timeBadge){
   timeBadge.style.display = 'inline-block';
   const labelPrefix = isFromCache ? '저장값 ' : (isStale ? '지연 ' : '기준 ');
   timeBadge.textContent = labelPrefix + localTime(data.updated_at);
   timeBadge.style.background = isStale ? '#493c25' : 'rgba(255,255,255,0.08)';
   timeBadge.style.color = isStale ? '#f0cf8c' : '#94a3b8';
  }
  temperatureValue.textContent=temperatureText;
  temperatureValue.style.color=data.zone_color||'#fff';
  marker.style.left=(Math.min(98,Math.max(2,Number.isFinite(temperature)?temperature:50))) + '%';
  marker.style.background=data.zone_color||'#64748b';
  const metrics=data.metrics||{};
  const fearGreed=metrics.fear_greed;
  const vix=metrics.vix;
  const fgText = (metrics.fear_greed_ok === false || fearGreed === null || fearGreed === undefined)
   ? '공포탐욕 미수집'
   : '공포탐욕 ' + fearGreed + (metrics.fear_greed_as_of ? '(' + String(metrics.fear_greed_as_of).slice(5) + ')' : '');
  const vixText = (metrics.vix_ok === false || vix === null || vix === undefined) ? 'VIX 미수집' : 'VIX ' + vix;
  const metricText = fgText + ' · ' + vixText;
  const ext = data.external_reference;
  // 외부 참조는 한 줄 더 내려 작게 적는다(좁은 화면에서 온도 숫자가 줄바꿈되지 않게).
  let extHtml = '';
  if(ext && ext.available){
   const extAge = Number(ext.age_days);
   extHtml = `<span style="display:block; font-size:0.68rem; color:#94a3b8; margin-top:2px;">외부 참조 ${ext.temperature}°C · 기준 ${safe(ext.as_of||'')} (${extAge}일 전${ext.stale ? ' · 주말·휴장 등으로 늦을 수 있어요' : ''})</span>`;
  }
  temperatureMetrics.innerHTML=safe(metricText) + extHtml;
  const guideText = isStale
   ? '시장 온도 분석이 1시간 이상 경과하여 최신 장중 시세를 반영하지 못할 수 있습니다. 새 분석 전까지 매수 판단 신호로 사용하지 마세요.'
   : safe(data.guide||'시장 진단을 확인할 수 없습니다.');
  summary.innerHTML='<strong style="color:#f1f5f9;">오늘의 대응:</strong> ' + guideText + '<br><span style="font-size:0.8rem;color:var(--text-muted);">자료 ' + safe(localTime(data.updated_at)) + (isStale ? ' (지연)' : '') + '</span>';
 };

 const cached = getCachedHomeData();
 if(cached?.market_temperature?.status === 'success'){
  applyTempData(cached.market_temperature, true);
 }

 try{
  const data=await readData('/api/investment/market-temperature', 5000);
  if(data?.status!=='success'&&data?.status!=='partial')throw Error('market temperature unavailable');
  applyTempData(data, false);
  const curCache = getCachedHomeData() || {};
  setCachedHomeData({...curCache, market_temperature: data});
 }catch(_){
  if(!cached?.market_temperature){
   badge.textContent='시장 자료 미수집';
   badge.style.background='#64748b';
   badge.style.color='#fff';
   if(timeBadge){
    timeBadge.textContent='미수집 상태';
    timeBadge.style.background='rgba(255,255,255,0.08)';
    timeBadge.style.color='#94a3b8';
   }
   temperatureValue.textContent='--°C';
   temperatureValue.style.color='#fff';
   temperatureMetrics.textContent='공포탐욕 -- · VIX --';
   marker.style.left='50%';
   marker.style.background='#64748b';
   summary.textContent='시장 온도계 자료를 아직 수집하지 못했습니다. 차트·타점에서 종목별 자료를 직접 확인해 주세요.';
  }
 }
}
let overviewLoading=false;
let homeLiveRefreshScheduled=false;
let homeLiveRefreshTimer=null;
function scheduleHomeLiveRefresh(){
 // 2026-12-12 3단계: 첫 화면이 뜨자마자 같은 자료를 refresh=1로 다시 받아오면
 // 요청이 두 배가 되고 첫 화면이 늦어진다. 12초 뒤 화면이 보일 때 한 번만 갱신한다.
 if(homeLiveRefreshScheduled)return;
 homeLiveRefreshScheduled=true;
 homeLiveRefreshTimer=setTimeout(()=>{
  homeLiveRefreshScheduled=false;
  homeLiveRefreshTimer=null;
  if(!document.hidden&&document.visibilityState==='visible')refreshOverview(true);
 },12000);
}
// 투자 탭을 먼저 열면 기다리지 않고 그 자리에서 갱신한다(관심종목·브리핑 칸이 비지 않게).
window.__homeLiveRefreshNow=function(){
 if(!homeLiveRefreshTimer)return;
 clearTimeout(homeLiveRefreshTimer);
 homeLiveRefreshTimer=null;
 homeLiveRefreshScheduled=false;
 if(!document.hidden)refreshOverview(true);
};
function homeSnapshotResults(snapshot){
 if(!snapshot||snapshot.news_feed_scope!=='key'||!['latest','briefing','overview','news_feed'].every(key=>snapshot[key]&&typeof snapshot[key]==='object'))return null;
 return ['latest','briefing','overview','news_feed'].map(key=>({status:'fulfilled',value:snapshot[key]}));
}
function saveServerHomeSnapshot(latest,briefing,overview,newsFeed){
 if(![latest,briefing,overview,newsFeed].every(value=>value&&typeof value==='object'))return;
 // /api/briefing/today 는 {status, briefing:{...}} 껍데기로 온다. 서버 스냅샷 규격(id·created_at·summary…)에 맞게 속을 꺼낸다.
 if(briefing&&briefing.briefing&&typeof briefing.briefing==='object')briefing=briefing.briefing;
 if(typeof briefing.created_at!=='string'||!briefing.created_at)return;
 fetch('/api/home/snapshot',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({latest,briefing,overview,news_feed:newsFeed,news_feed_scope:'key'}),signal:AbortSignal.timeout(3000)}).catch(()=>{});
}
async function renderHomePriorities({newsFeed, failedSources=[]}={}){
 const list=document.getElementById('home-todo-list');
 const badge=document.getElementById('home-todo-badge');
 if(!list||!badge)return;
 const [temperatureResult, sessionResult]=await Promise.allSettled([
  readData('/api/investment/market-temperature', 4000),
  readData('/api/home/market-session', 4000)
 ]);
 const temperature=temperatureResult.status==='fulfilled'?temperatureResult.value:null;
 const session=sessionResult.status==='fulfilled'?sessionResult.value:null;
 const subtitle=document.getElementById('home-subtitle');
 if(subtitle){
  const nowText=new Date().toLocaleString('ko-KR',{timeZone:'Asia/Seoul',month:'long',day:'numeric',weekday:'short',hour:'2-digit',minute:'2-digit',hour12:false});
  const kstDay = new Date().getDay();
  let sessionLabel = session?.label || '미국장 일정 확인 중';
  if(session?.status === 'CLOSED' && kstDay === 1 && !sessionLabel.includes('다음 개장') && !sessionLabel.includes('개장 예정')){
   sessionLabel = '주말 휴장 (오늘 23:30 KST 개장 예정)';
  }
  subtitle.textContent = nowText + ' · ' + sessionLabel;
 }
 const add=(level, icon, title, detail, action, actionText, color)=>cards.push({level,icon,title,detail,action,actionText,color});
 const sessionStatus=session?.status;
 if(sessionStatus==='PREOPEN' && session?.opens_at){
  const minutes=Math.ceil((Date.parse(session.opens_at)-Date.now())/60000);
  if(minutes>0 && minutes<=90){
   add('정보','🕒',`미국장 개장 ${minutes}분 전`,'주문을 결정하기 전에 최신 종가 날짜와 보유 수량을 대조하세요. 이 화면은 주문을 실행하지 않습니다.',"openInvestment('charts')",'시장 자료 확인 →','#38bdf8');
  }
 }
 if(temperatureResult.status!=='fulfilled' || !temperature?.updated_at || stale(temperature.updated_at, 24*3600)){
  add('주의','🌡️','시장 판단 자료 갱신 필요',temperatureResult.status==='fulfilled'?'시장 온도 자료가 하루 이상 지났습니다. 최신 일봉 기준인지 확인하세요.':'시장 온도 조회에 실패했습니다. 수치를 추정해 표시하지 않습니다.',"openInvestment('charts')",'시장 온도 확인 →','#fbbf24');
 }
 const items=Array.isArray(newsFeed?.items)?newsFeed.items:null;
 if(failedSources.includes('중요 뉴스')){
  add('주의','📰','중요 뉴스 조회 실패','뉴스가 없는 것인지 조회가 실패한 것인지 구분할 수 없습니다. 다시 조회해 주세요.',"switchTab('tab-briefing')",'뉴스 다시 확인 →','#f87171');
 }else if(items && items.length===0){
  add('정상','📰','중요 뉴스 0건','현재 필터를 통과한 중요 뉴스가 없습니다. 서버 조회는 정상 완료되었습니다.',"switchTab('tab-briefing')",'전체 뉴스 보기 →','#94a3b8');
 }
 if(!session){
  add('주의','🗓️','미국장 일정 확인 실패','휴장·조기 폐장을 확인하지 못해 개장 관련 권고를 표시하지 않습니다.',"openInvestment('charts')",'시장 자료 확인 →','#fbbf24');
 }
 const priority={긴급:0,주의:1,정보:2,정상:3};
 cards.sort((a,b)=>(priority[a.level]??9)-(priority[b.level]??9));
 const shown=cards.slice(0,3);
 if(!shown.length){
  shown.push({level:'정상',icon:'✓',title:'새로 확인할 행동 없음',detail:'연결된 자료에서 즉시 조치가 필요한 변화는 확인되지 않았습니다.',action:"switchTab('tab-briefing')",actionText:'자료 확인 →',color:'#34d399'});
 }
 badge.textContent=`${shown.length}건 · 실제 상태`;
 badge.className='badge '+(shown.some(card=>card.level==='긴급')?'status-warn':'status-ok');
 list.innerHTML=shown.map(card=>`<div style="background:rgba(255,255,255,.02);border:1px solid rgba(255,255,255,.06);border-left:3px solid ${card.color};padding:10px 12px;border-radius:8px;display:flex;justify-content:space-between;align-items:center;gap:8px"><div style="min-width:0;flex:1"><div style="font-size:.74rem;font-weight:700;color:${card.color};margin-bottom:2px">${safe(card.icon)} ${safe(card.level)} · ${safe(card.title)}</div><div style="font-size:.88rem;color:#f1f5f9;line-height:1.4;word-break:keep-all">${safe(card.detail)}</div></div><button class="btn-action" style="padding:4px 8px;font-size:.75rem;flex-shrink:0" onclick="${card.action}">${safe(card.actionText)}</button></div>`).join('');
}
