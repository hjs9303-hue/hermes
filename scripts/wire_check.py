#!/usr/bin/env python3
"""만든 도구가 실제로 '걸려' 있는지 검사한다.

지우님 지적(2026-12-14): "뭘 만들어도 하나하나 다 입력해줘야 하네. 만들고만 끝나는 표면적 해결."
그래서 '만들었다'의 정의를 바꾼다 — **어딘가에서 실제로 불릴 때만 만들어진 것이다.**

걸림으로 인정하는 다섯 가지
  1) systemd 타이머/서비스가 부른다
  2) crontab 이 부른다
  3) 다른 스크립트가 subprocess·os.system 으로 부른다
  4) 다른 코드가 import 한다
  5) 지침(SOUL_COMMON)이나 공유 문서가 사람에게 쓰라고 알린다

이 다섯 중 하나도 없으면 '고아'다. 고아는 아무리 잘 만들어도 영원히 안 돈다.

    python3 wire_check.py                 # 고아 목록
    python3 wire_check.py --new-only      # 최근 3일에 만들어진 고아만
    python3 wire_check.py --json
    python3 wire_check.py --name foo.py   # 하나만 확인(만든 직후 쓸 것)
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

S = os.path.expanduser("~/.hermes/scripts")
H = os.path.expanduser("~/.hermes")
KST = timezone(timedelta(hours=9))
STAMP = os.path.expanduser("~/.hermes/hq/wire_seen.json")
DOCS = [H + "/SOUL_COMMON.md"]
DOC_GLOBS = ["/mnt/nas_10tb/hermes/04_에이전트_협업/공유/규칙_한장_정본.md",
             "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/구조_현행_*.md"]


def sh(cmd, timeout=40):
    try:
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def _norm(name):
    """타이머는 하이픈, 스크립트는 밑줄을 쓴다. 같은 것으로 본다."""
    return re.sub(r"[-_.]", "", (name or "").strip().lower())


def collect_wiring():
    wired = {}          # 정규화한 이름 → 이유

    def add(name, why):
        n = _norm(name)
        if n and n not in wired:
            wired[n] = why

    out = sh("systemctl --user list-unit-files --no-pager 2>/dev/null")
    for m in re.findall(r"([A-Za-z0-9_.\-]+)\.(?:timer|service)", out):
        add(m, "systemd")
    # 유닛 파일 내용까지 본다(ExecStart 가 스크립트를 부르는 경우)
    for p in glob.glob(os.path.expanduser("~/.config/systemd/user/*.service")):
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for m in re.findall(r"([A-Za-z0-9_]+)\.(?:py|sh)", t):
            add(m, "systemd")

    cr = sh("crontab -l 2>/dev/null")
    for m in re.findall(r"([A-Za-z0-9_]+)\.(?:py|sh)", cr):
        add(m, "cron")

    # 허메스 크론 잡(jobs.json)의 script·pre_script·monitor_script 참조 — 261217-02, 261218-10021
    # 2026-12-16 청소가 크론이 부르던 래퍼 19개를 archive 로 옮겨 잡 5개가 실패했다.
    # jobs.json 의 script 는 시스템 crontab 이 아니라서 위 검사에 안 잡혔다.
    for jp in (os.path.join(H, "cron", "jobs.json"),
               os.path.join(H, "resources", "cron", "jobs.json")):
        try:
            _jobs = json.load(open(jp, encoding="utf-8")).get("jobs") or []
        except Exception:
            continue
        for _j in (_jobs if isinstance(_jobs, list) else _jobs.values()):
            if not isinstance(_j, dict):
                continue
            for _fld in ("script", "pre_script", "monitor_script", "command", "cmd"):
                _val = _j.get(_fld)
                _vals = _val if isinstance(_val, (list, tuple)) else [_val]
                for _v in _vals:
                    for _tok in re.findall(r"[A-Za-z0-9_./~\-]+\.(?:py|sh)", str(_v or "")):
                        add(os.path.basename(_tok), "hermes-cron")
            # 프롬프트 안에서 부르는 스크립트도 참조로 본다
            for m in re.findall(r"([A-Za-z0-9_]+)\.(?:py|sh)",
                                str(_j.get("prompt") or "")):
                add(m, "hermes-cron")

    # 다른 스크립트가 부르는 것 + import 하는 것
    body = sh("grep -rhoE '([A-Za-z0-9_]+)\\.(py|sh)|(import|from) +[A-Za-z0-9_]+' %s/*.py %s/*.sh 2>/dev/null | sort -u" % (S, S))
    for m in re.findall(r"([A-Za-z0-9_]+)\.(?:py|sh)", body):
        add(m, "called")
    for m in re.findall(r"(?:import|from) +([A-Za-z0-9_]+)", body):
        add(m, "imported")

    docs = []
    for d in DOCS:
        if os.path.exists(d):
            docs.append(d)
    for g in DOC_GLOBS:
        docs.extend(glob.glob(g))
    for d in docs:
        try:
            t = open(d, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for m in re.findall(r"([A-Za-z0-9_]+)\.(?:py|sh)", t):
            add(m, "documented")
    return wired


def scan(wired, new_only=False):
    cutoff = datetime.now().timestamp() - 3 * 86400
    rows = []
    files = [p for p in glob.glob(S + "/*.py") + glob.glob(S + "/*.sh")
             if ".bak" not in os.path.basename(p)]
    for p in files:
        base = os.path.basename(p)
        stem = base.rsplit(".", 1)[0]
        if _norm(stem) in wired or _norm(base) in wired:
            continue
        st = os.path.getmtime(p)
        if new_only and st < cutoff:
            continue
        rows.append({"file": base, "age_days": round((datetime.now().timestamp() - st) / 86400, 1)})
    # 오래된 것이 앞에 오도록 내림차순 (표시 이름이 '오래된 고아 상위')
    rows.sort(key=lambda x: x["age_days"], reverse=True)
    return rows, len(files)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--new-only", action="store_true")
    ap.add_argument("--name", default="")
    ap.add_argument("--limit", type=int, default=25)
    a = ap.parse_args()

    wired = collect_wiring()

    if a.name:
        stem = a.name.rsplit(".", 1)[0]
        ok = _norm(stem) in wired or _norm(a.name) in wired
        print(json.dumps({"file": a.name, "wired": ok,
                          "how": wired.get(_norm(stem), wired.get(_norm(a.name), "")),
                          "verdict": "걸림 — 실제로 돈다" if ok else "고아 — 아무도 안 부른다. 타이머/크론/호출/import 중 하나를 붙여야 한다"},
                         ensure_ascii=False, indent=1))
        return 0 if ok else 1

    orphans, total = scan(wired, a.new_only)

    # 새로 생긴 고아만 따로 표시
    seen = {}
    if os.path.exists(STAMP):
        try:
            seen = json.load(open(STAMP, encoding="utf-8"))
        except Exception:
            seen = {}
    fresh = [r for r in orphans if r["file"] not in seen]

    report = {"at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
              "scripts_total": total, "orphans": len(orphans), "new_orphans": len(fresh),
              "orphans_sample": [r["file"] for r in orphans[: a.limit]]}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print("스크립트 %d개 중 아무 데도 안 걸린 것 %d개 (새로 생긴 것 %d개)"
              % (total, len(orphans), len(fresh)))
        if fresh:
            print("\n새 고아 — 만든 사람이 걸어야 한다:")
            for r in fresh[:10]:
                print("  %-40s 만든 지 %.1f일" % (r["file"], r["age_days"]))
        if orphans:
            print("\n오래된 고아 상위:")
            for r in orphans[: min(10, a.limit)]:
                print("  %-40s %.0f일" % (r["file"], r["age_days"]))

    # 본 목록을 남긴다(다음에 '새로 생긴 것'만 알리기 위해)
    # --new-only 로 돌 때는 전체 목록이 아니므로 덮어쓰지 않는다(덮으면 다음 실행이 전부 새것으로 오인한다)
    if not a.new_only:
        try:
            os.makedirs(os.path.dirname(STAMP), exist_ok=True)
            json.dump({r["file"]: True for r in orphans}, open(STAMP, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
