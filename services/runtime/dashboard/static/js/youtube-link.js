(function(){
  function add(){
    var tab=document.getElementById('tab-youtube'); if(!tab||document.getElementById('yt-link-box'))return;
    var box=document.createElement('div'); box.id='yt-link-box'; box.className='card';
    box.innerHTML='<div class="card-header"><span class="card-title">유튜브 링크로 공부 교재 만들기</span></div>'
      +'<p style="margin:8px 0">링크만 넣으면 요점을 정리하고, 시놀로지 개념 기록과 지난 교재, 관련 뉴스와 종합해 공부 교재를 만들어요.</p>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap"><input id="yt-link-input" type="url" placeholder="유튜브 링크 붙여넣기" style="flex:1;min-width:220px;padding:12px;border-radius:12px">'
      +'<button class="btn-action" id="yt-link-go" style="padding:12px 16px">교재 만들기</button></div>'
      +'<p id="yt-link-msg" style="margin:8px 0"></p>';
    var detail=document.getElementById('youtube-detail');
    if(detail) tab.insertBefore(box,detail); else tab.appendChild(box);
    document.getElementById('yt-link-go').addEventListener('click',async function(){
      var url=document.getElementById('yt-link-input').value.trim();
      var msg=document.getElementById('yt-link-msg');
      if(!url){msg.textContent='링크를 먼저 넣어 주세요.';return;}
      msg.textContent='교재 만들기를 시작했어요. 자막과 요점을 정리하고 있어요.';
      try{
        var r=await fetch('/api/action/trigger?action=youtube_textbook&url='+encodeURIComponent(url),{cache:'no-store'});
        var d=await r.json();
        msg.textContent=d.message||'시작했어요. 끝나면 교재관에서 볼 수 있어요.';
      }catch(e){msg.textContent='시작하지 못했어요. 다시 눌러 주세요.';}
    });
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',add);else add();
  setInterval(add,3000);
})();
