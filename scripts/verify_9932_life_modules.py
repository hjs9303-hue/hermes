#!/usr/bin/env python3
"""261217-9932 생활앱 탭·모듈 로더 검사 (완료 게이트용).

실제로 화면이 쓰는 길로 확인한다(가짜 값 대신 실서비스 응답).
1) /api/life-modules 가 200이고 모듈 4종이 다 있는가
2) 모듈 하나만 콕 집어도 오는가(/api/life-modules/<id>)
3) collab.html 에 생활앱 탭·화면·자원이 붙어 있는가, CSS/JS 가 200인가
4) 파이썬·자바스크립트 문법이 성립하는가
어긋나면 1, 다 맞으면 0.
"""
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
BASE = "http://127.0.0.1:8082"
NEED = ("attendance_money", "life_radar", "fitness_health", "family_apps")
bad = []


def get(path, timeout=20):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return r.status, r.read()


def main():
    try:
        code, body = get("/api/life-modules?fresh=1")
    except Exception as e:  # noqa: BLE001
        print("!! 모듈 API 응답 없음:", e)
        return 1
    if code != 200:
        bad.append("API HTTP %s" % code)
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        print("!! API 응답이 JSON 이 아님:", e)
        return 1
    ids = [str(m.get("id")) for m in (data.get("modules") or [])]
    missing = [n for n in NEED if n not in ids]
    if missing:
        bad.append("빠진 모듈 %s" % missing)
    if data.get("count") != len(ids):
        bad.append("count 불일치 %s != %s" % (data.get("count"), len(ids)))

    try:
        code, body = get("/api/life-modules/attendance_money?fresh=1")
        one = json.loads(body.decode("utf-8"))
        if code != 200 or not one.get("module", {}).get("headline"):
            bad.append("모듈 단건 응답 이상(%s)" % code)
    except Exception as e:  # noqa: BLE001
        bad.append("모듈 단건 실패: %s" % e)

    html = (DASH / "collab.html")
    text = html.read_text(encoding="utf-8") if html.is_file() else ""
    for need, label in (('data-tab="life"', "생활앱 탭"), ('id="pane-life"', "생활앱 화면"),
                        ("collab-life.css", "카드 CSS"), ("collab-life.js", "카드 JS")):
        if need not in text:
            bad.append("%s 없음" % label)
    for path in ("/static/css/collab-life.css", "/static/js/collab-life.js", "/collab.html"):
        try:
            code, _ = get(path, timeout=10)
            if code != 200:
                bad.append("%s HTTP %s" % (path, code))
        except Exception as e:  # noqa: BLE001
            bad.append("%s 실패: %s" % (path, e))

    py_files = ["routes/life.py"] + ["life_modules/%s" % p.name
                                     for p in (DASH / "life_modules").glob("*.py")]
    for rel in py_files:
        r = subprocess.run([sys.executable, "-m", "py_compile", str(DASH / rel)],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad.append("py_compile 실패 %s: %s" % (rel, (r.stderr or "").strip()[:120]))
    for rel in ("static/js/collab-life.js", "static/js/collab.js"):
        r = subprocess.run(["node", "--check", str(DASH / rel)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            bad.append("node --check 실패 %s" % rel)

    print("모듈:", ", ".join(ids))
    if bad:
        for b in bad:
            print("!!", b)
        return 1
    print("통과 — API·단건·화면·자원·문법 모두 정상")
    return 0


if __name__ == "__main__":
    sys.exit(main())
