#!/usr/bin/env python3
import json, re, sys, time, urllib.request
_USAGE = "사용법: music_qa_wide.py [주소]\n  인자 없이 실행하면 기본 주소로 음악앱 넓은 검수를 돌립니다.\n  주소 한 개를 주면 그 주소로 검수합니다.\n  -h/--help: 이 도움말만 보여주고 검수 없이 끝납니다."
if sys.argv[1:] in (["-h"], ["--help"]):
    print(_USAGE); raise SystemExit(0)
if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
    print(_USAGE, file=sys.stderr); raise SystemExit(2)
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8082"
# 261220-261: 잘못된 주소는 요청·브라우저 전에 사용법으로 끝낸다
if not re.match(r"https?://[^/\s]+", BASE):
    print(_USAGE, file=sys.stderr); raise SystemExit(2)
from playwright.sync_api import sync_playwright
results = []
def rec(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)
def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return json.load(r)
try:
    d = get("/music-app/api/chart/trending")
    items = d.get("items", [])
    ext = [i for i in items if ("멜론" in str(i.get("source","")) or "벅스" in str(i.get("source",""))) and (i.get("delta", 0) > 0 or i.get("isNew"))]
    rec("급상승 외부차트 기준", len(items) >= 5 and len(ext) == len(items), f"items={len(items)} movers={len(ext)}")
except Exception as e:
    rec("급상승 외부차트 기준", False, str(e)[:120])
def _chart_fresh_ok(d):
    # 261220-1010: 오늘 수집했는데 어제와 목록이 같다는 경고(any_old)만으로
    # 실패시키지 않는다. 최신 날짜가 실제로 오래됐거나 자료가 없을 때만 실패.
    sources = (d or {}).get("sources") or {}
    if not (d or {}).get("ok") or not sources:
        return False
    for name, limit in (("melon", 1), ("bugs", 1), ("billboard", 7)):
        src = sources.get(name) or {}
        days = src.get("days_old")
        if not isinstance(days, int) or days < 0 or days > limit or not (src.get("count") or 0):
            return False
    return True
try:
    d = get("/music-app/api/chart/freshness")
    _src = d.get("sources") or {}
    _detail = " ".join("%s %s일전 동일%s일" % (k, (_src.get(k) or {}).get("days_old"), (_src.get(k) or {}).get("unchanged_days")) for k in ("melon", "bugs", "billboard"))
    rec("차트 신선도", _chart_fresh_ok(d), f"any_old={d.get('any_old')} {_detail}")
except Exception as e:
    rec("차트 신선도", False, str(e)[:120])
BREAK_JS = """() => {
  const vw = innerWidth;
  const vis = e => { const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden'; };
  const btns = [...document.querySelectorAll('button')].filter(e=>{if(e.closest('#tabbar'))return false; if(!vis(e))return false; const r=e.getBoundingClientRect(); return r.left>=-2 && r.right<=vw+2 && r.top>=-2 && r.bottom<=innerHeight+2;});
  let overlap = [];
  for (let i=0;i<btns.length;i++) for (let j=i+1;j<btns.length;j++){
    const a=btns[i].getBoundingClientRect(), b=btns[j].getBoundingClientRect();
    const ox=Math.min(a.right,b.right)-Math.max(a.left,b.left);
    const oy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
    if (ox>4 && oy>4 && !btns[i].contains(btns[j]) && !btns[j].contains(btns[i]))
      overlap.push((btns[i].innerText||btns[i].id||'?').slice(0,14)+'<>'+(btns[j].innerText||btns[j].id||'?').slice(0,14));
  }
  const texts = [...document.querySelectorAll('#view *')].filter(e=>vis(e)&&e.children.length===0&&(e.innerText||'').trim().length>1);
  let vertical=[], clipped=[];
  for (const e of texts){
    const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    if (s.writingMode && s.writingMode!=='horizontal-tb') vertical.push(e.innerText.slice(0,14));
    else if (r.width<18 && r.height>r.width*2.2 && e.innerText.trim().length>2) vertical.push(e.innerText.slice(0,14));
    if (e.scrollWidth > e.clientWidth+2 && r.right>vw+2) clipped.push(e.innerText.slice(0,14));
  }
  const rows=[...document.querySelectorAll('#view .row')].filter(vis).slice(0,30);
  const lefts=rows.map(e=>Math.round(e.getBoundingClientRect().left));
  return {vw, scrollW:document.documentElement.scrollWidth, btns:btns.length,
    overlap:overlap.slice(0,5), overlapN:overlap.length,
    vertical:vertical.slice(0,5), verticalN:vertical.length,
    clipped:clipped.slice(0,5), clippedN:clipped.length,
    rows:rows.length, alignSpread: lefts.length? Math.max(...lefts)-Math.min(...lefts) : 0,
    text:(document.getElementById('view')?.innerText||'').slice(0,4000)};
}"""
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width":390,"height":844}, has_touch=True, is_mobile=True)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    t0 = time.time()
    resp = page.goto(BASE + "/music-app", wait_until="domcontentloaded", timeout=30000)
    load_s = time.time() - t0  # 261219-MQA2 muse_4: 고정 대기 2.5초를 로딩 시간에 넣지 않는다
    page.wait_for_timeout(2500)
    rec("앱 로딩", resp and resp.status == 200, f"status={resp.status if resp else None} load={load_s:.1f}s")
    rec("로딩 속도 6초 안", load_s < 6, f"{load_s:.1f}s")
    page.evaluate("document.getElementById('mwObSkip')?.click()")
    page.wait_for_timeout(600)
    tabs = page.evaluate("[...document.querySelectorAll('#tabbar [data-tab]')].map(e=>e.dataset.tab)")
    rec("탭 버튼 존재", len(tabs) >= 6, f"tabs={tabs}")
    nas_hits, breakage = [], {}
    for mode in ["light", "dark"]:
        page.evaluate(f"() => {{ document.documentElement.dataset.theme='{mode}'; document.body.classList.toggle('dark', '{mode}'==='dark'); }}")
        for tab in tabs:
            page.evaluate(f"document.querySelector('#tabbar [data-tab=\"{tab}\"]')?.click()")
            page.wait_for_timeout(1800)
            m = page.evaluate(BREAK_JS)
            bad = []
            if m["scrollW"] > m["vw"] + 1: bad.append(f"가로넘침 {m['scrollW']}>{m['vw']}")
            if m["overlapN"]: bad.append(f"버튼겹침 {m['overlapN']}건 {m['overlap']}")
            if m["verticalN"]: bad.append(f"세로글자 {m['verticalN']}건 {m['vertical']}")
            if m["clippedN"]: bad.append(f"글자잘림 {m['clippedN']}건 {m['clipped']}")
            if m["alignSpread"] > 24: bad.append(f"정렬어긋남 {m['alignSpread']}px")
            if bad: breakage[f"{mode}/{tab}"] = "; ".join(bad)
            if "NAS" in m["text"] or "오프라인 보관" in m["text"]: nas_hits.append(f"{mode}/{tab}")
    rec("화면 깨짐 없음(밝음·어둠 전 탭)", not breakage and len(tabs) >= 6,  # 261220-1826A: 탭 0개면 검사한 화면이 없어 통과 아님
         "깨짐 0곳" if not breakage else str(breakage)[:300])
    rec("NAS·오프라인 표시 없음", not nas_hits and len(tabs) >= 6, f"hits={nas_hits}")
    page.evaluate("document.querySelector('#tabbar [data-tab=\"video\"]')?.click() || document.querySelector('#tabbar [data-tab=\"playlist\"]')?.click()")
    page.wait_for_timeout(3500)
    binge_home = page.evaluate("(document.getElementById('view')?.innerText.match(/정주행/g)||[]).length")
    page.evaluate("() => { const b=[...document.querySelectorAll('button')].find(e=>e.innerText.trim()==='공연 영상'); b && b.click(); }")
    page.wait_for_timeout(1500)
    page.evaluate("() => { const v=document.getElementById('view'); if(v) v.scrollTop = v.scrollHeight; window.scrollTo(0, document.body.scrollHeight); }")
    page.wait_for_timeout(800)
    vid = page.evaluate("""() => { const t=document.getElementById('view')?.innerText||'';
      return {binge:(t.match(/정주행/g)||[]).length, mama:t.includes('마마'),
        rows:document.querySelectorAll('#view .row').length,
        playBtns:document.querySelectorAll('#view [data-act*="play"], #view .play').length}; }""")
    rec("영상 탭 목록·재생 버튼", vid["rows"] > 0 and vid["playBtns"] > 0, str(vid))
    rec("프로그램 정주행 진입", max(vid["binge"], binge_home) >= 1, f"정주행 문구 홈 {binge_home}곳 목록 {vid['binge']}곳")
    rec("마마 진입", vid["mama"], f"mama={vid['mama']}")
    page.evaluate("document.getElementById('setBtn')?.click()")
    page.wait_for_timeout(800)
    opened = page.evaluate("""() => { const b=[...document.querySelectorAll('button')].find(e=>e.innerText.includes('테마 고르기'));
      if(b){b.click(); return true;} return false; }""")
    page.wait_for_timeout(700)
    theme = page.evaluate("""() => { const t=document.body.innerText;
      return {apple:t.includes('애플뮤직풍'), suno:t.includes('수노풍'), melon:t.includes('멜론풍')}; }""")
    rec("플레이어 테마 3종 비교 팝업", opened and all(theme.values()), f"opened={opened} {theme}")
    page.evaluate("document.getElementById('pthemeClose')?.click()"); page.wait_for_timeout(300)
    page.evaluate("document.querySelector('#tabbar [data-tab=\"home\"]')?.click()")
    page.wait_for_timeout(1500)
    clean = page.evaluate("""() => { const t=document.getElementById('view')?.innerText||'';
      return {viewLen:t.trim().length, internal:(t.match(/가수확인필요|NAS|오프라인 보관/g)||[]).length,
        deco:(t.match(/【|】|클린버전/g)||[]).length}; }""")
    rec("제목·태그 내부표시 없음", clean["internal"] == 0 and clean.get("viewLen", 0) >= 20,  # 261220-1826A: 빈 화면은 통과 근거 아님
         str(clean))
    # 261219-1109 검수 오류 패턴: 바로 듣기에 영상 꼬리말·뉴스성 제목이 섞이면 실패
    BAD_TITLE_KEYWORDS = ["수트댄스", "Suit Dance", "Performance", "퍼포먼스",
                          "예매 관심", "관심 속", "케이팝 트렌드", "KPOP Trend", "하이라이트", "한도초과", "직캠", "Fancam", "티저", "Teaser",
                          "속보", "화제", "근황", "실시간 검색", "검색어 순위",
                          "모아보기", "몰아보기", "됐다며", "비주얼 쇼크", "관심도"]
    quick = page.evaluate("""() => document.querySelector('.quick-list')?.innerText || ''""")
    bad_hits = [k for k in BAD_TITLE_KEYWORDS if k.lower() in quick.lower()]
    rec("바로듣기 제목 오염 없음", bool(quick.strip()) and not bad_hits,  # 261220-1826A: 바로듣기 목록이 없으면 통과 아님
         f"hits={bad_hits} quick={quick[:120]!r}")
    t1 = time.time()
    page.evaluate("() => { const e=document.querySelector('#view [data-act=\"play\"]'); e && e.click(); }")
    play_s = None
    for _ in range(24):
        page.wait_for_timeout(250)
        st = page.evaluate("""() => { const a=document.getElementById('aud'), b=document.getElementById('audB');
          const pk=[a,b].find(x=>x&&x.src&&!x.src.startsWith('data:'));
          return pk? {src:1, rs:pk.readyState} : {src:0}; }""")
        if st.get("src") and st.get("rs", 0) >= 2:
            play_s = time.time() - t1; break
    rec("재생 시작 속도 6초 안", play_s is not None and play_s < 6, f"{play_s:.1f}s" if play_s else "재생 자리 못 찾음")
    # 검수 패턴: 아래 탭 잘림 / 곡 준비 팝업 안 사라짐 / 출처 코드(MBC231216) 제목 노출
    tabclip = page.evaluate("""() => { const bar=document.getElementById('tabbar'); if(!bar) return {ok:false,why:'no tabbar'};
      const r=bar.getBoundingClientRect();
      const btns=[...bar.querySelectorAll('button')].map(b=>b.getBoundingClientRect());
      return {ok: r.bottom<=innerHeight+1 && btns.every(b=>b.bottom<=innerHeight+1 && b.height>=44),
              bottom:r.bottom, ih:innerHeight, minBtnH:Math.min(...btns.map(b=>b.height))}; }""")
    rec("아래 탭 잘림 없음", bool(tabclip.get("ok")), str(tabclip))

    # 261231-02 검수 패턴: 하단탭 불투명/겹침 + 디자인스튜디오 테마 적용·새로고침 유지
    tabopaque = page.evaluate("""() => { const bar=document.getElementById("tabbar"); if(!bar) return {ok:false,why:"no tabbar"};
      const cs=getComputedStyle(bar), r=bar.getBoundingClientRect();
      const m=String(cs.backgroundColor).match(/rgba?[(]([^)]+)[)]/); const parts=m?m[1].split(",").map(x=>parseFloat(x)):[];
      const alpha=parts.length>3?parts[3]:1;
      const hit=document.elementFromPoint(r.left+r.width/2, r.top+r.height/2);
      const view=document.getElementById("view"); const pad=view?parseFloat(getComputedStyle(view).paddingBottom):0;
      return {ok: alpha>=0.99 && parseFloat(cs.opacity)>=0.99 && !!(hit&&bar.contains(hit)) && pad>=r.height,
              bg:cs.backgroundColor, alpha, opacity:cs.opacity, hitInTab:!!(hit&&bar.contains(hit)), pad, tabH:r.height}; }""")
    rec("하단탭 불투명·겹침 없음", bool(tabopaque.get("ok")), str(tabopaque))
    theme_apply = {}
    try:
        page.evaluate("() => window.MWThemePicker && MWThemePicker.open()")
        page.wait_for_timeout(700)
        page.locator("button[data-mw-key=p-sunset]").first.click()
        page.wait_for_timeout(500)
        page.locator("#mwTpApply").click()
        page.wait_for_timeout(500)
        theme_apply = page.evaluate("""() => ({tp:document.documentElement.getAttribute("data-tp-theme"),
          accent:document.documentElement.getAttribute("data-tp-accent"),
          accentVar:getComputedStyle(document.documentElement).getPropertyValue("--accent").trim(),
          saved:!!localStorage.getItem("mw_theme_v3_app:/music")})""")
        page.reload(wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2500)
        theme_apply["afterReload"] = page.evaluate("document.documentElement.getAttribute('data-tp-theme')")
    except Exception as e:
        theme_apply = {"error": str(e)[:160]}
    rec("디자인스튜디오 자몽노을 적용·유지",
        theme_apply.get("tp") == "cozy-host-cream" and theme_apply.get("accent") == "coral"
        and theme_apply.get("accentVar", "").upper() == "#FF385C" and theme_apply.get("afterReload") == "cozy-host-cream",
        str(theme_apply))
    page.wait_for_timeout(4000)
    pop = page.evaluate("() => { const p=document.getElementById('mwWaitPop'); return p? getComputedStyle(p).display : 'none'; }")
    rec("곡 준비 팝업 자동 사라짐", pop == "none", f"display={pop}")
    srccode = page.evaluate("""() => { const t=document.getElementById('view')?.innerText||'';
      const titles=[...document.querySelectorAll('#view .title, #view .row b')].map(e=>e.innerText).join(' ');
      return (titles.match(/\\b(MBC|KBS2?|SBS|Mnet|JTBC|tvN|EBS)\\d{6}\\b/gi)||[]).length; }""")
    rec("제목 출처 코드 없음", srccode == 0, f"hits={srccode}")
    rec("JS 에러 0건", not errs, f"errors={errs[:3]}")
    b.close()
passed = sum(1 for _, ok, _ in results if ok)
print(f"RESULT {passed}/{len(results)} PASS")
sys.exit(0 if passed == len(results) else 1)
