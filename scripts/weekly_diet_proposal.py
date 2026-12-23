#!/usr/bin/env python3
"""weekly_diet_proposal.py — 주 1회 '다이어트 후보 3건' 제안 (0원·읽기 전용).

261219-485 항목 10: 안 쓰는 타이머 · 중복 스크립트 · 7일 초과 .bak 을 훑어
'지워도 되는 후보 3건'만 제안한다. 삭제·이동·발송은 하지 않는다(제안 적재만).

사용법:
  python3 weekly_diet_proposal.py [--out 경로] [--json] [--quiet]
"""
import argparse
import glob
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone, timedelta

HOME = os.path.expanduser("~")
SCRIPTS = HOME + "/.hermes/scripts"
DASH = HOME + "/.hermes/services/runtime/dashboard"
DATA = HOME + "/.hermes/data"
OUT_DEFAULT = DATA + "/weekly_diet_proposal.json"
MIRROR = DASH + "/data/weekly_diet_proposal.json"
KST = timezone(timedelta(hours=9))
SKIP_DIRS = ("/인우/",)


def _safe(path):
    return not any(s in path for s in SKIP_DIRS)


def unused_timers():
    """enabled 인데 한 번도 안 돈(LAST=n/a) 또는 LAST 가 30일 넘은 타이머."""
    try:
        out = subprocess.run(
            ["systemctl", "--user", "list-timers", "--all", "--no-pager", "--no-legend"],
            capture_output=True, text=True, timeout=20,
        ).stdout
    except Exception as e:
        return [], "systemctl 실패: %s" % e
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if not line or ".timer" not in line:
            continue
        # NEXT LEFT LAST PASSED UNIT ACTIVATES
        parts = line.split()
        unit = next((p for p in parts if p.endswith(".timer")), "")
        if not unit:
            continue
        if "n/a" in parts:
            rows.append({"unit": unit, "last": "n/a"})
    return rows, ""


def dup_scripts():
    """내용이 완전히 같은 .py 쌍(백업 제외) — 같은 일을 두 곳에서 도는 후보."""
    h = {}
    for p in glob.glob(SCRIPTS + "/*.py"):
        if ".bak" in p or not _safe(p):
            continue
        try:
            b = open(p, "rb").read()
        except OSError:
            continue
        if len(b) < 400:  # 껍데기 파일은 중복으로 보지 않는다
            continue
        h.setdefault(hashlib.md5(b).hexdigest(), []).append(p)
    return [sorted(v) for v in h.values() if len(v) > 1]


def old_baks(days=7):
    cut = time.time() - days * 86400
    rows = []
    for base in (SCRIPTS, DASH):
        for p in glob.glob(base + "/*.bak*"):
            if not _safe(p):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_mtime < cut:
                rows.append({"path": p, "mb": round(st.st_size / 1048576.0, 1)})
    rows.sort(key=lambda r: -r["mb"])
    return rows


def build():
    t_rows, t_err = unused_timers()
    d_rows = dup_scripts()
    b_rows = old_baks(7)
    b_mb = round(sum(r["mb"] for r in b_rows), 1)

    cands = []
    if t_rows:
        cands.append({
            "kind": "타이머",
            "title": "한 번도 안 돈 타이머 %d개" % len(t_rows),
            "detail": ", ".join(r["unit"] for r in t_rows[:6]),
            "action": "systemctl --user disable --now <unit> (확인 후)",
            "impact": "0",
        })
    if d_rows:
        cands.append({
            "kind": "중복스크립트",
            "title": "내용이 같은 스크립트 %d쌍" % len(d_rows),
            "detail": " / ".join(os.path.basename(a) + "=" + os.path.basename(b)
                                 for a, b in d_rows[:4]),
            "action": "쓰이는 쪽 1개만 남기고 나머지 보관 이동",
            "impact": "0",
        })
    if b_rows:
        cands.append({
            "kind": "오래된백업",
            "title": "7일 넘은 .bak %d개 (%.1fMB)" % (len(b_rows), b_mb),
            "detail": ", ".join(os.path.basename(r["path"]) for r in b_rows[:5]),
            "action": "NAS 백업 확인 뒤 로컬 사본 삭제",
            "impact": "%.1f" % b_mb,
        })
    return {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "mode": "읽기 전용 · 삭제·이동·발송 없음",
        "counts": {
            "unused_timers": len(t_rows),
            "dup_pairs": len(d_rows),
            "old_baks": len(b_rows),
            "old_baks_mb": b_mb,
        },
        "timer_error": t_err,
        "candidates": cands[:3],
        "raw": {"timers": t_rows[:20], "dups": d_rows[:10], "baks": b_rows[:20]},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=OUT_DEFAULT)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    p = build()
    try:
        os.makedirs(os.path.dirname(a.out), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
        os.makedirs(os.path.dirname(MIRROR), exist_ok=True)
        with open(MIRROR, "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)
    except OSError as e:
        print("저장 실패:", e)
    if a.json:
        print(json.dumps(p, ensure_ascii=False))
    elif not a.quiet:
        c = p["counts"]
        print("다이어트 후보 %d건 · 타이머 %d · 중복쌍 %d · .bak %d개(%.1fMB)"
              % (len(p["candidates"]), c["unused_timers"], c["dup_pairs"],
                 c["old_baks"], c["old_baks_mb"]))
        for x in p["candidates"]:
            print("- [%s] %s | %s" % (x["kind"], x["title"], x["detail"][:90]))


if __name__ == "__main__":
    main()
