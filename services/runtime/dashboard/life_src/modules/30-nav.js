/* life_src/modules/30-nav.js — 탭 이동·헤더 상태·알림 배지·설정·초기화 261217-121/122/124
   탭: 홈 · 가족일정 · 집안관리 · 돈흐름 · 유주기록 */
const RENDERERS = {
  home: ()=>{ if(typeof renderHome==='function') renderHome(); },
  family: ()=>{ if(typeof renderFamily==='function') renderFamily(); },
  manage: ()=>{ if(typeof renderHomeManage==='function') renderHomeManage(); },
  money: ()=>{ if(typeof renderMoney==='function') renderMoney(); },
  yuju: ()=>{ if(typeof renderYuju==='function') renderYuju(); }
};
const DATA_TAB = {family:'family', manage:'home', money:'money', yuju:'yuju'};

function goTab(name){
  if(!RENDERERS[name]) name='home';
  VIEW=name;
  document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('on', t.dataset.tab===name));
  document.querySelectorAll('.pane').forEach(p=>p.classList.toggle('on', p.id==='pane-'+name));
  renderAll();
  try{ history.replaceState(null,'', '#'+name); }catch(e){}
}

function updateSyncBar(){
  const st=document.getElementById('syncbar');
  if(!st) return;
  if(!SYNC.ok){
    st.className='sync err';
    st.textContent='불러오기 실패'+(SYNC.err?': '+SYNC.err:'')+' · 다시 시도해 주세요';
    return;
  }
  const d=SYNC.at;
  if(!d){
    st.className='sync';
    st.textContent='불러오는 중';
    return;
  }
  const hh=String(d.getHours()).padStart(2,'0');
  const mm=String(d.getMinutes()).padStart(2,'0');
  const ageMin=Math.floor((Date.now()-d.getTime())/60000);
  if(ageMin>=5){
    st.className='sync stale';
    st.textContent='낡은 자료 · '+ageMin+'분 전 ('+hh+':'+mm+')';
  } else {
    st.className='sync';
    st.textContent='최신 '+hh+':'+mm+' · 자동 갱신';
  }
}

function renderAll(){
  const r=RENDERERS[VIEW]||RENDERERS.home;
  r();
  updateSyncBar();
  const cnt=document.getElementById('admCount');
  if(cnt) cnt.textContent='전체 기록 '+ITEMS.length+'건';
  /* 탭 배지: 각 탭의 놓침+임박 합 (목록과 같은 단일 출처) */
  const all=taskItems(resolvedItems());
  document.querySelectorAll('.tab[data-tab]').forEach(t=>{
    const tab=t.dataset.tab;
    const badge=t.querySelector('.bg');
    if(!badge) return;
    const dataTab=DATA_TAB[tab]||tab;
    const c=countsOf(all.filter(it=>it.tab===dataTab));
    const n=c.missed+c.soon;
    badge.textContent=n?String(n):'';
    badge.hidden=!n;
  });
}

function openSettings(){
  const sh=document.getElementById('setSheet');
  if(sh) sh.classList.add('on');
  applyDesign(getDesign());
  setAdminMode(ADMIN_MODE);
}
function closeSettings(){
  const sh=document.getElementById('setSheet');
  if(sh) sh.classList.remove('on');
}

function boot(){
  applyDesign(getDesign());
  setAdminMode(false);
  document.querySelectorAll('.tab').forEach(t=>{
    t.onclick=()=>goTab(t.dataset.tab);
  });
  const openBtn=document.getElementById('openSetBtn');
  if(openBtn) openBtn.onclick=openSettings;
  const closeBtn=document.getElementById('closeSetBtn');
  if(closeBtn) closeBtn.onclick=closeSettings;
  const sh=document.getElementById('setSheet');
  if(sh) sh.onclick=(ev)=>{ if(ev.target===sh) closeSettings(); };
  document.querySelectorAll('#dsGrid .ds-opt').forEach(b=>{
    b.onclick=()=>applyDesign(b.dataset.design);
  });
  const admBtn=document.getElementById('adminToggleBtn');
  if(admBtn) admBtn.onclick=()=>setAdminMode(!ADMIN_MODE);

  const pm=document.getElementById('photoModal');
  const pmClose=document.getElementById('photoModalClose');
  if(pmClose) pmClose.onclick=()=>{ if(pm) pm.classList.remove('on'); };
  if(pm) pm.onclick=(ev)=>{ if(ev.target===pm) pm.classList.remove('on'); };

  const h=(location.hash||'').replace('#','');
  goTab(RENDERERS[h]?h:'home');
  loadItems();
  setInterval(()=>{
    if(!document.hidden) loadItems({silent:true});
    else updateSyncBar();
  }, 30000);
  document.addEventListener('visibilitychange', ()=>{ if(!document.hidden) loadItems({silent:true}); });
}
document.addEventListener('DOMContentLoaded', boot);
