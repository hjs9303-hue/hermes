#!/usr/bin/env python3
"""261217-9921 — 병목 화면 두 장에 '전후 체감 통계'와 '닫은 프로젝트 패치노트 타임라인'을 붙인다.

- bottleneck.html      : 전후 카드 6개 + 기준/지금 막대 + 24시간 추세 + 패치노트 타임라인
- bottleneck_board.html: 숫자 4개 아래에 '지금 vs 그때' 3줄 요약

두 화면 모두 before_after_data.json / patchnote_timeline.json 을 그대로 읽는다(새 API 없음,
서버 재시작 없음). 여러 번 돌려도 안전하고, 먼저 .bak 을 남긴다.
"""
import os
import shutil
import sys
from datetime import datetime

TS = datetime.now().strftime("%Y%m%d_%H%M%S")
D = os.path.expanduser("~/.hermes/services/runtime/dashboard")
BH = os.path.join(D, "bottleneck.html")
BB = os.path.join(D, "bottleneck_board.html")

CSS = """
/* ---- 261217-9921 전후 체감 · 패치노트 타임라인 ---- */
.sub,.mut{color:#5b6b7b}
/* 261217-9921: 소통메모·대기 목록·측정방법의 긴 낱자가 폰 화면을 밀어내던 것(기존 결함)을 함께 고정 */
.memo-item,.memo-item div,.memo-item .t,.pending li,.method,#sources,.flow-step,.flow-net{overflow-wrap:anywhere;min-width:0}
.flow-arrow{color:#5b6b7b}
.memo-item .t{color:#5b6b7b}
.ba-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:10px}
.ba-card{background:#f7fafd;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;min-width:0}
.ba-card .k{font-size:.8rem;color:#4b5b6b;font-weight:600}
.ba-card .v{font-size:1.5rem;font-weight:700;line-height:1.2;margin:2px 0;font-variant-numeric:tabular-nums;color:#1f2d3a}
.ba-card .d{font-size:.76rem;color:#4b5b6b;line-height:1.4;overflow-wrap:anywhere}
.ba-card .s{font-size:.7rem;color:#4b5b6b;margin-top:5px;border-top:1px solid #e6ecf3;padding-top:4px;overflow-wrap:anywhere}
.ba-cnt{font-size:.72rem;color:#4b5b6b;margin-left:3px}
.ba-delta{font-size:.75rem;font-weight:700;margin-left:4px;white-space:nowrap}
.ba-delta.good{color:#12703f}
.ba-delta.bad{color:#a8261b}
.ba-delta.none{color:#4b5b6b;font-weight:600;white-space:normal}
.ba-legend{display:flex;gap:14px;flex-wrap:wrap;font-size:.78rem;color:#4b5b6b;margin:0 0 8px}
.ba-legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px}
.ba-row{display:flex;align-items:center;gap:8px;margin:6px 0}
.ba-row .n{width:78px;flex:none;font-weight:600;font-size:.85rem}
.ba-row .t{flex:1;min-width:0;height:30px;background:#f2f5f9;border-radius:4px;position:relative;overflow:hidden}
.ba-row .b{position:absolute;left:0;top:0;height:12px;border-radius:3px;background:#b9c6d4}
.ba-row .c{position:absolute;left:0;top:16px;height:12px;border-radius:3px;background:#3d7ea6}
.ba-row .v{width:158px;flex:none;text-align:right;font-size:.78rem;color:#4b5b6b;font-variant-numeric:tabular-nums}
.ba-spark{width:100%;height:72px;display:block;margin-top:2px}
.tl2{position:relative;margin:4px 0 0;padding-left:14px}
.tl2:before{content:"";position:absolute;left:4px;top:6px;bottom:6px;width:2px;background:#dde5ee}
.tl2 .it{position:relative;margin:0 0 12px;min-width:0}
.tl2 .dot{position:absolute;left:-13px;top:6px;width:9px;height:9px;border-radius:50%;background:#3d7ea6;box-shadow:0 0 0 3px #fff}
.tl2 .w{font-size:.75rem;color:#4b5b6b}
.tl2 .p{font-weight:700;overflow-wrap:anywhere}
.tl2 ul{margin:3px 0;padding-left:16px;font-size:.82rem}
.tl2 li{overflow-wrap:anywhere}
.tl2 .num{font-size:.78rem;color:#4b5b6b;overflow-wrap:anywhere}
@media (max-width:520px){.ba-row .v{width:104px}.ba-row .n{width:64px}.bar-label{width:66px}.bar-val{width:132px}}
@media (prefers-color-scheme:dark){
 body{background:#11161c;color:#e6edf3}
 .card{background:#1b232d;border:1px solid #2c3844;box-shadow:none}
 .sub,.mut{color:#a9b8c6}
 .bar-track{background:#263039}
 .bar-val{color:#a9b8c6}
 .flow-step{background:#1f2831;border-color:#2c3844}
 .flow-arrow{color:#8a9aa9}
 .memo-item{background:#1a232b;border-left-color:#5b9fd6}
 .memo-item .t{color:#a9b8c6}
 .method{background:#1a232b;color:#a9b8c6}
 .flow-net{background:#161d25;border-color:#2c3844}
 .ba-card{background:#1f2831;border-color:#2c3844}
 .ba-card .k,.ba-card .d,.ba-card .s,.ba-cnt,.ba-row .v,.ba-legend,.tl2 .w,.tl2 .num{color:#a9b8c6}
 .ba-card .v{color:#e6edf3}
 .ba-delta.good{color:#6ee7a8}
 .ba-delta.bad{color:#ff9d94}
 .ba-delta.none{color:#a9b8c6}
 .ba-row .t{background:#263039}
 .ba-row .b{background:#3a4753}
 .ba-row .c{background:#5b9fd6}
 .tl2:before{background:#2c3844}
 .tl2 .dot{background:#5b9fd6;box-shadow:0 0 0 3px #1b232d}
 a{color:#7aa7ff}
 .err{background:#3a1f22;color:#ffb4ae}
}
"""

HTML_BA = """
  <div class="card" style="grid-column:1/-1">
    <h2>그때와 지금 — 전후 실측 체감 (토큰 0원)</h2>
    <div class="ba-grid" id="ba"></div>
    <div class="mut" id="ba-sub" style="margin-top:8px">읽는 중…</div>
  </div>

  <div class="card" style="grid-column:1/-1">
    <h2>단계별 대기 — 그때(기준) vs 지금</h2>
    <div class="ba-legend"><span><i style="background:#b9c6d4"></i>그때(기준)</span><span><i style="background:#3d7ea6"></i>지금</span></div>
    <div id="ba-bars"><div class="mut">읽는 중…</div></div>
    <h2 style="margin-top:14px">최근 24시간 선점 대기(분)</h2>
    <svg class="ba-spark" id="ba-spark" viewBox="0 0 100 30" preserveAspectRatio="none" role="img" aria-label="최근 24시간 선점 대기 추세"></svg>
    <div class="mut" id="ba-spark-sub">읽는 중…</div>
  </div>

  <div class="card" style="grid-column:1/-1">
    <h2>닫은 프로젝트 패치노트 타임라인</h2>
    <div class="tl2" id="ba-tl"><div class="mut">읽는 중…</div></div>
    <div class="mut" style="margin-top:6px"><a href="patchnote.html">전체 패치노트(일별 점수) →</a></div>
  </div>
"""

JS = r"""
/* ---- 261217-9921 전후 체감 · 패치노트 타임라인 (기존 화면은 그대로 두고 아래만 덧붙인다) ---- */
var BA_URL = "before_after_data.json", TL_URL = "patchnote_timeline.json";
function baNum(v, u){ return (v==null||v===""||isNaN(v)) ? "–" : ((Math.round(v*10)/10) + (u||"")); }
function baDelta(c, better){
  if(c==null||c===""||isNaN(c)) return '<span class="ba-delta none">그때 기록 없음</span>';
  if(Math.abs(c)<0.05) return '<span class="ba-delta none">■ 그대로</span>';
  var good=c>0, dir=(better==="lower"?"lower":"higher");
  var arrow = dir==="lower" ? (good?"↓":"↑") : (good?"↑":"↓");
  var word  = dir==="lower" ? (good?"줄었다":"늘었다") : (good?"늘었다":"줄었다");
  var cls = (better==="none") ? "none" : (good?"good":"bad");
  return '<span class="ba-delta '+cls+'">'+arrow+' '+baNum(Math.abs(c))+'% '+word+'</span>';
}
function renderBA(d){
  var el=document.getElementById("ba"); el.innerHTML="";
  (d.cards||[]).forEach(function(c){
    var div=document.createElement("div"); div.className="ba-card";
    var better=c.better || ({load:"lower",wait:"lower",speed:"lower",token:"higher",fail:"lower"})[c.key] || "none";
    div.innerHTML='<div class="k">'+esc(c.label)+'</div>'
      +'<div class="v">'+baNum(c.value)+'<span class="ba-cnt">'+esc(c.unit||"")+'</span>'+baDelta(c.change_pct, better)+'</div>'
      +'<div class="d">'+esc(c.detail||"")+'</div>'
      +'<div class="s">출처: '+esc(c.source||"")+'</div>';
    el.appendChild(div);
  });
  var sc=(d.reuse||{}).self_check||{};
  document.getElementById("ba-sub").textContent =
    "갱신 " + (d.updated_at||"–") + " · LLM 호출 0회(토큰 0원) · 3초 자가검문 "
    + (sc.hit_rate==null ? "기록 없음" : sc.pass+"/"+sc.total+" 통과("+sc.hit_rate+"%)")
    + " · 전(前) 값: 지시서 기준값 → 어제 → 첫 기록 순";
}
function renderBABars(g){
  var el=document.getElementById("ba-bars"); el.innerHTML="";
  if(!g||!g.length){ el.innerHTML='<div class="mut">아직 단계 기록이 없습니다.</div>'; return; }
  var maxV=Math.max.apply(null, g.map(function(s){return Math.max(s.now||0, s.before||0);}).concat([1]));
  g.forEach(function(s){
    var row=document.createElement("div"); row.className="ba-row";
    var bw=Math.max(1,((s.before||0)/maxV)*100), cw=Math.max(1,((s.now||0)/maxV)*100);
    row.innerHTML='<span class="n">'+esc(s.stage)+'</span>'
      +'<span class="t"><span class="b" style="width:'+bw.toFixed(1)+'%"></span>'
      +'<span class="c" style="width:'+cw.toFixed(1)+'%"></span></span>'
      +'<span class="v">'+baNum(s.before)+'분 → '+baNum(s.now)+'분</span>';
    el.appendChild(row);
  });
}
function renderBASpark(d){
  var svg=document.getElementById("ba-spark"), sub=document.getElementById("ba-spark-sub");
  var vals=(d.spark&&d.spark.length) ? d.spark.map(function(p){return p.v;}) : (((d.series||{}).wait)||[]);
  var pts=[], nums=[];
  vals.forEach(function(v,i){ if(v!=null && !isNaN(v)){ pts.push([i,v]); nums.push(v);} });
  if(pts.length<2){
    svg.innerHTML=""; sub.textContent="아직 24시간 추세를 그릴 만큼 기록이 쌓이지 않았습니다(5분마다 자동 갱신).";
    return;
  }
  var n=vals.length, lo=Math.min.apply(null,nums), hi=Math.max.apply(null,nums);
  var span=(hi-lo)||1;
  var d=pts.map(function(p,i){
    var x=(p[0]/(n-1))*100, y=28-((p[1]-lo)/span)*24;
    return (i?"L":"M")+x.toFixed(2)+" "+y.toFixed(2);
  }).join(" ");
  svg.innerHTML='<path d="'+d+'" fill="none" stroke="#3d7ea6" stroke-width="1.2" vector-effect="non-scaling-stroke"/>';
  var last=nums[nums.length-1];
  sub.textContent="최근 표본 "+pts.length+"개(5분 간격) · 지금 "+baNum(last)+"분 · 가장 짧음 "+baNum(lo)+"분 · 가장 김 "+baNum(hi)+"분";
}
function renderBATimeline(tl){
  var el=document.getElementById("ba-tl"); el.innerHTML="";
  var es=(tl&&tl.entries)||[];
  if(!es.length){ el.innerHTML='<div class="mut">아직 닫은 프로젝트 기록이 없습니다.</div>'; return; }
  es.slice(0,4).forEach(function(e){
    var nums=e.numbers||null, line="전후 실측 기록 없음";
    if(nums){
      var p=[];
      if(nums.claim_wait!=null) p.push("선점까지 "+baNum(nums.claim_wait)+"분(기준 107.5분)");
      if(nums.files!=null) p.push("파일 "+nums.files+"개");
      if(nums.token_rate!=null) p.push("토큰 캐시 "+baNum(nums.token_rate)+"%");
      line=p.join(" · ")||line;
    }
    var fixed=(e.fixed||[]).slice(0,2).map(function(t){return "<li>"+esc(t)+"</li>";}).join("")||"<li>기록 없음</li>";
    var links=(e.links||[]).slice(0,2).map(function(t){return "<li>"+esc(t)+"</li>";}).join("")||"<li>연계 설정 기록 없음</li>";
    var it=document.createElement("div"); it.className="it";
    it.innerHTML='<span class="dot"></span>'
      +'<div class="w">'+esc(e.date)+' · 완료 '+esc(e.count)+'건 · '+esc(e.version)+'</div>'
      +'<div class="p">'+esc(e.project)+'</div>'
      +'<ul>'+fixed+'</ul>'
      +'<div class="num">이어진 곳:</div><ul>'+links+'</ul>'
      +'<div class="num">전후: '+esc(line)+'</div>';
    el.appendChild(it);
  });
}
function loadBA(){
  Promise.all([
    fetch(BA_URL+"?t="+Date.now(),{cache:"no-store"}).then(function(r){if(!r.ok)throw new Error("전후 통계 HTTP "+r.status);return r.json();}),
    fetch(TL_URL+"?t="+Date.now(),{cache:"no-store"}).then(function(r){if(!r.ok)throw new Error("패치노트 HTTP "+r.status);return r.json();}).catch(function(){return {entries:[]};})
  ]).then(function(res){
    renderBA(res[0]); renderBABars(res[0].graph); renderBASpark(res[0]); renderBATimeline(res[1]);
  }).catch(function(e){
    document.getElementById("ba-sub").textContent="전후 통계를 읽지 못했습니다: "+e.message
      +" — 생성기: python3 ~/.hermes/scripts/before_after_stats.py";
  });
}
loadBA();
setInterval(loadBA, 60000);
"""

BB_CSS = """
.ba-mini{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin-top:12px}
.ba-mini .c{background:#fff;border-radius:10px;padding:10px;box-shadow:0 1px 4px rgba(0,0,0,.07);min-width:0}
.ba-mini .k{font-size:.78rem;color:#4b5b6b;font-weight:600}
.ba-mini .v{font-size:1.35rem;font-weight:700;color:#1f2d3a;font-variant-numeric:tabular-nums}
.ba-mini .d{font-size:.72rem;color:#4b5b6b;overflow-wrap:anywhere}
@media (prefers-color-scheme:dark){
 body{background:#11161c;color:#e6edf3}
 .card,.ba-mini .c{background:#1b232d;box-shadow:none;border:1px solid #2c3844}
 .card .l,.card .d,.card .s,.ba-mini .k,.ba-mini .d,.sub,.foot{color:#a9b8c6}
 .card .v,.card .u,.ba-mini .v{color:#e6edf3}
 a{color:#7aa7ff}
}
"""

BB_HTML = """
<h2 style="font-size:1rem;margin:16px 0 0">지금 vs 그때</h2>
<div class="ba-mini" id="ba-mini"><div class="c"><div class="k">읽는 중…</div></div></div>
<div class="foot" id="ba-mini-foot"></div>
"""

BB_JS = r"""
/* 261217-9921: 숫자 4개 아래에 '지금 vs 그때' 3줄 */
(function(){
  fetch("before_after_data.json?t="+Date.now(),{cache:"no-store"})
    .then(function(r){if(!r.ok)throw new Error("HTTP "+r.status);return r.json();})
    .then(function(d){
      var want={wait:1,token:1,fail:1}, el=document.getElementById("ba-mini");
      el.innerHTML="";
      (d.cards||[]).filter(function(c){return want[c.key];}).forEach(function(c){
        var div=document.createElement("div"); div.className="c";
        div.innerHTML='<div class="k">'+esc(c.label)+'</div><div class="v">'+(c.value==null?"–":Math.round(c.value*10)/10)+'<span style="font-size:.8rem"> '+esc(c.unit||"")+'</span></div><div class="d">'+esc(c.detail||"")+'</div>';
        el.appendChild(div);
      });
      document.getElementById("ba-mini-foot").innerHTML="갱신 "+esc(d.updated_at||"–")+" · 토큰 0원 실측 · 자세한 전후 그래프와 패치노트 타임라인은 <a href=\"bottleneck.html\">병목 대시보드</a>";
    })
    .catch(function(e){
      document.getElementById("ba-mini").innerHTML='<div class="c"><div class="k">전후 통계를 읽지 못했습니다</div><div class="d">'+esc(e.message)+'</div></div>';
    });
})();
"""


def patch(path, jobs):
    src = open(path, encoding="utf-8").read()
    if "261217-9921" in src:
        print("ALREADY_PATCHED " + os.path.basename(path))
        return 0
    for anchor, _new, _where in jobs:
        if anchor not in src:
            print("ANCHOR_MISSING %s: %r" % (os.path.basename(path), anchor[:70]))
            return 2
    bak = path + ".bak_261217_9921_" + TS
    shutil.copy2(path, bak)
    out = src
    for anchor, new, where in jobs:
        out = out.replace(anchor, (new + anchor) if where == "before" else (anchor + new), 1)
    tmp = path + ".new"
    open(tmp, "w", encoding="utf-8").write(out)
    os.replace(tmp, path)
    print("PATCHED %s bak=%s" % (os.path.basename(path), os.path.basename(bak)))
    return 0


def main():
    rc = 0
    rc |= patch(BH, [
        ("</style>", CSS, "before"),
        ('    <div id="bars"></div>\n  </div>\n', "\n" + HTML_BA.strip("\n") + "\n", "after"),
        ("load();\nsetInterval(load, REFRESH_MS);", "\n" + JS + "\n", "before"),
    ])
    rc |= patch(BB, [
        ("</style>", BB_CSS, "before"),
        ('<div class="foot" id="foot"></div>', "\n" + BB_HTML.strip("\n") + "\n", "after"),
        ("load();\nsetInterval(load, REFRESH_MS);", "\n" + BB_JS + "\n", "before"),
    ])
    return rc


if __name__ == "__main__":
    sys.exit(main())
