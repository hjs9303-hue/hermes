#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-HERMES-AUDIT1 — 헤르메스 시절 미연결·휴면 보물 전수조사 (0토큰 정적 스캔).

빠른 판: 참조 텍스트 전체에서 '*.py' 이름을 한 번에 뽑아 집합으로 만들고,
대상 파일 이름이 그 집합에 있는지로 연결 여부를 정한다.
출력: ~/.hermes/data/zero_reports/00_헤르메스_미연결_보물_전수조사표.json (+ 요약 stdout)
"""
import json
import pathlib
import re
import subprocess
import time

HOME = pathlib.Path.home()
H = HOME / ".hermes"
SCRIPTS = H / "scripts"
INVEST = SCRIPTS / "investment"
LIBS = H / "libs"
DASH = H / "services/runtime/dashboard"
ROUTES = DASH / "routes"
OUT_DIR = H / "data/zero_reports"
OUT_JSON = OUT_DIR / "00_헤르메스_미연결_보물_전수조사표.json"

NAME_RE = re.compile(r"[A-Za-z0-9_\-]{3,}\.py")


def read(p, limit=400_000):
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return ""


def main():
    t0 = time.time()
    parts = []
    # systemd
    ud = HOME / ".config/systemd/user"
    for p in list(ud.glob("*.service")) + list(ud.glob("*.timer")) + list(ud.glob("*.service.d/*.conf")):
        parts.append(read(p, 20000))
    try:
        parts.append(subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=10).stdout)
    except Exception:
        pass
    parts.append(read(H / "cron/jobs.json", 3_000_000))
    for p in (H / "registry").glob("*.json"):
        parts.append(read(p, 500_000))
    # dashboard front
    for pat in ("*.html", "*_src/*.js", "*_src/**/*.js", "static/*.js", "*.js"):
        for p in DASH.glob(pat):
            try:
                if p.is_file() and p.stat().st_size < 2_000_000:
                    parts.append(read(p, 400_000))
            except OSError:
                pass
    # python code (scripts, investment, libs, routes, dashboard)
    code_files = []
    for d in (SCRIPTS, LIBS, DASH):
        for p in d.rglob("*.py"):
            try:
                if p.is_file():
                    code_files.append(p)
            except OSError:
                pass
    for p in code_files:
        try:
            if p.stat().st_size < 300_000:
                parts.append(read(p, 300_000))
        except OSError:
            pass
    blob = "\n".join(parts)
    referenced = set(NAME_RE.findall(blob))

    groups = {
        "scripts": sorted([p for p in SCRIPTS.glob("*.py") if p.is_file()]),
        "investment": sorted([p for p in INVEST.glob("*.py") if p.is_file()]),
        "libs": sorted([p for p in LIBS.rglob("*.py") if p.is_file()]),
        "routes": sorted([p for p in ROUTES.glob("*.py") if p.is_file()]),
    }
    out = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "counts": {}, "groups": {}, "elapsed_s": 0}
    for g, files in groups.items():
        con, orph = [], []
        for p in files:
            if p.name in referenced:
                con.append(p.name)
            else:
                st = p.stat()
                orph.append({"file": p.name, "size": st.st_size,
                             "mtime": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))})
        orph.sort(key=lambda x: -x["size"])
        out["counts"][g] = {"total": len(files), "connected": len(con), "orphan": len(orph)}
        out["groups"][g] = {"connected_count": len(con), "orphan": orph}
    out["elapsed_s"] = round(time.time() - t0, 1)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"counts": out["counts"], "elapsed": out["elapsed_s"]}, ensure_ascii=False))
    for g in groups:
        print(g, "orphan top:", [(o["file"], o["size"]) for o in out["groups"][g]["orphan"][:10]])


if __name__ == "__main__":
    main()
