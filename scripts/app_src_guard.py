#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""app_src_guard.py — 앱 정본(src)과 라이브 합본이 어긋났는지 한눈에 본다.

규칙(지우님 2026-12-17 12:36): 모든 앱은 모듈화 → 테스트페이지 → 검수 → 라이브 반영.
라이브 직접 수정 금지. 이 검사기는 라이브를 건드리지 않고 '정본 vs 라이브'만 잰다.

쓰는 법
  python3 app_src_guard.py            # 표로 출력 (rc 0 = 모두 일치, 1 = 어긋남 있음)
  python3 app_src_guard.py --json     # 기계용
"""
import json
import os
import subprocess
import sys

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"

APPS = [
    ("음악", "music.html", "music_src", "release"),
    ("교번", "shift.html", "shift_src", "release"),
    ("공부방", "study.html", "study_src", "build"),
    ("협업관제", "collab.html", "collab_src", "build"),
    ("투자", "invest.html", "invest_src", "build"),
    ("업무", "work-app/index.html", "work_src", "build"),
    ("앱테크", "aptech.html", "aptech_src", "build"),
    ("뉴스", "news-feed.js", "news_src", "build"),
]


def _run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:  # noqa
        return 99, "ERR %s" % e


def check_app(name, live, src, kind):
    live_p = os.path.join(DASH, live)
    src_p = os.path.join(DASH, src)
    info = {"app": name, "live": live, "src": src, "kind": kind,
            "live_exists": os.path.exists(live_p), "src_exists": os.path.isdir(src_p),
            "live_mode": None, "match": None, "detail": ""}
    if os.path.exists(live_p):
        info["live_mode"] = oct(os.stat(live_p).st_mode & 0o777)
    if not info["src_exists"]:
        info["match"] = False
        info["detail"] = "정본 폴더 없음"
        return info
    if kind == "release":
        rc, out = _run([sys.executable, os.path.join(DASH, "release.py"), "check", name_map(name)])
        try:
            j = json.loads(out[out.index("{"):out.rindex("}") + 1])
            ok = bool(j.get("bundle_equals_live")) and not bool(j.get("live_drifted_from_baseline"))
            info["match"] = ok
            info["detail"] = "bundle=live %s, drifted %s" % (j.get("bundle_equals_live"), j.get("live_drifted_from_baseline"))
        except Exception:
            info["match"] = (rc == 0)
            info["detail"] = out.strip().splitlines()[-1][:200] if out.strip() else ""
        return info
    else:
        b = os.path.join(src_p, "build.py")
        rc, out = _run([sys.executable, b, "--check"])
    info["match"] = (rc == 0)
    info["detail"] = out.strip().splitlines()[-1][:200] if out.strip() else ""
    return info


def name_map(name):
    return {"음악": "music", "교번": "shift"}.get(name, name)


USAGE = "사용법: app_src_guard.py [--json]\n  인자 없이 실행하면 8개 앱 정본·라이브 일치를 표로 보여줍니다.\n  --json: 기계용 JSON으로 보여줍니다.\n  -h/--help: 이 도움말만 보여주고 검사 없이 끝납니다."


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return
    if args not in ([], ["--json"]):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    rows = [check_app(*a) for a in APPS]
    if args == ["--json"]:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        print("%-8s %-24s %-12s %-6s %-6s %s" % ("앱", "라이브", "정본", "모드", "일치", "비고"))
        for r in rows:
            print("%-8s %-24s %-12s %-6s %-6s %s" % (
                r["app"], r["live"], r["src"], r["live_mode"] or "-",
                "OK" if r["match"] else "어긋남", r["detail"][:80]))
    sys.exit(0 if all(r["match"] for r in rows) else 1)


if __name__ == "__main__":
    main()
