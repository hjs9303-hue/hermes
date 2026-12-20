<script>
/* 261213-155 (keyring_3): 거시 이벤트 매크로 일정 카드 — macro_calendar.json */
(function(){
  function el(id){ return document.getElementById(id); }
  function esc(s){ return String(s == null ? "" : s).replace(/[&<>"]/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function dday(v){
    if(v === 0) return "오늘";
    return v > 0 ? "D-" + v : "D+" + Math.abs(v);
  }
  function tone(v){
    if(v === 0) return "#f87171";
    if(v > 0 && v <= 7) return "#fbbf24";
    return "#94a3b8";
  }
  function mmdd(d){
    var p = String(d || "").split("-");
    if(p.length !== 3) return String(d || "");
    var thisYear = String(new Date().getFullYear());
    var y = (p[0] !== thisYear) ? (p[0] + "년 ") : "";
    return y + Number(p[1]) + "월 " + Number(p[2]) + "일";
  }
  function row(it, dim){
    var h = '<div style="display:flex; gap:10px; align-items:flex-start; padding:7px 9px; margin-bottom:6px; background:rgba(0,0,0,0.22); border-radius:8px;">';
    h += '<div style="flex:0 0 52px; font-weight:800; font-size:0.82rem; color:' + (dim ? "#94a3b8" : tone(it.d_day)) + ';">' + esc(dday(it.d_day)) + '</div>';
    h += '<div style="flex:1; min-width:0;">';
    h += '<div style="font-size:0.8rem; color:' + (dim ? "#94a3b8" : "#e2e8f0") + '; line-height:1.45; word-break:keep-all;">' + esc(it.text) + '</div>';
    h += '<div style="font-size:0.7rem; color:var(--text-muted); margin-top:2px;">' + esc(mmdd(it.date)) + (it.time ? " " + esc(it.time) : "") + " · " + esc((it.kinds || []).join("·")) + '</div>';
    h += '</div></div>';
    return h;
  }
  function render(d){
    var card = el("home-macro-calendar-card"), body = el("macro-cal-body"), badge = el("macro-cal-badge");
    if(!card || !body) return;
    if(!d || d.ok === false){ card.style.display = "block"; body.textContent = (d && d.error) || "일정을 불러오지 못했어요"; return; }
    var up = (d.upcoming || []).filter(function(x){ return x.bucket !== "far"; });
    var far = (d.upcoming || []).filter(function(x){ return x.bucket === "far"; });
    var past = d.past || [];
    card.style.display = "block";
    if(badge) badge.textContent = "기준 " + String(d.generated_at || "").slice(0, 10);
    if(!up.length && !far.length){
      body.innerHTML = '<div style="color:var(--text-sub);">앞으로 잡힌 일정이 아직 없습니다.</div>';
    } else {
      var h = "";
      up.forEach(function(it){ h += row(it, false); });
      body.innerHTML = h || '<div style="color:var(--text-sub);">앞으로 잡힌 일정이 아직 없습니다.</div>';
      if(far.length){
        body.innerHTML += '<div style="margin-top:8px; font-size:0.74rem; color:var(--text-muted); line-height:1.7;">'
          + far.map(function(it){ return esc(mmdd(it.date)) + " · " + esc((it.kinds || []).join("·")); }).join('<br>') + '</div>';
      }
    }
    var wrap = el("macro-cal-past-wrap"), pb = el("macro-cal-past");
    if(wrap && pb){
      if(past.length){
        pb.innerHTML = past.map(function(it){ return row(it, true); }).join("");
        wrap.style.display = "block";
      } else { wrap.style.display = "none"; }
    }
  }
  function load(){
    if(!el("home-macro-calendar-card")) return;
    fetch("/macro_calendar.json", {cache: "no-store"})
      .then(function(r){ if(!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(render)
      .catch(function(){ var b = el("macro-cal-body"); if(b) b.textContent = "일정을 불러오지 못했어요"; });
  }
  if(document.readyState === "loading") document.addEventListener("DOMContentLoaded", load);
  else load();
  /* 홈 새로고침 버튼과 같은 흐름에서 다시 읽는다. */
  var prevRefresh = window.refreshOverview;
  if(typeof prevRefresh === "function"){
    window.refreshOverview = function(){ var r = prevRefresh.apply(this, arguments); try{ load(); }catch(_){} return r; };
  }
})();
</script>
