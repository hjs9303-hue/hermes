/* --- 원문 5023-5354행: 다이아 시간표 그림·SVG·근무 시간대 --- */
/* ── 다이아 시간표 그림(앱에서 직접 그린다) ────────────────
   원본 규칙: 그날의 요일 종류(평일/토요일/공휴일) 표를 쓰되,
   야간은 '전날 종류 → 오늘 종류' 전환으로 표가 갈린다.
   비번은 전날 야간 표를 그대로 쓴다. */
function dayKindOf(dt){
  const k=key(dt);
  if(isHol(k))return '공휴일';
  const w=dt.getDay();
  if(w===0)return '공휴일';     // 원본은 일요일도 공휴일 표
  if(w===6)return '토요일';
  return '평일';
}
function kindLabel(k){return k==='평일'?'평일':k==='토요일'?'토요일':'휴일'}
function trTable(office,kind,n){
  const off=(typeof TR!=='undefined'&&TR&&typeof TR==='object')?TR[office]:null;if(!off||typeof off!=='object')return null;
  return (off[kind]||{})[String(n)]||null;
}
// 야간 전환: 전날 종류 → 오늘 종류
function nightKindPair(dt){
  const y=new Date(dt);y.setDate(y.getDate()-1);
  return [dayKindOf(y),dayKindOf(dt)];
}
function rowsFor(office,dt,e){
  // e: 그날 근무(비번이면 prevNight 사용)
  if(!e||typeof e!=='object'||!dt||isNaN(new Date(dt).getTime()))return null;
  let n=null,t=e.t,note='';
  if(t==='day'||t==='night')n=e.n;
  else if(t==='rest'&&e.prevNight){n=e.prevNight;t='night';note='전날 야간에서 이어짐';}
  if(!n)return null;
  const today=dayKindOf(dt);
  if(t==='day')return {kind:today,rows:trTable(office,today,n),note:''};
  // 야간: 오늘 표를 기본으로, 전날과 다르면 전환 표기가 된다
  const y=new Date(dt);y.setDate(y.getDate()-1);
  const yk=dayKindOf(y);
  const rows=trTable(office,today,n);
  const conv=(yk!==today)?(kindLabel(yk)+' → '+kindLabel(today)):'';
  return {kind:today,rows,note:conv||note,conv:conv};
}
function _diaTimeParts(t){const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');if(!m||Number(m[1])>29)return null;return [Number(m[1]),Number(m[2]),Number(m[3]||0)];}
function _diaEsc(x){return String(x==null?'':x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function hhmm(t){
  const p=_diaTimeParts(t);if(!p)return '--:--';
  return String(p[0]).padStart(2,'0')+':'+String(p[1]).padStart(2,'0');
}
function toMin(t){const p=_diaTimeParts(t);return p?p[0]*60+p[1]+p[2]/60:null}
function drawDia(office,dt,e){
  const info=rowsFor(office,dt,e);
  if(!info||!info.rows||!info.rows.length)return null;
  const rows=info.rows;
  // 시간순 정렬: 출고는 새벽(이른 시각), 승차는 저녁
  // 야간은 저녁 승차 → 다음 날 새벽 출고 순서다. 새벽(<12시) 항목은 출고로 본다.
  const isNight=(e.t==='night'||(e.t==='rest'&&e.prevNight));
  const items=(Array.isArray(rows)?rows:[]).filter(r=>Array.isArray(r)&&typeof r[0]==='string'&&toMin(r[1])!==null).map(([st,tm])=>{
    let m=toMin(tm);
    if(isNight&&m<12*60){m+=1440;st='출고';}
    return {st:st.slice(0,10),tm,min:m};
  });
  if(!items.length)return null;
  items.sort((a,b)=>a.min-b.min);
  // 첫 출고 ~ 마지막 승차+구간
  const first=items[0], last=items[items.length-1];
  const t0=first.min, t1=last.min+45;
  const span=Math.max(t1-t0,60);
  const H=132, W=318, L=46, R=W-10, PAD=20;
  const yOf=m=>PAD+((m-t0)/span)*(H-PAD*2);
  let svg='';
  // 세로 시간축
  svg+='<line x1="'+(L+18)+'" y1="'+(PAD-4)+'" x2="'+(L+18)+'" y2="'+(H-PAD+8)+'" stroke="#dcd8cf" stroke-width="1.5"/>';
  // 라벨이 겹치지 않게 최소 15px 간격을 벌린다
  let prevY=-99;
  items.forEach(it=>{
    let y=yOf(it.min);
    if(y-prevY<15)y=prevY+15;
    it._y=y;prevY=y;
  });
  items.forEach((it,i)=>{
    const y=it._y;
    const isOut=it.st==='출고';
    const col=isOut?'#c96442':'#5c7c4a';
    const bg=isOut?'#f5e9e3':'#eef2e8';
    svg+='<circle cx="'+(L+18)+'" cy="'+y.toFixed(1)+'" r="4" fill="'+col+'"/>';
    // 시간 라벨
    svg+='<text x="'+(L+10)+'" y="'+(y+4).toFixed(1)+'" text-anchor="end" font-size="11.5" font-weight="700" fill="'+col+'">'+hhmm(it.tm)+'</text>';
    // 가로선
    svg+='<line x1="'+(L+26)+'" y1="'+y.toFixed(1)+'" x2="'+(R-32)+'" y2="'+y.toFixed(1)+'" stroke="'+col+'" stroke-width="1.5" stroke-opacity=".5" stroke-dasharray="'+(i%2?'3 3':'0')+'"/>';
    // 구분 배지 (선 오른쪽 끝)
    svg+='<rect x="'+(R-30)+'" y="'+(y-8.5).toFixed(1)+'" width="30" height="17" rx="5" fill="'+bg+'"/>';
    svg+='<text x="'+(R-15)+'" y="'+(y+3.5).toFixed(1)+'" text-anchor="middle" font-size="9.5" font-weight="700" fill="'+col+'">'+_diaEsc(it.st)+'</text>';
  });

  const _hn=Number(e.n||e.prevNight);const head=(e.t==='day'?'주간':e.t==='night'?'야간':'비번')+' '+(isFinite(_hn)&&_hn>0?String(Math.min(Math.floor(_hn),99)).padStart(2,'0'):'--')+'DIA';
  let html='<div class="diabox">';
  html+='<div class="diah"><b>'+head+'</b>';
  if(info.conv)html+='<span class="diacv">'+info.conv+'</span>';
  html+='<span class="diak">'+kindLabel(info.kind)+' 표</span></div>';
  html+='<svg viewBox="-24 -16 '+(W+48)+' '+(H+32)+'" class="diasvg" preserveAspectRatio="xMidYMid meet">'+svg+'</svg>';
  if(info.note&&!info.conv)html+='<div class="hint" style="margin-top:6px">'+info.note+'</div>';
  html+='</div>';
  return html;
}


/* ── 근무 시간대 뱃지 (운용조 기준) ───────────────────── */
function diaTimes(e, dt){
  /* 261222-SHIFT-STAT1: DIA_T 시각은 시:분:초다. 입구에서 시:분으로 맞춰
     집계·수당·동료 화면이 전부 같은 값을 읽게 한다(초를 못 읽어 근무시간 0이 되던 문제). */
  const _norm=d=>d?Object.assign({},d,{s:hhmm(d.s)||d.s,e:hhmm(d.e)||d.e,d:hhmm(d.d)||d.d}):null;
  if(e.t==='day'||e.t==='night'){
    const d=DIA_T[String(e.n)];
    if(d&&d.s){
      // 261219-916: 요일별 정본(평일56·토54·휴50) 출근시각이 있으면 그 값을 쓴다.
      try{
        const _dt=dt||(e._dt)||null;
        const _s=stFor(e.n,_dt||new Date());
        if(_s && _s!==d.s) return _norm(Object.assign({}, d, {s:_s}));
      }catch(_){}
      return _norm(d);
    }
  }
  if(e.t==='rest'&&e.prevNight){
    const d=DIA_T[String(e.prevNight)];
    if(d&&d.s)return Object.assign(_norm(d),{rest:true});
  }
  if(e.t==='d1')return _norm(DIA_T['D1']||null);
  if(e.t==='d2')return null;
  return null;
}
function shiftTimeBand(e){
  const t=diaTimes(e);
  if(!t)return '';
  if(e.t==='rest')return '비번 · 전날 야간 '+hhmm(t.e)+' 퇴근';
  const kind=e.t==='day'?'주간':e.t==='night'?'야간':e.t==='d1'?'대기1':e.t==='d2'?'대기2':'';
  const over=(e.t==='night');
  return kind+' '+hhmm(t.s)+' 출근 ~ '+hhmm(t.e)+' 퇴근'+(over?' (익일)':'');
}
/* ── 261215-157: 다이아 시간표 SVG (추출 데이터 shift_dia.json 기반) ── */
let DIA_D=null;
function diaKindKey(dt){const k=dayKindOf(dt);return k==='토요일'?'saturday':k==='공휴일'?'holiday':'weekday';}
/* 261222-SHIFT-DIA1: 구간 시각은 시:분:초로 들어온다. 입구에서 시:분으로 맞춰
   그림·조각·대기 계산이 전부 같은 값을 쓰게 한다(NaN·역전 방지). */
function _diaHm(t){const p=_diaTimeParts(t);return p?String(p[0]).padStart(2,'0')+':'+String(p[1]).padStart(2,'0'):t;}
function diaRec(office,dt,n){
  if(!DIA_D||!DIA_D[office])return null;
  const by=DIA_D[office][diaKindKey(dt)];
  if(!by)return null;
  const rec=by[String(Number(n))]||by[String(n)]||null;
  if(!rec||!Array.isArray(rec.legs))return rec;
  return Object.assign({},rec,{
    legs:rec.legs.map(l=>Object.assign({},l,{dep:_diaHm(l.dep),arr:_diaHm(l.arr)})),
    marks:(rec.marks||[]).map(mk=>Object.assign({},mk,{at:_diaHm(mk.at)}))
  });
}
function diaHour(t){const p=_diaTimeParts(t);return p?p[0]:null;}
function diaSvgHTML(rec,kindKey,n,dt){
  const legs=((rec&&rec.legs)||[]).map(l=>{
    const toMin=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');return (m&&Number(m[1])<=29)?Number(m[1])*60+Number(m[2])+Number(m[3]||0)/60:NaN;}; /* 261221-2030A 다이아 그림 시각 깨진 표기면 구간·대기 엉뚱한 계산 방지 */
    let dep=l.dep,arr=l.arr,from=l.fromStation,to=l.toStation;
    const _dur=(toMin(arr)-toMin(dep)+1440)%1440,_rdur=(toMin(dep)-toMin(arr)+1440)%1440;
    if(_rdur<_dur&&_rdur<180){[dep,arr]=[arr,dep];[from,to]=[to,from];}
    return Object.assign({},l,{dep:dep,arr:arr,fromStation:from,toStation:to});
  });
  if(!legs.length)return '';
  // 조각으로 묶기: 승차에서 다음 승차 전까지가 한 조각
  const pieces=[];let cur=null;
  legs.forEach(l=>{if(l.board||!cur){cur=[];pieces.push(cur);}cur.push(l);});
  const W=414;
  /* 역 순서는 설정(PLACE_CFG.diaStations)으로 바꿀 수 있다. 자료에 있는 역이
     순서표에 없으면 뒤에 붙여 선 위치와 역 기둥이 어긋나지 않게 한다. */
  const _cfgStn=(typeof PLACE_CFG!=='undefined'&&PLACE_CFG&&Array.isArray(PLACE_CFG.diaStations))
    ?PLACE_CFG.diaStations.filter(x=>typeof x==='string'&&x):[];
  const STN=_cfgStn.length>=2?_cfgStn.slice():['양산','호포','광안','장산'];
  legs.forEach(l=>{[l.fromStation,l.toStation].forEach(st=>{if(st&&!STN.includes(st))STN.push(st);});});
  const SX={};STN.forEach((k,i)=>{SX[k]=Math.round(96+(338-96)*(STN.length<2?0:i/(STN.length-1)));});
  const toMin=t=>{const m=/^(\d{1,2}):([0-5]\d)(?::([0-5]\d))?$/.exec(typeof t==='string'?t.trim():'');return (m&&Number(m[1])<=29)?Number(m[1])*60+Number(m[2])+Number(m[3]||0)/60:NaN;};
  const sm=(rec&&rec.summary)||{};
  const rows=[['영업','회송','계'],['운전','준비','대기'],['편승','감시','합계']];
  const markCount=piece=>{const f=piece[0],l=piece[piece.length-1];
    return (rec.marks||[]).filter(mk=>mk&&mk.at===l.arr).length;};
  const startMarkCount=piece=>{const f=piece[0],l=piece[piece.length-1];
    return (rec.marks||[]).filter(mk=>mk&&mk.at===f.dep&&mk.at!==l.arr).length;};
  const waitOf=pi=>{
    if(pi>=pieces.length-1)return null;
    const last=pieces[pi][pieces[pi].length-1],next=pieces[pi+1][0];
    let gap=toMin(next.dep)-toMin(last.arr);if(gap<0)gap+=1440;
    return (isFinite(gap)&&gap>=20)?{gap:gap,last:last,next:next}:null;
  };
  const pieceH=pieces.map((p,pi)=>50+p.length*54+markCount(p)*20+startMarkCount(p)*30+12+(waitOf(pi)?30:0));
  const H=76+pieceH.reduce((a,b)=>a+b,0)+14+rows.length*20+30;
  const val=k=>{let v=sm[k];if(!v&&k==='계')v=sm['합계'];if(!v&&k==='합계')v=sm['계'];return v?String(v):'–';};
  let s='<rect x="8" y="8" width="'+(W-16)+'" height="'+(H-16)+'" rx="18" fill="#fffdf8" stroke="#e7dcc8"/>';
  STN.forEach(k=>{
    s+='<text x="'+SX[k]+'" y="42" text-anchor="middle" font-size="16" font-weight="800" fill="#2e2619">'+diaStnName(k)+'</text>';
    s+='<line x1="'+SX[k]+'" y1="52" x2="'+SX[k]+'" y2="'+(H-120)+'" stroke="#f0e6d2" stroke-dasharray="3 5"/>';
  });
  const isPrevDia=dt&&key(addD(dt,1))===key(new Date());
  const isTodayDia=dt&&(key(dt)===key(new Date())||isPrevDia);
  const nowMinDia=new Date().getHours()*60+new Date().getMinutes();
  const legState=l=>{
    if(!isTodayDia)return 'future';
    let d=toMin(l.dep),a=toMin(l.arr),now=nowMinDia;
    if(a<d)a+=1440;
    if(isPrevDia&&now<720&&d>1080)now+=1440;
    if(now>=d&&now<=a)return 'now';
    return a<now?'past':'future';
  };
  let y=76;
  pieces.forEach((piece,pi)=>{
    const first=piece[0],last=piece[piece.length-1];
    // 조각 머리: 어디서 타고 어디서 내리는지
    s+='<rect x="20" y="'+y+'" width="'+(W-40)+'" height="30" rx="10" fill="#f3ecd9"/>';
    s+='<text x="32" y="'+(y+20)+'" font-size="13.5" font-weight="800" fill="#2e2619">'
      +(pi+1)+'조각 · '+esc(diaStnName(first.fromStation))+' '+diaStartWord(first.fromStation)+' '+esc((first.dep||'').slice(0,5))
      +' → '+esc(diaStnName(last.toStation))+' '+diaEndWord(last.toStation,pi===pieces.length-1)+' '+esc((last.arr||'').slice(0,5))+'</text>';
    y+=50;
    let startMarks=0;
    (rec.marks||[]).forEach(mk=>{
      if(mk&&mk.at===first.dep&&mk.at!==last.arr){
        s+='<text x="24" y="'+(y+4+startMarks*16)+'" font-size="12.5" font-weight="700" fill="#8a6a30">'+(mk.type==='triangle'?'▲ 입고':'● 출고')+' '+esc((mk.at||'').slice(0,5))+'</text>';
        startMarks++;
      }
    });
    if(startMarks)y+=30;
    piece.forEach((l,i)=>{
      const fx=(l.fromStation in SX)?SX[l.fromStation]:W/2,tx=(l.toStation in SX)?SX[l.toStation]:W/2;
      const dir=diaStnName(tx>fx?STN[STN.length-1]:STN[0])+'방향';
      const st=legState(l);
      const op=st==='past'?' opacity="0.42"':'';
      const lw=st==='now'?'4.6':'2.4';
      const lc=st==='now'?'#c96442':'#2e2619';
      s+='<g'+op+'>';
      // 구간선 (모든 운행 구간은 실선으로 그린다)
      s+='<line data-train="'+esc(l.train||'')+'" data-from="'+esc(l.fromStation||'')+'" data-to="'+esc(l.toStation||'')+'" x1="'+fx+'" y1="'+y+'" x2="'+tx+'" y2="'+y+'" stroke="'+lc+'" stroke-width="'+lw+'" stroke-linecap="round"/>';
      s+='<circle cx="'+fx+'" cy="'+y+'" r="'+(st==='now'?'5.5':'4.5')+'" fill="'+(l.board?'#7cb342':'#fff')+'" stroke="'+lc+'" stroke-width="2"/>';
      s+='<circle cx="'+tx+'" cy="'+y+'" r="'+(st==='now'?'5.5':'4.5')+'" fill="'+lc+'"/>';
      // 열차번호와 방향
      const cx=Math.round((fx+tx)/2);
      s+='<text x="'+cx+'" y="'+(y-10)+'" text-anchor="middle" font-size="12.5" font-weight="'+(st==='now'?'900':'700')+'" fill="'+lc+'">'+esc(l.train||'')+' '+dir+'</text>';
      // 출발·도착 시각: 점 바깥쪽으로 정렬해 짧은 바퀴에서도 닿지 않게
      const depA=fx<tx?'end':'start', arrA=fx<tx?'start':'end';
      const depX=fx<tx?fx-8:fx+8, arrX=fx<tx?tx+8:tx-8;
      s+='<text x="'+depX+'" y="'+(y+19)+'" text-anchor="'+depA+'" font-size="12" font-weight="700" fill="#4a3f30">'+esc((l.dep||'').slice(0,5))+'</text>';
      s+='<text x="'+arrX+'" y="'+(y+19)+'" text-anchor="'+arrA+'" font-size="12" font-weight="700" fill="#4a3f30">'+esc((l.arr||'').slice(0,5))+'</text>';
      s+='</g>';
      // 회차 안내: 점선 가운데, 시각·다음 열차번호와 겹치지 않는 높이
      const nxt=piece[i+1];
      if(nxt){
        let gap=toMin(nxt.dep)-toMin(l.arr);if(gap<0)gap+=1440;
        const nx=SX[nxt.fromStation]||262;
        s+='<path d="M'+tx+' '+y+' V'+(y+54)+' H'+nx+'" fill="none" stroke="#96793f" stroke-width="2" stroke-dasharray="4 3"/>';
        const mx=Math.round((tx+nx)/2);
        const txA=tx>=300?'start':(tx<=110?'end':'middle');
        const txX=tx>=300?tx+12:(tx<=110?tx-8:mx);
        if(isFinite(gap)&&gap>=0&&gap<=240)s+='<text x="'+txX+'" y="'+(y+36)+'" text-anchor="'+txA+'" font-size="11.5" font-weight="700" fill="#8a6a30">회차 '+gap+'분</text>';
      }
      y+=54;
    });
    // 입고·출고: 바퀴 끝점 가까이
    (rec.marks||[]).forEach(mk=>{
      if(mk&&mk.at===last.arr){
        const mkX=SX[last.toStation]||262;
        s+='<text x="'+mkX+'" y="'+(y-12)+'" text-anchor="middle" font-size="12.5" font-weight="700" fill="#8a6a30">'+(mk.type==='triangle'?'▲ 입고':'● 출고')+' '+esc((mk.at||'').slice(0,5))+'</text>';
        y+=20;
      }
    });
    const _w=waitOf(pi);
    if(_w){
      const _wp=diaWaitPlace(_w.last.toStation,_w.next.fromStation);
      const _isN=Number(n)>=1&&Number(n)<=18; const _sp=(_isN&&_w.gap>=240&&typeof sleepPlace==='function')?sleepPlace(n):'';
      const _place=(_sp?esc(_sp)+' 취침·대기':esc(diaStnName(_wp))+' '+(_w.gap>=240?(_isN?'취침·대기':'긴 대기'):'대기'))
        +(_w.last.toStation!==_w.next.fromStation
          ? ' ('+esc(diaStnName(_w.last.toStation))+' '+diaEndWord(_w.last.toStation,false)+' → '+esc(diaStnName(_w.next.fromStation))+' '+diaStartWord(_w.next.fromStation)+')':'');
      const _gt=Math.floor(_w.gap/60)?Math.floor(_w.gap/60)+'시간 '+(_w.gap%60)+'분':(_w.gap%60)+'분';
      s+='<rect x="20" y="'+(y+2)+'" width="'+(W-40)+'" height="26" rx="9" fill="#f7f1e2" stroke="#e7dcc8" stroke-dasharray="4 3"/>';
      s+='<text x="'+(W/2)+'" y="'+(y+19)+'" text-anchor="middle" font-size="12.5" font-weight="800" fill="#8a6a30">⏳ '+_place+' '+_gt+' ('+esc((_w.last.arr||'').slice(0,5))+' → '+esc((_w.next.dep||'').slice(0,5))+')</text>';
      y+=30;
    }
    y+=12;
  });
  const ty=y+6;
  s+='<line x1="20" y1="'+ty+'" x2="'+(W-20)+'" y2="'+ty+'" stroke="#e7dcc8"/>';
  rows.forEach((r,ri)=>{
    const ry=ty+20+ri*20;
    r.forEach((k,ci)=>{
      const lx=28+ci*132;
      s+='<text x="'+lx+'" y="'+ry+'" font-size="12.5" fill="#8a7a63">'+k+'</text>';
      s+='<text x="'+(lx+38)+'" y="'+ry+'" font-size="13" font-weight="700" fill="#2e2619">'+esc(val(k))+'</text>';
    });
  });
  return '<div class="dsv"><div class="dsv-band" style="cursor:pointer" onclick="toggleDiaPhoto(this)" title="누르면 원본 사진">'+esc(String(n))+' : '+esc(rec.title||'')+wakeBandTxt(n)+' <span style="font-weight:600;opacity:.75">· 누르면 원본 사진</span></div>'
    +'<svg class="dsv-svg" viewBox="-16 -12 '+(W+32)+' '+(H+24)+'" preserveAspectRatio="xMidYMid meet" role="img" aria-label="'+esc(String(n))+'DIA 시간표">'+s+'</svg></div>';
}


/* 다이아 번호 누르면 원본 사진 ↔ 그림 */
function toggleDiaPhoto(band){
  const wrap=band.closest('.dsv');
  const photo=wrap?wrap.parentElement.querySelector('.dia-photo'):null;
  const svg=wrap?wrap.querySelector('.dsv-svg'):null;
  if(!photo)return;
  const show=photo.style.display==='none';
  photo.style.display=show?'block':'none';
  if(svg)svg.style.display=show?'none':'block';
}
/* 261219-SHIFTCOV1: 안내·등록 창이 탭 막대를 덮지 않게, 창은 탭 아래부터 띄운다. */
function ovTopPx(){
  try{ var n=document.querySelector('nav');
    if(n){ var b=Math.round(n.getBoundingClientRect().bottom); if(b>0) return b; } }catch(e){}
  return 0;
}
/* 창을 띄울 때마다·화면 크기가 바뀔 때마다 탭 막대 아래로 다시 맞춘다. */
function fitOvTop(el){ if(el) el.style.top=ovTopPx()+'px'; }
window.addEventListener('resize',function(){
  try{ ['diaGuideOv','onboardOv'].forEach(function(id){ fitOvTop(document.getElementById(id)); }); }catch(e){}
});
/* 처음 안내 화면 2장: 한 번 확인하면 다시 안 뜨고, 설정에서 다시 보기 */
function showDiaGuide(){
  let ov=document.getElementById('diaGuideOv');
  if(ov){fitOvTop(ov);ov.style.display='flex';return;}
  ov=document.createElement('div');
  ov.id='diaGuideOv';
  ov.style.cssText='position:fixed;left:0;right:0;bottom:0;top:'+ovTopPx()+'px;z-index:9999;background:rgba(30,25,18,.55);display:flex;align-items:center;justify-content:center;padding:18px';
  const card='background:#fffdf8;color:#2e2619;border-radius:20px;padding:22px;max-width:420px;width:100%;max-height:88vh;overflow:auto';
  const btn='width:100%;padding:14px;border:0;border-radius:14px;background:#a34728;color:#fff;font-size:16px;font-weight:800;cursor:pointer;margin-top:16px';
  ov.innerHTML='<div style="'+card+'">'
    +'<div id="dgPage1"><div style="font-size:20px;font-weight:900">다이아를 노선 그림으로 봐요</div>'
    +'<div style="font-size:14px;line-height:1.7;margin-top:8px;color:#4a3f30">달력에서 날짜를 누르면 사진 대신 노선 그림이 먼저 나와요. 지금 타는 바퀴는 굵게, 지난 바퀴는 옅게 보여요.</div>'
    +'<svg viewBox="0 0 360 150" style="width:100%;height:auto;margin-top:12px;background:#fff;border:1px solid #e7dcc8;border-radius:14px">'
    +'<text x="60" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">'+stnLabel('hopo')+'</text><text x="180" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">'+stnLabel('gwangan')+'</text><text x="300" y="24" text-anchor="middle" font-size="13" font-weight="800" fill="#2e2619">장산</text>'
    +'<line x1="180" y1="60" x2="300" y2="60" stroke="#c96442" stroke-width="5" stroke-linecap="round"/><circle cx="180" cy="60" r="6" fill="#7cb342" stroke="#c96442" stroke-width="2"/><circle cx="300" cy="60" r="6" fill="#c96442"/>'
    +'<text x="240" y="48" text-anchor="middle" font-size="12" font-weight="800" fill="#c96442">2255 '+dirLabel('jangsan')+'</text>'
    +'<line x1="300" y1="105" x2="60" y2="105" stroke="#2e2619" stroke-width="2.4" opacity="0.45"/><circle cx="300" cy="105" r="5" fill="#fff" stroke="#2e2619" stroke-width="2" opacity="0.45"/><circle cx="60" cy="105" r="5" fill="#2e2619" opacity="0.45"/>'
    +'<text x="180" y="132" text-anchor="middle" font-size="12" fill="#8a7a63">굵은 선이 지금 타는 바퀴예요</text></svg>'
    +'<button style="'+btn+'" onclick="document.getElementById(\'dgPage1\').style.display=\'none\';document.getElementById(\'dgPage2\').style.display=\'block\'">다음</button></div>'
    +'<div id="dgPage2" style="display:none"><div style="font-size:20px;font-weight:900">이렇게 쓰면 돼요</div>'
    +'<div style="font-size:14px;line-height:1.85;margin-top:10px;color:#4a3f30">'
    +'1. <b>노선 그림으로 보기</b> — 달력 날짜를 누르면 그림이 나와요.<br>'
    +'2. <b>번호 누르면 원본 사진</b> — 그림 위 다이아 번호를 누르면 원래 사진과 비교할 수 있어요. 다시 누르면 그림으로 돌아가요.<br>'
    +'3. <b>잠금화면</b> — 웹앱이라 폰 잠금화면에 직접 띄우지는 못해요. 대신 홈 화면에 추가하거나 설정의 위젯 주소를 쓰면 바로 열려요.<br>'
    +'4. <b>실제 다이아와 꼭 확인해 주세요.</b> 그림은 자료를 옮긴 것이라 틀린 부분이 있을 수 있어요.</div>'
    +'<button style="'+btn+'" onclick="try{localStorage.setItem(\'diaGuideSeen\',\'1\')}catch(e){}document.getElementById(\'diaGuideOv\').style.display=\'none\'">확인했어요</button></div>'
    +'</div>';
  document.body.appendChild(ov);
  fitOvTop(ov);
}
setTimeout(()=>{try{if(!localStorage.getItem('diaGuideSeen') && !document.getElementById('onboardOv'))showDiaGuide();}catch(e){}},900); // 261218-81: 등록 안내와 겹치면 다음 방문에

window.__svgDia=function(office,y,m,d){
  const dt=new Date(y,m,d);
  const out=drawDia(office,dt,entry(dt));
  return out||'<div class="noimg">이 근무 시간표 그림이 없어요</div>';
};

/* @@SH-SLICE-END@@ */
