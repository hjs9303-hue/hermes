<script>
(function(){
  var KEY="investChecklist261213159";
  function load(){ try{return JSON.parse(localStorage.getItem(KEY)||"{}");}catch(e){return {};} }
  function save(v){ try{localStorage.setItem(KEY,JSON.stringify(v));}catch(e){} }
  function init(){
    var boxes=document.querySelectorAll("[data-invest-check]");
    if(!boxes.length) return;
    var state=load(), done=0;
    boxes.forEach(function(b){
      b.checked=!!state[b.getAttribute("data-invest-check")];
      if(b.checked) done++;
      b.addEventListener("change",function(){
        var v=load(); v[b.getAttribute("data-invest-check")]=b.checked; save(v); badge();
      });
    });
    function badge(){
      var el=document.getElementById("invest-checklist-badge"); if(!el) return;
      var v=load(), d=0; boxes.forEach(function(b){ if(v[b.getAttribute("data-invest-check")]) d++; });
      el.textContent=d+" / "+boxes.length+" 체크 · 이 기기에 저장";
    }
    badge();
    var r=document.getElementById("invest-checklist-reset");
    if(r) r.addEventListener("click",function(){ save({}); boxes.forEach(function(b){b.checked=false;}); badge(); });
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",init); else init();
})();
</script>
<script id="muse2-ios-no-zoom">document.addEventListener('gesturestart',function(e){e.preventDefault()},{passive:false});document.addEventListener('gesturechange',function(e){e.preventDefault()},{passive:false});</script><script id="data-freshness-js">
