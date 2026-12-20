#!/usr/bin/env python3
"""261219-DASH 검증 — 팀 보드 설치형 PWA 자산이 200 이고 team.html 이 그것을 부르는지.

사용: verify_261219_dash_ok.py            실제 검사 (통과 rc0 · 실패 rc1)
      verify_261219_dash_ok.py --help     사용법만 (rc0, 검사 안 돌림)
      그 밖의 인자                        잘못된 인자 (rc2)
"""
import sys, urllib.request

USAGE = "사용: verify_261219_dash_ok.py [--help]  (인자 없이 실행하면 검사)"

BASE = "http://127.0.0.1:8082"
URLS = ["/team.html", "/manifest-team.json", "/team-sw.js", "/team-icon-192.png",
        "/team-icon-512.png", "/team-icon-180.png", "/team-maskable-512.png",
        "/static/shared/pwa-install.js"]


def main(argv):
    if argv in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if argv:
        print(USAGE)
        print("잘못된 인자: " + " ".join(argv), file=sys.stderr)
        return 2

    bad = []
    for u in URLS:
        try:
            with urllib.request.urlopen(BASE + u, timeout=8) as r:
                if r.status != 200:
                    bad.append((u, r.status))
        except Exception as e:
            bad.append((u, repr(e)[:60]))

    try:
        with urllib.request.urlopen(BASE + "/team.html", timeout=8) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        print("FAIL team.html 본문을 받지 못했어요:", repr(e)[:120])
        return 1
    for needle in ("manifest-team.json", "team-sw.js", "pwa-install.js", "team-icon-180.png"):
        if needle not in html:
            bad.append(("team.html missing " + needle, 0))

    if bad:
        print("FAIL", bad)
        return 1
    print("OK 8/8 200 + team.html links")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
