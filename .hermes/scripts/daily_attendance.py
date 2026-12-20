#!/usr/bin/env python3
import json, pathlib, time, urllib.request
from playwright.sync_api import sync_playwright
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

PROFILE = str(pathlib.Path.home() / "pw_profile")
SITES = [
    ("G마켓", "https://www.gmarket.co.kr/n/smilehome", "출첵"),
    ("칠성몰", "https://mall.lottechilsung.co.kr/daily-check", "출석"),
    ("알리익스프레스", "https://www.aliexpress.com/p/coin-pc-index/index.html", "받기"),
    ("셰프애찬", "https://www.chefechan.com/Board/newDetail/4337", "출석"),
    ("푸드엔", "https://www.fooden.com/shop/attend_list.php", "출석"),
    ("현대Hmall", "https://www.hmall.com/md/eva/evntView?evntNo=00078365", "출석"),
    ("꿈꾸는달팽이", "https://ggumdalmall.com/attend/stamp.html", "출석"),
    ("프로쉬몰", "https://m.frosch.co.kr/attend/stamp.html", "출석"),
    ("크린랩몰", "https://www.cleanlabmall.co.kr/ASP/Event/Attend.asp", "출석"),
    ("네이버페이", "https://point.pay.naver.com/m/main", "원"),
    ("알라딘", "https://www.aladin.co.kr/events/wevent.aspx?EventId=318854", "출석"),
    ("옥션퀴즈", "https://eventv2.auction.co.kr/event3/2022/08/0822_MaeilPlus/w_point.aspx", "퀴즈"),
]

results = []
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        PROFILE,
        executable_path="/snap/bin/chromium",
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"]
    )
    page = ctx.new_page()
    for name, url, kw in SITES:
        try:
            page.goto(url, timeout=20000, wait_until="domcontentloaded")
            time.sleep(2)
            txt = page.inner_text("body")[:1500]
            need_login = any(x in txt for x in ["로그인", "Sign in", "Login"]) and kw not in txt
            results.append({"site": name, "ok": True, "need_login": need_login, "title": page.title()[:40]})
        except Exception as e:
            results.append({"site": name, "ok": False, "error": str(e)[:80]})
    ctx.close()

out = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}
out_path = pathlib.Path.home() / ".hermes/runtime/state/daily_attendance_last.json"
out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

# Push summary to /events so Pickle updates mini-app without opening browser
req = urllib.request.Request(
    "http://127.0.0.1:8090/events",
    data=json.dumps({"from": "hermes", "to": "pickle", "type": "notice", "title": "N100 출석체크 실행 완료", "body": json.dumps(results, ensure_ascii=False)[:1200]}).encode(),
    headers={"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
)
try: urllib.request.urlopen(req, timeout=5)
except Exception: pass
print(json.dumps(out, ensure_ascii=False))
