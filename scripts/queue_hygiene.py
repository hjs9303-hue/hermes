#!/usr/bin/env python3
"""공용 백로그 위생 점검 — 쌓이기만 하는 세 곳을 매일 정리한다.

진단(2026-12-14 실측):
  1) 대기: 31건 중 16건이 24시간 넘음. owner=any 17건. `expire_stale_tickets.py` 가
     있는데 **타이머에 안 걸려 있어** 아무도 안 돌렸다.
  2) 보류: 39건. 사람 결정 14 · 3회 반납 초과 10 · 선행 티켓 7 · 날짜 대기 8.
     '3회 반납 초과' 10건은 아무도 안 봐서 그대로 굳는다.
  3) 완료: 최근 60건 중 17건은 진행 기록이 아예 없다. 쌓이기만 하고 되돌아보는 단계가 없다.

하는 일
  · 안전한 자동 정리: 만료된 자동 티켓 취소, 보류 되돌림 → `expire_stale_tickets.py` 에 맡긴다.
  · 목록 보고: 사람이 봐야 하는 것(3회 반납 초과·장기 대기·기록 없는 완료)을 한 장에 모은다.
  · 표본 검수: 완료 티켓을 무작위로 뽑아 일곱 줄이 있는지 센다.

    python3 queue_hygiene.py            # 보기만
    python3 queue_hygiene.py --apply    # 안전한 정리까지 실행
"""
import argparse
import glob
import json
import os
import random
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
S = os.path.expanduser("~/.hermes/scripts")
KST = timezone(timedelta(hours=9))
SEVEN = ("원인", "과정", "결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")


def frontmatter(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    d = {}
    if t.startswith("---"):
        end = t.find("\n---", 3)
        if end < 0:  # 261220-1451 닫는 줄 없는 머리말은 빈 값으로
            return d, t
        for line in t[3:end].splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"')
    return d, t


def age_hours(iso):
    try:  # 261220-1451 시간대 표기를 그대로 존중
        c = datetime.fromisoformat(str(iso).strip().strip('"'))
        if c.tzinfo is not None:
            return (datetime.now(KST) - c).total_seconds() / 3600
        return (datetime.now(KST).replace(tzinfo=None) - c).total_seconds() / 3600
    except Exception:
        return -1


def scan_waiting():
    long_wait, unowned = [], []
    for p in glob.glob(QUEUE + "/대기/*.md"):
        d, _ = frontmatter(p)
        h = age_hours(d.get("created", ""))
        item = {"id": d.get("id", "?"), "owner": d.get("owner", "?"),
                "hours": round(h, 1), "title": (d.get("title") or "")[:50]}
        if h >= 24:
            long_wait.append(item)
        if d.get("owner") in ("any", "", "?"):
            unowned.append(item)
    long_wait.sort(key=lambda x: -x["hours"])
    return long_wait, unowned


def scan_hold():
    buckets = {"사람 결정": [], "3회 반납 초과": [], "선행 티켓": [], "날짜 대기": [], "기타": []}
    for p in glob.glob(QUEUE + "/보류/**/*.md", recursive=True):
        d, _ = frontmatter(p)
        reason = d.get("blocked_reason", "")
        it = {"id": d.get("id", "?"), "reason": reason[:70]}
        if d.get("wait_human", "").lower() in ("yes", "true", "1", "y"):
            buckets["사람 결정"].append(it)
        elif "3회 반납" in reason:
            buckets["3회 반납 초과"].append(it)
        elif d.get("depends_on"):
            buckets["선행 티켓"].append(it)
        elif d.get("resume_after"):
            buckets["날짜 대기"].append(it)
        else:
            buckets["기타"].append(it)
    return buckets


def audit_done(sample=40):
    fs = glob.glob(QUEUE + "/완료/**/*.md", recursive=True)  # 261220-1451 하위폴더 완료 포함
    if not fs:
        return {"total": 0}
    random.seed(20261214)
    pick = random.sample(fs, min(sample, len(fs)))
    no_record, five_ok, seven_ok = [], 0, 0
    for p in pick:
        t = open(p, encoding="utf-8", errors="replace").read()
        i = t.rfind("## 진행 기록")
        seg = t[i:] if i >= 0 else ""
        if not seg.strip() or not any(re.search(l + r"\s*[:：]", seg) for l in SEVEN):
            no_record.append(os.path.basename(p)[:60])
            continue
        if all(re.search(l + r"\s*[:：]", seg) for l in ("결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")):
            five_ok += 1
        if all(re.search(l + r"\s*[:：]", seg) for l in SEVEN):
            seven_ok += 1
    return {"total": len(fs), "sampled": len(pick), "no_record": len(no_record),
            "no_record_sample": no_record[:5], "five_ok": five_ok, "seven_ok": seven_ok}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    long_wait, unowned = scan_waiting()
    holds = scan_hold()
    done = audit_done()

    report = {
        "at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
        "waiting": {"total": len(glob.glob(QUEUE + "/대기/*.md")),
                    "over_24h": len(long_wait), "unowned": len(unowned),
                    "top_long": long_wait[:5]},
        "hold": {k: len(v) for k, v in holds.items()},
        "hold_needs_decision": holds["사람 결정"][:10],
        "hold_stuck_3returns": holds["3회 반납 초과"][:10],
        "done_audit": done,
    }
    # 사실 카드 파이프라인 점검(티켓 261214-12) — 수정 뒤로 카드가 실제로 붙는지 매일 확인
    try:
        r = subprocess.run([sys.executable, S + "/verify_factcard_pipeline.py"],
                           capture_output=True, text=True, timeout=120)
        report["factcard"] = {"ok": r.returncode == 0,
                              "tail": (r.stdout or r.stderr).strip().splitlines()[-4:]}
    except Exception as e:
        report["factcard"] = {"ok": None, "error": str(e)[:200]}

    print(json.dumps(report, ensure_ascii=False, indent=1))

    if not a.apply:
        print("\n보기만 했습니다. 안전한 정리까지 하려면 --apply")
        return 0

    # 안전한 정리만 실행한다(만료 자동티켓 취소·보류 되돌림). 판단이 필요한 건 건드리지 않는다.
    r = subprocess.run(["python3", S + "/expire_stale_tickets.py", "--apply", "--json"],
                       capture_output=True, text=True, timeout=120)
    try:
        ex = json.loads(r.stdout)
        summary = {
            "waiting_canceled": len(ex.get("waiting", {}).get("canceled", [])),
            "hold_unheld": len(ex.get("hold", {}).get("unheld", [])),
        }
    except Exception:
        summary = {"raw": (r.stdout or r.stderr)[:300]}
    try:
        if S not in sys.path:
            sys.path.insert(0, S)
        import queue_board as _qb
        wait_clean = _qb._cleanup_waiting_junk_and_dups(QUEUE)
        summary["waiting_bak_moved"] = len(wait_clean.get("moved_bak", []))
        summary["waiting_dup_moved"] = len(wait_clean.get("moved_dup", []))
    except Exception as _ce:
        summary["waiting_clean_err"] = str(_ce)[:200]
    print(json.dumps({"ok": True, "expire": summary}, ensure_ascii=False))

    # 결과를 남긴다
    out = os.path.expanduser("~/.hermes/hq/hygiene_last.json")
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
