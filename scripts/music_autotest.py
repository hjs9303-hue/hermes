#!/usr/bin/env python3
import json, re, sys
from pathlib import Path

if sys.argv[1:] in (["-h"], ["--help"]):
    print("사용법: music_autotest.py [주소]  (주소 없으면 기본 음악앱 주소로 검수)")
    raise SystemExit(0)
if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
    print("사용법: music_autotest.py [주소]", file=sys.stderr)
    raise SystemExit(2)

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8082/music-app"
# 261220-254: 잘못된 주소는 브라우저를 띄우기 전에 사용법으로 끝낸다
if not re.match(r"https?://[^/\s]+", URL):
    print("사용법: music_autotest.py [주소]", file=sys.stderr)
    raise SystemExit(2)

from playwright.sync_api import sync_playwright
REPORT_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료/2026-12-12_헤르메스_음악앱_자동검수_실행보고.md")

results = []
def rec(name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    page = context.new_page()
    console_errs = []
    page_errs = []
    page.on("console", lambda m: console_errs.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: page_errs.append(str(e)))

    # 1. 앱 로딩
    resp = page.goto(URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2000)
    # 첫 방문 취향 팝업이 뜨면 건너뛰기로 닫는다 (261219-MQA1)
    page.evaluate("""() => {
        const m=document.getElementById('mwOnboardModal');
        if(!m) return;
        const b=[...m.querySelectorAll('button')].find(x=>/건너뛰기|닫기/.test(x.textContent||''));
        if(b) b.click();
    }""")
    page.wait_for_timeout(400)
    rec("앱 로딩 (HTTP 200)", resp and resp.status == 200, f"status={resp.status if resp else None}, title={page.title()}")

    # 2. 모바일 가로 스크롤 없음
    overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    dims = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    rec("모바일 가로 스크롤 없음(390px)", not overflow, f"scrollWidth={dims[0]}, innerWidth={dims[1]}")

    # 3. 6개 탭 전환
    tab_ok = True
    tab_details = []
    for t in ["explore", "chart", "video", "ai", "mymusic", "home"]:
        btn = page.locator(f'#tabbar [data-tab="{t}"]')
        if btn.count() == 0:
            tab_ok = False
            tab_details.append(f"{t}:missing")
            continue
        btn.first.click()
        page.wait_for_timeout(350)
        tab_details.append(f"{t}:ok")
    rec("6개 탭 전환(홈·탐색·차트·영상·AI·내음악)", tab_ok, ", ".join(tab_details))

    # 4. 차트 목록 표시 (100곡)
    page.locator('#tabbar [data-tab="chart"]').first.click()
    page.wait_for_timeout(2500)
    chart_count = page.evaluate("document.querySelectorAll('#view .row').length")
    rec("차트 목록 표시", chart_count >= 100, f"rendered_rows={chart_count}")

    # 5. 홈/차트에서 실제 재생 버튼 클릭 후 오디오 확인
    page.locator('#tabbar [data-tab="home"]').first.click()
    page.wait_for_timeout(1500)
    clicked = page.evaluate("""() => {
        const playEl = [...document.querySelectorAll('#view button')].find(b => /듣기/.test(b.textContent||'') && !/섞어|전체|이어/.test(b.textContent||''))
            || document.querySelector('#view [data-act*="play"], #view .play, #view .card, #view .row');
        if (playEl) { playEl.click(); return playEl.outerHTML.slice(0, 80); }
        return '';
    }""")
    page.wait_for_timeout(4500)
    aud_state = page.evaluate("""() => {
        const a = document.getElementById('aud');
        const b = document.getElementById('audB');
        const pick = (a && a.src && !a.src.startsWith('data:')) ? a : ((b && b.src && !b.src.startsWith('data:')) ? b : (a || b));
        return {
            hasRealSrc: !!(pick && pick.src && !pick.src.startsWith('data:')),
            src: pick ? pick.src.slice(0, 80) : '',
            paused: pick ? pick.paused : true,
            currentTime: pick ? pick.currentTime : 0,
            readyState: pick ? pick.readyState : 0,
            mTitle: document.getElementById('mTitle')?.textContent || '',
            clicked: """ + json.dumps(clicked) + """
        };
    }""")
    play_ok = aud_state["mTitle"] not in ("", "재생 중인 곡 없음") and (aud_state["hasRealSrc"] or not aud_state["paused"])
    rec("노래 재생 및 오디오 요소 동작", play_ok, json.dumps(aud_state, ensure_ascii=False))

    # 6. 전체 플레이어 열기
    page.evaluate("document.getElementById('mOpen')?.click()")
    page.wait_for_timeout(500)
    full_open = page.evaluate("(() => { const f=document.getElementById('full'); if(!f) return false; const st=getComputedStyle(f); return f.classList.contains('open') || (st.display!=='none' && f.getBoundingClientRect().top < window.innerHeight); })()")
    rec("전체 플레이어 열기", full_open, f"full_open={full_open}")

    # 7. 가사 보기 전환
    lyr_ok = False
    if page.locator("#fLyricsBtn").is_visible():
        page.locator("#fLyricsBtn").click()
        page.wait_for_timeout(800)
        lyr_ok = page.evaluate("getComputedStyle(document.getElementById('fLyr')).display !== 'none'")
    rec("가사 보기 전환", lyr_ok, f"fLyr_visible={lyr_ok}")

    # 앨범 보기 복귀
    if page.locator("#fAlbumBtn").is_visible():
        page.locator("#fAlbumBtn").click()
        page.wait_for_timeout(400)

    # 8. 플레이어 제어 버튼(재생·다음·이전·좋아요)
    btns_ok = True
    btn_info = []
    for bid in ["#fPlay", "#fNext", "#fPrev", "#fLike"]:  # 261220-244: 좋아요 중복 제거
        loc = page.locator(bid)
        if loc.count() and loc.is_visible():
            loc.click()
            page.wait_for_timeout(250)
            btn_info.append(f"{bid}:ok")
        else:
            btns_ok = False
            btn_info.append(f"{bid}:hidden")
    rec("플레이어 제어 버튼(재생·다음·이전·좋아요)", btns_ok, ", ".join(btn_info))

    if page.locator("#fClose").is_visible():
        page.locator("#fClose").click()
        page.wait_for_timeout(300)

    # 9. 설정 페이지 열기/닫기
    page.locator("#setBtn").click()
    page.wait_for_timeout(500)
    set_open = page.evaluate("(() => { const v=(document.getElementById('view')?.innerText||''); return v.includes('설정') || v.includes('가사') || document.getElementById('setSheet')?.classList.contains('open'); })()")
    page.locator('#tabbar [data-tab="home"]').first.click()
    page.wait_for_timeout(250)
    rec("설정 페이지 열기/복귀", set_open, f"set_open={set_open}")

    # 10. JS 페이지 에러 0건
    # 261220-1751C: 콘솔 오류도 실패로 센다
    rec("JS 페이지 에러 0건", len(page_errs) == 0 and len(console_errs) == 0, f"page_errs={page_errs[:3]}, console_errs={console_errs[:3]}")

    # 11~18. 오늘 고친 분야 회귀 검사 (261219-MQA1)
    page.locator('#tabbar [data-tab="home"]').first.click()
    page.wait_for_timeout(1200)
    body_text = page.evaluate("document.body.innerText || ''")
    bad_marks = [w for w in ["가수확인필요", "NAS", "오프라인"] if w in body_text]
    rec("내부 표시 없음(NAS·오프라인·가수확인필요)", not bad_marks, f"found={bad_marks}")
    overlap = page.evaluate("""() => {
        const btns=[...document.querySelectorAll('#tabbar button, #tabbar [data-tab]')].filter(e=>e.offsetParent!==null);
        let n=0;
        for(let i=0;i<btns.length;i++)for(let j=i+1;j<btns.length;j++){
            const a=btns[i].getBoundingClientRect(), b=btns[j].getBoundingClientRect();
            if(a.left<b.right-2 && b.left<a.right-2 && a.top<b.bottom-2 && b.top<a.bottom-2) n++;
        }
        return n;
    }""")
    rec("하단 탭 버튼 겹침 없음", overlap == 0, f"overlaps={overlap}")
    broken = page.evaluate("""() => {
        const imgs=[...document.querySelectorAll('#view img')].filter(i=>i.complete && i.naturalWidth===0 && i.src);
        const vert=[...document.querySelectorAll('#view *')].filter(e=>getComputedStyle(e).writingMode.startsWith('vertical')).length;
        const btns=[...document.querySelectorAll('#view button')].filter(e=>e.offsetParent!==null).length;
        return {broken: imgs.length, vertical: vert, buttons: btns};
    }""")
    rec("화면 깨짐 없음(깨진 이미지·세로표기·버튼)", broken["broken"] == 0 and broken["vertical"] == 0 and broken["buttons"] >= 5, str(broken))
    contrast = page.evaluate("""() => {
        const cs=getComputedStyle(document.body);
        return {color: cs.color, bg: cs.backgroundColor};
    }""")
    rec("글자·배경 색 구분(대비 기본)", contrast["color"] != contrast["bg"], str(contrast))
    rate = page.evaluate("""() => {
        const a=document.getElementById('aud')||document.getElementById('audB');
        if(!a) return -1;
        a.playbackRate=1.25; const v=a.playbackRate; a.playbackRate=1; return v;
    }""")
    rec("재생 속도 조절", rate == 1.25, f"playbackRate={rate}")
    idx = body_text.find("급상승")
    seg = body_text[idx:idx+300] if idx >= 0 else ""
    # 261220-1751C: 급상승 구역 자체가 없으면 통과로 치지 않는다
    rec("급상승에 개인목록 안 섞임", idx >= 0 and "개인" not in seg and "내 목록" not in seg, f"급상승구역={'있음' if idx>=0 else '홈에 없음'}")
    dirty = [w for w in ["[Official", "(Official", "Official MV]", "가수확인필요"] if w in body_text]
    rec("제목·태그 깔끔함(공식표기 장식 없음)", not dirty, f"found={dirty}")
    horiz = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    rec("검사 끝 가로 넘침 0", horiz[0] <= horiz[1], f"scrollWidth={horiz[0]}, innerWidth={horiz[1]}")

    browser.close()

passed = sum(1 for r in results if r["ok"])
total = len(results)
md = [
    f"# 🎵 음악앱(MuseWave) 자동 검수 실행 보고",
    f"- 대상: `{URL}`",
    f"- 결과: **{passed} / {total} PASS**",
    "",
    "| 항목 | 결과 | 세부 내용 |",
    "| --- | --- | --- |",
]
for r in results:
    md.append(f"| {r['name']} | {'✅ PASS' if r['ok'] else '❌ FAIL'} | {r['detail']} |")

REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
REPORT_PATH.write_text("\n".join(md) + "\n", encoding="utf-8")
print(f"REPORT_SAVED:{REPORT_PATH}")
sys.exit(0 if passed == total else 1)

