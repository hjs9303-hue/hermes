<script>
/* 261212-123: 투자탭 채널 필터 — 적중률 표를 고른 채널만 남깁니다. */
(function(){
  var TRACKED = ["자산제곱", "지텐", "차분남", "코봉"];
  function paint(box){
    box.querySelectorAll("[data-ca-pick]").forEach(function(b){
      b.classList.toggle("active", b.getAttribute("data-ca-pick") === (window.__caPickedChannel || "all"));
    });
  }
  function boot(){
    var box = document.getElementById("ca-channel-pills");
    if (!box || box.dataset.ready) return;
    box.dataset.ready = "1";
    window.__caPickedChannel = window.__caPickedChannel || "all";
    box.innerHTML = '<span style="font-size:0.78rem; color:var(--text-muted); align-self:center;">채널 필터</span>'
      + '<button type="button" class="pill-btn active" data-ca-pick="all" style="padding:5px 12px; font-size:0.8rem; white-space:nowrap;">전체</button>'
      + TRACKED.map(function(n){
          return '<button type="button" class="pill-btn" data-ca-pick="' + n + '" style="padding:5px 12px; font-size:0.8rem; white-space:nowrap;">' + n + '</button>';
        }).join("");
    box.addEventListener("click", function(ev){
      var b = ev.target.closest("[data-ca-pick]");
      if (!b) return;
      window.__caPickedChannel = b.getAttribute("data-ca-pick");
      paint(box);
      if (window.__caData && window.__caRender) window.__caRender(window.__caData);
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
</script>
