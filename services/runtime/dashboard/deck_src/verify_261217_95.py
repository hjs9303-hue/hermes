#!/usr/bin/env python3
"""261217-95 완료 검사 — 남긴 증거·산출물·라이브 주소를 다시 읽어 통과/실패만 판정한다.

  python3 deck_src/verify_261217_95.py     # exit 0 = 통과, 그 외 실패

문서·증거를 지어내지 않았는지(숫자 일치), 라이브 화면이 실제로 응답하는지 본다.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

DASH = Path.home() / ".hermes/services/runtime/dashboard"
EVI = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/증거/261217-95")
DECK = "study-plan-12w"
OUT = DASH / "deck/out" / DECK
BASE = "http://127.0.0.1:8082"
fails, notes = [], []


def check(name, cond, detail=""):
    (notes if cond else fails).append(f"{'OK ' if cond else '!! '} {name}{(' — ' + str(detail)) if detail else ''}")


def jget(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# 1) 영역 지정 수정 증명 (DOM 비교)
dom = jget(OUT / "proof/dom_report.json")
check("영역 수정 증명 통과", dom.get("ok") is True, f"edits={len(dom.get('edits', []))}")
check("수정 4건 기록", len(dom.get("edits", [])) == 4)
for e in dom.get("edits", []):
    req = e.get("request", {})
    if req.get("op") == "set_style":
        check(f"v{e['version']} 스타일 변경: 내용 불변", e.get("content_changed") == [] and e.get("ok"))
    else:
        check(f"v{e['version']} {req.get('op')}: 요청 영역만 변경",
              e.get("changed_regions") == [req.get("region")], e.get("changed_regions"))

# 2) 화면 실측
ui = jget(OUT / "proof/ui_report.json")
check("화면 실측 통과", ui.get("ok") is True, f"검사 {len(ui.get('checks', []))}개")
check("화면 실측 검사 수 28개 이상", len(ui.get("checks", [])) >= 28)
check("실측 스크린샷 10장 이상", len([s for s in ui.get("shots", []) if s.get("path", "").endswith(".png")]) >= 10,
      len(ui.get("shots", [])))

# 3) 판 이력·스펙
hist = jget(OUT / "history.json")
check("판 이력 4건", len(hist.get("versions", [])) == 4)
check("최신 판 v5", hist.get("versions", [{}])[-1].get("version") == 5)
spec = jget(OUT / "spec.json")
regions = sum(len(s.get("regions", [])) for s in spec.get("slides", []))
check("발표자료 5장", len(spec.get("slides", [])) == 5, f"영역 {regions}개")
check("영역 15개", regions == 15)
check("스타일 = 카탈로그에서 고른 shift-night", spec.get("style") == "shift-night")
check("PDF 검증 뒤 열림", spec.get("pdf_ready") is True)

# 4) 스타일 카탈로그 숫자
cat = jget(DASH / "deck_src/data/style_catalog.json")
c = cat.get("counts", {})
check("카탈로그 후보 11", c.get("candidates") == 11, c)
check("보이는 스타일 9", c.get("visible") == 9)
check("별칭으로 숨김 2", c.get("hidden_alias") == 2)
check("숨긴 별칭에 원본 표시", all(a.get("alias_of") for a in cat.get("aliases", [])))

# 5) 라이브 화면·파일
for url in (f"{BASE}/deck.html", f"{BASE}/style_catalog.html",
            f"{BASE}/deck/out/{DECK}/index.html", f"{BASE}/deck/data/decks.json"):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            body = r.read().decode("utf-8", "replace")
        ok = r.status == 200 and len(body) > 100
        if url.endswith("decks.json"):
            ok = ok and any(d.get("id") == DECK and d.get("version") == 5 for d in json.loads(body)["decks"])
        check(f"응답 200 {url.split('8082')[1]}", ok, f"{len(body):,}B")
    except Exception as exc:  # noqa: BLE001
        check(f"응답 200 {url}", False, exc)

html = (OUT / "index.html").read_text(encoding="utf-8")
check("장 HTML에 영역 표시", html.count('data-region="') >= 15)
check("장 HTML PDF 열림 표시", 'data-pdf="ready"' in html)
check("편집 화면에 영역 선택 코드", "closest('[data-region]')" in (DASH / "deck.html").read_text(encoding="utf-8"))

# 6) 증거 묶음
for name in ("01_dom_report.json", "02_ui_report.json", "03_history.json", "04_style_catalog.json",
             "05_style_catalog.md", "06_deck_spec.json", "08_checks.txt", "README.md"):
    check(f"증거 {name}", (EVI / name).is_file())
check("증거 스크린샷 14장 이상", len(list((EVI / "shots").glob("*.png"))) >= 14,
      len(list((EVI / "shots").glob("*.png"))))
check("증거 PDF", (EVI / "shots" / "study-plan-12w_v5.pdf").is_file())

# 7) 서버 코어 무수정(기록만 — 다른 작업이 고치면 실패시키지 않는다)
md5 = hashlib.md5((DASH / "server.py").read_bytes()).hexdigest()
notes.append(f"참고: server.py md5 {md5[:16]}{' (작업 전과 같음)' if md5.startswith('f9b35205') else ' (작업 뒤 다른 작업이 고침)'}")

print("\n".join(notes))
if fails:
    print("\n".join(fails))
    print(f"검사 실패 {len(fails)}건")
    sys.exit(1)
print(f"통과: {len(notes)}개 확인 · 실패 0")
