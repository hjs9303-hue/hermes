/* --- 원문 1243-1338행: 다이아 검색·출근 시간표·백업/복원 --- */
/* ── 다이아 검색 · 시간표 · 백업/복원 ─────────────────── */
/* 261220-1498: 없는 팝업 id여도 죽지 않게 있는 팝업에만 붙인다 */
/* 261220-S2224A: 다이아검색 결과 줄도 _tlKey·_tlWd로 읽는다 */
/* 261220-S2201C: 칸·날짜·근무 도우미가 동기 던져도 도구 화면이 죽지 않게 한다 */
function _tlTry(fn,fb){try{const v=fn();return v===undefined?fb:v;}catch(e){return fb;}}
function _tlEl(id){return _tlTry(()=>document.getElementById(id),null);}
function _tlKey(d){return _tlTry(()=>key(d),d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'));}
function _tlAddD(d,n){const r=_tlTry(()=>addD(d,n),null);return (r&&isFinite(r.getTime()))?r:new Date(d.getTime()+n*86400000);}
function _tlWd(d){const w=(typeof WD!=='undefined'&&Array.isArray(WD))?WD[d.getDay()]:'';return typeof w==='string'?w:'';}
function openPop(id){const el=_tlEl(id);if(el)_tlTry(()=>el.classList.add('on'));}
function closePop(id){const el=_tlEl(id);if(el)_tlTry(()=>el.classList.remove('on'));}
document.addEventListener('click',e=>{
  const t=_tlTry(()=>(e.target&&e.target.closest)?e.target.closest('[data-close]'):null,null);
  if(t&&t.dataset)closePop(t.dataset.close);
});
/* 261220-S2043C: 근무기록·패턴이 비거나 깨져도 검색 화면이 죽지 않게 한다 */
function _tlEntry(d){try{const e=(typeof entry==='function')?entry(d):null;return (e&&typeof e==='object'&&!Array.isArray(e))?e:null;}catch(_){return null;}}
function _tlDiaNum(v){return (typeof v==='number'&&Number.isInteger(v))?v:(typeof v==='string'&&/^\d+$/.test(v.trim())?Number(v.trim()):NaN);} /* 261221-1746B 다이아검색 근무번호 지수·16진 표기가 엉뚱한 근무를 찾는 것 방지 */
function diaSearch(){
  const _in=_tlEl('diaNum');
  const n=_in?_tlDiaNum(_in.value):NaN;
  const box=_tlEl('diaRes');
  if(!box)return;
  /* 261220-1498: 1.5 같은 소수 번호는 근무번호가 아니므로 안내로 끝낸다 */
  if(!Number.isInteger(n)||n<1){box.innerHTML='<div class="r"><span>번호를 넣어 주세요</span></div>';return}
  const want=(n<=18)?'night':'day';
  const arr=(typeof PAT!=='undefined'&&PAT&&typeof PAT==='object'&&typeof S!=='undefined'&&S)?PAT[S.office]:null;
  if(!Array.isArray(arr)){box.innerHTML='<div class="r"><span>이 근무는 찾지 못했어요</span></div>';return}
  const today=new Date();today.setHours(0,0,0,0);
  const tk=_tlKey(today);
  const out=[];
  // 오늘부터 1년 앞까지, 오늘 근무가 맨 위로 오게 정렬
  const end=_tlAddD(today,365);
  for(let d=new Date(today);d<=end;d=_tlAddD(d,1)){
    const e=_tlEntry(d);if(!e)continue;
    if(e.t===want&&_tlDiaNum(e.n)===n){
      const sp=_tlTry(()=>span(e),null);
      const isT=_tlKey(d)===tk;
      out.push('<div class="r'+(isT?' now':'')+'">'
        +'<b>'+(isT?'<span class="nowtag">오늘</span>':'')+_tlKey(d).replace(/-/g,'. ')+' ('+_tlWd(d)+')</b>'
        +'<span>'+(sp?_tlTry(()=>startTime(e,d),'')+' 출근':'')+(e.ov?' · 변경됨':'')+'</span></div>');
    }
  }
  // 지난 날짜도 보여 준다(올해 초부터 어제까지)
  const y0=new Date(today.getFullYear(),0,1);
  const past=[];
  for(let d=new Date(y0);d<today;d=_tlAddD(d,1)){
    const e=_tlEntry(d);if(!e)continue;
    if(e.t===want&&_tlDiaNum(e.n)===n){
      const sp=_tlTry(()=>span(e),null);
      past.push('<div class="r past"><b>'+_tlKey(d).replace(/-/g,'. ')+' ('+_tlWd(d)+')</b><span>'
        +(sp?_tlTry(()=>startTime(e,d),'')+' 출근':'')+'</span></div>');
    }
  }
  let html='';
  if(out.length)html+='<div class="dlab">앞으로</div>'+out.join('');
  if(past.length)html+='<div class="dlab">지난 날짜</div>'+past.reverse().join('');
  if(!html)html='<div class="r"><span>이 근무는 찾지 못했어요</span></div>';
  box.innerHTML=html;
  box.scrollTop=0;
}
/* ── 출근 시간표: 근무별 지하철 출발안(여유 3단계) ──────────
   SUBWAY 는 shift_data.json 의 subway 키(근무번호→요일별 3단계). */
function dayKindFor(dt){
  if(!dt||!isFinite(new Date(dt).getTime()))dt=new Date(); else dt=new Date(dt);
  const k=_tlKey(dt);
  if(_tlTry(()=>isHol(k),false))return '일/공휴일';
  const dow=dt.getDay();
  if(dow===0)return '일/공휴일';
  if(dow===6)return '토요일';
  return '평일';
}
function subwayRows(num,dt){
  if(typeof SUBWAY==='undefined'||!SUBWAY||typeof SUBWAY!=='object'||!SUBWAY.by_shift||typeof SUBWAY.by_shift!=='object'||Array.isArray(SUBWAY.by_shift))return [];
  const e=SUBWAY.by_shift[String(num)];
  if(!e||typeof e!=='object'||Array.isArray(e))return [];
  const dk=dayKindFor(dt||new Date());
  const rows=(e.days&&typeof e.days==='object'&&!Array.isArray(e.days))?e.days[dk]:null;
  return Array.isArray(rows)?rows:[];
}
function openTimeTable(){
  /* 261220-S1953C: 근무번호는 정상 정수 키만, 시각은 HH:MM 모양일 때만 계산한다 */
  const _ST=(typeof ST!=='undefined'&&ST&&typeof ST==='object'&&!Array.isArray(ST))?ST:{};
  const nums=Object.keys(_ST).map(Number).filter(n=>Number.isInteger(n)&&n>=1&&n<=99).sort((a,b)=>a-b);
  const today=new Date();
  const dk=dayKindFor(today);
  const cfg=_tlTry(()=>commuteCfg(),null)||{};
  const _hm=t=>{const m=/^(\d{1,2}):(\d{2})$/.exec(String(t||'').trim());if(!m)return null;const h=Number(m[1]),mi=Number(m[2]);return (h<=23&&mi<=59)?String(h).padStart(2,'0')+':'+m[2]:null;};
  const _fin=v=>{/* 261221-S1172A: 참값·배열·16진수 문자열은 분으로 보지 않는다 */const n=(typeof v==='number')?v:(typeof v==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(v.trim())?Number(v.trim()):NaN);return isFinite(n)?n:0;};
  const addT=(t,n)=>{const s=_hm(t);const _nn=(typeof n==='number')?n:(typeof n==='string'&&/^-?(?:\d+\.?\d*|\.\d+)$/.test(n.trim())?Number(n.trim()):NaN);if(!s||!isFinite(_nn))return '--:--';const [h,m]=s.split(':').map(Number);const d=new Date(2000,0,1,h,m+_nn);
    return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');};
  let todayNum=null;
  try{const te=entry(today);if(te&&(te.t==='day'||te.t==='night'))todayNum=(typeof te.n==='number'&&Number.isInteger(te.n))?te.n:(typeof te.n==='string'&&/^\d+$/.test(te.n.trim())?Number(te.n.trim()):null);}catch(e){}
  const rows=nums.map(n=>{
    const night=n<=18;
    const st=_hm(_ST[String(n)])||'';
    const dep=st?addT(st,-(_fin(cfg.ride)+_fin(cfg.buf)+(cfg.mode==='car'?_fin(cfg.walk):0))):'';
    const arr=st?addT(st,-_fin(cfg.buf)):'';
    const subTxt=st?((cfg.mode==='car'?('집 '+dep+' → '+String(cfg.to||'')+' '+arr):(String(cfg.from||'')+' '+dep+' → '+String(cfg.to||'')+' '+arr))+' (여유 '+cfg.buf+'분)'):'';
    const cm=_tlTry(()=>commuteRows(n,today),null);
    const end=(cm&&_hm(cm.end))?_hm(cm.end):'';
    const home=end?addT(_tlTry(()=>endReadyTime(end),end),_fin(cfg.ride)+_fin(cfg.walk)):'';
    const cmTxt=end?(end+' 퇴근 → 집 '+home):'';
    const hi=(n===todayNum)?' style="background:#fdf3e3"':'';
    return '<tr'+hi+'><td><b>'+String(n).padStart(2,'0')+'DIA</b><br><span style="font-size:11px;color:#888">'+(night?'야간':'주간')+'</span></td>'
      +'<td>'+st+'</td>'
      +'<td style="font-size:12px;line-height:1.5">'+subTxt+'</td>'
      +'<td style="font-size:12px;line-height:1.5">'+cmTxt+'</td></tr>';
  }).join('');
  const route=(cfg.mode==='car')?null:_tlTry(()=>metroRoute(cfg.from,cfg.to),null);
  const routeTxt=(cfg.mode==='car')?cfg.label:(route?String(route.label||''):(String(cfg.from||'')+'역 → '+String(cfg.to||'')+'역'));
  const _tb=_tlEl('timeBody');if(!_tb)return;
  _tb.innerHTML=
    '<div class="hint" style="margin-bottom:10px">설정한 기준 <b>'+routeTxt+'</b>이에요. '+(cfg.mode==='car'?('운전 '+cfg.ride+'분, 주차·도보 '+cfg.walk+'분'):('이동 약 '+cfg.ride+'분, 도보 '+cfg.walk+'분'))+', 여유 '+cfg.buf+'분으로 계산해요. 설정에서 바꾸면 이 표도 따라 바뀌어요.</div>'
    +'<table class="tbl"><thead><tr><th>근무</th><th>출근</th><th>'+(cfg.mode==='car'?'자차(집 출발)':('지하철('+String(cfg.from||'')+' 출발)'))+'</th><th>퇴근</th></tr></thead><tbody>'+rows+'</tbody></table>';
  openPop('timePop');
}

/* @@SH-SLICE-END@@ */
