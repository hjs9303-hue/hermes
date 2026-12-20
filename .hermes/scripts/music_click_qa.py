#!/usr/bin/env python3
"""음악앱 눌러서 이동 검수 (261219-ARTMAP1).

전 탭의 카드·버튼을 실제로 눌러 보고 이동·반응을 숫자로 센다.
실패로 잡는 것: 안 눌림(가려짐·비활성), 눌렀는데 아무 반응 없음,
이동했다가 원래 탭으로 팅겨 돌아옴, 아티스트 지도 카드·함께 듣기 이름이
가수 페이지로 안 감.
사용: python3 music_click_qa.py [주소]   기본 http://127.0.0.1:8082/music-app
"""
import json, re, sys

_USAGE = "사용법: music_click_qa.py [주소]\n  인자 없이 실행하면 기본 주소로 음악앱 눌러보기 검수를 돌립니다.\n  주소 한 개를 주면 그 주소로 검수합니다.\n  -h/--help: 이 도움말만 보여주고 검수 없이 끝납니다."
if sys.argv[1:] in (["-h"], ["--help"]):
    print(_USAGE); raise SystemExit(0)
if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
    print(_USAGE, file=sys.stderr); raise SystemExit(2)
URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8082/music-app"
# 261220-248: 잘못된 주소는 브라우저를 띄우기 전에 사용법으로 끝낸다
if not re.match(r"https?://[^/\s]+", URL):
    print(_USAGE, file=sys.stderr); raise SystemExit(2)
from playwright.sync_api import sync_playwright
TABS = ["home", "explore", "chart", "video", "ai", "mymusic"]
results = []
def rec(name, ok, detail=""):
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

def state(pg):
    return pg.evaluate("""() => ({
      tab: (document.body && document.body.dataset.tab) || '',
      view: (document.getElementById('view')||{}).innerText?.slice(0,200) || '',
      sheet: !!document.querySelector('#artistSheet.open'),
      q: (document.getElementById('qInput')||{}).value || ''
    })""")

def close_popups(pg):
    pg.evaluate("""() => {
      const m=document.getElementById('mwOnboardModal');
      if(m){const b=[...m.querySelectorAll('button')].find(x=>/건너뛰기|닫기/.test(x.textContent||'')); if(b)b.click();}
      const back=document.querySelector('#artistSheet.open [data-act="artist-back"]');
      if(back) back.click();
    }""")
    pg.wait_for_timeout(350)
    try:
        if pg.evaluate("!!document.querySelector('#artistSheet.open')"):
            pg.keyboard.press("Escape"); pg.wait_for_timeout(500)
    except Exception:
        pass

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
    pg = b.new_context(viewport={"width":390,"height":844}, has_touch=True, is_mobile=True).new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    resp = pg.goto(URL, wait_until="domcontentloaded", timeout=30000)
    pg.wait_for_timeout(2500)
    close_popups(pg)
    rec("앱 로딩", resp and resp.status == 200, f"status={resp.status if resp else None}")

    # 1) 전 탭: 보이는 카드·버튼 수, 가려진 것(안 눌림) 수
    for t in TABS:
        pg.locator(f'#tabbar [data-tab="{t}"]').first.click()
        pg.wait_for_timeout(900)
        close_popups(pg)
        info = pg.evaluate("""() => {
          const els=[...document.querySelectorAll('#view button, #view [role="button"]')]
            .filter(e=>e.offsetParent!==null && e.getBoundingClientRect().width>0);
          let covered=0, disabled=0;
          for(const e of els.slice(0,60)){
            if(e.disabled){disabled++; continue;}
            const r=e.getBoundingClientRect();
            if(r.bottom<0||r.top>innerHeight-96) continue;
            const hit=document.elementFromPoint(r.left+r.width/2, Math.min(r.top+r.height/2, innerHeight-4));
            if(hit && hit!==e && !e.contains(hit) && !hit.contains(e)) covered++;
          }
          return {tab:(document.body && document.body.dataset.tab) || '', buttons:els.length, covered, disabled};
        }""")
        # 261220-1800E: 다른 탭에 머물거나 비활성 버튼이 있으면 통과로 치지 않는다
        rec(f"{t} 탭 버튼 눌림 가능", info["tab"] == t and info["buttons"] >= 3 and info["covered"] == 0 and info["disabled"] == 0,
            f"탭={info['tab']} 버튼={info['buttons']} 가려짐={info['covered']} 비활성={info['disabled']}")

    # 2) 아티스트 지도: AA070에서 사진 없는 글자 카드라 일부러 숨김.
    #    숨김이 유지되는지 확인하고, 다시 켜지면 카드 이동까지 검사한다.
    pg.locator('#tabbar [data-tab="explore"]').first.click(); pg.wait_for_timeout(900); close_popups(pg)
    cards = pg.locator('.gm7-artist:visible').count()
    relbtns = pg.locator('.gm7-relbtn:visible').count()
    if cards == 0:
        rec("아티스트 지도 숨김 유지(AA070)", relbtns == 0,
            f"카드={cards} 함께듣기={relbtns} (사진 자료 생기면 다시 켜요)")
    else:
        rec("아티스트 지도 카드·함께 듣기 이름 있음", cards >= 12 and relbtns >= 36,
            f"카드={cards} 함께듣기={relbtns}")
        before = state(pg)
        pg.locator('.gm7-artist:visible').first.scroll_into_view_if_needed()
        pg.locator('.gm7-artist:visible .gm7-name').first.click()
        opened = False
        for _ in range(30):
            pg.wait_for_timeout(400)
            if state(pg)["sheet"]:
                opened = True; break
        after = state(pg)
        rec("아티스트 지도 카드 눌러 가수 페이지 이동", opened,
            f"전탭={before['tab']} 후탭={after['tab']} 가수페이지={after['sheet']} 검색어={after['q']}")
        close_popups(pg); pg.wait_for_timeout(500)
        # 3) 함께 듣기 이름 -> 그 가수 페이지 (팅겨 돌아오지 않음)
        pg.locator('#tabbar [data-tab="explore"]').first.click(); pg.wait_for_timeout(900); close_popups(pg)
        rel = pg.locator('.gm7-relbtn:visible').first
        rel_name = rel.get_attribute("data-gm7-artist") or ""
        rel.scroll_into_view_if_needed(); rel.click()
        opened = False
        for _ in range(30):
            pg.wait_for_timeout(400)
            if state(pg)["sheet"]:
                opened = True; break
        sheet_text = pg.evaluate("(document.getElementById('artistSheet')||{}).innerText?.slice(0,120)||''")
        rec("함께 듣기 이름 눌러 가수 페이지 이동", opened,
            f"이름={rel_name} 가수페이지={opened} 내용={sheet_text[:60]!r}")
        close_popups(pg); pg.wait_for_timeout(500)

    # 4) 상황별 라디오 카드 -> 검색으로 이동하고 팅겨 돌아오지 않음
    pg.locator('#tabbar [data-tab="explore"]').first.click(); pg.wait_for_timeout(900); close_popups(pg)
    radio_cards = pg.locator('.gm7-card:visible').count()
    rec("상황별 라디오 카드 있음", radio_cards >= 1, f"카드={radio_cards}")
    if radio_cards == 0:
        rec("라디오 카드 눌러 검색 이동·안 팅김", False, "라디오 카드=0이라 누를 수 없음")
        bounce = 0
        for t_ in TABS:
            try:
                pg.locator(f'#tabbar [data-tab="{t_}"]').first.click(timeout=5000); pg.wait_for_timeout(700); close_popups(pg)
                if state(pg)["tab"] != t_: bounce += 1
            except Exception: bounce += 1
        rec("전 탭 이동 후 안 팅김", bounce == 0, f"팅김={bounce}/{len(TABS)}")
        rec("페이지 오류 0건", len(errs) == 0, f"errors={errs[:3]}")
        b.close()
        passed = sum(1 for r in results if r["ok"])
        print(json.dumps({"passed": passed, "total": len(results)}, ensure_ascii=False))
        sys.exit(0 if passed == len(results) else 1)
    pg.locator('.gm7-card:visible').first.scroll_into_view_if_needed()
    pg.locator('.gm7-card:visible').first.click()
    pg.wait_for_timeout(1200)
    mid = state(pg)
    pg.wait_for_timeout(2000)
    end = state(pg)
    rec("라디오 카드 눌러 검색 이동·안 팅김", mid["tab"] == "search" and end["tab"] == "search",
        f"직후탭={mid['tab']} 2초뒤탭={end['tab']} 검색어={end['q']}")

    # 5) 탭 이동이 팅겨 돌아오지 않음
    bounce = 0
    for t in TABS:
        pg.locator(f'#tabbar [data-tab="{t}"]').first.click(); pg.wait_for_timeout(700); close_popups(pg)
        if state(pg)["tab"] != t:
            bounce += 1
    rec("전 탭 이동 후 안 팅김", bounce == 0, f"팅김={bounce}/{len(TABS)}")
    rec("페이지 오류 0건", len(errs) == 0, f"errors={errs[:3]}")
    b.close()

passed = sum(1 for r in results if r["ok"])
print(json.dumps({"passed": passed, "total": len(results)}, ensure_ascii=False))
sys.exit(0 if passed == len(results) else 1)
