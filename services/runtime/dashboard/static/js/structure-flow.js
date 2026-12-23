(function(){
 if(document.querySelector('.structure-flow'))return;
 var icons={
  collect:'<svg viewBox="0 0 24 24"><path d="M12 3v10m0 0l-4-4m4 4l4-4M4 17v3h16v-3"/></svg>',
  clean:'<svg viewBox="0 0 24 24"><path d="M4 5h16l-6 7v6l-4 2v-8L4 5z"/></svg>',
  judge:'<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>',
  save:'<svg viewBox="0 0 24 24"><path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6"/></svg>',
  screen:'<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="12" rx="2"/><path d="M9 21h6"/></svg>',
  review:'<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 1 0 3-6.2M4 4v5h5"/></svg>'};
 var nodes=[
  ['collect','수집','뉴스·시세·건강','뉴스'],
  ['clean','정제','중복·노이즈 제거','뉴스'],
  ['judge','판정','핵심·투자 판단','투자'],
  ['save','저장','기록 한곳에','작업'],
  ['screen','화면','아침 한 장','홈'],
  ['review','복기','다음 판단으로','투자']];
 var box=document.createElement('section');box.className='structure-flow';
 var folded=localStorage.getItem('structureFlowFold')==='1';
 box.innerHTML='<button class="sf-fold" type="button">'+(folded?'펼치기':'접기')+'</button>'+
  '<h2>오늘 흐름</h2><p>수집부터 복기까지 한 흐름으로 이어져요. 그림을 누르면 그 자리로 이동해요.</p>'+
  '<div class="sf-body" '+(folded?'hidden':'')+'><div class="sf-row">'+
  nodes.map(function(n,i){return (i?'<span class="sf-arrow">→</span>':'')+
   '<button class="sf-node" type="button" data-go="'+n[3]+'">'+icons[n[0]]+'<b>'+n[1]+'</b><span>'+n[2]+'</span></button>';}).join('')+
  '</div><div class="sf-loop">복기 기록이 다음 수집과 판정을 좋게 만들어요</div>'+
  '<div class="sf-strip">'+
  '<div class="sf-chip"><b>아침 한 장</b>뉴스·투자·할 일·건강</div>'+
  '<div class="sf-chip"><b>막힌 일</b>협업 화면에서 확인</div>'+
  '<div class="sf-chip"><b>품질 숫자</b>미분류·중복·요약·실패</div>'+
  '<div class="sf-chip"><b>워치 상태</b>작업 중·대기·막힌 일</div>'+
  '</div></div>';
 box.querySelector('.sf-fold').addEventListener('click',function(){
  var b=box.querySelector('.sf-body');var h=!b.hidden;b.hidden=h;
  this.textContent=h?'펼치기':'접기';localStorage.setItem('structureFlowFold',h?'1':'0');});
 box.querySelectorAll('.sf-node').forEach(function(el){
  el.addEventListener('click',function(){
   var go=el.getAttribute('data-go');
   var btn=[].slice.call(document.querySelectorAll('button,a')).find(function(x){return x.textContent.trim()===go;});
   if(btn){btn.click();window.scrollTo({top:0,behavior:'smooth'});}
   else if(location.pathname.indexOf('collab')>-1){location.href='/';}
  });});
 var anchor=document.querySelector('.morning-summary,main,.container,body');
 if(anchor&&anchor!==document.body&&anchor.parentNode){anchor.parentNode.insertBefore(box,anchor);}
 else{document.body.insertBefore(box,document.body.firstChild);}
})();
