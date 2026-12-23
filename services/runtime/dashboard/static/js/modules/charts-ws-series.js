const CHART_TIMEFRAME_LABELS={'1h':'1시간','4h':'4시간','1d':'일봉','1w':'주봉','1M':'월봉'};
let currentMarketTimeframe='1d',marketSeriesSequence=0,currentMarketSeriesData=null,marketChartExpanded=false;
function dailyCandlestickMarkup(data,options={}){
 const compact=!options.expanded&&typeof window!=='undefined'&&window.matchMedia&&window.matchMedia('(max-width: 600px)').matches;
 const bars=(data?.bars||[]).slice(compact?-60:-100);
 if(bars.length<20)return '<p class="muted">표시할 일봉 시세가 충분하지 않습니다.</p>';
 const finiteNumber=value=>value===null||value===undefined||value===''?null:(Number.isFinite(Number(value))?Number(value):null);
 const width=compact?480:900,height=560,left=54,right=compact?(data.currency==='KRW'?112:92):(data.currency==='KRW'?96:72),top=24,priceBottom=430,volumeTop=462,volumeBottom=532;
 const plotWidth=width-left-right,step=plotWidth/bars.length,candleWidth=Math.max(2,Math.min(7,step*.62));
 const overlays=data.overlays||{},overlayLevels=[...(overlays.support||[]),...(overlays.resistance||[])].map(Number).filter(Number.isFinite);
 const plottedValues=bars.flatMap(b=>[b.low,b.high,b.bb_lower,b.bb_upper,b.ma5,b.ma20,b.ma40,b.ma200].map(finiteNumber).filter(value=>value!==null));
 const rawLow=Math.min(...bars.map(b=>Number(b.low))),rawHigh=Math.max(...bars.map(b=>Number(b.high)));
 overlayLevels.filter(value=>value>=rawLow*.85&&value<=rawHigh*1.15).forEach(value=>plottedValues.push(value));
 const low=Math.min(...plottedValues),high=Math.max(...plottedValues);
 const padding=(high-low)*.06||1,minPrice=low-padding,maxPrice=high+padding,range=maxPrice-minPrice;
 const y=value=>top+(maxPrice-Number(value))/range*(priceBottom-top);
 const x=index=>left+step*index+step/2;
 const maxVolume=Math.max(...bars.map(b=>Number(b.volume)||0),1);
 const fmt=value=>data.currency==='KRW'?Math.round(value).toLocaleString('ko-KR')+'원':'$'+Number(value).toLocaleString('en-US',{maximumFractionDigits:2});
 const axisFont=compact?16:11,dateFont=compact?14:11;
 const grids=Array.from({length:6},(_,i)=>{const value=maxPrice-range*i/5,pos=y(value);return `<line x1="${left}" y1="${pos}" x2="${width-right}" y2="${pos}" stroke="#1e293b" stroke-width="1"/><text class="chart-price-axis" x="${width-right+8}" y="${pos+axisFont*.34}" fill="#94a3b8" font-size="${axisFont}">${safe(fmt(value))}</text>`;}).join('');
 const candles=bars.map((bar,index)=>{const rising=Number(bar.close)>=Number(bar.open),color=rising?'#26a69a':'#ef5350';const bodyTop=Math.min(y(bar.open),y(bar.close)),bodyHeight=Math.max(1.5,Math.abs(y(bar.open)-y(bar.close)));const volumeHeight=(Number(bar.volume)||0)/maxVolume*(volumeBottom-volumeTop);return `<g><title>${safe(bar.date)} · 시 ${fmt(bar.open)} · 고 ${fmt(bar.high)} · 저 ${fmt(bar.low)} · 종 ${fmt(bar.close)}</title><line x1="${x(index)}" y1="${y(bar.high)}" x2="${x(index)}" y2="${y(bar.low)}" stroke="${color}" stroke-width="1"/><rect x="${x(index)-candleWidth/2}" y="${bodyTop}" width="${candleWidth}" height="${bodyHeight}" fill="${color}" rx=".5"/><rect x="${x(index)-candleWidth/2}" y="${volumeBottom-volumeHeight}" width="${candleWidth}" height="${volumeHeight}" fill="${color}" opacity=".5"/></g>`;}).join('');
 function indicatorLine(field,color,width=1.7,dash=''){
  const points=bars.map((bar,index)=>finiteNumber(bar[field])!==null?`${x(index)},${y(bar[field])}`:null).filter(Boolean);
  return points.length>1?`<polyline points="${points.join(' ')}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round" ${dash?`stroke-dasharray="${dash}"`:''}/>`:'';
 }
 const upperPoints=bars.map((bar,index)=>finiteNumber(bar.bb_upper)!==null?`${x(index)},${y(bar.bb_upper)}`:null).filter(Boolean);
 const lowerPoints=bars.map((bar,index)=>finiteNumber(bar.bb_lower)!==null?`${x(index)},${y(bar.bb_lower)}`:null).filter(Boolean);
 const bollingerFill=upperPoints.length>1&&lowerPoints.length>1?`<polygon points="${upperPoints.concat(lowerPoints.reverse()).join(' ')}" fill="#0284c7" opacity=".08"/>`:'';
 const levelItems=[...(overlays.support||[]).map((value,index)=>({value:Number(value),label:'지지',color:'#22c55e',showLabel:!compact||index===0})),...(overlays.resistance||[]).map((value,index)=>({value:Number(value),label:'저항',color:'#ef4444',showLabel:!compact||index===0}))];
 const levelLines=levelItems.filter(item=>Number.isFinite(item.value)&&item.value>=minPrice&&item.value<=maxPrice).map(item=>`<line x1="${left}" y1="${y(item.value)}" x2="${width-right}" y2="${y(item.value)}" stroke="${item.color}" stroke-width="1.2" stroke-dasharray="6 4" opacity=".85"/>${item.showLabel?`<text class="chart-level-label" x="${left+4}" y="${y(item.value)-5}" fill="${item.color}" font-size="${compact?13:10}">${item.label} ${safe(fmt(item.value))}</text>`:''}`).join('');
 const trendLines=(overlays.trendlines||[]).map(line=>{const i1=bars.findIndex(bar=>bar.timestamp===line.x1_timestamp),i2=bars.findIndex(bar=>bar.timestamp===line.x2_timestamp);if(i1<0||i2<0)return '';const color=String(line.type).includes('상승')?'#22c55e':'#ef4444';return `<line x1="${x(i1)}" y1="${y(line.y1)}" x2="${x(i2)}" y2="${y(line.y2)}" stroke="${color}" stroke-width="2" stroke-dasharray="8 4"><title>${safe(line.type||'추세선')}</title></line>`;}).join('');
 const first=bars[0],last=bars[bars.length-1],change=(Number(last.close)-Number(first.close))/Number(first.close)*100,periodLabel=CHART_TIMEFRAME_LABELS[data.timeframe]||data.timeframe;
 const dateLabels=[0,Math.floor((bars.length-1)/2),bars.length-1].map(i=>`<text class="chart-date-axis" x="${x(i)}" y="${height-12}" fill="#94a3b8" font-size="${dateFont}" text-anchor="middle">${safe(bars[i].date)}</text>`).join('');
 return `<div class="market-chart-content" style="width:100%;">
  <div class="market-chart-heading"><div class="market-chart-identity"><strong class="market-chart-symbol">${safe(data.ticker)}</strong><span class="market-chart-period">${safe(periodLabel)}</span></div><div class="market-chart-summary"><div class="market-chart-quote"><strong class="market-chart-price" style="color:${change>=0?'#26a69a':'#ef5350'};">${safe(fmt(last.close))}</strong><small class="market-chart-change" style="color:${change>=0?'#26a69a':'#ef5350'};">구간 ${change>=0?'+':''}${change.toFixed(1)}%</small></div><button type="button" class="chart-expand-button" onclick="toggleMarketChartExpanded()" aria-label="${options.expanded?'큰 차트 닫기':'차트 크게 보기'}">${options.expanded?'× 닫기':'⛶ 확대'}</button></div></div>
  <div class="market-chart-legend"><span style="color:#ff3b30;">━ 5선</span><span style="color:#ff9500;">━ 20선</span><span style="color:#ffd60a;">━ 40선</span><span style="color:#00c7ff;">━ 200선</span><span style="color:#38bdf8;">┄ 볼린저밴드</span><span style="color:#22c55e;">┄ 지지·추세</span><span style="color:#ef4444;">┄ 저항·추세</span></div>
  <div class="market-chart-scroll" data-visible-bars="${bars.length}" aria-label="${options.expanded?'큰 차트 좌우 이동 영역':'차트 표시 영역'}"><svg class="market-chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${safe(data.ticker)} ${safe(periodLabel)} 캔들차트">${grids}<line x1="${left}" y1="${volumeTop}" x2="${width-right}" y2="${volumeTop}" stroke="#25324a"/>${bollingerFill}${indicatorLine('bb_upper','#0284c7',1,'4 3')}${indicatorLine('bb_lower','#0284c7',1,'4 3')}${levelLines}${trendLines}${candles}${indicatorLine('ma5','#ff3b30',1.5)}${indicatorLine('ma20','#ff9500',1.8)}${indicatorLine('ma40','#ffd60a',1.5)}${indicatorLine('ma200','#00c7ff',1.8)}${dateLabels}</svg></div>
  <div class="market-chart-meta"><span>기준 ${safe(data.data_as_of||last.date)}</span><span>초록 상승 · 빨강 하락</span></div>
 </div>`;
}
function toggleMarketChartExpanded(force){
 if(!currentMarketSeriesData)return;
 marketChartExpanded=typeof force==='boolean'?force:!marketChartExpanded;
 const host=document.getElementById('daily-candlestick-chart');
 host.classList.toggle('is-expanded',marketChartExpanded);
 host.setAttribute('role',marketChartExpanded?'dialog':'region');
 host.setAttribute('aria-modal',marketChartExpanded?'true':'false');
 document.body.classList.toggle('chart-modal-open',marketChartExpanded);
 host.innerHTML=dailyCandlestickMarkup(currentMarketSeriesData,{expanded:marketChartExpanded});
 if(marketChartExpanded)host.querySelector('.chart-expand-button')?.focus();
}
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&marketChartExpanded)toggleMarketChartExpanded(false);});
async function renderMarketSeries(ticker,parentSeq=chartSequence){
 const requestSeq=++marketSeriesSequence,timeframe=currentMarketTimeframe,label=CHART_TIMEFRAME_LABELS[timeframe]||timeframe;
 const host=document.getElementById('daily-candlestick-chart'),status=document.getElementById('daily-candle-status');
 host.textContent=label+' 시세를 불러오는 중…';status.textContent=label+' · 조회 중';
 try{
  const data=await readData('/api/charts/daily-series?ticker='+encodeURIComponent(ticker)+'&timeframe='+encodeURIComponent(timeframe));
  if(requestSeq!==marketSeriesSequence||parentSeq!==chartSequence||timeframe!==currentMarketTimeframe)return;
  if(data.timeframe!==timeframe)throw Error('선택한 주기 데이터가 아직 서버에 반영되지 않았습니다.');
  currentMarketSeriesData=data;
  host.classList.toggle('is-expanded',marketChartExpanded);
  host.innerHTML=dailyCandlestickMarkup(data,{expanded:marketChartExpanded});status.textContent=label+' · '+(data.data_as_of||'시점 미확인');
 }catch(e){
  if(requestSeq!==marketSeriesSequence||parentSeq!==chartSequence||timeframe!==currentMarketTimeframe)return;
  status.textContent=label+' 조회 실패';host.textContent=label+' 차트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.';
 }
}
function loadChartTimeframe(timeframe,button){
 if(!CHART_TIMEFRAME_LABELS[timeframe])return;
 currentMarketTimeframe=timeframe;
 document.querySelectorAll('[data-market-timeframe]').forEach(item=>item.classList.toggle('active',item===button||item.dataset.marketTimeframe===timeframe));
 const ticker=currentChartTicker('BTC-USD');
 return renderMarketSeries(ticker,chartSequence);
}
async function renderChartWorkspace(ticker,button){
 const seq=++chartSequence;currentStrategyBriefingRaw='';let canonicalDecision=null;
 saveTickerToHistory(ticker);
 const badge=document.getElementById('chart-target-badge'),status=document.getElementById('strategy-status-badge'),box=document.getElementById('strategy-briefing-box'),grid=document.getElementById('chart-images-grid');
 const stanceBadge=document.getElementById('chart-stance-badge');
 if(stanceBadge)stanceBadge.style.display='none';
 document.querySelectorAll('#chart-quick-pills .pill-btn, #chart-history-pills .pill-btn').forEach(b=>b.classList.toggle('active',(b.getAttribute('onclick')||'').includes("'"+ticker+"'")));
 setChartTicker(ticker);status.textContent='실시간 조회 중';document.getElementById('btn-copy-strategy').disabled=true;
 const feedbackEl=document.getElementById('chart-search-feedback');if(feedbackEl)feedbackEl.textContent='';
 document.getElementById('selected-symbol').innerHTML=`<div style="display:flex;align-items:center;gap:16px;flex:1;min-width:0;">${getSymbolLogo(ticker)}<div><h2>${safe(ticker)}</h2><p>종목 정보 확인 중</p></div></div><div>${favoriteButtonMarkup(ticker)}</div>`;
 getSymbolCatalog().then(rows=>{if(seq!==chartSequence)return;const r=rows.find(x=>x.ticker===ticker);document.getElementById('selected-symbol').innerHTML=`<div style="display:flex;align-items:center;gap:16px;flex:1;min-width:0;">${getSymbolLogo(ticker)}<div><h2>${safe(r?.name||ticker)}</h2><p>${safe(ticker)} · ${ticker.endsWith('.KS')?'코스피':ticker.endsWith('.KQ')?'코스닥':ticker.endsWith('-USD')?'가상자산':'해외 종목'}</p></div></div><div>${favoriteButtonMarkup(ticker)}</div>`;}).catch(()=>{});
 box.textContent='타점을 불러오는 중…';grid.textContent='저장된 차트를 불러오는 중…';
 document.getElementById('technical-judgment-box').textContent='현재 판단을 불러오는 중…';document.getElementById('technical-judgment-status').textContent='조회 중';
 document.getElementById('judgment-history-box').textContent='과거 판단과 결과를 불러오는 중…';document.getElementById('judgment-history-status').textContent='조회 중';
 const isAssetTicker=str=>/-USD(T)?$/i.test(String(str||''));
 const fitCompanyTitle=()=>{const el=document.getElementById('company-profile-title');if(el)el.textContent=isAssetTicker(ticker)?'자산 개요':'이 기업은 어떤 회사일까요?';};
 fitCompanyTitle();
 document.getElementById('company-profile-box').innerHTML='<div style="display:flex;align-items:center;gap:8px;color:#93c5fd;font-size:0.9rem;"><span style="animation:spin 1s linear infinite;">⏳</span> '+(isAssetTicker(ticker)?'자산 설명과 유통 구조를 정리하는 중입니다…':'기업 공시와 사업 모델을 정밀 분석하는 중입니다…')+'</div>';document.getElementById('company-profile-status').textContent='AI 분석 중';
 const dailySeriesTask=renderMarketSeries(ticker,seq);
 const decisionTask=(async()=>{
  try{
   const decisionPath='/home/fred9303/.hermes/charts/'+ticker+'_investment_decision.json';
   const response=await fetch('/api/media?path='+encodeURIComponent(decisionPath),{cache:'no-store',signal:AbortSignal.timeout(6000)});
   if(!response.ok)return;
   const decision=await response.json();
   if(seq!==chartSequence||!decision||decision.ticker!==ticker||!decision.state)return;
   canonicalDecision=decision;
   const decisionText=investmentDecisionText(decision);
   currentStrategyBriefingRaw=decisionText;
   box.innerHTML=investmentDecisionMarkup(decision,'strategy');
   document.getElementById('technical-judgment-box').innerHTML=investmentDecisionMarkup(decision,'technical');
   document.getElementById('technical-judgment-status').textContent='차트 리포트 정본';
   status.textContent='판단 기준 '+String(decision.data_as_of||'시점 미확인').slice(0,10);
   document.getElementById('btn-copy-strategy').disabled=false;
   const sBadge=document.getElementById('chart-stance-badge');
   if(sBadge){
    sBadge.textContent=decision.state;
    sBadge.style.background='rgba(245,158,11,0.18)';sBadge.style.borderColor='rgba(245,158,11,0.4)';sBadge.style.color='#fbbf24';
    if(decision.state==='매수 차단'){sBadge.style.background='rgba(239,68,68,0.18)';sBadge.style.borderColor='rgba(239,68,68,0.4)';sBadge.style.color='#f87171';}
    else if(decision.state==='진입 조건 충족'){sBadge.style.background='rgba(16,185,129,0.18)';sBadge.style.borderColor='rgba(16,185,129,0.4)';sBadge.style.color='#34d399';}
    sBadge.style.display='inline-flex';
    const reasonEl=document.getElementById('chart-stance-reason');
    if(reasonEl){
     const blocks=Array.isArray(decision.blocks)?decision.blocks.filter(Boolean):[];
     const timeframes=decision.timeframes||{};
     const tf=Object.entries(timeframes).map(([k,v])=>k+' '+v).join(' · ');
     if(decision.state==='매수 차단'){
      reasonEl.textContent='차단 기준: '+(blocks[0]||(tf?tf+' 추세':'개별 종목 추세·변동성 기준 미충족'));
      reasonEl.title=(blocks.length?blocks.join(' · '):'')+(tf?'\n추세: '+tf:'');
      reasonEl.style.display='inline';
     }else{
      reasonEl.style.display='none';
      reasonEl.textContent='';
     }
    }
   }
  }catch(e){/* 판단 파일이 없는 종목은 기존 읽기 전용 화면을 유지한다. */}
 })();
 const companyTask=(async()=>{
  try{
   // 1. 브라우저 세션 스토리지 캐시 우선 확인 (0.1초 즉시 렌더링)
   const cacheKey='hermes_company_'+ticker;
   const cached=globalThis.sessionStorage?.getItem(cacheKey);
   if(cached){
    try{
     const parsed=JSON.parse(cached);
     if(parsed && parsed.profile){
      document.getElementById('company-profile-box').innerHTML=companyProfileMarkup(parsed.profile,ticker);
      document.getElementById('company-profile-status').textContent=(isAssetTicker(ticker)?'자산 설명':(parsed.profile?.is_company?'기업 공부':'상품 설명'))+' (캐시)';
     }
    }catch(err){}
   }

   let data=await readData('/api/company/profile?ticker='+encodeURIComponent(ticker), 40000);
   if(seq!==chartSequence)return;
   // 해설을 서버가 아직 만들고 있으면 화면을 비우지 않고 한 번만 다시 물어본다.
   for(let attempt=0;attempt<3&&data?.profile?.analysis_pending&&!data.profile.business_summary;attempt++){
    document.getElementById('company-profile-box').innerHTML=companyProfileMarkup(data.profile,ticker);
    document.getElementById('company-profile-status').textContent=attempt===0?'해설 준비 중':'해설 만드는 중…';
    await new Promise(resolve=>setTimeout(resolve,11000));
    if(seq!==chartSequence)return;
    try{ data=await readData('/api/company/profile?ticker='+encodeURIComponent(ticker), 40000); }catch(err){break;}
    if(seq!==chartSequence)return;
   }
   document.getElementById('company-profile-box').innerHTML=companyProfileMarkup(data.profile,ticker);
   document.getElementById('company-profile-status').textContent=isAssetTicker(ticker)?'자산 설명':(data.profile?.is_company?'기업 공부':'상품 설명');
   try{ globalThis.sessionStorage?.setItem(cacheKey, JSON.stringify(data)); }catch(err){}
  }catch(e){
   if(seq!==chartSequence)return;
   if(!globalThis.sessionStorage?.getItem('hermes_company_'+ticker)){
    document.getElementById('company-profile-status').textContent='조회 실패';
    document.getElementById('company-profile-box').innerHTML=`<div style="display:flex;flex-direction:column;gap:10px;align-items:flex-start;padding:6px 0;">
     <div style="color:var(--text-muted);font-size:0.9rem;">${isAssetTicker(ticker)?'자산 설명을':'기업 정보를'} 불러오지 못했습니다. 서버 조회 길이 막혔거나 응답이 늦어진 경우예요.</div>
     <button class="pill-btn" onclick="retryCompanyProfile('${safe(ticker)}')" style="display:inline-flex;align-items:center;gap:6px;padding:6px 14px;font-size:0.85rem;background:rgba(59,130,246,0.15);border:1px solid rgba(59,130,246,0.3);color:#60a5fa;border-radius:6px;cursor:pointer;">
      <span>🔄</span> 다시 조회
     </button>
    </div>`;
   }
  }
 })();
 const strategyTask=(async()=>{try{const data=await readData('/api/strategy/briefing?ticker='+encodeURIComponent(ticker));if(seq!==chartSequence)return;if(canonicalDecision)return;const briefingText=typeof data.briefing==='string'?data.briefing:(data.briefing?`▶ ${data.briefing.stance||'판단 미확인'}\n종합점수 ${Number(data.briefing.composite_score||0).toFixed(1)}점 · 손절 ${data.briefing.stop_loss??'미확인'} · 목표 ${(data.briefing.targets||[]).join(', ')||'미확인'}`:'');if(!briefingText||/전략 산출 실패|OHLCV 조회 실패/.test(briefingText))throw Error('분석에 필요한 시세가 없거나 조회에 실패했습니다.');currentStrategyBriefingRaw=briefingText;box.innerHTML=strategyMarkup(briefingText);document.getElementById('technical-judgment-box').innerHTML=technicalJudgmentMarkup(data.technical_judgment);document.getElementById('technical-judgment-status').textContent=data.technical_judgment?.record_status||'확인 불가';status.textContent='조회 '+localTime(new Date().toISOString());document.getElementById('btn-copy-strategy').disabled=false;
 const sBadge=document.getElementById('chart-stance-badge');
 if(sBadge){
  const stanceMatch=briefingText.match(/▶\s*([^\n\r]+)/);
  const stanceText=stanceMatch?stanceMatch[1].trim():(data.technical_judgment?.label||'');
  if(stanceText){
   let bg='rgba(59,130,246,0.18)',border='rgba(59,130,246,0.4)',col='#93c5fd';
   if(/적극|매수|상승/.test(stanceText)){bg='rgba(16,185,129,0.18)';border='rgba(16,185,129,0.4)';col='#34d399';}
   else if(/손절|하락|매도|이탈/.test(stanceText)){bg='rgba(239,68,68,0.18)';border='rgba(239,68,68,0.4)';col='#f87171';}
   else if(/관망|대기|수렴|중립/.test(stanceText)){bg='rgba(245,158,11,0.18)';border='rgba(245,158,11,0.4)';col='#fbbf24';}
   sBadge.textContent=stanceText;
   sBadge.style.background=bg;
   sBadge.style.borderColor=border;
   sBadge.style.color=col;
   sBadge.style.display='inline-flex';
  }
 }}catch(e){if(seq!==chartSequence||canonicalDecision)return;status.textContent='조회 실패';document.getElementById('technical-judgment-status').textContent='조회 실패';document.getElementById('technical-judgment-box').textContent='현재 기술판단을 불러오지 못했습니다. 판단 파일도 없고 실시간 조회도 실패한 경우예요.';box.textContent=e.message+' · 종목을 다시 선택해 재시도해 주세요.';}})();
 const historyTask=(async()=>{try{const data=await readData('/api/technical/judgments?ticker='+encodeURIComponent(ticker)+'&timeframe=1d&limit=20');if(seq!==chartSequence)return;document.getElementById('judgment-history-box').innerHTML=judgmentHistoryMarkup(data);document.getElementById('judgment-history-status').textContent=(data.history||[]).length+'건';}catch(e){if(seq!==chartSequence)return;document.getElementById('judgment-history-status').textContent='조회 실패';document.getElementById('judgment-history-box').textContent='저장된 판단 기록을 불러오지 못했습니다.';}})();
 const channelTagMarkup=(d)=>{
  const items=(d&&d.items)||[];
  const counts=(d&&d.issue_counts)||{};
  if(!items.length)return '';
  const chips=Object.entries(counts).filter(([,v])=>v>0).map(([k,v])=>`<span style="background:rgba(56,189,248,0.14);border:1px solid rgba(56,189,248,0.3);color:#7dd3fc;border-radius:999px;padding:1px 8px;font-size:0.72rem;">${safe(k)} ${v}</span>`).join(' ');
  const rows=items.map(it=>`<div style="background:rgba(255,255,255,0.03);border-left:3px solid #38bdf8;border-radius:6px;padding:8px 11px;font-size:0.85rem;line-height:1.45;">
    <div style="color:#e2e8f0;">${safe(it.text)}</div>
    <div style="font-size:0.72rem;color:var(--text-muted);margin-top:3px;">${(it.issues||[]).map(x=>'#'+safe(x)).join(' ')} · ${safe(String(it.created||'').replace('T',' ').slice(0,16))}${it.link?' · <a href="'+safe(it.link)+'" target="_blank" rel="noopener noreferrer" style="color:var(--accent);">원문</a>':''}</div>
   </div>`).join('');
  return `<div style="margin-bottom:10px;padding:10px 12px;background:rgba(56,189,248,0.06);border:1px solid rgba(56,189,248,0.22);border-radius:8px;">
    <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:8px;">
     <span style="font-weight:700;font-size:0.86rem;color:#38bdf8;">지텐 채널 공급망 태그</span>${chips}
    </div>
    <div style="display:flex;flex-direction:column;gap:6px;">${rows}</div>
    <div style="font-size:0.72rem;color:var(--text-muted);margin-top:7px;">${safe(d.basis||'')} · 태그는 원문 분류만이며 매매 판단이 아닙니다.</div>
   </div>`;
 };
 const newsTask=(async()=>{
  const nBox=document.getElementById('stock-news-box');
  if(!nBox)return;
  try{
   const nData=await readData('/api/stock/news?ticker='+encodeURIComponent(ticker));
   if(seq!==chartSequence)return;
   const items=nData.items||[];
   let tagBlock='';
   try{ const tagData=await readData('/api/stock/channel-tags?ticker='+encodeURIComponent(ticker)); if(seq===chartSequence) tagBlock=channelTagMarkup(tagData); }catch(e){}
   let shown=items;
   if(!shown.length){
    try{
     const feed=await readData('/api/news/feed?scope=all&sector=all&channel=all&sort=latest');
     if(seq!==chartSequence)return;
     const base=String(ticker).replace('-USD','').replace('.KS','').replace('.KQ','').toUpperCase();
     const aliases={NVDA:['엔비디아','nvidia'],TSLA:['테슬라','tesla'],AAPL:['애플','apple'],MSFT:['마이크로소프트','microsoft'],GOOGL:['구글','알파벳','google'],BTC:['비트코인','bitcoin','btc'],ETH:['이더리움','ethereum','eth'],005930:['삼성전자','삼전'],000660:['하이닉스']}[base]||[base.toLowerCase()];
     shown=(feed.items||[]).filter(it=>{
      const tks=(it.tickers||[]).map(t=>String(t).toUpperCase());
      if(tks.includes(String(ticker).toUpperCase())||tks.includes(base))return true;
      const title=String(it.title||'').toLowerCase();
      return aliases.some(a=>title.includes(String(a).toLowerCase()));
     }).slice(0,4).map(it=>({title:it.title,url:it.url,time:it.collected_at?new Date(it.collected_at).toLocaleString('ko-KR',{timeZone:'Asia/Seoul',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'',source:it.channel_name||it.source}));
    }catch(e){}
   }
   if(!shown.length && !tagBlock){
    nBox.innerHTML='<div style="color:var(--text-muted);font-size:0.85rem;">해당 종목과 관련된 최근 수집 뉴스가 없습니다.</div>';
    return;
   }
   const cleanNewsText=value=>String(value||'').replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}]/gu,'').replace(/\s+/g,' ').trim();
   const cleanSource=value=>cleanNewsText(value).replace(/\s*\([^)]*\)\s*$/,'').trim();
   nBox.innerHTML=tagBlock+shown.map(it=>{
    const hasUrl=Boolean(it.url);
    const cleanTitle=cleanNewsText(it.title);
    const link=hasUrl
     ? `<a href="${safe(it.url)}" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;text-decoration:none;display:inline-flex;align-items:center;gap:4px;">${safe(cleanTitle)} <span style="font-size:0.75rem;opacity:0.8;">↗</span></a>`
     : `<span style="color:#f1f5f9;">${safe(cleanTitle)}</span>`;
    return `<div style="background:rgba(255,255,255,0.03);border-left:3px solid var(--accent);border-radius:6px;padding:9px 12px;font-size:0.88rem;line-height:1.45;transition:background 0.2s;" onmouseover="this.style.background='rgba(59,130,246,0.08)'" onmouseout="this.style.background='rgba(255,255,255,0.03)'">
     <div style="font-weight:600;margin-bottom:3px;">${link}</div>
     <div style="font-size:0.75rem;color:var(--text-muted);display:flex;justify-content:space-between;align-items:center;">
      <span>수집 ${safe(it.time)}${cleanSource(it.source)?' · '+safe(cleanSource(it.source)):''}</span>
      ${hasUrl?`<a href="${safe(it.url)}" target="_blank" rel="noopener noreferrer" style="color:var(--accent);font-size:0.72rem;text-decoration:underline;">원문 보기</a>`:''}
     </div>
    </div>`;
   }).join('');
  }catch(e){
   if(seq===chartSequence&&nBox)nBox.innerHTML='<div style="color:var(--text-muted);font-size:0.85rem;">시황 뉴스를 조회할 수 없습니다.</div>';
  }
 })();
 const textbookTask=(async()=>{
  const tBox=document.getElementById('stock-textbook-box');
  if(!tBox)return;
  try{
   const tbData=await readData('/api/textbooks');
   if(seq!==chartSequence)return;
   const list=tbData.textbooks||[];
   const queryWords={
    'BTC-USD':['비트코인','btc','크립토','가상자산','mstu','디벨로몽'],
    'BTC':['비트코인','btc','크립토','가상자산','mstu','디벨로몽'],
    'NVDA':['반도체','엔비디아','ai','고영민'],
    'AAPL':['애플','미국주식','빅테크','나스닥'],
    'TSLA':['테슬라','미국주식','2차전지','성장주'],
    'TQQQ':['나스닥','레버리지','etf','웅덩이','지수']
   }[ticker]||[ticker.replace('-USD','').toLowerCase()];

   const matched=list.filter(t=>{
    const target=(t.title+' '+t.channel+' '+t.category).toLowerCase();
    return queryWords.some(w=>target.includes(w.toLowerCase()));
   }).slice(0,3);

   if(!matched.length){
    tBox.innerHTML='<div style="color:var(--text-muted);font-size:0.85rem;">교재 폴더에 이 종목 교재가 아직 없습니다. 관련 교재가 만들어지면 여기에 연결돼요.</div>';
    return;
   }

   tBox.innerHTML=matched.map(t=>{
    return `<div style="background:rgba(255,255,255,0.03);border-left:3px solid #10b981;border-radius:6px;padding:8px 10px;font-size:0.85rem;line-height:1.4;display:flex;justify-content:space-between;align-items:center;">
     <div>
      <div style="color:#f1f5f9;font-weight:600;">📘 ${safe(t.title)}</div>
      <div style="font-size:0.75rem;color:var(--text-muted);">${safe(t.channel||'정본 교재')} · ${safe(t.category)}</div>
     </div>
     <button class="btn-action" style="padding:4px 8px;font-size:0.75rem;white-space:nowrap;" data-reader-path="${safe(encodeURIComponent(t.md_path))}" data-reader-title="${safe(t.title)}" onclick="switchTab('tab-textbooks');openTextbookFromOutside('${safe(encodeURIComponent(t.md_path))}','${safe(t.title)}')">열람</button>
    </div>`;
   }).join('');
  }catch(e){
   if(seq===chartSequence&&tBox)tBox.innerHTML='<div style="color:var(--text-muted);font-size:0.85rem;">교재 연동 정보를 불러올 수 없습니다.</div>';
  }
 })();
  const chartTask=(async()=>{try{
   const [data, histData] = await Promise.all([
    readData('/api/charts/artifacts?ticker='+encodeURIComponent(ticker)),
    readData('/api/charts/history?ticker='+encodeURIComponent(ticker)).catch(()=>({history:[]}))
   ]);
   if(seq!==chartSequence)return;
   const rawArts=data.artifacts||{};const arts={weekly:rawArts.weekly||rawArts['weekly_chart.png'],daily:rawArts.daily||rawArts['daily_chart.png'],'4h':rawArts['4h']||rawArts['4h_chart.png'],report:rawArts.report||rawArts['technical_analysis_report.pdf']};Object.values(arts).forEach(item=>{if(item&&!item.mtime&&item.modified)item.mtime=Math.floor(Date.parse(item.modified)/1000)||0;});
   const highlights=data.highlights||{};
   const historyList=histData.history||[];
   window._currentChartHistory = historyList;
   window._currentChartArtifacts = arts;
   const frames=[['weekly','주봉'],['daily','일봉'],['4h','4시간봉']];
   let nav='',panels='',count=0;let maxMtime=0;
  for(const [key,label] of frames){const item=arts[key];if(!item||item.exists===false||(key==='4h'&&!/_4h_chart\.png$/.test(item.path||'')))continue;if(item.mtime>maxMtime)maxMtime=item.mtime;const active=count++===0;nav+=`<button class="btn-action chart-period ${active?'active':''}" data-chart-frame="${key}" aria-pressed="${active}">${label}</button>`;const url='/api/media?path='+encodeURIComponent(item.path)+(item.mtime?'&v='+encodeURIComponent(item.mtime):'');
  const tfPoints=highlights[key]||[];
  let highlightHtml='';
  if(tfPoints.length){
   highlightHtml=`<div class="chart-tf-highlights" style="margin-top:14px;padding:14px 16px;background:rgba(15,23,42,0.75);border:1px solid rgba(56,189,248,0.25);border-radius:10px;font-size:0.88rem;line-height:1.6;box-shadow:0 4px 12px rgba(0,0,0,0.2);">
    <div style="font-weight:700;margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid rgba(255,255,255,0.08);padding-bottom:8px;">
     <span style="display:flex;align-items:center;gap:6px;color:#38bdf8;font-size:0.92rem;">
       <span>🎯</span> <span>차트 그림 ${label} 번호별(①·②·③) 상세 해설</span>
     </span>
     <span style="font-size:0.75rem;color:var(--text-muted);background:rgba(255,255,255,0.06);padding:2px 8px;border-radius:4px;">10P 정본 분석</span>
    </div>
    <div style="display:flex;flex-direction:column;gap:8px;">
     ${tfPoints.map(pt=>{
      const match=pt.match(/^([①②③④⑤])\s*(.*?)(?::\s*|\s*:\s*|\s+-\s+)(.*)$/);
      const numColors={'①':'#f59e0b','②':'#10b981','③':'#ef4444'};
      if(match){
       const num=match[1],title=match[2],desc=match[3];
       const col=numColors[num]||'#38bdf8';
       return `<div style="display:flex;align-items:flex-start;gap:10px;background:rgba(255,255,255,0.02);padding:6px 10px;border-radius:6px;border-left:3px solid ${col};"><span style="color:${col};font-weight:800;font-size:1.15rem;line-height:1.2;min-width:20px;text-align:center;">${safe(num)}</span><div><strong style="color:#f8fafc;font-size:0.89rem;">${safe(title)}</strong>: <span style="color:#cbd5e1;">${safe(desc)}</span></div></div>`;
      }
      return `<div style="display:flex;align-items:flex-start;gap:10px;padding:4px 8px;"><span style="color:#38bdf8;font-weight:700;">•</span><div style="color:#cbd5e1;">${safe(pt)}</div></div>`;
     }).join('')}
    </div>
   </div>`;
  }
  const encodedItemPath = encodeURIComponent(item.path);
  panels+=`<div class="chart-panel" id="frame-${key}" ${active?'':'hidden'}>
   <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
     <p class="muted" style="margin:0;">${label} · 파일 저장 ${safe(localTime(item.mtime*1000))}</p>
     <div style="display:flex;align-items:center;gap:6px;">
       <button type="button" class="btn-action" style="padding:3px 8px;font-size:0.75rem;" onclick="openMedia('${safe(encodedItemPath)}')">🔍 팝업 크게 보기</button>
       <a href="${safe(url)}" target="_blank" rel="noopener" class="btn-action" style="padding:3px 8px;font-size:0.75rem;color:var(--text-muted);">새 창 ↗</a>
     </div>
   </div>
   <div class="chart-display-container" id="container-${key}" style="display:grid;grid-template-columns:1fr;gap:12px;transition:all 0.2s;">
     <div class="current-chart-box">
       <div style="font-size:0.8rem;color:#38bdf8;font-weight:600;margin-bottom:4px;display:none;" class="chart-view-label">현재 차트 (최신)</div>
       <div style="cursor:pointer;" onclick="openMedia('${safe(encodedItemPath)}')" title="클릭하여 화면 안에서 크게 보기">
         <img src="${safe(url)}" alt="${safe(ticker)} ${label} 차트" loading="${active?'eager':'lazy'}" decoding="async" style="width:100%;height:auto;aspect-ratio:13/7.6;display:block;border-radius:6px;border:1px solid rgba(255,255,255,0.08);transition:opacity 0.2s;" onmouseover="this.style.opacity='0.92'" onmouseout="this.style.opacity='1'">
       </div>
     </div>
     <div class="past-chart-box" id="past-box-${key}" style="display:none;background:rgba(15,23,42,0.6);border:1px solid rgba(245,158,11,0.3);border-radius:8px;padding:8px;">
       <div style="font-size:0.8rem;color:#f59e0b;font-weight:600;margin-bottom:6px;display:flex;align-items:center;justify-content:space-between;">
         <span id="past-chart-title-${key}">과거 차트</span>
         <span id="past-chart-time-${key}" style="font-size:0.75rem;color:var(--text-muted);font-weight:normal;"></span>
       </div>
       <div style="cursor:pointer;" id="past-chart-click-${key}" title="과거 차트 크게 보기">
         <img id="past-chart-img-${key}" alt="과거 차트" style="width:100%;height:auto;aspect-ratio:13/7.6;display:block;border-radius:6px;">
       </div>
     </div>
   </div>
   ${highlightHtml}
  </div>`;}
  const missing=frames.filter(([k])=>!arts[k]||arts[k].exists===false||(k==='4h'&&!/_4h_chart\.png$/.test(arts[k].path||''))).map(x=>x[1]);
  const pdf=arts.report?`<a class="btn-primary" href="/api/media?path=${encodeURIComponent(arts.report.path)}${arts.report.mtime?'&v='+encodeURIComponent(arts.report.mtime):''}" target="_blank" rel="noopener" style="padding:6px 12px;font-size:0.8rem;text-decoration:none;display:inline-flex;align-items:center;gap:4px;">📄 10P 리포트 PDF 열기 ↗</a>`:'<span class="muted">PDF 미저장</span>';
  
  let historySelector = '';
  if(historyList.length > 0){
   const opts = historyList.map(h => `<option value="${safe(h.timestamp)}">🕒 ${safe(h.label)} 보관본</option>`).join('');
   historySelector = `<div class="chart-history-selector">
     <label for="chart-history-select" style="font-size:0.78rem;color:var(--text-muted);white-space:nowrap;">과거 차트 비교:</label>
     <select id="chart-history-select" onchange="toggleHistoryComparison(this.value)" style="background:#0f172a;color:#f8fafc;border:1px solid rgba(255,255,255,0.2);border-radius:4px;padding:3px 6px;font-size:0.78rem;outline:none;cursor:pointer;">
       <option value="">(현재 차트 단독 보기)</option>
       ${opts}
     </select>
     <span id="history-stance-badge" style="display:none;font-size:0.75rem;padding:2px 8px;border-radius:4px;border:1px solid;font-weight:600;"></span>
     <span id="history-price-return" style="display:none;font-size:0.75rem;padding:2px 8px;border-radius:4px;font-weight:600;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.15);"></span>
     <a id="history-report-pdf-link" href="#" target="_blank" rel="noopener" class="btn-action" style="display:none;padding:3px 8px;font-size:0.75rem;color:#f59e0b;border-color:rgba(245,158,11,0.4);text-decoration:none;">📄 과거 PDF 열기 ↗</a>
   </div>`;
  }
  
  let timeNotice='';
  if(maxMtime>0){
   const hoursDiff=Math.round((Date.now()-(maxMtime*1000))/(1000*3600));
   if(hoursDiff>=24){
    timeNotice=`<div style="background:rgba(239,68,68,0.12);border:1px solid #ef4444;border-radius:8px;padding:10px 14px;margin-bottom:12px;color:#fca5a5;font-size:0.85rem;line-height:1.4;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
      <div><strong>차트 시점 주의</strong>: 위 타점은 실시간 기준이나, 아래 차트는 <strong>${Math.floor(hoursDiff/24)}일 전</strong> 보관본입니다.</div>
      <button class="btn-action" data-generate-ticker="${safe(ticker)}" style="padding:4px 10px;font-size:0.78rem;background:rgba(239,68,68,0.2);border-color:#ef4444;color:#fff;">최신 차트 다시 그리기</button>
    </div>`;
   }
  }
  grid.innerHTML=`${timeNotice}<div class="chart-periods" style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;"><div>${nav}${pdf}</div>${historySelector}</div>${panels}<p class="muted">${count}/3개 차트 준비${missing.length?' · '+safe(missing.join(', '))+' 파일 미확인':''}</p>`+(count?'':`<p>저장된 차트가 없습니다. 생성하면 주봉·일봉·4시간봉과 PDF를 여기서 볼 수 있습니다.</p><button class="btn-action" data-generate-ticker="${safe(ticker)}">차트 3종 + PDF 생성</button>`);
  }catch(e){if(seq===chartSequence)grid.textContent='차트 조회 실패. 종목을 다시 선택해 재시도해 주세요.';}})();
 await Promise.allSettled([dailySeriesTask,decisionTask,companyTask,strategyTask,historyTask,newsTask,textbookTask,chartTask]);
}
document.addEventListener('click',event=>{const button=event.target.closest('[data-chart-frame]');if(!button)return;document.querySelectorAll('.chart-panel').forEach(p=>p.hidden=p.id!=='frame-'+button.dataset.chartFrame);document.querySelectorAll('[data-chart-frame]').forEach(b=>{b.classList.toggle('active',b===button);b.setAttribute('aria-pressed',String(b===button));});});

copyStrategyBriefing=async function(){
 if(!currentStrategyBriefingRaw)return;
 const button=document.getElementById('btn-copy-strategy');
 try{
  if(navigator.clipboard?.writeText && window.isSecureContext) await navigator.clipboard.writeText(currentStrategyBriefingRaw);
  else {const area=document.createElement('textarea');area.value=currentStrategyBriefingRaw;area.style.cssText='position:fixed;left:-9999px';document.body.appendChild(area);area.select();try{if(!document.execCommand('copy'))throw Error('copy unavailable');}finally{area.remove();}}
  button.textContent='복사됨';setTimeout(()=>button.textContent='📋 복사',1800);
 }catch(e){document.getElementById('chart-search-feedback').textContent='자동 복사를 지원하지 않는 브라우저입니다. 전체 분석을 펼쳐 텍스트를 선택해 주세요.';}
};

async function sendStrategyToTelegram(){
 if(!currentStrategyBriefingRaw)return;
 const button=document.getElementById('btn-tg-strategy');
 const ticker=currentChartTicker('BTC-USD');
 if(button){button.disabled=true;button.textContent='전송 중…';}
 try{
  const res=await fetch('/api/strategy/send_telegram',{
   method:'POST',
   headers:{'Content-Type':'application/json'},
   body:JSON.stringify({ticker:ticker,text:currentStrategyBriefingRaw,send_pdf:true})
  });
  const data=await res.json();
  if(!res.ok||!data.ok)throw Error(data.error||'전송 실패');
  const successMsg=data.pdf_sent?'✅ 타점+PDF 전송 완료':'✅ 타점 전송 완료';
  if(button){button.textContent=successMsg;setTimeout(()=>{button.textContent='📲 텔레그램 전송';button.disabled=false;},2500);}
  if(data.message)document.getElementById('chart-search-feedback').textContent=data.message;
 }catch(e){
  if(button){button.textContent='전송 실패';setTimeout(()=>{button.textContent='📲 텔레그램 전송';button.disabled=false;},2000);}
  document.getElementById('chart-search-feedback').textContent='텔레그램 전송 실패: '+e.message;
 }
}
async function generateSelectedChart(ticker,button){
 button.disabled=true;button.textContent='차트 생성 중… 최대 5분';
 try{const response=await fetch('/api/charts/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticker}),signal:AbortSignal.timeout(330000)});if(response.status===501||response.status===404)throw Error('웹 생성 기능 서버 반영 대기');const result=await response.json();if(!response.ok||!result.ok)throw Error(result.error||'생성 실패');if(currentChartTicker()===ticker)await renderChartWorkspace(ticker);}
 catch(e){button.disabled=false;button.textContent='차트 생성 재시도';document.getElementById('chart-search-feedback').textContent=e.message;}
}
document.addEventListener('click',event=>{const button=event.target.closest('[data-generate-ticker]');if(button)generateSelectedChart(button.dataset.generateTicker,button);});

