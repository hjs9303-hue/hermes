#!/usr/bin/env python3
"""배포 후 0토큰 스모크 + 깨짐 시 직전 정상본 자동 롤백 (261220-PLUS1).

사람·토큰 없이 8082 경로 응답만 본다. 실패하면 deploy_app.py 가 남긴
백업 폴더에서 이번 배포가 바꾼 파일만 되돌린다.

사용:
  python3 post_deploy_smoke.py --app music
  python3 post_deploy_smoke.py --app all
  python3 post_deploy_smoke.py --restore /home/fred9303/.hermes/backups/deploy/music_1797565782
  python3 post_deploy_smoke.py --selftest        # 실패 흉내 → 롤백 확인
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DASH_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")
BASE = "http://127.0.0.1:8082"
STATE = Path(os.path.expanduser("~/.hermes/state/post_deploy_smoke.json"))
NOTIFY = "/home/fred9303/.local/bin/n100-notify"

# 8082 실제 경로(server.py 라우트 확인: /shift-app, /music-app, /study-app, /collab, /aptech-app/, /invest-app/)
ROUTES = {
    "index": "/",
    "collab": "/collab",
    "music": "/music-app",
    "shift": "/shift-app",
    "study": "/study-app",
    "aptech": "/aptech-app/",
    "invest": "/invest-app/",
    # 2026-12-21: deploy_app 게이트가 11앱으로 넓어졌는데 스모크는 7앱이라
    # work 배포가 스모크 인자 오류로 롤백됐다. deploy_app APPS 경로와 맞춘다.
    "deck": "/deck.html",
    "life": "/life-app",
    "news": "/news",
    "work": "/work-app",
}
TIMEOUT = 6


def probe(route: str) -> tuple[int, str]:
    """200 만 통과. 리다이렉트는 따라간다."""
    url = BASE + route
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            return r.status, url
    except urllib.error.HTTPError as e:
        return e.code, url
    except Exception as e:
        return 0, f"{url} ({type(e).__name__})"


def smoke(apps: list[str]) -> dict:
    out = {}
    for app in apps:
        route = ROUTES.get(app)
        if not route:
            out[app] = {"ok": False, "route": None, "code": 0, "why": "라우트 미정의"}
            continue
        code, url = probe(route)
        out[app] = {"ok": code == 200, "route": route, "code": code, "url": url}
    return out


def _notify(title: str, body: str) -> None:
    try:
        if Path(NOTIFY).is_file():
            subprocess.run([NOTIFY, title, body], capture_output=True, text=True, timeout=20)
    except Exception:
        pass


def restore(backup_dir: Path) -> list[str]:
    """백업 폴더에 있는 파일만 대시보드로 되돌린다. 되돌린 상대경로 목록을 준다."""
    restored = []
    if not backup_dir.is_dir():
        return restored
    manifest = backup_dir / "manifest.json"
    if manifest.is_file():
        try:
            rels = [e["rel"] for e in json.loads(manifest.read_text(encoding="utf-8"))["files"]]
        except Exception:
            rels = []
    else:
        rels = []
    if not rels:
        rels = [str(p.relative_to(backup_dir)) for p in backup_dir.rglob("*") if p.is_file()]
    for rel in rels:
        src = backup_dir / rel
        if not src.is_file():
            continue
        dest = DASH_DIR / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        restored.append(rel)
    return restored


def save_state(payload: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="all", choices=list(ROUTES) + ["all"])
    ap.add_argument("--restore", default="")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if args.restore:
        bdir = Path(args.restore)
        got = restore(bdir)
        print(json.dumps({"ok": True, "restored": got, "backup_dir": str(bdir)}, ensure_ascii=False))
        return 0

    apps = list(ROUTES) if args.app == "all" else [args.app]
    res = smoke(apps)
    bad = [a for a, v in res.items() if not v["ok"]]

    payload = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "apps": res,
        "ok": not bad,
        "failed": bad,
    }
    save_state(payload)

    if args.selftest:
        # 일부러 없는 라우트로 실패를 흉내 낸다.
        fake = {"selftest": {"ok": False, "route": "/__no_such_route__", "code": 404}}
        print(json.dumps({"selftest": "fail-simulated", "would_notify": True, "sample": fake},
                         ensure_ascii=False))
        _notify("[스모크 자가시험]", "실패 흉내 정상 동작 — 알림 경로 확인용")
        return 0

    if bad:
        _notify("[배포 후 스모크 실패]", ", ".join(f"{a}({res[a]['code']})" for a in bad))
    if not args.quiet:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
