let symbolCatalogPromise, symbolMatches=[], symbolActive=-1, chartSequence=0;
const LOCAL_LOGOS = {
 'BTC-USD': '/static/logos/btc.png',
 'BTC': '/static/logos/btc.png',
 'ETH-USD': '/static/logos/eth.png',
 'ETH': '/static/logos/eth.png',
 'SOL-USD': '/static/logos/sol.png',
 'SOL': '/static/logos/sol.png',
 'NVDA': '/static/logos/nvda.png',
 'AAPL': '/static/logos/aapl.png',
 'MSFT': '/static/logos/msft.png',
 'TQQQ': '/static/logos/tqqq.png',
 'AMD': '/static/logos/amd.png',
 'TSLA': '/static/logos/tsla.png',
 '005930.KS': '/static/logos/005930.png',
 '005930': '/static/logos/005930.png',
 '000660.KS': '/static/logos/000660.png',
 '000660': '/static/logos/000660.png'
};
function getSymbolLogo(ticker){
 const t=String(ticker||'').toUpperCase().trim();
 const clean=t.replace('-USD','').replace('.KS','').replace('.KQ','');
 const fallbackText=safe(t.slice(0,2));
 const localSrc=LOCAL_LOGOS[t] || LOCAL_LOGOS[clean];
 const fallbackUrl=`https://assets.parqet.com/logos/symbol/${encodeURIComponent(clean)}?format=png`;
 const initialSrc=localSrc || fallbackUrl;
 return `<div class="symbol-monogram" style="overflow:hidden;position:relative;background:#1e293b;display:flex;align-items:center;justify-content:center;">
  <img src="${initialSrc}" alt="${safe(t)}" style="width:100%;height:100%;object-fit:cover;border-radius:12px;" onerror="if(this.src!=='${fallbackUrl}'){this.src='${fallbackUrl}';}else{this.style.display='none';this.nextElementSibling.style.display='flex';}">
  <span style="display:none;width:100%;height:100%;align-items:center;justify-content:center;font-weight:800;font-size:1.15rem;color:#fff;background:linear-gradient(135deg,#2563eb,#3b82f6);">${fallbackText}</span>
 </div>`;
}
function currentChartTicker(fallback){
 const el=document.getElementById('chart-target-badge');
 if(!el)return fallback||'BTC-USD';
 const stored=String((el.dataset&&el.dataset.ticker)||'').trim();
 if(stored)return stored;
 const txt=String(el.textContent||'').trim();
 if(/^[A-Za-z^][A-Za-z0-9.^=\-]{0,19}$/.test(txt)){el.dataset.ticker=txt.toUpperCase();return el.dataset.ticker;}
 return fallback||'BTC-USD';
}
function setChartTicker(ticker){
 const el=document.getElementById('chart-target-badge');
 const t=String(ticker||'').trim();
 if(!el||!t)return t;
 el.dataset.ticker=t;
 el.textContent=t;
 return t;
}
function normalizedSymbol(value){return String(value||'').trim().toLocaleLowerCase().replace(/\s/g,'');}
function getSymbolCatalog(){
 if(!symbolCatalogPromise)symbolCatalogPromise=readData('/data/symbols.json').catch(e=>{symbolCatalogPromise=null;throw e;});
 return symbolCatalogPromise;
}
function findSymbols(rows,query){
 const q=normalizedSymbol(query);if(!q)return [];
 const scored=rows.map(row=>{const fields=[row.ticker,row.ticker.replace(/\.(KS|KQ)$/,''),row.name,...row.aliases].map(normalizedSymbol);return {row,score:fields.includes(q)?0:fields.some(f=>f.startsWith(q))?1:fields.some(f=>f.includes(q))?2:9};});
 return scored.filter(x=>x.score<9).sort((a,b)=>a.score-b.score||a.row.ticker.localeCompare(b.row.ticker)).slice(0,10).map(x=>x.row);
}
let symbolQuerySequence=0;
async function searchSymbols(query){
 const seq=++symbolQuerySequence;symbolActive=-1;
 try{const rows=await getSymbolCatalog();if(seq!==symbolQuerySequence)return;symbolMatches=findSymbols(rows,query);renderSymbolMatches(query);}
 catch(e){document.getElementById('symbol-results').textContent='종목 사전을 불러오지 못했습니다. 티커를 직접 입력해 조회할 수 있습니다.';}
}
function renderSymbolMatches(query){
 const host=document.getElementById('symbol-results');
 host.innerHTML=!query.trim()?'':symbolMatches.length?symbolMatches.map((r,i)=>`<button type="button" class="symbol-option ${i===symbolActive?'chosen':''}" data-symbol-index="${i}"><span><strong>${safe(r.name)}</strong><small>${safe(r.ticker)}</small></span><span aria-hidden="true">↗</span></button>`).join(''):'<p class="muted">일치하는 회사명이 없습니다. 정확한 티커로 조회해 주세요.</p>';
}
function symbolSearchKey(event){
 if(event.isComposing)return;
 if(event.key==='Escape'){document.getElementById('symbol-results').innerHTML='';return;}
 if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();symbolActive=Math.max(0,Math.min(symbolMatches.length-1,symbolActive+(event.key==='ArrowDown'?1:-1)));renderSymbolMatches(event.target.value);}
 if(event.key==='Enter'){event.preventDefault();if(symbolActive>=0&&symbolMatches[symbolActive])chooseSymbol(symbolMatches[symbolActive]);else submitSymbolSearch();}
}
function chooseSymbol(row){++symbolQuerySequence;document.getElementById('chart-ticker-input').value=row.name;document.getElementById('symbol-results').innerHTML='';loadStockChartAndStrategy(row.ticker);}
async function submitSymbolSearch(){
 const input=document.getElementById('chart-ticker-input').value.trim();
 const feedback=document.getElementById('chart-search-feedback');if(!input){feedback.textContent='회사명 또는 티커를 입력해 주세요.';return;}
 try{const rows=await getSymbolCatalog();const found=findSymbols(rows,input);const q=normalizedSymbol(input);const exact=found.filter(r=>[r.ticker,r.name,r.ticker.replace(/\.(KS|KQ)$/,''),...r.aliases].some(x=>normalizedSymbol(x)===q));
 if(exact.length===1){chooseSymbol(exact[0]);return;}
 if(found.length){symbolMatches=found;symbolActive=-1;renderSymbolMatches(input);feedback.textContent='검색 결과에서 종목을 선택해 주세요.';return;}
 }catch(e){}
 if(/^[A-Za-z^][A-Za-z0-9.^=\-]{0,19}$/.test(input)){loadStockChartAndStrategy(input.toUpperCase());document.getElementById('symbol-results').innerHTML='';}
 else feedback.textContent='검색된 종목이 없습니다. 회사명이나 거래소가 포함된 티커를 확인해 주세요.';
}
document.addEventListener('click',event=>{const button=event.target.closest('[data-symbol-index]');if(button&&symbolMatches[Number(button.dataset.symbolIndex)])chooseSymbol(symbolMatches[Number(button.dataset.symbolIndex)]);});
function strategyMarkup(text){
 const clean=String(text).replace(/\\n/g,'\n');
 const lines=clean.split('\n');
 const prices=lines.filter(l=>/현재가:|1차.*(?:진입|매수가)|2차.*(?:진입|매수가)|손절 기준:|1차 목표가:|2차 목표가:/.test(l)).slice(0,6);

 function getVal(label){
  const l=lines.find(x=>x.includes(label));
  if(!l)return null;
  const parts=l.split(':');
  if(parts.length<2)return null;
  const m=parts.slice(1).join(':').match(/[0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]+)?/);
  return m?parseFloat(m[0].replace(/,/g,'')):null;
 }

 const cur=getVal('현재가');
 const stop=getVal('손절 기준');
 const target=getVal('1차 목표가');
 const buy1=getVal('1차 매수가');

 let gaugeHtml='';
 if(cur&&stop&&target&&target>stop){
  const pct=Math.max(0,Math.min(100,((cur-stop)/(target-stop))*100));
  let zoneText='⏳ 수렴/관망 구간';
  let zoneColor='#60a5fa';
  if(cur<=stop){
   zoneText='🚨 손절 기준선 하회 (위험/로스컷 대응)';
   zoneColor='#ef4444';
  }else if(buy1&&cur<=buy1){
   zoneText='🎯 매수 타점 도달 (분할 진입 구간)';
   zoneColor='#10b981';
  }else if(cur>=target){
   zoneText='🎉 1차 목표가 도달 (분할 익절 구간)';
   zoneColor='#fbbf24';
  }

  gaugeHtml=`<div style="background:rgba(255,255,255,0.03);border:1px solid #2a374f;border-radius:12px;padding:12px 14px;margin-bottom:14px;">
   <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
    <span style="font-size:12px;font-weight:700;color:${zoneColor};">${zoneText}</span>
    <span style="font-size:11px;color:#94a3b8;">손절-목표가 상대위치 ${pct.toFixed(0)}%</span>
   </div>
   <div style="position:relative;height:8px;background:#1e293b;border-radius:4px;overflow:hidden;margin-bottom:6px;">
    <div style="position:absolute;left:0;top:0;bottom:0;width:30%;background:#ef4444;opacity:0.35;"></div>
    <div style="position:absolute;left:30%;top:0;bottom:0;width:40%;background:#10b981;opacity:0.35;"></div>
    <div style="position:absolute;left:70%;top:0;bottom:0;width:30%;background:#fbbf24;opacity:0.35;"></div>
    <div style="position:absolute;left:${Math.max(2,Math.min(96,pct))}%;top:0;bottom:0;width:8px;margin-left:-4px;background:#38bdf8;border-radius:2px;box-shadow:0 0 8px #38bdf8;"></div>
   </div>
   <div style="display:flex;justify-content:space-between;font-size:11px;color:#94a3b8;">
    <span style="color:#f87171;">손절선 ${stop.toLocaleString()}</span>
    <span style="color:#38bdf8;font-weight:700;">현재가 ${cur.toLocaleString()}</span>
    <span style="color:#fbbf24;">목표가 ${target.toLocaleString()}</span>
   </div>
  </div>`;
 }

 const summary=prices.length?'<div class="price-facts">'+prices.map(l=>{
  const v=l.replace(/^[^가-힣A-Za-z0-9]+/,'').replace(/\*\*/g,'');
  const at=v.indexOf(':');
  const label=at<0?'참고':v.slice(0,at).trim();
  let val=at<0?v:v.slice(at+1).trim();
  val=val.replace(/원([0-9,]+(?:\.[0-9]+)?)/g,(_,n)=>Number(n.replace(/,/g,'')).toLocaleString('ko-KR',{maximumFractionDigits:0})+'원').replace(/([₩$])([0-9,]+\.[0-9]{3,})/g,(_,currency,number)=>currency+Number(number.replace(/,/g,'')).toLocaleString('en-US',{maximumFractionDigits:2}));
  let toneClass='tone-default';
  if(label.includes('현재가')) toneClass='tone-current';
  else if(label.includes('매수')||label.includes('진입')) toneClass='tone-buy';
  else if(label.includes('목표')) toneClass='tone-target';
  else if(label.includes('손절')) toneClass='tone-stop';
  return `<div class="fact-card ${toneClass}"><span class="fact-label">${safe(label)}</span><strong class="fact-val">${safe(val)}</strong></div>`;
 }).join('')+'</div>':'';
 return gaugeHtml+summary+'<details '+(!prices.length?'open':'')+'><summary class="summary-toggle"><span>📊 분석 근거 및 전체 타점 보기</span><span class="chevron">▼</span></summary><div class="strategy-reading">'+formatMarkdown(clean)+'</div></details>';
}

function investmentDecisionText(decision){
 const tf=decision?.timeframes||{}, prices=decision?.key_prices||{}, news=decision?.news||{};
 const ticker=String(decision?.ticker||'').toUpperCase();
 const won=ticker.endsWith('.KS')||ticker.endsWith('.KQ');
 const price=value=>(value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))&&Number(value)!==0)?(won?'₩':'$')+Number(value).toLocaleString(won?'ko-KR':'en-US',{maximumFractionDigits:won?0:2}):'미확인';
 const resistance=(prices.short_resistance!==null&&prices.short_resistance!==undefined&&Number(prices.short_resistance)>0)
  ? price(prices.short_resistance)
  : (Number(prices.nearest_resistance)>0&&Number(prices.current)>0
     ? `가까운 저항 없음 · 가장 가까운 저항 ${price(prices.nearest_resistance)} (현재가보다 ${Math.round((Number(prices.nearest_resistance)/Number(prices.current)-1)*100)}% 위)`
     : '가까운 저항 없음');
 const conditions=(decision?.unmet_conditions||[]).filter(Boolean);
 const blocks=(decision?.blocks||[]).filter(Boolean);
 return `${ticker} 투자 판단

현재 판단: ${decision?.state||'미확인'}
현재가: ${price(prices.current)}
주봉·일봉·4시간: ${tf.weekly||'미확인'} · ${tf.daily||'미확인'} · ${tf['4h']||'미확인'}
핵심 가격: 지지 ${price(prices.support)} / 추세 회복 ${price(prices.daily_recovery)} / 단기 저항 ${resistance}
남은 조건: ${conditions.join(' · ')||'추가 확인 조건 없음'}
뉴스 상태: ${news.state||'미확인'}
근거: ${decision?.action||blocks.join(' · ')||'판단 근거를 확인할 수 없습니다.'}`;
}

function investmentDecisionMarkup(decision,mode){
 const tf=decision?.timeframes||{}, prices=decision?.key_prices||{}, news=decision?.news||{};
 const ticker=String(decision?.ticker||'').toUpperCase();
 const won=ticker.endsWith('.KS')||ticker.endsWith('.KQ');
 const price=value=>(value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))&&Number(value)!==0)?(won?'₩':'$')+Number(value).toLocaleString(won?'ko-KR':'en-US',{maximumFractionDigits:won?0:2}):'미확인';
 const color=/^#[0-9a-f]{6}$/i.test(String(decision?.state_color||''))?decision.state_color:'#60a5fa';
 const conditions=(decision?.unmet_conditions||[]).filter(Boolean);
 const blocks=(decision?.blocks||[]).filter(Boolean);
 const hasShort=prices.short_resistance!==null&&prices.short_resistance!==undefined&&Number(prices.short_resistance)>0;
 const nearestPct=(Number(prices.nearest_resistance)>0&&Number(prices.current)>0)?Math.round((Number(prices.nearest_resistance)/Number(prices.current)-1)*100):null;
 const resistanceCard=hasShort
  ? `<div class="fact-card"><span class="fact-label">단기 저항</span><strong class="fact-val">${safe(price(prices.short_resistance))}</strong></div>`
  : `<div class="fact-card"><span class="fact-label">가까운 저항</span><strong class="fact-val">없음</strong>${nearestPct!==null?`<small style="color:var(--text-muted);line-height:1.4;">가장 가까운 저항 ${safe(price(prices.nearest_resistance))} · 현재가보다 ${nearestPct}% 위</small>`:''}</div>`;
 const plan=decision?.entry_plan||{};
 const entryPlan=plan.allowed
  ? `<div style="margin-top:10px;color:#bbf7d0;font-size:.84rem;line-height:1.55;">진입 계획: ${price(plan.entry)} / 손절 ${price(plan.stop)} / 목표 ${price(plan.target)}</div>`
  : `<div style="margin-top:10px;color:#fde68a;font-size:.84rem;line-height:1.55;">진입 계획은 조건이 갖춰지기 전까지 표시하지 않습니다.</div>`;
 const head=`<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">
   <div><div style="font-size:.78rem;color:var(--text-muted);">${mode==='strategy'?'매매 기준 가격':mode==='technical'?'방향과 근거':'근거 기반 투자 판단'}</div><strong style="font-size:1.18rem;color:${safe(color)};">${safe(decision?.state||'미확인')}</strong></div>
   <span style="font-size:.78rem;color:var(--text-muted);">기준 ${safe(String(decision?.data_as_of||'시점 미확인').slice(0,10))}</span>
  </div>`;
 const priceCards=`<div class="price-facts" style="grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:8px;margin:0;">
   <div class="fact-card tone-current"><span class="fact-label">현재가</span><strong class="fact-val">${safe(price(prices.current))}</strong></div>
   <div class="fact-card"><span class="fact-label">핵심 관찰 지지</span><strong class="fact-val">${safe(price(prices.support))}</strong></div>
   <div class="fact-card"><span class="fact-label">추세 회복 확인</span><strong class="fact-val">${safe(price(prices.daily_recovery))}</strong></div>
   ${resistanceCard}
  </div>`;
 const reasoning=`<div style="color:#e2e8f0;font-size:.92rem;">${safe(decision?.action||'판단 근거를 확인할 수 없습니다.')}</div>
  <div style="font-size:.84rem;color:#cbd5e1;">주봉 ${safe(tf.weekly||'미확인')} · 일봉 ${safe(tf.daily||'미확인')} · 4시간 ${safe(tf['4h']||'미확인')}</div>
  <div style="font-size:.84rem;color:#cbd5e1;">남은 조건: ${safe(conditions.join(' · ')||'추가 확인 조건 없음')}</div>
  ${blocks.length?`<div style="font-size:.84rem;color:#fca5a5;">차단 근거: ${safe(blocks.join(' · '))}</div>`:''}
  <div style="font-size:.84rem;color:${news.state==='원문 연결됨'?'#a7f3d0':'#fde68a'};">뉴스 상태: ${safe(news.state||'미확인')}${Number.isFinite(Number(news.source_count))?` · 원문 ${Number(news.source_count)}건`:''}</div>`;
 if(mode==='technical')return `<div style="display:grid;gap:12px;line-height:1.55;">${head}${reasoning}</div>`;
 if(mode==='strategy')return `<div style="display:grid;gap:12px;line-height:1.55;">${head}${priceCards}${entryPlan}</div>`;
 return `<div style="display:grid;gap:12px;line-height:1.55;">${head}${reasoning}${priceCards}${entryPlan}</div>`;
}

function technicalJudgmentMarkup(item){
 if(!item)return '<p class="muted" style="font-size:0.85rem;">현재 기술판단을 확인할 수 없습니다.</p>';
 const price=item.price==null?'기준가격 미확인':Number(item.price).toLocaleString(undefined,{maximumFractionDigits:2});
 const rawDate=(item.data_as_of||'').split(' ')[0]||item.data_as_of||'실시간';
 const conditions=Array.isArray(item.entry_conditions)?item.entry_conditions:[];
 const invalidations=Array.isArray(item.invalidations)?item.invalidations:[];
 const label=item.label||'판단 미확인';
 const labelColor=label.includes('매수')?'#34d399':label.includes('매도')?'#f87171':'#93c5fd';
 return `<div style="display:grid;gap:10px;">
  <div style="display:flex;justify-content:space-between;gap:8px;align-items:center;">
   <strong style="font-size:1.05rem;color:${labelColor};">${safe(label)}</strong>
   <span class="badge" style="background:rgba(59,130,246,0.15);color:#93c5fd;font-size:0.75rem;">${safe(item.record_status||'실시간')}</span>
  </div>
  <div class="price-facts" style="grid-template-columns: 1fr 1fr; gap: 8px;">
   <div class="fact-card tone-current" style="padding:8px 10px;"><span class="fact-label" style="font-size:0.75rem;">기준가격</span><strong class="fact-val" style="font-size:0.95rem;">${safe(price)}</strong></div>
   <div class="fact-card" style="padding:8px 10px;"><span class="fact-label" style="font-size:0.75rem;">데이터 기준</span><strong class="fact-val" style="font-size:0.95rem;">${safe(rawDate)}</strong></div>
  </div>
  <div style="font-size:0.85rem;line-height:1.5;">
   <span style="font-weight:600;color:var(--text-title);display:block;margin-bottom:2px;">💡 판단 근거</span>
   <p style="margin:0;color:var(--text-sub);">${safe(item.why||'근거 미확인')}</p>
  </div>
  <div style="font-size:0.85rem;line-height:1.5;">
   <span style="font-weight:600;color:#fca5a5;display:block;margin-bottom:2px;">⚠️ 리스크 및 반대 요인</span>
   <p style="margin:0;color:var(--text-sub);">${safe(item.risks||'위험 요인 미확인')}</p>
  </div>
  ${conditions.length?`<div style="font-size:0.82rem;"><span style="font-weight:600;color:var(--text-title);">진입 조건:</span> <span style="color:var(--text-sub);">${conditions.map(safe).join(' · ')}</span></div>`:''}
  ${invalidations.length?`<div style="font-size:0.82rem;"><span style="font-weight:600;color:#f87171;">무효화 조건:</span> <span style="color:var(--text-sub);">${invalidations.map(safe).join(' · ')}</span></div>`:''}
 </div>`;
}

function horizonMarkup(item,label){
 const h=item?.horizons?.[label]||{status:'unavailable'};
 if(h.status==='evaluated'){
  const isCorrect=Boolean(h.correct);
  const bg=isCorrect?'rgba(16,185,129,0.15)':'rgba(239,68,68,0.15)';
  const border=isCorrect?'rgba(16,185,129,0.3)':'rgba(239,68,68,0.3)';
  const color=isCorrect?'#34d399':'#f87171';
  const sign=Number(h.return_pct)>0?'+':'';
  return `<span style="display:inline-flex;align-items:center;gap:4px;padding:3px 8px;border-radius:6px;font-size:0.75rem;font-weight:600;background:${bg};border:1px solid ${border};color:${color};">
   <span>${label}</span>
   <span>${isCorrect?'적중':'불일치'}</span>
   <span>(${sign}${Number(h.return_pct).toFixed(1)}%)</span>
  </span>`;
 }
 if(h.status==='pending'){
  return `<span style="display:inline-flex;align-items:center;padding:3px 8px;border-radius:6px;font-size:0.75rem;background:rgba(255,255,255,0.05);border:1px solid rgba(255,255,255,0.08);color:var(--text-muted);">${label} 평가 대기</span>`;
 }
 return `<span style="display:inline-flex;align-items:center;padding:3px 8px;border-radius:6px;font-size:0.75rem;background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.05);color:var(--text-muted);opacity:0.6;">${label} 미평가</span>`;
}

function judgmentHistoryMarkup(data){
 const allRows=data.history||[];
 const recordedRows=allRows.filter(item=>(item.label||'판단 미기록')!=='판단 미기록');
 const unrecordedRows=allRows.filter(item=>(item.label||'판단 미기록')==='판단 미기록');
 const rows=recordedRows.slice(0,10);
 const stats=data.statistics||{};
 const points=(data.history||[]).slice().reverse().map(item=>item?.horizons?.['1d']).filter(h=>h?.status==='evaluated'&&Number.isFinite(Number(h.return_pct))).map(h=>Number(h.return_pct));
 const chart=points.length>=2?(()=>{const min=Math.min(0,...points),max=Math.max(0,...points),range=max-min||1,w=240,h=72;const path=points.map((value,index)=>`${(index/(points.length-1)*w).toFixed(1)},${(h-8-(value-min)/range*(h-16)).toFixed(1)}`).join(' ');return `<div style="margin:10px 0 2px"><svg viewBox="0 0 ${w} ${h}" style="display:block;width:100%;height:72px;overflow:visible" role="img" aria-label="1일차 평가 수익률 추이"><line x1="0" y1="${(h-8-(0-min)/range*(h-16)).toFixed(1)}" x2="${w}" y2="${(h-8-(0-min)/range*(h-16)).toFixed(1)}" stroke="rgba(148,163,184,.45)"/><polyline points="${path}" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg></div>`;})():'<div style="margin-top:10px;color:var(--text-muted);font-size:.78rem;">그래프는 1일차 평가 2건부터 표시됩니다.</div>';
 
 // 1·7·30일 실제 평가 완료 건수 및 적중률 실시간 계산
 let eval1d=0, hit1d=0, eval7d=0, hit7d=0, eval30d=0, hit30d=0;
 (data.history||[]).forEach(item=>{
  const h=item?.horizons||{};
  if(h['1d']?.status==='evaluated'){ eval1d++; if(h['1d'].correct) hit1d++; }
  if(h['7d']?.status==='evaluated'){ eval7d++; if(h['7d'].correct) hit7d++; }
  if(h['30d']?.status==='evaluated'){ eval30d++; if(h['30d'].correct) hit30d++; }
 });

 const rate1d = eval1d > 0 ? Math.round((hit1d / eval1d) * 100) : null;
 const rate7d = eval7d > 0 ? Math.round((hit7d / eval7d) * 100) : null;
 const rate30d = eval30d > 0 ? Math.round((hit30d / eval30d) * 100) : null;

 const summary=`<div style="background:rgba(59,130,246,0.06);border:1px solid rgba(59,130,246,0.15);border-radius:10px;padding:12px 14px;margin-bottom:12px;">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
   <div style="display:flex;align-items:center;gap:6px;font-weight:700;font-size:0.9rem;color:var(--text-title);">
    <span>복기 적중률 추세</span>
   </div>
   <span style="font-size:0.75rem;color:var(--text-muted);">${`기록된 판단 ${recordedRows.length}건 · 미기록 ${unrecordedRows.length}건 · 평가 표본 ${eval1d}건${eval1d<10?' · 표본이 적어 참고만 하세요':''}`}</span>
  </div>
  <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;font-size:0.8rem;text-align:center;">
   <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:6px;padding:6px;">
    <div style="color:var(--text-muted);font-size:0.72rem;margin-bottom:2px;">1일차 적중률</div>
    <div style="font-weight:800;font-size:0.95rem;color:${rate1d !== null ? (rate1d >= 60 ? '#34d399' : '#f87171') : 'var(--text-muted)'};">
     ${rate1d !== null ? `${rate1d}%` : '-'}
    </div>
    <div style="font-size:0.68rem;color:var(--text-muted);">${eval1d}건 평가</div>
   </div>
   <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:6px;padding:6px;">
    <div style="color:var(--text-muted);font-size:0.72rem;margin-bottom:2px;">7일차 적중률</div>
    <div style="font-weight:800;font-size:0.95rem;color:${rate7d !== null ? (rate7d >= 60 ? '#34d399' : '#f87171') : 'var(--text-muted)'};">
     ${rate7d !== null ? `${rate7d}%` : '-'}
    </div>
    <div style="font-size:0.68rem;color:var(--text-muted);">${eval7d}건 평가</div>
   </div>
   <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:6px;padding:6px;">
    <div style="color:var(--text-muted);font-size:0.72rem;margin-bottom:2px;">30일차 적중률</div>
    <div style="font-weight:800;font-size:0.95rem;color:${rate30d !== null ? (rate30d >= 60 ? '#34d399' : '#f87171') : 'var(--text-muted)'};">
     ${rate30d !== null ? `${rate30d}%` : '-'}
    </div>
    <div style="font-size:0.68rem;color:var(--text-muted);">${eval30d}건 평가</div>
   </div>
  </div>
 </div>`;
 const rowMarkup=item=>{
  const rawDate=(item.data_as_of||'').split(' ')[0]||item.data_as_of||'시점 미확인';
  const label=item.label||'판단 미기록';
  const priceStr=item.price==null?'-':Number(item.price).toLocaleString(undefined,{maximumFractionDigits:2});
  const labelColor=label.includes('매수')?'#34d399':label.includes('매도')?'#f87171':'#94a3b8';
  const labelBg=label.includes('매수')?'rgba(16,185,129,0.12)':label.includes('매도')?'rgba(239,68,68,0.12)':'rgba(255,255,255,0.05)';
  const failures=[];
  [['1d','1일차'],['7d','7일차']].forEach(([key,name])=>{const h=item?.horizons?.[key];if(h&&h.status==='evaluated'&&!h.correct&&Array.isArray(h.failure_reasons))failures.push(...h.failure_reasons.map(r=>`${name}: ${r}`));});
  return `<details style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.06);border-radius:8px;padding:10px 12px;font-size:0.85rem;">
   <summary style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:8px;">
    <span style="display:flex;align-items:center;gap:8px;"><span style="font-weight:600;color:var(--text-title);">${safe(rawDate)}</span><span style="padding:2px 7px;border-radius:4px;font-size:0.75rem;font-weight:700;color:${labelColor};background:${labelBg};">${safe(label)}</span></span>
    <span style="color:var(--text-sub);font-weight:600;">${safe(priceStr)}</span>
   </summary>
   <div style="margin-top:10px;padding-top:10px;border-top:1px solid rgba(255,255,255,0.06);">
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">${horizonMarkup(item,'1d')}${horizonMarkup(item,'7d')}${horizonMarkup(item,'30d')}</div>
    ${failures.length?`<div style="background:rgba(239,68,68,0.08);border-left:3px solid #ef4444;border-radius:4px;padding:6px 10px;margin-bottom:8px;font-size:0.8rem;color:#fca5a5;"><strong>오답 분석:</strong> ${safe(failures.join(' · '))}</div>`:''}
    <p style="color:#cbd5e1;margin:0;line-height:1.5;font-size:0.83rem;">${safe(item.why||'판단 근거가 저장되지 않았습니다.')}</p>
   </div>
  </details>`;
 };
 const recordedHtml=rows.length
  ? `<div style="display:flex;flex-direction:column;gap:8px;">${rows.map(rowMarkup).join('')}</div>`
  : '<div style="color:var(--text-muted);font-size:0.85rem;padding:8px 0;">기록된 판단이 아직 없습니다.</div>';
 const unrecordedHtml=unrecordedRows.length
  ? `<details style="margin-top:10px;background:rgba(255,255,255,0.015);border:1px solid rgba(255,255,255,0.06);border-radius:8px;padding:10px 12px;">
      <summary style="cursor:pointer;color:var(--text-muted);font-size:0.85rem;font-weight:600;">판단 미기록 ${unrecordedRows.length}건 접어 보기</summary>
      <div style="display:flex;flex-direction:column;gap:6px;margin-top:10px;">${unrecordedRows.slice(0,20).map(rowMarkup).join('')}</div>
     </details>`
  : '';
 return summary+chart+recordedHtml+unrecordedHtml;
}

let currentStockAnalysisView='company';
function switchStockAnalysisView(view){
 currentStockAnalysisView=view==='technical'?'technical':'company';
 const company=document.getElementById('company-analysis-panel');
 if(company)company.style.display=currentStockAnalysisView==='company'?'':'none';
 document.querySelectorAll('.technical-study-card').forEach(card=>card.style.display=currentStockAnalysisView==='technical'?'':'none');
 const companyButton=document.getElementById('stock-view-company');
 const technicalButton=document.getElementById('stock-view-technical');
 if(companyButton)companyButton.classList.toggle('active',currentStockAnalysisView==='company');
 if(technicalButton)technicalButton.classList.toggle('active',currentStockAnalysisView==='technical');
}

function compactMoney(value,currency){
 if(value===null||value===undefined||value==='')return '자료 없음';
 const number=Number(value);if(!Number.isFinite(number))return '자료 없음';
 const sign=number<0?'-':'';const amount=Math.abs(number);
 const unit=currency==='KRW'?'원':currency==='EUR'?'유로':'달러';
 if(amount>=1e12)return `${sign}${(amount/1e12).toFixed(1)}조 ${unit}`;
 if(amount>=1e8)return `${sign}${(amount/1e8).toFixed(1)}억 ${unit}`;
 if(amount>=1e6)return `${sign}${(amount/1e6).toFixed(1)}백만 ${unit}`;
 return `${sign}${amount.toLocaleString('ko-KR')} ${unit}`;
}
function companyMetric(label,value,meaning,basis=''){
 if(!value || value==='자료 없음')return '';
 const basisHtml=basis?`<span style="display:block;font-size:0.7rem;color:#60a5fa;margin-top:3px;">${safe(basis)}</span>`:'';
 return `<div class="fact-card" style="padding:10px;"><span class="fact-label">${safe(label)}</span><strong class="fact-val" style="font-size:.95rem;">${safe(value)}</strong><small style="color:var(--text-muted);line-height:1.35;">${safe(meaning)}</small>${basisHtml}</div>`;
}
function companyProfileMarkup(profile,ticker){
 if(!profile)return '<p class="muted">'+(/-USD(T)?$/i.test(String(ticker||''))?'자산 설명을 아직 불러오지 못했습니다. 가상자산은 기업 정보가 없어요.':'기업 정보를 확인할 수 없습니다.')+'</p>';
 const metrics=profile.metrics||{},currency=metrics.currency||'USD';
 const pct=value=>(value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value)))?(Number(value)*100).toFixed(1)+'%':null;
 const multiple=value=>(value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value)))?Number(value).toFixed(1)+'배':null;
 const factsTime=profile.fetched_at?localTime(profile.fetched_at*1000):'최근 조회';
 
 const rawFacts=[
  companyMetric('기업가치',compactMoney(metrics.marketCap,currency),'주식시장이 이 회사 전체에 매긴 값이에요.',`기준: 현재 시총 (${factsTime})`),
  companyMetric('최근 1년 매출',compactMoney(metrics.totalRevenue,currency),'제품과 서비스를 팔아 벌어들인 총액이에요.','기준: 최근 12개월(TTM) 누적'),
  companyMetric('본업 이익률',pct(metrics.operatingMargins),'매출에서 본업 비용을 빼고 남는 비율이에요.','기준: 영업이익 / 매출액'),
  companyMetric('순이익률',pct(metrics.profitMargins),'모든 비용과 세금을 내고 남는 비율이에요.','기준: 당기순이익 / 매출액'),
  companyMetric('잉여현금',compactMoney(metrics.freeCashflow,currency),'회사가 자유롭게 쓸 수 있게 실제로 남긴 현금이에요.','기준: 영업현금흐름 - 자본지출'),
  companyMetric('주가수익비율',multiple(metrics.trailingPE),'현재 주가가 최근 이익의 몇 배인지 보여줘요.',`기준: 과거 12개월 실적 (${factsTime})`),
 ];
 const facts=rawFacts.filter(Boolean);
	 const isAsset=!profile.is_company;
	 const assetNames={'BTC-USD':'비트코인','BTC':'비트코인','ETH-USD':'이더리움','ETH':'이더리움'};
	 const displayName=isAsset?(assetNames[String(profile.ticker||ticker||'').toUpperCase()]||(/[가-힣]/.test(String(profile.name||''))?profile.name:'가상자산')):(profile.name||profile.ticker);
	 const cleanAssetText=value=>{let out=String(value||'');if(!isAsset)return out;return out.replace(/Bitcoin USD|Bitcoin/g,'비트코인').replace(/Ethereum/g,'이더리움').replace(/이 회사를 공부할 때/g,'이 자산을 볼 때').replace(/이 회사/g,'이 자산').replace(/가격 움직임과 실제 기업 실적을 같은 것으로 보지 않는 것이 중요해요\.?/g,'가격 움직임만으로 자산 가치를 단정하지 않는 것이 중요해요.').replace(/기업 실적 대신/g,'기업 실적이 아니라').replace(/비트코인는/g,'비트코인은').replace(/무엇을 따라 움직이는 상품인지/g,'무엇에 따라 움직이는 자산인지').replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}]/gu,'').trim();};
	 const tags=[profile.entity_label,profile.sector,profile.industry,profile.country].filter(Boolean).filter(tag=>!isAsset||/[가-힣]/.test(String(tag)));
	 const summary=cleanAssetText(profile.business_summary)||(isAsset?'자산 설명 자료를 아직 확인하지 못했습니다.':'사업 설명 자료를 준비하고 있습니다. 잠시 뒤 다시 열어 주세요.');
	 const mechanics=cleanAssetText(profile.economic_engine||'');
	 const points=(profile.watch_points||[]).map(point=>`<li style="margin:5px 0;">${safe(point)}</li>`).join('');
	 const employees=Number(profile.employees)>0?` · 함께 일하는 사람 약 ${Number(profile.employees).toLocaleString('ko-KR')}명`:'';
	 const analysisTime=profile.analysis_generated_at?localTime(profile.analysis_generated_at*1000):'시각 미확인';
	 const previousNotice=profile.analysis_stale?`<div style="padding:9px 12px;border-radius:7px;background:rgba(245,158,11,.1);border:1px solid rgba(245,158,11,.25);color:#fcd34d;font-size:.8rem;line-height:1.5;">새 해설 생성이 일시적으로 실패해 ${safe(analysisTime)}에 검증된 설명을 보여드려요.</div>`:'';
	 return `<div style="display:grid;gap:14px;">
  <div>
   <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:4px;">
    <strong style="font-size:1.1rem;color:var(--text-title);">${safe(displayName)}</strong>
    <span class="badge" style="background:rgba(59,130,246,0.15);color:#60a5fa;font-size:0.75rem;padding:2px 8px;">${profile.is_company?'기업 이야기':'자산 이야기'}</span>
   </div>
   <div style="background:rgba(59,130,246,0.06);border-left:3px solid #3b82f6;border-radius:6px;padding:10px 14px;color:#e2e8f0;font-size:0.92rem;line-height:1.65;word-break:keep-all;">
    <div style="font-weight:700;color:#93c5fd;font-size:0.85rem;margin-bottom:4px;">한마디로 어떤 ${profile.is_company?'회사':'자산'}일까요?</div>
    ${safe(cleanAssetText(profile.easy_intro||''))}
   </div>
  </div>
  <div style="display:flex;gap:6px;flex-wrap:wrap;">${tags.map(tag=>`<span class="badge">${safe(tag)}</span>`).join('')}</div>
  <div>
	   <div style="font-weight:700;color:var(--text-title);margin-bottom:8px;display:flex;align-items:center;gap:6px;font-size:0.95rem;">
	    ${profile.is_company?'어떻게 돈을 버는 구조인가요?':'가치가 만들어지는 구조'}
	   </div>
	   ${previousNotice}
	   <div style="display:flex;flex-direction:column;gap:8px;">
    ${(summary.split(/(?<=[.!?])\s+|(?=누가 사요:|돈은 이렇게 벌어요:|이익은 이것에 흔들려요:)/).filter(Boolean)).map(s=>`
     <div style="background:rgba(255,255,255,0.025);border-left:3px solid #3b82f6;border-radius:6px;padding:9px 13px;color:#e2e8f0;font-size:0.9rem;line-height:1.6;word-break:keep-all;">
      ${safe(s)}
     </div>
    `).join('')}
	   </div>
	  </div>
	  ${mechanics?`<div>
	   <div style="font-weight:700;color:var(--text-title);margin-bottom:8px;display:flex;align-items:center;gap:6px;font-size:0.95rem;">
	    ${profile.is_company?'왜 이익이 달라질까요?':'가격은 무엇에 흔들릴까요?'}
	   </div>
	   <div style="background:rgba(59,130,246,.06);border:1px solid rgba(96,165,250,.16);border-radius:8px;padding:12px 14px;color:#dbeafe;font-size:.9rem;line-height:1.65;word-break:keep-all;">${safe(mechanics)}</div>
	  </div>`:''}
  <div>
   <div style="font-weight:700;color:var(--text-title);margin-bottom:8px;display:flex;align-items:center;gap:6px;font-size:0.95rem;">
    ${profile.is_company?'이 회사를 공부할 때 꼭 조심할 점':'이 자산을 볼 때 꼭 조심할 점'}
   </div>
   <div style="display:flex;flex-direction:column;gap:6px;">
    ${(profile.watch_points||[]).map(point=>`
     <div style="background:rgba(255,255,255,0.02);border:1px solid rgba(255,255,255,0.05);border-radius:6px;padding:9px 13px;color:#cbd5e1;font-size:0.88rem;line-height:1.55;word-break:keep-all;">
      <span style="color:#60a5fa;font-weight:700;margin-right:6px;">•</span><span>${safe(cleanAssetText(point))}</span>
     </div>
    `).join('')}
   </div>
  </div>
  ${profile.one_line_summary?`
  <div style="background:rgba(16,185,129,0.08);border:1px solid rgba(16,185,129,0.25);border-radius:8px;padding:12px 14px;color:#a7f3d0;font-size:0.9rem;line-height:1.6;display:flex;align-items:flex-start;gap:8px;">
   <div><strong style="color:#6ee7b7;font-size:0.85rem;display:block;margin-bottom:3px;">오늘의 핵심 한 줄 정리</strong>${safe(cleanAssetText(profile.one_line_summary).replace(/^\s*(?:📌\s*)?오늘의\s*한\s*줄\s*(?:정리)?\s*[:：]\s*/, ''))}</div>
  </div>`:''}
  ${profile.is_company?`
  <details style="background:rgba(255,255,255,0.015);border:1px solid rgba(255,255,255,0.06);border-radius:8px;padding:8px 12px;">
   <summary style="font-size:0.85rem;font-weight:700;color:#94a3b8;cursor:pointer;user-select:none;display:flex;align-items:center;gap:6px;">
    <span>핵심 재무 사실 펼쳐보기 (시총·매출·이익률)</span>
   </summary>
   <div class="price-facts" style="grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:8px;margin-top:10px;">${facts.join('')}</div>
  </details>`:''}
  <div style="margin-top:6px;padding:10px 14px;background:rgba(59,130,246,0.05);border-radius:8px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;font-size:.78rem;">
	   <span style="color:var(--text-muted);">${safe(profile.ticker)}${safe(employees)}<br>${profile.is_company?'사업 사실 확인':'자산 사실 확인'} ${safe(factsTime)} · 해설 생성 ${safe(analysisTime)}<br>${safe(profile.analysis_basis||'자료 기반 해설')}</span>
   <a href="${safe(profile.source_url||'#')}" target="_blank" rel="noopener noreferrer" style="color:#60a5fa;text-decoration:none;font-weight:600;display:inline-flex;align-items:center;gap:4px;padding:5px 12px;background:rgba(59,130,246,0.15);border-radius:6px;border:1px solid rgba(59,130,246,0.3);transition:background 0.2s;" onmouseover="this.style.background='rgba(59,130,246,0.25)'" onmouseout="this.style.background='rgba(59,130,246,0.15)'">
    <span>${profile.is_company?'기업 상세 원문 보기':'자료 원문 보기'}</span> <span style="font-size:0.75rem;">↗</span>
   </a>
  </div>
  <p class="muted" style="font-size:.72rem;margin:2px 0 0;color:#64748b;">숫자는 공급자 갱신 시점에 따라 늦을 수 있으며 ${profile.is_company?'투자 권유가 아닌 기업 공부 자료예요.':'투자 권유가 아닌 자산 공부 자료예요.'}</p>
 </div>`;
}

