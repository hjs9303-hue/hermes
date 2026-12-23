async function refreshOverview(forceLive=false){
 if(overviewLoading)return;overviewLoading=true;
 // 261217-9913: 교번앱 아침 브리핑을 먼저 불러 둔다(정적 JSON 1회, 토큰 0)
 try{ if(typeof window.loadShiftMorning==='function') window.loadShiftMorning(); }catch(_){ }
 const refreshStartedAt=new Date().toISOString();
 setHomeDataBasis(forceLive?'오늘 자료로 갱신 중입니다.':'저장 자료를 먼저 표시하고 오늘 자료를 확인하는 중입니다.');
 const overviewTimeEl=document.getElementById('overview-time');
 if(overviewTimeEl)overviewTimeEl.textContent='운영 자료를 확인하고 있습니다…';
 try{
 let results=null;
 if(!forceLive){
  // 1순위: 로컬 스토리지에 캐시된 서버 스냅샷이 있다면 즉시 1차 복원
  const localCachedSnapshot = getCachedHomeData()?.home_snapshot;
  if(localCachedSnapshot){
   try{
    const cachedResults = homeSnapshotResults(localCachedSnapshot);
    if(cachedResults && !window._homeInitialCacheRendered){
     window._homeInitialCacheRendered = true;
     // 캐시로 백그라운드 1차 선제 렌더링
     setTimeout(() => {
      try {
       const [cLatest, cNews, cOverview, cNewsFeed] = cachedResults.map(r => r.value);
       window._homeNewsRawArticles = Array.isArray(cNewsFeed?.items) ? cNewsFeed.items : [];
       renderHomeNewsList();
       renderHomeDailySummary();
 renderHomeIntegratedPillars();
      } catch(_) {}
     }, 0);
    }
   }catch(_){}
  }
  try{
   const serverSnapshot = await readData('/api/home/snapshot', 3500);
   results=homeSnapshotResults(serverSnapshot);
   if(results){
    const curCache = getCachedHomeData() || {};
    setCachedHomeData({...curCache, home_snapshot: serverSnapshot});
   }
  }catch(_){}
 }
 if(!results){
  const briefingUrl=forceLive?'/api/briefing/today?refresh=1':'/api/briefing/today';
  results=await Promise.allSettled([readData('/data/latest.json'),readData(briefingUrl),readData('/data/overview.json'),readData('/api/news/feed?scope=key&sort=importance')]);
 }
 // 저장 자료의 주요 뉴스가 비어 있으면 옛 빈 목록을 믿지 않고 새 목록을 가져온다.
 if(results && results[3].status==='fulfilled' && !(results[3].value?.items?.length)){
  try{ results[3]={status:'fulfilled',value:await readData('/api/news/feed?scope=key&sort=importance',6000)}; }catch(_){}
 }
 const latest=results[0].status==='fulfilled'?results[0].value:null;
 const news=results[1].status==='fulfilled'?results[1].value:null;
 const overview=results[2].status==='fulfilled'?results[2].value:null;
 const newsFeed=results[3].status==='fulfilled'?results[3].value:null;

 const failedSources=[];
 if(results[0].status==='rejected')failedSources.push('시스템 제어면');
 if(results[1].status==='rejected')failedSources.push('일일 브리핑');
 if(results[2].status==='rejected')failedSources.push('운영 통계');
 if(results[3].status==='rejected')failedSources.push('중요 뉴스');

 const cp=latest?.control_plane, execution=cp?.execution, audit=overview?.youtube_audit, job=overview?.youtube_job;
 const problems=[];
 if(failedSources.length>0)problems.push(`일부 자료 조회 지연 (${failedSources.join(', ')}) · 정상 영역은 계속 확인 가능`);
 if(!cp || stale(cp.evaluated_at))problems.push('운영 상태를 확인할 최신 자료가 없습니다.');
 else if(cp.status!=='OK'){
  const reqLen = execution?.review_required?.length || 0;
  if(reqLen > 0){
   problems.push(`운영 확인 필요 · ${reqLen}건의 실행 결과를 확인하세요.`);
  }
 }
 if(audit?.review_required)problems.push(`유튜브 · ${audit.review_required}건의 지식 연결 확인 필요 (점검 ${localTime(audit.observed_at)})`);
 if(overview && stale(overview.observed_at))problems.push('예약 설정 자료가 오래되었습니다.');
 if(overview && overview.book?.status!=='OBSERVED') problems.push('독서 저장 기록을 조회하지 못했습니다.');

 const attentionEl=document.getElementById('attention');
 const emergencyAlertEl=document.getElementById('home-emergency-alert');
 const emergencyTitleEl=document.getElementById('home-emergency-title');
 const emergencyMsgEl=document.getElementById('home-emergency-msg');
 // 알림 제목은 실제 상태를 말한다. 확인되지 않은 장애를 '긴급'으로 올리지 않는다.
 if(problems.length>0){
  if(attentionEl){
   attentionEl.style.display='block';
   attentionEl.innerHTML='<strong>확인할 일</strong>'+problems.map(p=>'<p>'+safe(p)+'</p>').join('');
  }
  const realProblems=problems.filter(p=>!/조회 지연/.test(p));
  if(emergencyAlertEl && emergencyMsgEl){
   if(realProblems.length>0){
    emergencyMsgEl.textContent = realProblems[0];
    if(emergencyTitleEl) emergencyTitleEl.textContent='확인이 필요합니다';
    emergencyAlertEl.style.display = 'block';
   }else{
    emergencyAlertEl.style.display = 'none';
   }
  }
 }else{
  if(attentionEl){
   attentionEl.style.display='none';
   attentionEl.innerHTML='';
  }
  if(emergencyAlertEl){
   emergencyAlertEl.style.display = 'none';
  }
 }

 const briefing=news?.briefing;
 const newsStatus=briefing? (stale(briefing.created_at,86400)?'오래된 자료':briefing.state==='FULL_SUCCESS'?'최근 기록 성공':'확인 필요'):'미확인';
 const pipelineEl=document.getElementById('pipeline-grid');
 if(pipelineEl){
  pipelineEl.innerHTML=
  pipelineCard('뉴스',newsStatus,['최근 브리핑 · '+localTime(briefing?.created_at),'실시간 수집·전체 처리량은 별도 확인'], 'tab-briefing',newsStatus==='최근 기록 성공'?'good':'')+
  pipelineCard('차트',execution?.review_required?.some(x=>String(x.kind).includes('chart'))?'전달 확인 필요':'미확인',['생성과 전달 결과를 구분해 확인','주봉 · 일봉 · 4시간봉 · PDF'],'tab-charts',execution?.review_required?.some(x=>String(x.kind).includes('chart'))?'warn':'')+
  pipelineCard('유튜브',audit?.review_required?'연결 확인 필요':'미확인',['최근 예약 실행 · '+localTime(job?.last_run_at),'다음 예약 기록 · '+localTime(job?.next_run_at)],'tab-youtube',audit?.review_required?'warn':'')+
  pipelineCard('독서',overview?.book?.status==='OBSERVED'?'저장 기록 확인':'미확인',[overview?.book?.status==='OBSERVED'?`저장된 도서 ${overview.book.total}권`:'저장 기록 미확인','전달 완료는 별도 확인'],'tab-books');
 }
 if(overview?.book)renderBooks(overview.book,overview.observed_at);

 // 1. 상단 일정 표시 갱신
 const homeSubtitleEl=document.getElementById('home-subtitle');
 if(homeSubtitleEl){
  const bTime = briefing?.created_at ? localTime(briefing.created_at) : '오늘';
  homeSubtitleEl.textContent = `나의 투자·지식 개인비서 · 브리핑(${bTime})`;
 }

 // 1-2. 오늘의 AI 개인비서: 현재 뉴스와 관심 종목을 기존 실행 도구에 연결한다.
 const homeTodoCardEl=document.getElementById('home-todo-card');
 const homeTodoListEl=document.getElementById('home-todo-list');
 const homeTodoBadge=document.getElementById('home-todo-badge');
 if(homeTodoListEl){
  const tasks = [];
  const leadNews = Array.isArray(newsFeed?.items) ? newsFeed.items[0] : null;
  const topNewsTitle = leadNews?.title?.split('\n')?.[0]?.slice(0, 50);
  const candidateTicker = String((leadNews?.tickers || [])[0] || '').trim().toUpperCase();
  const focusTicker = /^[A-Z][A-Z0-9.\-]{0,11}$/.test(candidateTicker) ? candidateTicker : '';
  const highPriorityNews = Number(leadNews?.priority_score || 0) >= 90;

  // 1. 시장/뉴스 추천
  if(topNewsTitle){
   tasks.push({
    icon: '📰',
    tag: '시장 점검',
    text: `주요 이슈 확인: ${topNewsTitle}`,
    action: "switchTab('tab-briefing')",
    actionText: '뉴스 확인 →',
    color: '#38bdf8'
   });
  } else {
   tasks.push({
    icon: '📰',
    tag: '뉴스 상태',
    text: '중요 뉴스 조회 결과가 없습니다. 실제 0건인지 화면 상태를 다시 확인하세요.',
    action: "switchTab('tab-briefing')",
    actionText: '시황 점검 →',
    color: '#38bdf8'
   });
  }

  // 2. 중요 뉴스와 연결된 종목을 바로 분석한다. 티커가 없으면 관심 종목 화면으로 간다.
  tasks.push({
   icon: '📈',
   tag: '종목 타점',
   text: focusTicker ? `${focusTicker} 차트·타점과 1·2차 진입 가격대를 확인하세요.` : '관심 종목의 차트·타점과 1·2차 진입 가격대를 확인하세요.',
   action: focusTicker ? `openInvestment('charts'); setTimeout(() => { if(typeof loadStockChartAndStrategy==='function') loadStockChartAndStrategy('${focusTicker}'); }, 100);` : "openInvestment('charts')",
   actionText: focusTicker ? `${focusTicker} 분석 →` : '타점 분석 →',
   color: '#34d399'
  });

  // 3. 레버리지 관심 이슈면 무한매수, 그 외에는 VR 리밸런싱 계산을 제안한다.
  const useInfinite = ['TQQQ', 'SOXL', 'QLD', 'UPRO'].includes(focusTicker);
  tasks.push({
   icon: useInfinite ? '♾️' : '⚖️',
   tag: useInfinite ? '무한매수 계산' : 'VR 리밸런싱',
   text: useInfinite ? `${focusTicker} 분할매수 금액과 다음 회차를 계산하세요.` : '목표 비중과 현재 가격으로 리밸런싱 범위를 계산하세요.',
   action: useInfinite ? "openInvestment('infinite')" : "openInvestment('vr')",
   actionText: useInfinite ? '무한매수 열기 →' : 'VR 계산 열기 →',
   color: '#a78bfa'
  });

  // 4. 근거를 다시 확인할 학습 경로를 남긴다.
  tasks.push({
   icon: '📚',
   tag: '근거·학습',
   text: '오늘 판단에 필요한 투자 원칙과 관련 교재를 짧게 복습하세요.',
   action: "openLearning('textbooks')",
   actionText: '교재관 열기 →',
   color: '#fbbf24'
  });

  // 높은 중요도의 뉴스가 잡힌 날에만 차트 캡처 AI 진단을 안내한다.
  if(highPriorityNews){
   tasks.push({
    icon: '📸',
    tag: '차트 사진 진단',
    text: '변동 구간의 차트 캡처가 있다면 AI 진단으로 지지·저항을 함께 확인하세요.',
    action: "openInvestment('charts'); setTimeout(() => document.getElementById('vision-dropzone')?.scrollIntoView({behavior:'smooth', block:'center'}), 150);",
    actionText: '사진 진단 →',
    color: '#c084fc'
   });
  }

  // 홈은 실행 도구의 홍보 공간이 아니라 오늘 확인할 일만 남긴다.
  const marketClosed=isUsMarketWeekend();
  const kstDay=new Date().getDay();
  tasks.splice(0, tasks.length,
   {
    icon: (marketClosed && kstDay === 1)?'🕒':(marketClosed?'🛑':'🗓️'),
    tag: (marketClosed && kstDay === 1)?'미국장 개장 대기':(marketClosed?'미국장 주말 휴장':'거래 전 확인'),
    text: (marketClosed && kstDay === 1)?'오늘(월) 밤 23:30 정규장이 개장합니다. 낮 시간 동안 보유 수량과 관심 종목 타점을 미리 점검하세요.':(marketClosed?'미국 정규장은 주말 휴장입니다. 다음 거래일의 계획만 검토하세요.':'주문을 결정하기 전 기준 가격의 날짜와 시장 상태를 확인하세요.'),
    action:"openInvestment('charts')", actionText:'시장 확인 →', color:(marketClosed && kstDay === 1)?'#38bdf8':(marketClosed?'#94a3b8':'#38bdf8')
   },
   {
    icon:'⚖️', tag:'자금·보유 수량 확인',
    text:'무한매수와 VR 계산값은 합산하지 않았습니다. 실제 보유 수량과 주문 가능 금액을 먼저 대조하세요.',
    action:"openInvestment('research')", actionText:'투자 계산 보기 →', color:'#a78bfa'
   },
   {
    icon:'📚', tag:'이어서 공부하기',
    text:'최근 읽던 교재와 투자 원칙을 확인한 뒤 판단을 이어가세요.',
    action:"openLearning('textbooks')", actionText:'공부 이어보기 →', color:'#fbbf24'
   }
  );

  if(homeTodoCardEl){ homeTodoCardEl.style.display = 'block'; }
  if(homeTodoBadge){
   homeTodoBadge.textContent = `${tasks.length}건 추천`;
   homeTodoBadge.className = 'badge status-ok';
  }
  homeTodoListEl.innerHTML = tasks.map((t, idx) => `
   <div style="background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.06); border-left: 3px solid ${t.color}; padding: 10px 12px; border-radius: 8px; display: flex; justify-content: space-between; align-items: center; gap: 8px;">
    <div style="min-width: 0; flex: 1;">
     <div style="font-size: 0.74rem; font-weight: 700; color: ${t.color}; margin-bottom: 2px;">
      ${t.icon} ${t.tag}
     </div>
     <div style="font-size: 0.88rem; color: #f1f5f9; line-height: 1.4; word-break: keep-all;">
      ${safe(t.text)}
     </div>
    </div>
    <button class="btn-action" style="padding: 4px 8px; font-size: 0.75rem; flex-shrink: 0;" onclick="${t.action}">
     ${t.actionText}
    </button>
   </div>
  `).join('');
 }
 // 일반 안내문은 임시 표시일 뿐이다. 실제 계좌·시장·뉴스 상태가 도착하면
 // 이 카드가 최대 3개의 근거 있는 우선순위로 교체된다.
 renderHomePriorities({newsFeed, failedSources});

 // 2. 홈 - 시장 핵심 3가지 렌더링 (구조화된 1·2·3 카드)
 const homeMarketSummaryEl=document.getElementById("home-market-summary");
 if(homeMarketSummaryEl){
  let rawSummary = briefing?.summary || "";
  let isTemplateSummary = !rawSummary || rawSummary.includes("기존 학습 범위 외") || rawSummary.length < 50;

  if(!isTemplateSummary){
   // 브리핑 원문은 텔레그램 HTML(<b>, <a> 등)을 포함할 수 있다.
   // 이 카드는 텍스트 전용으로 이스케이프해 렌더링하므로, 태그를 먼저
   // 제거해 화면에 <b>·</b>가 그대로 노출되지 않게 한다.
   let cleanSummary = rawSummary
    .replace(/\\n/g,"\n")
    .replace(/<[^>]*>/g, "")
    .replace(/#{1,6}\s|\*\*/g,"")
    .trim();

   let rawLines = cleanSummary.split("\n").map(l => l.trim()).filter(Boolean);

   // 헤더형 브리핑(예: 🌐 1. 오늘 글로벌 시장 핵심, 🎯 2. 내 관심 종목 등) 지원
   const findSectionBody = (headerKeywords, fallback) => {
    let headerIdx = rawLines.findIndex(l => headerKeywords.some(kw => l.includes(kw)));
    if(headerIdx !== -1){
     for(let i = headerIdx + 1; i < rawLines.length; i++){
      let line = rawLines[i];
      if(/^[🌐🎯📊⚠️💡📌]\s*\d+\.|\b\d+\.\s*(오늘|내\s*관심|시장|위험|체크)/.test(line)) break;
      let cleaned = line.replace(/^[•\-\*\s]+/, "").trim();
      if(cleaned.length > 5 && !cleaned.startsWith("기준시각:") && !cleaned.includes("HERMES · 오늘의 시장 해설")){
       return cleaned;
      }
     }
    }
    return fallback;
   };

   // 4줄 해설형(시장 변화:, 오늘 알아둘 점: 등) 검색
   const findBriefingLine = (prefix, fallback) => {
    const line = rawLines.find(item => item.startsWith(prefix));
    return line ? line.slice(prefix.length).trim() : fallback;
   };

   // 유효한 본문 후보 필터링 (제목, 기준시각, 날짜 헤더 제외)
   let validContentLines = rawLines.filter(l => {
    if(l.includes("HERMES · 오늘의 시장 해설")) return false;
    if(l.startsWith("기준시각:") || l.startsWith("📅")) return false;
    if(/^[🌐🎯📊⚠️💡📌]\s*\d+\./.test(l)) return false;
    return l.replace(/^[•\-\*\s]+/, "").trim().length > 5;
   }).map(l => l.replace(/^[•\-\*\s]+/, "").trim());

  // AI 비서 스타일로 한글 친화적 메시지 변환 함수 (하드코딩 템플릿 제거)
   const humanizeBriefingLine = (text) => {
    let clean = String(text || '').replace(/\[원문\]/g, '').replace(/https?:\/\/\S+/g, '').trim();
    clean = clean.replace(/^\[\d{1,2}\/\d{1,2}\s*[\d\:]*\]\s*/, '');
    clean = clean.replace(/-\s*네이버\s*프리미엄콘텐츠.*$/, '');
    clean = clean.replace(/-\s*코인리더스.*$/, '');
    clean = clean.replace(/-\s*주달.*$/, '');
    clean = clean.trim();
    return clean;
   };

   // 1번: 당일 브리핑 요약 또는 첫 번째 팩트 헤드라인
   const firstMarketNews = (news?.market_news && news.market_news[0]) || null;
   let fallbackP1 = findSectionBody(["1. 오늘 글로벌", "글로벌 시장 핵심"], validContentLines[0] || "");
   if(firstMarketNews && firstMarketNews.title){
    const mnTitle = firstMarketNews.title.trim();
    const mnExcerpt = (firstMarketNews.excerpt || "").split(".")[0].trim();
    fallbackP1 = mnExcerpt ? `${mnTitle} — ${mnExcerpt}.` : mnTitle;
   }
   const rawP1 = findBriefingLine("시장 변화:", fallbackP1);
   const p1 = humanizeBriefingLine(rawP1);

   // 2번: 내 관심 종목 직접 영향 헤드라인
   const rawP2 = findBriefingLine("오늘 알아둘 점:",
                 findSectionBody(["2. 내 관심", "관심 종목", "2. 관심 종목"],
                 validContentLines[1] || ""));
   const p2 = humanizeBriefingLine(rawP2);

   // 3번: 특이사항 또는 대응 지침
   const rawP3 = findBriefingLine("특이사항:",
                 findBriefingLine("오늘의 대응:",
                 findSectionBody(["4. 오늘 확인", "위험 관리", "3. 시장 이슈"],
                 validContentLines[2] || "")));
   const p3 = humanizeBriefingLine(rawP3);

   let tickerMatches = [];
   let bracketMatches = ((p1 + " " + p2 + " " + rawSummary).match(/\[([A-Z0-9,\s\-]{2,15})\]/g) || []);
   bracketMatches.forEach(b => {
    let inner = b.replace(/[\[\]]/g, "");
    inner.split(",").forEach(t => {
     let tk = t.trim().toUpperCase();
     if(/^[A-Z]{2,6}(-[A-Z]+)?$/.test(tk) && !["KST", "USD", "AI", "CPI", "ETF"].includes(tk)){
      if(!tickerMatches.includes(tk)) tickerMatches.push(tk);
     }
    });
   });
   if(!tickerMatches.length) tickerMatches = ["SOXL", "NVDA"];

   const tickerPillsHtml = tickerMatches.slice(0, 3).map(tk => `
    <button type="button" style="background: rgba(52,211,153,0.12); color: #34d399; border: 1px solid rgba(52,211,153,0.3); border-radius: 6px; padding: 2px 7px; font-size: 0.76rem; font-weight: 600; cursor: pointer; transition: all 0.15s ease;" onclick="event.stopPropagation(); switchTab('tab-charts'); if(typeof loadStockChartAndStrategy==='function'){loadStockChartAndStrategy('${tk}');} setTimeout(() => { const sb = document.getElementById('strategy-briefing-box') || document.querySelector('.technical-study-card'); if(sb) sb.scrollIntoView({behavior: 'smooth', block: 'center'}); }, 300);">
     📈 ${tk} 차트 & 타점
    </button>
   `).join("");

   const primaryTicker = tickerMatches[0] || 'SOXL';

   // 의미 있는 데이터만 최대 3건 동적 생성
   const summaryItems = [];
   if(p1 && p1.length > 5){
    summaryItems.push({
     num: summaryItems.length + 1,
     title: '시장 변화',
     color: '#38bdf8',
     bgHover: 'rgba(56,189,248,0.06)',
     text: p1,
     action: "switchTab('tab-briefing');",
     actionBtn: '<button type="button" style="background: rgba(56,189,248,0.1); color: #38bdf8; border: 1px solid rgba(56,189,248,0.25); border-radius: 6px; padding: 2px 8px; font-size: 0.76rem; cursor: pointer;" onclick="event.stopPropagation(); switchTab(\'tab-briefing\');">전체 브리핑 보기 →</button>'
    });
   }
   if(p2 && p2.length > 5 && p2 !== p1){
    summaryItems.push({
     num: summaryItems.length + 1,
     title: '오늘 알아둘 점',
     color: '#34d399',
     bgHover: 'rgba(52,211,153,0.06)',
     text: p2,
     action: `switchTab('tab-charts'); if(typeof loadStockChartAndStrategy==='function'){loadStockChartAndStrategy('${primaryTicker}');}`,
     actionBtn: `<div style="display: flex; gap: 6px; align-items: center; flex-wrap: wrap;">${tickerPillsHtml}</div>`
    });
   }
   if(p3 && p3.length > 5 && p3 !== p1 && p3 !== p2){
    summaryItems.push({
     num: summaryItems.length + 1,
     title: '특이사항',
     color: '#fbbf24',
     bgHover: 'rgba(251,191,36,0.06)',
     text: p3,
     action: "openInvestment('charts');",
     actionBtn: '<button type="button" style="background: rgba(251,191,36,0.1); color: #fbbf24; border: 1px solid rgba(251,191,36,0.25); border-radius: 6px; padding: 2px 8px; font-size: 0.76rem; cursor: pointer;" onclick="event.stopPropagation(); openInvestment(\'charts\');">타점 & 리스크 점검 →</button>'
    });
   }

   if(summaryItems.length > 0){
    homeMarketSummaryEl.innerHTML = `
     <div style="display: flex; flex-direction: column; gap: 8px;">
      ${summaryItems.map(item => `
       <div style="display: flex; align-items: flex-start; gap: 10px; background: rgba(255,255,255,0.02); padding: 8px 12px; border-radius: 8px; border-left: 3px solid ${item.color}; cursor: pointer; transition: background 0.15s ease;" onmouseover="this.style.background='${item.bgHover}'" onmouseout="this.style.background='rgba(255,255,255,0.02)'" onclick="${item.action}">
        <span style="background: ${item.color}26; color: ${item.color}; font-weight: 800; font-size: 0.78rem; width: 22px; height: 22px; border-radius: 6px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; margin-top: 1px;">${item.num}</span>
        <div style="flex: 1; min-width: 0;">
         <div style="font-size: 0.9rem; color: #f1f5f9; line-height: 1.45;"><strong style="color: ${item.color};">${item.title}:</strong> ${safe(item.text)}</div>
         <div style="margin-top: 6px; display: flex; gap: 8px; align-items: center;">
          ${item.actionBtn}
         </div>
        </div>
       </div>
      `).join('')}
     </div>
    `;
   }else{
    homeMarketSummaryEl.innerHTML = `
     <div style="padding:9px 11px;border-left:3px solid #34d399;background:rgba(52,211,153,.08);border-radius:8px;color:#e2e8f0;line-height:1.45;">
      <strong>새로운 주요 시장 변화 없음</strong><br>
      <span style="font-size:.84rem;color:#94a3b8;">최근 브리핑 기준 추가 특이사항이 없습니다. 종목별 실시간 타점 및 차트를 확인하세요.</span>
     </div>
    `;
   }
  }else{
   // 근거가 없는 브리핑은 일반론으로 채우지 않는다.
   homeMarketSummaryEl.innerHTML = `
    <div style="padding:9px 11px;border-left:3px solid #94a3b8;background:rgba(148,163,184,.08);border-radius:8px;color:#e2e8f0;line-height:1.45;"><strong>검증된 시장 요약이 아직 없습니다.</strong><br><span style="font-size:.84rem;color:#94a3b8;">추정 해설을 표시하지 않습니다. 종목 카드와 시장 온도의 기준 시각을 확인하세요.</span></div>
   `;
  }
  const isWeekend = isUsMarketWeekend();
  const kstDay = new Date().getDay(); // 0: 일, 1: 월, ..., 6: 토
  // 한국 월요일(1) 오전~낮에는 뉴욕이 일요일 휴장이지만 오늘 밤 개장 예정이므로 안내 보완
  if(isWeekend){
   const extraNote = (kstDay === 1) ? '<br><span style="font-size:.82rem;color:#38bdf8;font-weight:600;">오늘(월) 밤 23:30 미국 정규장이 개장합니다. 낮에는 주말 저장 자료와 일과 퀘스트를 점검하세요.</span>' : '';
   homeMarketSummaryEl.innerHTML=`
    <div style="display:flex;flex-direction:column;gap:6px;">
     <div style="padding:9px 11px;border-left:3px solid #38bdf8;background:rgba(56,189,248,.08);border-radius:8px;color:#e2e8f0;line-height:1.45;">
      <strong>미국 증시 개장 대기</strong><br>
      <span style="font-size:.84rem;color:#94a3b8;">주말 및 휴장 시간대에는 주문 권고를 표시하지 않습니다. 저장된 시장 지표와 오늘 밤 개장 일정을 참고하세요.</span>
      ${extraNote}
     </div>
    </div>`;
  }
  const homeTimeBadge=document.getElementById("home-briefing-time");
  if(homeTimeBadge){
   if(briefing?.created_at){
    const isStale = stale(briefing.created_at, 86400);
    homeTimeBadge.textContent = isStale ? `지연 ${localTime(briefing.created_at)}` : `기준 ${localTime(briefing.created_at)}`;
    homeTimeBadge.className = 'badge ' + (isStale ? 'status-warn' : 'status-ok');
   }else{
    homeTimeBadge.textContent = '자료 없음';
    homeTimeBadge.className = 'badge status-warn';
   }
  }
 }

 // 2-1. 홈 - 오늘의 통합 루틴 배너 렌더링 (운동 루틴 & 단식 연계)
 renderHomeRoutineBanner();

 // 2-2. 홈 - 실전 목표 달성률 & D-Day 위젯 렌더링
 renderHomeGoalWidget();

 // 2-3. 홈 - 오늘 하루 활동 종합 서머리 카드 렌더링
 renderHomeDailySummary();

 // 3. 홈 - 나의 관심 종목 현황 렌더링
 renderHomeWatchlistCards(forceLive);

 // 3-0. 홈 - 무한매수 VR 3종 미니 차트 (xlsx raw data)
 try { renderHomeVrCharts(); } catch (e) {}
 try { renderHomeInvestBrief(); } catch (e) {}

 // 3-1. 홈 - 투자 실행판은 진단만 보여 주고 기존 계산기로 연결한다.
 renderHomeInvestmentAction();

 // 4. 홈 - 최신 주요 뉴스 피드 (포털형 카드 리스트 & 분야 필터 & 검색/북마크 & 추가 로딩)
 window._homeNewsRawArticles = Array.isArray(newsFeed?.items) ? newsFeed.items : [];
 window._homeNewsCurrentSector = 'all';
 window._homeNewsSearchQuery = '';
 window._homeNewsBookmarkOnly = false;
 window._homeNewsCursor = null;
 window._homeNewsLoading = false;

 window.onHomeNewsSearchInput = function(val){
  window._homeNewsSearchQuery = String(val || '').trim().toLowerCase();
  renderHomeNewsList();
 };

 window.toggleHomeNewsBookmarkView = function(btn){
  window._homeNewsBookmarkOnly = !window._homeNewsBookmarkOnly;
  if(btn){
   if(window._homeNewsBookmarkOnly){
    btn.style.background = '#eab308';
    btn.style.color = '#000';
    btn.textContent = '⭐ 보관함 닫기';
   } else {
    btn.style.background = '';
    btn.style.color = '';
    btn.textContent = '⭐ 보관함';
   }
  }
  renderHomeNewsList();
 };

 window.toggleNewsBookmark = function(event, id){
  if(event) event.stopPropagation();
  let bms = [];
  try { bms = JSON.parse(localStorage.getItem('hermes_bookmarked_news') || '[]'); } catch(_) { bms = []; }
  if(!Array.isArray(bms)) bms = [];

  const strId = String(id);
  const idx = bms.indexOf(strId);
  if(idx >= 0){
   bms.splice(idx, 1);
  } else {
   bms.push(strId);
  }
  localStorage.setItem('hermes_bookmarked_news', JSON.stringify(bms));
  renderHomeNewsList();
 };

 window.filterHomeNewsSector = function(sector, btn){
  window._homeNewsCurrentSector = sector;
  const bar = document.getElementById('home-news-sector-bar');
  if(bar){
   bar.querySelectorAll('button').forEach(b => b.classList.remove('active'));
   if(btn) btn.classList.add('active');
  }
  renderHomeNewsList();
 };

 window.loadMoreHomeNews = async function(btn){
  if(window._homeNewsLoading) return;
  window._homeNewsLoading = true;
  const originalText = btn ? btn.textContent : '';
  if(btn) btn.textContent = '불러오는 중...';

  try {
   const sectorParam = window._homeNewsCurrentSector || 'all';
   let url = `/api/news/feed?scope=all&sector=${encodeURIComponent(sectorParam)}&sort=latest`;
   if(window._homeNewsCursor){
    url += `&cursor=${encodeURIComponent(window._homeNewsCursor)}`;
   }
   const res = await fetch(url);
   if(!res.ok) throw new Error('뉴스 조회 실패');
   const data = await res.json();
   const newItems = Array.isArray(data?.items) ? data.items : [];
   window._homeNewsCursor = data?.next_cursor || null;

   if(newItems.length > 0){
    // 기존 목록과 합치되 중복 ID 제거
    const existingIds = new Set((window._homeNewsRawArticles || []).map(a => a.id));
    for(const item of newItems){
     if(!existingIds.has(item.id)){
      window._homeNewsRawArticles.push(item);
      existingIds.add(item.id);
     }
    }
    renderHomeNewsList();
   }
   if(btn){
    if(!window._homeNewsCursor){
     btn.textContent = '오늘의 모든 뉴스를 불러왔습니다';
     btn.disabled = true;
    }else{
     btn.textContent = '뉴스 더 보기 ↓';
    }
   }
  } catch(e) {
   if(btn) btn.textContent = '불러오기 실패 (다시 시도)';
  } finally {
   window._homeNewsLoading = false;
  }
 };

 function renderHomeNewsList(){
  const homeNewsListEl = document.getElementById('home-news-list');
  if(!homeNewsListEl) return;
  const rawArticles = window._homeNewsRawArticles || [];
  if(rawArticles && rawArticles.length > 0){
   const sectorMap = {
    'all': '전체', 'kr': '국내 증시', 'us': '미국 주식',
    'crypto': '코인', 'macro': '거시경제', 'ai': 'AI·반도체'
   };
   let bms = [];
   try { bms = JSON.parse(localStorage.getItem('hermes_bookmarked_news') || '[]'); } catch(_) { bms = []; }
   if(!Array.isArray(bms)) bms = [];

   let filtered = window._homeNewsCurrentSector === 'all'
    ? rawArticles
    : rawArticles.filter(item => item.sector === window._homeNewsCurrentSector || item.sector_label === sectorMap[window._homeNewsCurrentSector]);

   if(window._homeNewsBookmarkOnly){
    filtered = filtered.filter(item => bms.includes(String(item.id)));
   }

   const q = window._homeNewsSearchQuery;
   if(q){
    filtered = filtered.filter(item => {
     const t = (item.title || '') + ' ' + (item.summary || '') + ' ' + (item.excerpt || '') + ' ' + (item.source || '');
     return t.toLowerCase().includes(q);
    });
   }

   const watchList = ['SOXL', 'TQQQ', 'NVDA', 'TSLA', 'AAPL', 'BTC', 'ETH', 'SOL', 'SPY', 'QQQ', 'META', 'MSFT', 'GOOGL', 'AMZN'];
   const collapsed = collapseHomeEvents(filtered, 60);

   const sortedNews = [...collapsed].sort((a, b) => {
    const textA = (a.title + ' ' + (a.summary || a.excerpt || '')).toUpperCase();
    const textB = (b.title + ' ' + (b.summary || b.excerpt || '')).toUpperCase();
    const matchA = watchList.some(w => textA.includes(w));
    const matchB = watchList.some(w => textB.includes(w));
    if(matchA && !matchB) return -1;
    if(!matchA && matchB) return 1;
    const timeA = Date.parse(a.published_at || a.collected_at || 0) || 0;
    const timeB = Date.parse(b.published_at || b.collected_at || 0) || 0;
    return timeB - timeA;
   });

   const isHomeCompact = !window._homeNewsSearchQuery && !window._homeNewsBookmarkOnly && window._homeNewsCurrentSector === 'all';
   const topNews = isHomeCompact ? sortedNews.slice(0, 5) : sortedNews.slice(0, 50);

   if(topNews.length === 0){
    const emptyMsg = window._homeNewsBookmarkOnly
     ? '보관함에 저장된 뉴스가 없습니다. 기사 우측의 ⭐ 아이콘을 눌러 중요한 뉴스를 보관해 보세요.'
     : (q ? `"${safe(q)}" 검색 결과가 없습니다.` : '해당 분야의 최신 주요 뉴스가 없습니다.');
    homeNewsListEl.innerHTML = `<div class="muted" style="padding: 12px 6px;">${emptyMsg}</div>`;
    return;
   }

    homeNewsListEl.innerHTML = topNews.map(item => {
     const combinedText = (item.title + ' ' + (item.summary || item.excerpt || '')).toUpperCase();
     const matchedWatch = watchList.find(w => combinedText.includes(w));
     const watchBadge = matchedWatch ? `<span class="badge" style="background:#1e3a8a; color:#93c5fd; padding:1px 6px; font-size:0.72rem; font-weight:700; margin-right:6px; border:1px solid #3b82f6; border-radius:4px;">${matchedWatch}</span>` : '';
     const sectorTag = item.sector_label ? `<span style="background: rgba(255,255,255,0.06); color: #cbd5e1; padding: 1px 6px; font-size: 0.72rem; border-radius: 4px; margin-right: 6px;">${safe(item.sector_label)}</span>` : '';
     const dupBadge = item.event_duplicate_count > 1 ? `<span style="color: #38bdf8; font-size: 0.72rem; font-weight: 600; margin-left: 6px;">외 ${item.event_duplicate_count - 1}건</span>` : '';

     const isBookmarked = bms.includes(String(item.id));
     const starColor = isBookmarked ? 'var(--cc-amber)' : 'var(--cc-muted)';
     const starTitle = isBookmarked ? '보관 취소' : '뉴스 보관하기';

     const sourceUrl = safeHttpUrl(item.url);

     let rawTitle = item.title || '';
     let displayTitle = (item.summary && item.summary.length > 10 && (rawTitle.includes('\n') || rawTitle.startsWith('2026.') || rawTitle.includes('기업명:')))
      ? item.summary
      : (rawTitle || item.summary || '제목 확인 필요');

     const title = safe(String(displayTitle).replace(/https?:\/\/\S+/g,'').replace(/\s+/g,' ').trim().slice(0, 200));
     // 게시 시각(원문이 올라온 때)과 수집 시각(우리가 받은 때)을 구분해 적는다.
     const publishedRel = item.published_at ? '게시 ' + homeRelTime(item.published_at) : '';
     const collectedRel = item.collected_at ? '수집 ' + homeRelTime(item.collected_at) : '';
     const timeText = [publishedRel, collectedRel].filter(Boolean).join(' · ');
     const timeTitle = [
      item.published_at ? '게시 ' + localTime(item.published_at) : '',
      item.collected_at ? '수집 ' + localTime(item.collected_at) : ''
     ].filter(Boolean).join(' / ');

     return `
      <div style="background: rgba(255,255,255,0.02); border-bottom: 1px solid rgba(255,255,255,0.06); padding: 10px 12px; transition: background 0.15s ease; max-width: 100%; box-sizing: border-box; overflow: hidden; display: flex; align-items: flex-start; justify-content: space-between; gap: 8px;" onmouseover="this.style.background='rgba(255,255,255,0.04)'" onmouseout="this.style.background='rgba(255,255,255,0.02)'">
       <div style="min-width: 0; flex: 1;">
        <div style="font-size: 0.92rem; font-weight: 600; color: var(--cc-ink); line-height: 1.45; word-break: break-word; overflow-wrap: anywhere;">
         ${watchBadge}${sectorTag}
         ${sourceUrl ? `<a href="${safe(sourceUrl)}" target="_blank" rel="noopener noreferrer" style="color: var(--cc-ink); text-decoration: none;">${title}</a>` : title}
         ${dupBadge}
        </div>
        <div style="font-size: 0.76rem; color: var(--cc-muted); display: flex; align-items: center; gap: 8px; margin-top: 5px; flex-wrap: wrap;">
         <span>${safe(item.source || '실시간')}</span>
         ${timeText ? `<span>·</span><span title="${safe(timeTitle)}">${safe(timeText)}</span>` : ''}
        </div>
       </div>
       <button type="button" onclick="toggleNewsBookmark(event, '${item.id}')" title="${starTitle}" style="background: none; border: none; cursor: pointer; font-size: 1.1rem; color: ${starColor}; padding: 0 4px; line-height: 1; flex-shrink: 0;">★</button>
      </div>
     `;
    }).join('');
  }else{
   homeNewsListEl.innerHTML='<div class="muted">현재 중요도 검증을 통과한 뉴스가 없습니다. <a href="javascript:void(0)" onclick="switchTab(\'tab-briefing\')" style="color:#93c5fd;">전체 뉴스 보기 →</a></div>';
  }
 }
 renderHomeNewsList();

 // 6. 홈 - 시스템 상태 요약 한 줄 (친절한 일상어 + 실제 팩트 기반 표시)
 const homeSystemSummaryEl=document.getElementById('home-system-summary');
 if(homeSystemSummaryEl){
  const isHealthy = cp?.status === 'OK';
  
  let statusText = '핵심 서비스와 웹 대시보드가 정상 가동 중입니다.';
  let badgeTone = 'color: #34d399;';
  let badgeLabel = '정상';

  if(!isHealthy){
   if(cp?.status === 'DEGRADED'){
    const staleCount = execution?.stale_running?.length || 0;
    statusText = staleCount > 0 ? `지연된 백그라운드 작업 ${staleCount}건 정리 점검 중입니다.` : '핵심 서비스 정상 동작 중 (백그라운드 점검 완료)';
    badgeTone = 'color: #38bdf8;';
    badgeLabel = '정상 가동';
   }else{
    statusText = '시스템 세부 상태를 점검하고 있습니다.';
    badgeTone = 'color: #94a3b8;';
    badgeLabel = '점검 중';
   }
  }

  const bookTotal = overview?.book?.total;
  const bookText = (bookTotal && bookTotal > 0) ? ` · <span style="color: #38bdf8;">교재 ${bookTotal}권</span>` : '';

  homeSystemSummaryEl.innerHTML = `
   <div class="home-system-summary-row">
    <span style="color: #f1f5f9; font-size: 0.9rem; line-height: 1.5;">${safe(statusText)}</span>
    <span class="home-system-summary-meta">
     상태: <strong style="${badgeTone}">${badgeLabel}</strong>${bookText} · 최근 점검 ${localTime(cp?.evaluated_at || new Date().toISOString())}
    </span>
   </div>
  `;
 }

 if(document.getElementById('home-briefing')){
  document.getElementById('home-briefing').textContent=briefing?.summary?.replace(/\\n/g,'\n').replace(/#{1,6}\s|\*\*/g,'').slice(0,700)||'브리핑을 불러오지 못했습니다. 새로고침으로 다시 확인하세요.';
 }
 if(document.getElementById('youtube-detail')){
  document.getElementById('youtube-detail').innerHTML='<h2>기존 저장 자료 점검</h2>'+(audit?`<p>점검 ${safe(audit.checked)}건 · 지식 연결 존재 ${safe(audit.linked)}건 · 확인 필요 ${safe(audit.review_required)}건</p><p class="muted">점검 시각 ${safe(localTime(audit.observed_at))} · ${safe(audit.basis || "연결 존재가 내용 품질을 보장하지는 않습니다.")}</p>`:'<p>점검 자료 미확인</p>')+`<div class="setting-row"><p>최근 예약 결과: ${safe(job?.last_status==='ok'?'성공 기록':job?.last_status==='error'?'실패 기록':'미확인')}</p><p>최근 실행 ${safe(localTime(job?.last_run_at))}</p><p>다음 예약 기록 ${safe(localTime(job?.next_run_at))}</p></div><p class="muted">예약 작업은 기존 자막의 지식 저장입니다. 교재 생성·전달 완료는 별도 확인이 필요합니다.</p>`;
 }
 const settings=overview?.settings||[];
 if(document.getElementById('settings-detail')){
  document.getElementById('settings-detail').innerHTML=`<p class="muted">자료 생성 ${safe(localTime(overview?.observed_at))}${stale(overview?.observed_at)?' · 최신 설정 확인 필요':''}</p>`+(settings.length?settings.map(s=>`<div class="setting-row"><h2>${s.name==='youtube_auto_processor'?'유튜브 지식 저장':'아침 브리핑'}</h2><p>예약 ${s.enabled?'켜짐':'꺼짐'}</p><p>다음 실행 기록 ${safe(localTime(s.next_run_at))}</p><p>최근 실행 ${safe(localTime(s.last_run_at))} · ${safe(s.last_status==='ok'?'성공 기록':s.last_status==='error'?'실패 기록':'미확인')}</p></div>`).join(''):'<p>설정 자료를 불러오지 못했습니다.</p>');
 }
 const serverTimeEl = document.getElementById('server-time');
 if(serverTimeEl){
  const now = new Date();
  serverTimeEl.textContent = now.toLocaleTimeString('ko-KR', {timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hour12: false});
 }
 if(results.some(result=>result.status==='fulfilled')){
  const displayedAt=!forceLive&&news?.cached_at?news.cached_at:refreshStartedAt;
  setHomeDataBasis(`${forceLive?'오늘 갱신':'저장 자료 표시'} 기준 ${homeSnapshotTime(displayedAt)} · 자료별 기준 시각은 각 카드에 표시`);
  saveHomeSnapshot(refreshStartedAt);
  saveServerHomeSnapshot(latest,news,overview,newsFeed);
  if(!forceLive)scheduleHomeLiveRefresh();
 }
 }catch(error){
  const attentionEl=document.getElementById('attention');
  if(attentionEl){
   attentionEl.style.display='block';
   attentionEl.textContent='화면 렌더링 중 오류가 발생했습니다. 새로고침으로 다시 확인해 주세요.';
  }
 }
 finally{overviewLoading=false;}
}
document.addEventListener('click', event => {
 const button=event.target.closest('[data-reader-path]');
 if(button)openTextbookReader(button.dataset.readerPath,button.dataset.readerTitle);
});
document.addEventListener('click', async event => {
 const chart=event.target.closest('[data-home-ticker]');
 if(chart){
  const ticker=chart.dataset.homeTicker;
  const input=document.getElementById('chart-ticker-input');
  if(input)input.value=ticker;
  switchTab('tab-charts');
  if(typeof loadStockChartAndStrategy==='function')loadStockChartAndStrategy(ticker);
  return;
 }
 const study=event.target.closest('[data-home-study]');
 if(study){
  switchTab('tab-textbooks');
  if(typeof loadTextbooks==='function')await loadTextbooks();
  const input=document.getElementById('textbook-search-input');
  if(input){
   input.value=study.dataset.homeStudy;
   if(typeof applyTextbookFilter==='function')applyTextbookFilter();
  }
 }
});

// 이전에 확인한 화면을 먼저 표시하고, 이어서 오늘 자료로 갱신한다.
restoreHomeSnapshot();
refreshOverview();

// 5. 홈 - 이어서 공부하기 (마지막 읽던 교재 1권 + 최근 생성 교재 1권)
async function renderHomeRecentActions(){
 const continueStudyEl=document.getElementById('home-continue-study');
 if(!continueStudyEl) return;

 try{
  const res=await fetch('/api/textbooks', {signal: AbortSignal.timeout(5000)});
  if(res.ok){
   const data=await res.json();
   const items=data.textbooks || data.items || [];
   if(items.length>0){
    // 최근 생성 교재 1권 (목록 최상단)
    const newestBook = items[0];

    // 마지막으로 읽던 교재 1권 (localStorage 확인, 없으면 2번째 최신 교재)
    let lastReadBook = null;
    let savedLastRead = null;
    try {
     const raw = localStorage.getItem('hermes_last_read_textbook');
     if(raw) savedLastRead = JSON.parse(raw);
    }catch(e){}

    if(savedLastRead && savedLastRead.path){
     lastReadBook = items.find(b => b.md_path === savedLastRead.path) || {
      title: savedLastRead.title || '최근 열람 교재',
      md_path: savedLastRead.path,
      has_pdf: false
     };
    } else if(items.length > 1){
     lastReadBook = items[1];
    }

    const cardsHtml = [];

    // 카드 1: 마지막으로 읽던 교재
    if(lastReadBook){
     cardsHtml.push(`
      <div class="home-study-card" style="background: rgba(255,255,255,0.03); border: 1px solid rgba(59, 130, 246, 0.4); border-left: 3px solid #3b82f6; border-radius: 12px; padding: 12px 14px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;">
       <div>
        <div style="font-size: 0.76rem; color: #93c5fd; font-weight: 700; margin-bottom: 4px;">📖 마지막으로 읽던 교재</div>
        <div class="study-title" style="font-weight: 700; font-size: 0.9rem; color: #fff; line-height: 1.4; word-break: keep-all;">${safe(lastReadBook.title || '최근 열람 교재')}</div>
       </div>
       <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
        ${lastReadBook.md_path ? `<button class="btn-action" style="padding: 6px 12px; font-size: 0.78rem; background: var(--accent); color: #fff; border-color: var(--accent); font-weight: 600;" onclick="openTextbookReader('${safe(lastReadBook.md_path)}', '${safe(lastReadBook.title)}')">읽던 페이지부터 이어보기 →</button>` : ''}
        ${lastReadBook.has_pdf && lastReadBook.pdf_path ? `<a class="btn-action" style="padding: 6px 10px; font-size: 0.78rem; text-decoration: none;" href="/api/media?path=${encodeURIComponent(lastReadBook.pdf_path)}" target="_blank">📄 PDF</a>` : ''}
       </div>
      </div>
     `);
    }

    // 카드 2: 최근 생성된 교재
    if(newestBook && (!lastReadBook || newestBook.md_path !== lastReadBook.md_path)){
     cardsHtml.push(`
      <div class="home-study-card" style="background: rgba(255,255,255,0.03); border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;">
       <div>
        <div style="font-size: 0.76rem; color: #34d399; font-weight: 700; margin-bottom: 4px;">✨ 최근 생성된 교재</div>
        <div class="study-title" style="font-weight: 700; font-size: 0.9rem; color: #fff; line-height: 1.4; word-break: keep-all;">${safe(newestBook.title || '최신 등록 교재')}</div>
       </div>
       <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: center;">
        ${newestBook.md_path ? `<button class="btn-action" style="padding: 6px 12px; font-size: 0.78rem; font-weight: 600;" onclick="openTextbookReader('${safe(newestBook.md_path)}', '${safe(newestBook.title)}')">📖 본문 읽기</button>` : ''}
        ${newestBook.has_pdf && newestBook.pdf_path ? `<a class="btn-action" style="padding: 6px 10px; font-size: 0.78rem; text-decoration: none;" href="/api/media?path=${encodeURIComponent(newestBook.pdf_path)}" target="_blank">📄 PDF 열기</a>` : ''}
       </div>
      </div>
     `);
    }

    continueStudyEl.innerHTML = cardsHtml.join('');
   }else{
    continueStudyEl.innerHTML = '<div class="muted">저장된 교재가 없습니다.</div>';
   }
  }else{
   continueStudyEl.innerHTML = '<div class="muted">교재 목록을 조회할 수 없습니다.</div>';
  }
 }catch(e){
  continueStudyEl.innerHTML = '<div class="muted">교재 조회 지연 · 잠시 후 다시 확인하세요.</div>';
 }
}
let savedBooks=[];
let savedBookStatuses=new Map();
let bookStatusObservedAt=null;
let bookRequest=0;
let bookListRequest=0;
let catalogueSearchRequest=0;
let bookViewInitialized=false;
let selectedBookCandidate=null;
let bookRequestsLoading=false;
let bookRequestsSignature='';
let activeBookId=null;
let restoreBookId=null;
function renderBooks(book,observedAt){
 const host=document.getElementById('tab-books');
 if(bookViewInitialized){if(document.getElementById('tab-books')?.classList.contains('active')&&typeof window.loadBookDataOnce==='function')window.loadBookDataOnce();return;}
 bookViewInitialized=true;
 book=book||{status:'UNKNOWN',total:0,items:[]};
 savedBooks=book.items || [];
 savedBookStatuses=new Map(savedBooks.filter(x=>x.id).map(x=>[x.id,x]));
 bookStatusObservedAt=observedAt;
 host.innerHTML=`<div class="intro"><div><span class="eyebrow">READING LIBRARY</span><h1>독서 기록</h1><p id="book-library-summary">저장된 도서 ${safe(book.total)}권 · 확인 ${safe(localTime(observedAt))}</p></div></div><div class="notice"><p>저장 파일 기준 목록입니다. 집필 진행·품질 검증·실제 전달 완료는 이 목록만으로 판단하지 않습니다.</p></div><section class="card"><h2>새 책 검색</h2><p class="muted">책 제목을 입력하세요. 저자나 출판사를 함께 적으면 판본을 찾기 쉽습니다.</p><form id="book-search-form"><label for="book-catalogue-query" class="muted">찾을 책 제목</label><div class="book-actions"><input id="book-catalogue-query" class="book-query" type="search" minlength="2" maxlength="160" required placeholder="예: 데미안 헤르만 헤세"><button id="book-search-submit" class="btn-action" type="submit">도서 검색</button></div></form><p id="book-search-status" role="status" aria-live="polite"></p><div id="book-search-results"></div><div id="book-selection" hidden></div></section><section class="card"><h2>독서 요청 현황</h2><p id="book-request-status" role="status"></p><div id="book-requests"></div></section><h2>저장된 독서 자료</h2><label for="book-query" class="muted">저장된 책 제목 또는 저자로 찾기</label><input id="book-query" class="book-query" type="search" placeholder="책 검색" oninput="filterBookLibrary(this.value)"><p id="book-load-status" role="status"></p><div id="book-reader" class="card" hidden></div><div id="book-library"></div>`;
 restoreBookUi();
 filterBookLibrary(document.getElementById('book-query').value||'');
 if(document.getElementById('tab-books')?.classList.contains('active')&&typeof window.loadBookDataOnce==='function')window.loadBookDataOnce();
}

async function loadBookLibrary(){
 const request=++bookListRequest;
 try{
  const data=await readData('/api/books');
  if(request!==bookListRequest)return;
  if(data.status!=='OBSERVED'||!Array.isArray(data.items))throw Error('invalid library');
  savedBooks=data.items;
  document.getElementById('book-library-summary').textContent=`저장된 도서 ${data.total}권 · 현재 목록 조회`;
  if(data.observed_at){savedBookStatuses=new Map(data.items.map(x=>[x.id,x]));bookStatusObservedAt=data.observed_at;}
  if(data.ledger_available===false)document.getElementById('book-load-status').textContent='작업 기록 조회 실패 · 저장 파일만 확인했습니다.';
  if(data.ledger_available!==false)document.getElementById('book-load-status').textContent=`현재 저장본 ${data.total}권 · 품질 검증과 전달 완료는 별도 확인`;
  filterBookLibrary(document.getElementById('book-query').value||'');
  if(restoreBookId){const id=restoreBookId;restoreBookId=null;await openBookReader(id);}
 }catch(e){if(request===bookListRequest)document.getElementById('book-load-status').textContent='실시간 도서 조회 실패 · 아래는 이전 저장 목록입니다. 본문 연결은 서버 반영 후 다시 확인해 주세요.';}
}
async function searchBookCatalogue(){
 const term=document.getElementById('book-catalogue-query').value.trim();
 const status=document.getElementById('book-search-status'),results=document.getElementById('book-search-results'),button=document.getElementById('book-search-submit');
 if(term.length<2||term.length>160){status.textContent='책 제목을 2~160자로 입력해 주세요.';return;}
 const request=++catalogueSearchRequest;button.disabled=true;results.innerHTML='';status.textContent='도서 정보를 찾고 있습니다. 검색처 응답에 따라 시간이 걸릴 수 있습니다…';
 try{
  const response=await fetch('/api/books/search?q='+encodeURIComponent(term),{cache:'no-store',signal:AbortSignal.timeout(180000)});
  if(!response.ok)throw Error(response.status===429?'다른 도서 검색이 진행 중입니다. 잠시 후 다시 검색해 주세요.':'도서 검색을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.');
  const data=await response.json();if(request!==catalogueSearchRequest)return;
  if(!Array.isArray(data.items))throw Error('검색 응답을 확인할 수 없습니다.');
  status.textContent=data.items.length?`${data.items.length}개 후보 · 제목과 판본을 확인해 주세요.`:'확인 가능한 도서 후보를 찾지 못했습니다. 제목이나 저자 표기를 바꿔 다시 검색해 주세요.';
  window.bookCatalogueItems=data.items;
  renderBookCandidates(data.items);
 }catch(e){if(request===catalogueSearchRequest)status.textContent=e.name==='TimeoutError'?'검색 응답이 늦어 중단했습니다. 잠시 후 다시 검색해 주세요.':e.message;}
 finally{if(request===catalogueSearchRequest)button.disabled=false;}
}
document.addEventListener('submit',event=>{if(event.target.id==='book-search-form'){event.preventDefault();searchBookCatalogue();}});
function renderBookCandidates(items){
 window.bookCatalogueItems=items;
  document.getElementById('book-search-results').innerHTML=items.map((item,index)=>{
   let link='';try{const url=new URL(item.url);if(['http:','https:'].includes(url.protocol))link=`<a class="btn-action" href="${safe(url.href)}" target="_blank" rel="noopener noreferrer">원문에서 확인</a>`;}catch(e){}
   return `<article class="library-row"><div><h3>${safe(item.title)}</h3><p>${safe(item.author||'저자 미확인')} · ${safe(item.publisher||'출판사 미확인')}</p><p>발행 ${safe(item.year||'미확인')} · ISBN ${safe(item.isbn||'미확인')}</p>${item.provisional?'<p class="muted">설명 기반 후보 · 판본 미확정</p>':''}</div><div class="book-actions">${link}${item.selection&&!item.provisional?`<button class="btn-action" data-book-select="${index}">이 판본 선택</button>`:''}</div></article>`;
  }).join('');
}
function restoreBookUi(){
 try{
  const state=JSON.parse(sessionStorage.getItem('hermes-book-view')||'null');
  if(!state||Date.now()-state.at>86400000)return;
  document.getElementById('book-catalogue-query').value=state.query||'';
  document.getElementById('book-query').value=state.libraryQuery||'';
  if(Array.isArray(state.items)){renderBookCandidates(state.items);document.getElementById('book-search-status').textContent='이전 검색 결과 · 필요하면 다시 검색해 주세요.';}
  if(state.selected){selectedBookCandidate=state.selected;showBookSelection(state.selected);document.getElementById('book-source').value=state.source||'';}
  restoreBookId=state.openId||null;
 }catch(e){}
}
function saveBookUi(){
 if(!bookViewInitialized)return;
 try{sessionStorage.setItem('hermes-book-view',JSON.stringify({at:Date.now(),query:document.getElementById('book-catalogue-query').value,libraryQuery:document.getElementById('book-query').value,items:window.bookCatalogueItems||[],selected:selectedBookCandidate,source:document.getElementById('book-source')?.value||'',openId:activeBookId}));}catch(e){}
}
if(typeof window.addEventListener==='function')window.addEventListener('pagehide',saveBookUi);
function selectBookCandidate(index){
 const item=window.bookCatalogueItems?.[index];if(!item)return;
 selectedBookCandidate=item;
 showBookSelection(item);
}
function showBookSelection(item){
 const host=document.getElementById('book-selection');host.hidden=false;
 host.innerHTML=`<h3>${safe(item.title)}</h3><p>${safe(item.author||'')} · ${safe(item.publisher||'')} · ISBN ${safe(item.isbn||'미확인')}</p><p class="muted">자료 없이 요청하면 판본 정보 기반 입문 가이드를 저장합니다. 본문 발췌나 독서 메모를 더하면 확인된 장만 심층 교재로 만듭니다.</p><label for="book-source">보충 자료 (선택 · 본문 발췌나 독서 메모 200자 이상)</label><textarea id="book-source" class="book-query" maxlength="50000" rows="5"></textarea><button id="book-request-submit" class="btn-action" type="button" onclick="submitBookRequest()">입문 가이드 만들기</button><p id="book-submit-status" role="status"></p>`;
 host.scrollIntoView({behavior:'smooth',block:'nearest'});
}
async function submitBookRequest(){
 if(!selectedBookCandidate)return;
 const button=document.getElementById('book-request-submit'),status=document.getElementById('book-submit-status');
 const source=document.getElementById('book-source').value.trim();
 if(source&&source.length<200){status.textContent='보충 자료는 200자 이상 입력해 주세요.';return;}
 button.disabled=true;status.textContent='저장본과 진행 중인 요청을 확인하고 있습니다…';
 try{
  const response=await fetch('/api/books/request',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({selection:selectedBookCandidate.selection,source,retry_from:selectedBookCandidate.retry_from}),signal:AbortSignal.timeout(20000)});
  const data=await response.json();if(!response.ok)throw Error(data.error||'요청 접수 실패');
  if(data.saved_id){await loadBookLibrary();await openBookReader(data.saved_id);status.textContent='같은 판본의 저장본을 열었습니다. 보충 자료를 입력하면 새 요청을 보낼 수 있습니다.';}
  else{status.textContent=data.reused?'이미 접수된 요청을 표시합니다.':'독서 요청을 접수했습니다. 아래에서 진행 상황을 확인하세요.';await loadBookRequests();}
 }catch(e){status.textContent='접수 확인 실패: '+e.message+' · 요청 현황을 먼저 확인해 주세요.';loadBookRequests();}
 finally{button.disabled=false;}
}
async function loadBookRequests(){
 if(bookRequestsLoading)return;bookRequestsLoading=true;
 try{
  const data=await readData('/api/books/requests');
  if(!Array.isArray(data.items))throw Error('invalid request list');
  window.bookRequestItems=data.items;
  document.getElementById('book-request-status').textContent='최근 요청 '+data.items.length+'건 · 완료 범위와 다음 행동을 확인하세요.';
  document.getElementById('book-requests').innerHTML=data.items.map((item,index)=>`<article class="library-row"><div><h3>${safe(item.title)}</h3>${item.reader_state?`<p><strong>${safe(item.reader_state)}</strong></p>`:''}<p>${safe(item.message)}</p><p class="muted">${safe(localTime(item.updated_at*1000))}</p></div><div class="book-actions">${item.saved_id?`<button class="btn-action" data-book-result="${safe(item.saved_id)}">저장 결과 보기</button>`:''}${['interrupted','web_failed','web_needs_source','web_overview'].includes(item.status)?`<button class="btn-action" data-book-retry="${index}">${item.status==='web_overview'||item.status==='web_needs_source'?'메모 추가':'다시 시도'}</button>`:''}</div></article>`).join('')||'<p class="muted">아직 웹에서 요청한 독서 작업이 없습니다.</p>';
  const signature=JSON.stringify(data.items.map(x=>[x.id,x.status]));
  if(signature!==bookRequestsSignature){bookRequestsSignature=signature;await loadBookLibrary();}
 }catch(e){document.getElementById('book-request-status').textContent='요청 기록 조회 실패 · 재요청 전에 잠시 후 다시 확인해 주세요.';}
 finally{bookRequestsLoading=false;}
}
document.addEventListener('click',async event=>{
 const select=event.target.closest('[data-book-select]');if(select)selectBookCandidate(Number(select.dataset.bookSelect));
 const retry=event.target.closest('[data-book-retry]');if(retry){const item=window.bookRequestItems?.[Number(retry.dataset.bookRetry)];if(item){selectedBookCandidate={title:item.title,selection:item.selection,retry_from:item.id};showBookSelection(selectedBookCandidate);}}
 const result=event.target.closest('[data-book-result]');if(result){await loadBookLibrary();await openBookReader(result.dataset.bookResult);}
});
if(typeof setInterval==='function')setInterval(()=>{if(bookViewInitialized&&!document.hidden&&document.getElementById('tab-books')?.classList.contains('active'))loadBookRequests();},8000);
function filterBookLibrary(query){
 const items=savedBooks.filter(x=>(x.title+' '+(x.author||'')).toLowerCase().includes(query.toLowerCase()));
 document.getElementById('book-library').innerHTML=items.length?items.map(x=>`<article class="library-row"><div><h2>${safe(x.title)}</h2><p>${safe(x.author || '저자 미기재')} · 저장 ${safe(localTime(x.saved_at))}</p><p>${x.has_pdf?'PDF 파일 있음':'PDF 파일 없음'}</p>${bookStatusMarkup(x)}</div><div class="book-actions">${x.id&&x.has_content?`<button class="btn-action" data-book-id="${safe(x.id)}">본문 읽기</button>`:'<span class="muted">본문 연결 미확인</span>'}${x.id&&x.has_pdf?`<a class="btn-action" href="/api/book/pdf?id=${encodeURIComponent(x.id)}" download>PDF 다운로드</a>`:''}</div></article>`).join(''):'<p class="muted">검색 결과가 없습니다.</p>';
}
function bookStatusMarkup(book){
 const record=savedBookStatuses.get(book.id);
 if(!record)return '<p class="muted">집필·검증·전달 기록 미확인</p>';
 const writing={FULL:'전체 교재 저장',PARTIAL:'부분 교재 · 전체 미완료',OVERVIEW:'개요 저장',UNKNOWN:'미확인'};
 const verdict={PASS:'통과 기록',FAIL:'실패 기록',UNKNOWN:'미확인'};
 const jobs={queued:'대기 기록',running:'진행 중 기록',completed:'완료 기록',failed:'실패 기록',cancelled:'취소 기록',awaiting_material:'자료 대기 기록',UNKNOWN:'연결 기록 없음',web_queued:'접수 기록',web_running:'처리 중 기록',web_saved:'웹 저장 완료',web_overview:'입문 가이드 저장',web_failed:'처리 확인 필요',web_needs_source:'자료 보충 필요'};
 return `<div class="book-status"><p>집필: ${safe(writing[record.writing_status]||'미확인')}</p><p>저장 시 검증: 장 구성 ${safe(verdict[record.chapter_status]||'미확인')} · 주장 근거 ${safe(verdict[record.evidence_status]||'미확인')}</p><p>전달: ${record.delivery_status==='WEB_ONLY'?'웹 열람용 · Telegram 전송 미요청':record.delivery_status==='VERIFIED_RECORD'?'해당 저장본의 첨부 전달 확인 기록 있음':'미확인 · 해당 저장본의 확인 기록 없음'}</p><p class="muted">작업: ${safe(jobs[record.job_status]||'미확인')} · 자료 조회 ${safe(localTime(bookStatusObservedAt))}${stale(bookStatusObservedAt)?' · 오래된 자료':''}</p></div>`;
}
function closeBookReader(){activeBookId=null;restoreBookId=null;++bookRequest;document.getElementById('book-reader').hidden=true;}
function compactWatchlistLabel(label){
 const text=String(label||'관측 중').trim();
 return text.split(/[（(·]/)[0].trim().slice(0,8)||'관측 중';
}
async function openBookReader(id){
 const book=savedBooks.find(x=>x.id===id);if(!book){const host=document.getElementById('book-reader');host.hidden=false;host.textContent='저장 결과가 현재 목록에서 확인되지 않습니다. 새로고침 후 다시 확인해 주세요.';return;}
 activeBookId=id;
 const request=++bookRequest,host=document.getElementById('book-reader');
 host.hidden=false;host.textContent='본문을 불러오는 중…';host.scrollIntoView({behavior:'smooth',block:'start'});
 try{
  const data=await readData('/api/book/content?id='+encodeURIComponent(id));
  if(request!==bookRequest)return;
  let index=0;const toc=[];
  const body=String(data.content||'').split(/\r?\n/).map(line=>{
   const match=line.match(/^(#{1,6})\s+(.+)$/);
   if(match){const anchor='book-section-'+index++;toc.push(`<a href="#${anchor}">${safe(match[2])}</a>`);return `<h3 id="${anchor}">${safe(match[2])}</h3>`;}
   return `<div class="book-line">${safe(line)||'&nbsp;'}</div>`;
  }).join('');
  host.innerHTML=`<div class="book-actions"><h2>${safe(book.title)}</h2><button class="btn-action" data-book-close>닫기</button></div><nav class="book-toc" aria-label="독서 목차">${toc.join('')}</nav><div class="book-body">${body||'저장된 본문이 비어 있습니다.'}</div>`;
 }catch(e){if(request===bookRequest)host.innerHTML='<p role="alert">본문을 불러오지 못했습니다. 파일 상태를 확인하거나 본문 읽기를 다시 눌러 주세요.</p><button class="btn-action" data-book-close>닫기</button>';}
}
document.addEventListener('click',event=>{
 const open=event.target.closest('[data-book-id]');if(open)openBookReader(open.dataset.bookId);
 if(event.target.closest('[data-book-close]'))closeBookReader();
});

async function renderHomeRoutineBanner(){
 const banner = document.getElementById('home-routine-banner');
 if(!banner) return;
 try {
  const data = await readData('/api/fitness/dashboard');
  if(!data) {
   banner.style.display = 'none';
   return;
  }
  const active = data.active_session;
  const upcoming = data.upcoming;
  const fasting = data.fasting;

  let fitnessHtml = '';
  if(active){
   const sets = Array.isArray(active.sets) ? active.sets : [];
   const completedSets = sets.filter(s => s.completed || s.outcome === 'completed').length;
   const totalSets = sets.length;
   const routineName = safe(active.routine_name || '운동');
   fitnessHtml = `
    <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
     <div style="display: flex; align-items: center; gap: 8px;">
      <span style="font-size: 1.15rem;">🏃</span>
      <div>
       <span style="font-weight: 700; color: #f8fafc; font-size: 0.95rem;">${routineName} 진행 중</span>
       <span style="color: #38bdf8; font-size: 0.85rem; margin-left: 6px; font-weight: 600;">(${completedSets}/${totalSets} 세트 완료)</span>
      </div>
     </div>
     <button class="btn-action" style="padding: 4px 12px; font-size: 0.82rem; font-weight: 600;" onclick="switchTab('tab-fitness')">기록 이어하기 →</button>
    </div>
   `;
  } else if(upcoming){
   const nextRoutine = safe(upcoming.routine_name || '오늘의 추천 운동');
   const exList = (upcoming.exercises || []).map(e => safe(e.exercise_name || e.name || '')).filter(Boolean).slice(0, 3).join(', ');
   fitnessHtml = `
    <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
     <div style="display: flex; align-items: center; gap: 8px;">
      <span style="font-size: 1.15rem;">💪</span>
      <div>
       <span style="font-weight: 700; color: #f8fafc; font-size: 0.95rem;">오늘의 추천 루틴: ${nextRoutine}</span>
       ${exList ? `<span style="color: #94a3b8; font-size: 0.82rem; margin-left: 6px;">(${exList})</span>` : ''}
      </div>
     </div>
     <button class="btn-action" style="padding: 4px 12px; font-size: 0.82rem; font-weight: 600;" onclick="switchTab('tab-fitness')">운동 시작 →</button>
    </div>
   `;
  }

  let fastingHtml = '';
  const planHours = (fasting && fasting.plan_hours) || 14;
  if(fasting && fasting.active){
   const startMs = Date.parse(fasting.active.fasting_start_at || fasting.active.started_at || 0);
   const elapsedMinutes = startMs > 0 ? Math.max(0, Math.floor((Date.now() - startMs) / 60000)) : 0;
   const hours = Math.floor(elapsedMinutes / 60);
   const mins = elapsedMinutes % 60;
   const progressPct = Math.min(100, Math.max(0, (elapsedMinutes / (planHours * 60)) * 100));
   fastingHtml = `
    <div style="margin-top: ${fitnessHtml ? '8px' : '0'}; padding-top: ${fitnessHtml ? '8px' : '0'}; border-top: ${fitnessHtml ? '1px solid rgba(255,255,255,0.06)' : 'none'};">
     <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
      <div style="display: flex; align-items: center; gap: 8px;">
       <span style="font-size: 1.1rem;">⏳</span>
       <span style="color: #cbd5e1; font-size: 0.88rem;">${planHours}시간 단식 중: <strong style="color: #34d399;">${hours}시간 ${mins}분 경과</strong> (${progressPct.toFixed(0)}%)</span>
      </div>
      <div style="display: flex; align-items: center; gap: 6px;">
       <button class="btn-action" style="padding: 3px 8px; font-size: 0.74rem; background: rgba(239,68,68,0.15); border-color: rgba(239,68,68,0.3); color: #f87171;" onclick="toggleHomeFasting(false)">단식 종료</button>
       <a href="javascript:void(0)" onclick="switchTab('tab-fitness')" style="color: #93c5fd; font-size: 0.78rem; text-decoration: none;">상세 →</a>
      </div>
     </div>
     <div style="width: 100%; height: 5px; background: rgba(0,0,0,0.3); border-radius: 3px; overflow: hidden; margin-top: 6px;">
      <div style="width: ${progressPct}%; height: 100%; background: linear-gradient(90deg, #10b981, #34d399); border-radius: 3px;"></div>
     </div>
    </div>
   `;
  } else {
   fastingHtml = `
    <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-top: ${fitnessHtml ? '8px' : '0'}; padding-top: ${fitnessHtml ? '8px' : '0'}; border-top: ${fitnessHtml ? '1px solid rgba(255,255,255,0.06)' : 'none'};">
     <div style="display: flex; align-items: center; gap: 8px;">
      <span style="font-size: 1.1rem;">⏳</span>
      <span style="color: #94a3b8; font-size: 0.85rem;">현재 단식 상태가 아닙니다 (${planHours}시간 목표).</span>
     </div>
     <div style="display: flex; align-items: center; gap: 6px;">
      <button class="btn-action" style="padding: 3px 10px; font-size: 0.74rem; background: rgba(16,185,129,0.15); border-color: rgba(16,185,129,0.3); color: #34d399;" onclick="toggleHomeFasting(true, ${planHours})">단식 시작</button>
      <a href="javascript:void(0)" onclick="switchTab('tab-fitness')" style="color: #93c5fd; font-size: 0.78rem; text-decoration: none;">상세 →</a>
     </div>
    </div>
   `;
  }

  // 주간 건강 복리 점수 및 당일 단백질/러닝 미니 지표 결합
  const compound = data.weekly_compound || {};
  const score = compound.compound_score ?? 0;
  const grade = compound.compound_grade ?? 'C';
  const gradeColor = grade === 'S' ? '#eab308' : (grade === 'A' ? '#10b981' : (grade === 'B' ? '#38bdf8' : '#94a3b8'));
  const diet = data.diet || {};
  const proteinCurrent = diet.total_protein_g ?? 0;
  const proteinTarget = diet.target_protein_g ?? 140;
  const cardio = data.cardio || {};
  const cardioKm = cardio.total_distance_km ?? 0;

  const healthWidgetHtml = `
   <div style="margin-top: 8px; padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.06); display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px; font-size: 0.78rem;">
    <div style="display: flex; align-items: center; gap: 6px;">
     <span style="background: ${gradeColor}22; border: 1px solid ${gradeColor}55; color: ${gradeColor}; font-weight: 800; font-size: 0.7rem; padding: 1px 6px; border-radius: 4px;">복리 ${score}점 (${grade})</span>
     <span style="color: #94a3b8;">단백질 <strong style="color: #34d399;">${proteinCurrent}g</strong>/${proteinTarget}g · 러닝 <strong style="color: #fbbf24;">${cardioKm}km</strong></span>
    </div>
    <a href="javascript:void(0)" onclick="switchTab('tab-fitness')" style="color: #38bdf8; text-decoration: none; font-size: 0.75rem;">건강 탭 보기 →</a>
   </div>
  `;

  // 퀵 런처 '나의 성장' 아이콘 알림 닷 업데이트 (진행 중인 운동/단식 또는 미달성 시 켜짐)
  const badgeDot = document.getElementById('home-growth-badge-dot');
  if (badgeDot) {
   const hasActiveOrPending = Boolean(active || (fasting && fasting.active));
   badgeDot.style.display = hasActiveOrPending ? 'block' : 'none';
  }

  if(!fitnessHtml && !fastingHtml){
   banner.style.display = 'none';
   return;
  }

  banner.style.display = 'block';
  banner.innerHTML = `
   <div style="background: rgba(30, 41, 59, 0.7); border: 1px solid rgba(56, 189, 248, 0.25); border-radius: 8px; padding: 12px 14px; box-shadow: 0 4px 12px rgba(0,0,0,0.15);">
    ${fitnessHtml}
    ${fastingHtml}
    ${healthWidgetHtml}
   </div>
  `;
 } catch(e){
  banner.style.display = 'none';
 }
}

const HOME_WATCHLIST_VIEW_KEY='hermes_home_watchlist_view_v1';

function homeWatchlistView(){
 try{return localStorage.getItem(HOME_WATCHLIST_VIEW_KEY)==='charts'?'charts':'cards';}catch(_){return 'cards';}
}

function setHomeWatchlistView(view){
 const selected=view==='charts'?'charts':'cards';
 try{localStorage.setItem(HOME_WATCHLIST_VIEW_KEY,selected);}catch(_){}
 const cards=document.getElementById('home-watchlist-cards');
 const charts=document.getElementById('home-watchlist-charts');
 const cardsTab=document.getElementById('home-watchlist-tab-cards');
 const chartsTab=document.getElementById('home-watchlist-tab-charts');
 if(cards)cards.hidden=selected!=='cards';
 if(charts)charts.hidden=selected!=='charts';
 if(cardsTab){cardsTab.classList.toggle('active',selected==='cards');cardsTab.setAttribute('aria-selected',String(selected==='cards'));}
 if(chartsTab){chartsTab.classList.toggle('active',selected==='charts');chartsTab.setAttribute('aria-selected',String(selected==='charts'));}
}

function homeWatchlistSparkline(bars, color){
 const closes=(Array.isArray(bars)?bars:[]).slice(-32).map(bar=>Number(bar?.close)).filter(Number.isFinite);
 if(closes.length<2)return '<div class="home-watchlist-chart-empty">차트 자료를 불러오지 못했습니다.</div>';
 const min=Math.min(...closes), max=Math.max(...closes), range=max-min||1;
 const points=closes.map((value,index)=>`${(index/(closes.length-1)*220).toFixed(1)},${(58-((value-min)/range*50)).toFixed(1)}`).join(' ');
 return `<svg class="home-watchlist-sparkline" viewBox="0 0 220 64" role="img" aria-label="최근 ${closes.length}개 종가 추이"><polyline points="${points}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

async function renderHomeWatchlistCards(forceLive=false){
 const container=document.getElementById('home-watchlist-cards');
 const timeBadge=document.getElementById('home-watchlist-time-badge');
 if(!container)return;
 const chartContainer=document.getElementById('home-watchlist-charts');

 const setBadge=(text,isLive)=>{
  if(!timeBadge)return;
  timeBadge.textContent=text;
  timeBadge.style.background=isLive?'rgba(56,189,248,0.15)':'rgba(255,255,255,0.08)';
  timeBadge.style.color=isLive?'#38bdf8':'#94a3b8';
 };

 const renderSnapshot=(snap,isFromCache=false)=>{
  const items=Array.isArray(snap?.symbols)?snap.symbols:[];
  if(!items.length)return false;
  const asOfs=items.map(s=>s.data_as_of).filter(Boolean).sort();
  const asOf=asOfs.length?asOfs[asOfs.length-1]:'';
  if(!isFromCache) updateHomePriceStaleBanner(items,'watchlist');
  const prefix=isFromCache?'저장값 ':'';
  const staleCount=items.filter(s=>{const d=homeAgeDays(s.data_as_of);return d!==null&&d>HOME_PRICE_STALE_DAYS;}).length;
  setBadge((asOf?prefix+'기준 '+asOf:prefix+'기준일 확인')+(snap?.cached?' · 캐시':'')+(snap?.stale?' · 갱신 지연':'')+(staleCount?(' · 오래된 가격 '+staleCount+'종목'):''),false);
  const cards=items.map(s=>{
   const clean=String(s.symbol||'').trim().toUpperCase();
   const priceStr=Number.isFinite(Number(s.price))?`$${Number(s.price).toFixed(2)}`:'';
   const pct=Number(s.change_pct);
   const changeStr=Number.isFinite(pct)?`${pct>0?'+':''}${pct.toFixed(2)}%`:'';
   const changeColor=Number.isFinite(pct)?(pct>0?'#f87171':(pct<0?'#60a5fa':'#94a3b8')):'#94a3b8';
   const supportStr=Array.isArray(s.support)&&s.support.length?`1차 지지 $${Number(s.support[0]).toFixed(2)}`:'';
   const resistStr=Array.isArray(s.resistance)&&s.resistance.length?`저항 $${Number(s.resistance[0]).toFixed(2)}`:'';
   const rsiStr=Number.isFinite(Number(s.rsi14))?`RSI ${Number(s.rsi14).toFixed(1)}`:'';
   const gapStr=Number.isFinite(Number(s.gap20_pct))?`20일선 ${Number(s.gap20_pct)>0?'+':''}${Number(s.gap20_pct).toFixed(1)}%`:'';
   const rsiNum=Number(s.rsi14);
   let labelStr='관측 중';
   if(Number.isFinite(rsiNum)){ if(rsiNum>=70)labelStr='과열'; else if(rsiNum<=30)labelStr='침체'; }
   const asOfStr=s.data_as_of?String(s.data_as_of).slice(5):'';
   const priceNum=Number(s.price);
   const nearOf=(v,label)=>{const n=Number(v);if(!Number.isFinite(priceNum)||priceNum<=0||!Number.isFinite(n))return '';const gap=Math.abs(priceNum-n)/priceNum*100;return gap<=1?label+' 근접 '+gap.toFixed(2)+'%':'';};
   const nearStr=nearOf(Array.isArray(s.support)?s.support[0]:null,'지지')||nearOf(Array.isArray(s.resistance)?s.resistance[0]:null,'저항');
   return {clean, priceStr, changeStr, changeColor, supportStr, resistStr, rsiStr, gapStr, labelStr, asOfStr, nearStr, bars:s.bars||[]};
  });
  container.innerHTML=cards.map(c=>`
    <div class="watchlist-card" onclick="switchTab('tab-charts'); if(typeof loadStockChartAndStrategy==='function'){loadStockChartAndStrategy('${c.clean}');}else if(typeof loadTechnicalData==='function'){loadTechnicalData('${c.clean}');}">
     <div class="watchlist-card-head">
      <div class="watchlist-card-quote">
       <span class="watchlist-card-symbol">${safe(c.clean)}</span>
       ${c.priceStr?`<span class="watchlist-card-price">${c.priceStr}</span>`:""}
       ${c.changeStr?`<span class="watchlist-card-change" style="color:${c.changeColor};">${c.changeStr}</span>`:""}
       ${c.nearStr?`<span class="watchlist-near-badge" title="매수·매도 타점 1% 이내 근접" style="background:#b45309;color:#fff;font-size:0.72rem;font-weight:800;padding:2px 7px;border-radius:9999px;white-space:nowrap;">${c.nearStr}</span>`:""}
      </div>
      <div class="watchlist-card-actions">
       <button type="button" class="btn-action" onclick="event.stopPropagation(); openQuickStrategyModal('${c.clean}')" title="원클릭 실전 매매 타점 계산기">타점 🧮</button>
       <span class="pill neutral" title="${safe(c.labelStr)}" aria-label="현재 판단: ${safe(c.labelStr)}">${safe(compactWatchlistLabel(c.labelStr))}</span>
      </div>
     </div>
     <div class="watchlist-card-levels">
      ${c.supportStr?`<span class="watchlist-level support">${c.supportStr}</span>`:'<span class="watchlist-level">지지선 확인 중</span>'}
      ${c.resistStr?`<span class="watchlist-level target">${c.resistStr}</span>`:''}
      ${c.rsiStr?`<span class="watchlist-level">${c.rsiStr}</span>`:''}
      ${c.gapStr?`<span class="watchlist-level">${c.gapStr}</span>`:''}
      ${c.asOfStr?`<span class="watchlist-asof">기준 ${c.asOfStr}</span>`:''}
     </div>
    </div>`).join('');
  if(chartContainer){
   chartContainer.innerHTML=cards.map(c=>`
    <button type="button" class="home-watchlist-chart-card" onclick="switchTab('tab-charts'); if(typeof loadStockChartAndStrategy==='function')loadStockChartAndStrategy('${c.clean}');">
     <span class="home-watchlist-chart-head"><strong>${safe(c.clean)}</strong><span>${c.priceStr||'가격 확인 중'}</span></span>
     ${homeWatchlistSparkline(c.bars,c.changeColor)}
     <span class="home-watchlist-chart-foot"><span style="color:${c.changeColor};">${c.changeStr||'변동 확인 중'}</span><span>${c.asOfStr?`기준 ${c.asOfStr}`:''}</span></span>
    </button>`).join('');
  }
  setHomeWatchlistView(homeWatchlistView());
  return true;
 };

 const cached=getCachedHomeData();
 if(cached?.watchlist_snapshot) renderSnapshot(cached.watchlist_snapshot, true);

 const url='/data/watchlist_snapshot.json'+(forceLive?('?v='+Date.now()):'');
 for(let attempt=0;attempt<2;attempt++){
  try{
   const snap=await readData(url, 8000);
   if(snap && snap.ok && renderSnapshot(snap, false)){
    const cur=getCachedHomeData()||{};
    setCachedHomeData({...cur, watchlist_snapshot:snap});
    return;
   }
  }catch(e){}
  if(attempt===0) await new Promise(r=>setTimeout(r,2500));
 }

 if(!cached?.watchlist_snapshot){
  setBadge('자료 준비 중', false);
  container.innerHTML='<div class="muted">관심 종목 자료를 준비하고 있습니다. 잠시 뒤 새로고침해 주세요.</div>';
 }
}

const HOME_JUDGMENT_REVIEW_KEY='hermes_home_judgment_review_v1';
const HOME_JUDGMENT_REVIEW_TTL=10*60*1000;
function cleanHomeTicker(value){
 const ticker=String(value||'').trim().toUpperCase();
 return /^[A-Z][A-Z0-9.\-]{0,11}$/.test(ticker)?ticker:'';
}
function homeJudgmentHorizon(label, direction, horizon){
 if(horizon?.status==='evaluated'){
  const change=Number(horizon.return_pct);
  const suffix=Number.isFinite(change)?` (${change>0?'+':''}${change.toFixed(2)}%)`:'';
  if(direction==='HOLD'){
   if(horizon.correct)return `${label} 관망 유지가 맞음${suffix}`;
   const movement=change>2?'상승':'하락';
   const reason=Array.isArray(horizon.failure_reasons)&&horizon.failure_reasons.length?` · 원인 단서: ${horizon.failure_reasons.join(', ')}`:'';
   return `${label} 관망 뒤 ${movement} 놓침${suffix}${reason}`;
  }
  if(direction==='BUY')return `${label} ${horizon.correct?'상승 판단 적중':'상승 판단 빗나감'}${suffix}`;
  if(direction==='SELL')return `${label} ${horizon.correct?'하락 경고 적중':'하락 경고 빗나감'}${suffix}`;
  return `${label} ${horizon.correct?'적중':'빗나감'}${suffix}`;
 }
 return `${label} 대기`;
}
function showHomeJudgmentReview(payload){
 const box=document.getElementById('home-judgment-review');
 const badge=document.getElementById('home-judgment-review-badge');
 if(!box||!badge)return;
 if(!payload?.ticker||!payload?.label){
  badge.textContent='저장 기록 없음';
  badge.className='badge status-warn';
  box.textContent='현재 관심 종목의 평가 가능한 저장 판단이 없습니다.';
  return;
 }
 const details=Array.isArray(payload.details)&&payload.details.length?payload.details.join(' · '):'평가 시점 대기';
 badge.textContent=payload.evaluated?'복기 확인':'평가 대기';
 badge.className='badge '+(payload.evaluated?'status-ok':'status-warn');
 box.innerHTML=`<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;"><div style="min-width:0;flex:1;"><strong style="color:#e2e8f0;">${safe(payload.ticker)} · ${safe(payload.label)}</strong><div style="font-size:0.82rem;color:var(--text-sub);margin-top:4px;line-height:1.45;">${safe(details)}</div><div style="font-size:0.74rem;color:var(--text-muted);margin-top:4px;">판단 기준 ${safe(payload.dataAsOf||'미확인')}</div></div><button class="btn-action" style="padding:5px 9px;font-size:0.76rem;white-space:nowrap;" type="button" onclick="openHomeJudgmentReview('${safe(payload.ticker)}')">상세 복기 →</button></div>`;
}
function openHomeJudgmentReview(value){
 const ticker=cleanHomeTicker(value);
 if(!ticker)return;
 openInvestment('charts');
 setTimeout(()=>{
  if(typeof loadStockChartAndStrategy==='function')loadStockChartAndStrategy(ticker);
  document.getElementById('judgment-history-card')?.scrollIntoView({behavior:'smooth',block:'start'});
 },250);
}
async function renderHomeJudgmentReview(){
 const box=document.getElementById('home-judgment-review');
 if(!box)return;
 try{
  const cached=JSON.parse(sessionStorage.getItem(HOME_JUDGMENT_REVIEW_KEY)||'null');
  if(cached?.savedAt&&Date.now()-cached.savedAt<HOME_JUDGMENT_REVIEW_TTL&&cached.payload){
   showHomeJudgmentReview(cached.payload);
   return;
  }
 }catch(_){}
 try{
  const settings=await readData('/api/settings',3500);
  const watchlist=Array.isArray(settings?.settings?.watchlist)?settings.settings.watchlist:[];
  const ticker=watchlist.map(cleanHomeTicker).find(Boolean)||'NVDA';
  const data=await readData(`/api/technical/judgments?ticker=${encodeURIComponent(ticker)}&timeframe=1d&limit=10`,9000);
  const current=data?.current;
  if(!current)throw Error('judgment unavailable');
  // 오늘 판단이 아직 평가 전이면, 가장 최근에 실제 결과가 나온 저장 판단을 우선 보여 준다.
  const records=[current,...(Array.isArray(data?.history)?data.history:[])];
  const record=records.find(item=>Object.values(item?.horizons||{}).some(horizon=>horizon?.status==='evaluated'))||current;
  const horizons=record.horizons||{};
  const details=[
   homeJudgmentHorizon('1일',record.direction,horizons['1d']),
   homeJudgmentHorizon('7일',record.direction,horizons['7d']),
   homeJudgmentHorizon('30일',record.direction,horizons['30d'])
  ];
  const payload={
   ticker:cleanHomeTicker(record.ticker||record.symbol)||ticker,
   label:String(record.label||'판단 미확인'),
   details,
   dataAsOf:record.data_as_of?String(record.data_as_of).slice(0,10):'',
   evaluated:Object.values(horizons).some(item=>item?.status==='evaluated')
  };
  try{sessionStorage.setItem(HOME_JUDGMENT_REVIEW_KEY,JSON.stringify({savedAt:Date.now(),payload}));}catch(_){}
  showHomeJudgmentReview(payload);
 }catch(_){
  const badge=document.getElementById('home-judgment-review-badge');
  if(badge){badge.textContent='조회 미확인';badge.className='badge status-warn';}
  box.textContent='저장된 판단 결과를 지금 확인하지 못했습니다. 잠시 후 다시 확인해 주세요.';
 }
}

const originalSwitchTab=switchTab;
function updateBackButton(tabId){
 const btn=document.getElementById('app-btn-back');
 if(!btn)return;
 const isSubPage = Boolean(tabId && tabId !== 'tab-home');
 btn.style.display = isSubPage ? 'flex' : 'none';
}
function navigateBack(){
 if(window.history.length > 1){
  window.history.back();
 }else{
  switchTab('tab-home');
 }
}
switchTab=function(tabId,button,skipHistory=false){
 if(!document.getElementById(tabId))return;
 originalSwitchTab(tabId,button);
 if(!skipHistory){
  if(location.hash !== '#'+tabId){
   history.pushState({tabId}, '', '#'+tabId);
  }
 }
 updateBackButton(tabId);
 const active=document.querySelector('.nav-item.active');
 active?.scrollIntoView({block:'nearest',inline:'nearest'});
};
window.addEventListener('popstate', (e)=>{
 const state = e.state || {};
 const targetTab = state.tabId || location.hash.slice(1) || 'tab-home';
 if(document.getElementById(targetTab)){
  switchTab(targetTab, null, true);
  if(targetTab === 'tab-nas' && typeof loadNasDir === 'function'){
   loadNasDir(state.nasPath || '', true);
  }
 }
});
const previousLoadOps=loadOps;
loadOps=async function(){await previousLoadOps();const badge=document.getElementById('ops-health-badge');try{const data=await readData('/data/latest.json');const cp=data.control_plane;badge.textContent=!cp||stale(cp.evaluated_at)?'최신 상태 미확인':cp.status==='OK'?'관측 범위 정상':'확인 필요';badge.className='badge '+(cp?.status==='OK'&&!stale(cp.evaluated_at)?'status-ok':'status-warn');}catch(e){badge.textContent='조회 실패 · 미확인';badge.className='badge status-warn';}};
refreshOverview().then(()=>{
 const rawHash=location.hash.slice(1) || 'tab-home';
 const tab=(rawHash==='news-feed') ? 'tab-briefing' : rawHash;
 if(tab && document.getElementById(tab)) switchTab(tab, null, true);
 if(rawHash==='news-feed'){
  const nf=document.getElementById('news-feed');
  if(nf) setTimeout(()=>nf.scrollIntoView({behavior:'smooth'}), 150);
 }
 updateBackButton(tab);
});

/* 261213-150 (keyring_2): 오늘 투자 브리프 — 아침(08:30)·장전(22:30) 6종목 1분 브리프.
   정보만 보여 주고 사라·팔라 같은 매매 판단은 넣지 않는다. */
function homeBriefEsc(v){
 return String(v==null?'':v).replace(/[&<>"']/g, function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
 });
}
function homeBriefSectionHtml(b, fallbackNote){
 if(!b){
  return '<div style="padding:6px 0; color:var(--text-muted);">'+homeBriefEsc(fallbackNote)+'</div>';
 }
 var out='';
 var ageNote = b.is_today ? ' · 오늘' : ' · 오늘 것 아님';
 out += '<div style="display:flex;align-items:center;gap:6px;margin:10px 0 4px;">'
   + '<strong style="font-size:0.82rem;color:'+(b.is_today?'#38bdf8':'#fbbf24')+';">'+homeBriefEsc(b.slot)+' 브리프</strong>'
   + '<span style="font-size:0.72rem;color:var(--text-muted);">'+homeBriefEsc(b.date)+ageNote+'</span></div>';
 if(Array.isArray(b.summary) && b.summary.length){
  out += '<ul style="margin:0 0 6px;padding-left:16px;font-size:0.8rem;line-height:1.5;color:var(--text-sub);">'
    + b.summary.map(function(t){ return '<li>'+homeBriefEsc(t)+'</li>'; }).join('') + '</ul>';
 }
 if(Array.isArray(b.rows) && b.rows.length){
  out += '<div style="display:flex;flex-direction:column;gap:6px;">'
    + b.rows.map(function(r){
        var name=r[0]||'', price=r[1]||'', rsi=r[2]||'', sig=r[3]||'', lvl=r[4]||'', note=r[5]||'';
        var small=function(t,color){ return '<div style="font-size:0.72rem;line-height:1.4;color:'+(color||'var(--text-muted)')+';word-break:keep-all;">'+homeBriefEsc(t)+'</div>'; };
        return '<div style="background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:8px;padding:7px 9px;">'
          + '<div style="display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;">'
          +   '<strong style="font-size:0.84rem;color:#e2e8f0;">'+homeBriefEsc(name)+'</strong>'
          +   '<span style="font-size:0.8rem;color:#e2e8f0;font-weight:600;">'+homeBriefEsc(price)+'</span>'
          +   '<span style="font-size:0.72rem;color:var(--text-muted);">RSI '+homeBriefEsc(rsi)+'</span>'
          + '</div>'
          + (sig ? '<div style="font-size:0.76rem;color:#38bdf8;margin-top:2px;word-break:keep-all;">'+homeBriefEsc(sig)+'</div>' : '')
          + (lvl ? small('지지/저항 · '+lvl) : '')
          + (note ? small('주의 · '+note) : '')
          + '</div>';
      }).join('') + '</div>';
 }
 return out;
}
window.renderHomeInvestBrief = async function(){
 var card=document.getElementById('home-invest-brief-card');
 var body=document.getElementById('home-invest-brief-body');
 var badge=document.getElementById('home-invest-brief-badge');
 if(!card||!body) return;
 var data=null;
 try{
  var res=await fetch('/api/investment/today-brief',{cache:'no-store'});
  data=await res.json();
 }catch(e){ data=null; }
 if(!data || data.ok===false){
  if(badge){ badge.textContent='확인 실패'; badge.className='badge status-warn'; }
  body.innerHTML='<div style="color:var(--text-muted);">브리프를 불러오지 못했어요. 잠시 뒤 새로고침해 주세요.</div>';
  return;
 }
 var morning=data.morning||null, premarket=data.premarket||null;
 if(!morning && !premarket){
  if(badge){ badge.textContent='브리프 없음'; badge.className='badge status-warn'; }
  body.innerHTML='<div style="padding:8px 0;font-size:0.86rem;color:var(--text-sub);">오늘 브리프가 아직 없어요. 아침 08:30·장전 22:30에 자동으로 올라옵니다.</div>';
  return;
 }
 var slots=[morning,premarket].filter(Boolean);
 var hasToday = slots.some(function(b){ return b.is_today; });
 var latestDate = slots.map(function(b){ return b.date; }).sort().pop() || '';
 if(badge){
  badge.textContent = latestDate + (hasToday?'':' (지난 브리프)');
  badge.className = 'badge ' + (hasToday?'status-ok':'status-warn');
 }
 body.innerHTML = homeBriefSectionHtml(morning,'오늘 아침 브리프는 아직 없어요.')
   + homeBriefSectionHtml(premarket,'오늘 장전 브리프는 아직 없어요. (22:30에 올라옵니다)')
   + '<div style="margin-top:8px;font-size:0.7rem;color:var(--text-muted);line-height:1.35;">정보만 보여 드려요. 사고팔 판단은 넣지 않습니다.</div>';
};

/* 261213-158 (keyring_3): 가격 데이터 신선도 자동 확인.
   2일 넘게 안 바뀐 종목이 있으면 홈 투자 화면 배너와 배지로 알린다. 매매 판단은 넣지 않는다. */
var HOME_PRICE_STALE_DAYS=2;
function homeKstTodayStr(){
 try{
  const f=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'});
  return f.format(new Date());
 }catch(e){ return new Date().toISOString().slice(0,10); }
}
function homeAgeDays(asOf){
 if(!asOf) return null;
 const a=Date.parse(String(asOf).slice(0,10)+'T00:00:00+09:00');
 const t=Date.parse(homeKstTodayStr()+'T00:00:00+09:00');
 if(!Number.isFinite(a)||!Number.isFinite(t)) return null;
 return Math.round((t-a)/86400000);
}
var _homePriceStaleBySource={};
function updateHomePriceStaleBanner(items,source){
 const key=source||'default';
 _homePriceStaleBySource[key]=Array.isArray(items)?items:[];
 const merged=[];
 Object.keys(_homePriceStaleBySource).forEach(function(k){
  (_homePriceStaleBySource[k]||[]).forEach(function(s){ merged.push(s); });
 });
 const card=document.getElementById('home-price-stale-card');
 const title=document.getElementById('home-price-stale-title');
 const detail=document.getElementById('home-price-stale-detail');
 if(!card||!title||!detail) return;
 const seen={};
 const rows=merged
  .map(function(s){
   var sym=String((s&&s.symbol)||'').trim().toUpperCase();
   return {sym:sym, asOf:(s&&s.data_as_of)?String(s.data_as_of).slice(0,10):'', age:homeAgeDays(s&&s.data_as_of)};
  })
  .filter(function(r){
   if(!r.sym||r.age===null||r.age<=HOME_PRICE_STALE_DAYS) return false;
   if(seen[r.sym]) return false;
   seen[r.sym]=1; return true;
  })
  .sort(function(x,y){ return y.age-x.age; });
 if(!rows.length){ card.style.display='none'; detail.textContent=''; return; }
 var oldest=rows[0];
 title.textContent='가격이 오래됐어요 — '+rows.length+'종목';
 detail.textContent=rows.map(function(r){ return r.sym+' '+r.asOf+'('+r.age+'일 전)'; }).join(' · ')
  +' 기준입니다. 가장 오래된 값은 '+oldest.age+'일 전이라, 지금 보이는 가격으로 판단하면 실제 시세와 다를 수 있어요.';
 card.style.display='block';
}

/* 무한매수 VR 3종 미니 차트 — data/vr_chart_data.json (gen_vr_chart_data.py 생성) */
async function renderHomeVrCharts(){
 const grid=document.getElementById('home-vr-chart-grid');
 if(!grid)return;
 const badge=document.getElementById('home-vr-chart-badge');
 const warn=document.getElementById('home-vr-stale-warning');
 const setBadge=(text)=>{ if(badge) badge.textContent=text; };
 const draw=(data)=>{
  const items=(data&&Array.isArray(data.symbols))?data.symbols.filter(s=>s&&s.ok&&Array.isArray(s.bars)&&s.bars.length>1):[];
  if(!items.length){
   grid.innerHTML='<div class="home-watchlist-chart-empty">차트 자료를 불러오지 못했습니다.</div>';
   setBadge('자료 없음');
   return;
  }
  const asOfs=items.map(s=>s.data_as_of).filter(Boolean).sort();
  const asOf=asOfs.length?asOfs[asOfs.length-1]:'';
  setBadge(asOf?('기준 '+asOf.slice(5)):'기준일 확인');
  grid.innerHTML=items.map(s=>{
   const pct=Number(s.change_pct);
   const color=Number.isFinite(pct)?(pct>0?'#f87171':(pct<0?'#60a5fa':'#94a3b8')):'#94a3b8';
   const priceStr=Number.isFinite(Number(s.price))?('$'+Number(s.price).toFixed(2)):'';
   const changeStr=Number.isFinite(pct)?((pct>0?'+':'')+pct.toFixed(2)+'%'):'';
   const stale=s.stale===true;
   return '<div class="home-watchlist-chart-card" style="cursor:default;">'
    +'<span class="home-watchlist-chart-head"><strong>'+safe(s.symbol)+'</strong><span>'+priceStr+'</span></span>'
    +homeWatchlistSparkline(s.bars.map(b=>({close:b.c})),color)
    +'<span class="home-watchlist-chart-foot"><span style="color:'+color+';">'+changeStr+'</span>'
    +'<span>'+((s.data_as_of?'기준 '+String(s.data_as_of).slice(5):'')+(stale?' · 오래됨':''))+'</span></span>'
    +'</div>';
  }).join('');
  updateHomePriceStaleBanner(items,'vr');
  const staleItems=items.filter(s=>s.stale===true);
  if(warn){
   if(staleItems.length){
    const oldest=staleItems.slice().sort((a,b)=>String(a.data_as_of).localeCompare(String(b.data_as_of)))[0];
    warn.style.display='block';
    warn.textContent='가격이 오래됐어요 — '+staleItems.map(s=>s.symbol+' '+String(s.data_as_of).slice(5)).join(' · ')+' 기준입니다. xlsx 원본이 마지막으로 갱신된 날짜와 같고, 오늘과 '+String(oldest.age_days||'?')+'일 차이입니다.';
   }else{
    warn.style.display='none';
    warn.textContent='';
   }
  }
 };
 try{
  const data=await readData('/vr_chart_data.json',8000);
  if(data&&data.ok){ draw(data); return; }
 }catch(e){}
 grid.innerHTML='<div class="home-watchlist-chart-empty">차트 자료를 불러오지 못했습니다.</div>';
 setBadge('자료 없음');
}
