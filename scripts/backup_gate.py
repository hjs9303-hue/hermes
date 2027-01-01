#!/usr/bin/env python3
"""위험 작업 게이트 — 되돌리기 어려운 일 앞에서 '사본이 있는가'를 묻는다.

왜: DSM 업그레이드·대량 삭제·저장소 이전·서비스 교체 같은 일은 잘못되면 되돌릴 수 없다.
    그런 작업은 ① 최근 24시간 안에 성공한 백업이 대상를 지키고 ② 되돌림 절차가 한 줄
    있고 ③ 대상 목록이 적혀 있을 때만 진행한다(261213-1001).

쓰는 법:
    python3 backup_gate.py --op "DSM 업그레이드" --targets "/mnt/nas_10tb/hermes" \
        --rollback "업그레이드 전 스냅샷으로 복원"
    python3 backup_gate.py ... --json
    python3 backup_gate.py ... --assume-no-backup   # 백업이 없는 상태를 흉내내 거부되는지 시험

종료 코드: 0 = 진행해도 됨, 2 = 적어야 할 것이 빠짐, 3 = 거부(백업 근거 없음)
결과는 ~/.hermes/data/backup_gate_log.jsonl 에 남는다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

HOME = os.path.expanduser("~")
MAP_JSON = os.path.join(HOME, ".hermes", "data", "backup_protection_map.json")
LOG = os.path.join(HOME, ".hermes", "data", "backup_gate_log.jsonl")
BACKUP_MAX_AGE = timedelta(hours=24)
RESTORE_MAX_AGE_DAYS = 100


def load_map():
    try:
        with open(MAP_JSON, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def covers(unit_targets, wanted):
    """그 백업이 이 대상을 지키는가. 경로는 앞자리 일치, db: 는 정확히 같은 이름."""
    for t in unit_targets:
        if t.startswith("db:"):
            if wanted.strip() == t:
                return True
        elif wanted == t or wanted.startswith(t.rstrip("/") + "/"):
            return True
    return False


def parse(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def decide(op, targets, rollback, assume_no_backup=False):
    missing = []
    if not (op or "").strip():
        missing.append("--op(작업 이름)")
    if not [t for t in targets if t.strip()]:
        missing.append("--targets(대상 목록)")
    if not (rollback or "").strip():
        missing.append("--rollback(되돌림 절차 한 줄)")
    if missing:
        return 2, {"allowed": False, "reason": "적어야 할 것이 빠졌습니다: " + ", ".join(missing)}, []

    data = load_map()
    now = datetime.now().astimezone()
    if data is None:
        return 3, {"allowed": False,
                   "reason": "보호 지도가 없습니다. 먼저 backup_protection_map.py 를 실행해 주세요."}, []
    if assume_no_backup:
        return 3, {"allowed": False,
                   "reason": "거부: 최근 24시간 안에 성공한 백업이 없습니다(시험 모드: 백업 없음 상태).",
                   "test_mode": True}, []

    matched, reasons = [], []
    for t in [x.strip() for x in targets if x.strip()]:
        hits = [r for r in data.get("rows", []) if covers(r.get("targets") or [], t)]
        if not hits:
            reasons.append(f"'{t}' 를 지키는 백업이 지도에 없습니다.")
            continue
        fresh = []
        for r in hits:
            last = parse(r.get("last_success"))
            age_ok = bool(r.get("last_ok")) and last is not None and (now - last) <= BACKUP_MAX_AGE
            rest = r.get("restore_ok")
            if age_ok and rest:
                fresh.append(r["unit"])
            elif not age_ok:
                reasons.append(f"'{t}': {r['unit']} 의 마지막 성공이 24시간을 넘겼습니다.")
            else:
                reasons.append(f"'{t}': {r['unit']} 의 복원 시험이 없거나 {RESTORE_MAX_AGE_DAYS}일을 넘겼습니다.")
        if fresh:
            matched.append({"target": t, "units": fresh})

    if reasons:
        return 3, {"allowed": False, "reason": "거부: " + " / ".join(reasons[:4])}, matched
    return 0, {"allowed": True,
               "reason": "진행 가능: 최근 24시간 안에 성공한 백업이 대상를 지키고, 복원 시험도 통과했습니다.",
               "matched": matched}, matched


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--op", default="")
    ap.add_argument("--targets", default="")
    ap.add_argument("--rollback", default="")
    ap.add_argument("--assume-no-backup", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    targets = [x.strip() for x in a.targets.split(",") if x.strip()]
    code, result, matched = decide(a.op, targets, a.rollback, a.assume_no_backup)
    entry = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
             "op": a.op, "targets": targets, "rollback": a.rollback,
             "assume_no_backup": a.assume_no_backup,
             "exit": code, **result}
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as _e:
        print(f"[silent-io] backup_gate log write failed: {_e}", file=sys.stderr)

    if a.json:
        print(json.dumps(entry, ensure_ascii=False, indent=2))
    else:
        mark = {0: "✅ 진행 가능", 2: "⚠️ 입력 부족", 3: "⛔ 거부"}.get(code, "?")
        print(f"{mark} — {result.get('reason')}")
        if matched:
            for m in matched:
                print(f"   지키는 백업: {m['target']} → {', '.join(m['units'])}")
    return code


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
