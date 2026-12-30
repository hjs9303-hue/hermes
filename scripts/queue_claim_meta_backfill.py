#!/usr/bin/env python3
"""queue_claim_meta_backfill.py — 대기 티켓 입구 표시(ready·claimable·claim_block·prereq) 보강 (261227-CLAIM-META1).

- 대기 폴더 티켓만 머리말 표시 칸을 계산해 빈 칸·어긋난 칸을 채운다. 파일을 옮기거나 지우지 않는다.
- 계산은 qb_modules.qb_add.claim_meta_display 한 곳(입구 add 와 같은 정본)만 쓴다.
- 파일마다 보드락(_board_lock) 안에서 write_fm(거울 포함)으로 쓴다.
- 원본은 --backup-dir 에 1회 복사해 둔다. 되돌리기: 백업 파일 복원.
- 롤백: CLAIM_META_ENTRY_V1=0 이면 아무것도 쓰지 않는다(입구 강제와 같은 스위치).

사용: python3 queue_claim_meta_backfill.py [--root <큐루트>] [--dry-run] [--limit N]
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

SCRIPTS = Path("/home/fred9303/.hermes/scripts")
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import queue_board as qb  # noqa: E402
from qb_modules import qb_add  # noqa: E402

BACKUP_DIR = os.path.expanduser("~/.hermes/backups/pickle_3/261228_claim_meta1/backfill")
FIELDS = ("ready", "claimable", "claim_block", "prereq", "claim_block_owner", "claim_block_unlock")


def _counts(files):
    c = {"total": 0, "ready_없음": 0, "claimable_없음": 0, "prereq_없음": 0}
    for p in files:
        try:
            m, _ = qb.parse(p)
        except Exception:
            continue
        c["total"] += 1
        if str(m.get("ready") or "").strip().lower() not in ("true", "false"):
            c["ready_없음"] += 1
        if str(m.get("claimable") or "").strip().lower() not in ("true", "false"):
            c["claimable_없음"] += 1
        if not str(m.get("prereq") or "").strip():
            c["prereq_없음"] += 1
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description="대기 티켓 입구 표시(ready·claimable·prereq) 보강")
    ap.add_argument("--root", default=str(qb.ROOT))
    ap.add_argument("--dry-run", action="store_true", dest="dry_run")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--backup-dir", dest="backup_dir", default=BACKUP_DIR)
    ap.add_argument("--quiet", action="store_true", help="한 줄 요약만 출력(일일 훅용)")
    a = ap.parse_args(argv)
    if not qb_add.claim_meta_entry_on():
        print("[backfill] CLAIM_META_ENTRY_V1=0 — 입구 표시 강제 꺼짐, 아무것도 쓰지 않음")
        return 0
    root = Path(a.root)
    wait_dir = root / "대기"
    files = sorted(p for p in wait_dir.glob("*.md")
                   if p.is_file() and ".bak" not in p.name and not p.name.startswith("."))
    before = _counts(files)
    changed = []
    skipped = []
    for p in files:
        if a.limit and len(changed) >= a.limit:
            break
        try:
            meta, body = qb.parse(p)
        except Exception:
            skipped.append(p.name)
            continue
        if not str(meta.get("id") or "").strip():
            skipped.append(p.name)
            continue
        try:
            d = qb_add.claim_meta_display(qb, meta, root, body)
        except Exception as exc:  # noqa: BLE001
            skipped.append(p.name + ":" + type(exc).__name__)
            continue
        upd = {}
        for k in FIELDS:
            cur = str(meta.get(k) or "")
            if cur != str(d.get(k, "")):
                upd[k] = d.get(k, "")
        if not upd:
            continue
        changed.append((p.name, sorted(upd.keys())))
        if a.dry_run:
            continue
        try:
            if not p.exists():
                skipped.append(p.name + ":moved")
                continue
            bdir = Path(a.backup_dir)
            bdir.mkdir(parents=True, exist_ok=True)
            bdst = bdir / ("__".join(p.relative_to(root).parts) + ".orig")
            if not bdst.exists():
                shutil.copy2(p, bdst)
            with qb._board_lock("claim_meta_backfill", timeout=15):
                if not p.exists():
                    skipped.append(p.name + ":moved")
                    continue
                meta2, body2 = qb.parse(p)
                qb.write_fm(p, meta2, body2, upd)
        except Exception as exc:  # noqa: BLE001
            skipped.append(p.name + ":" + type(exc).__name__)
    after = _counts(files)
    report = {"root": str(root), "dry_run": bool(a.dry_run), "changed": len(changed),
              "skipped": len(skipped), "before": before, "after": after,
              "fields_updated": sorted({k for _, ks in changed for k in ks}),
              "samples": [name for name, _ in changed[:5]],
              "skipped_samples": skipped[:10]}
    if a.quiet:
        print("[선점표시백필] 대기 %s · ready없음 %s→%s · claimable없음 %s→%s · prereq없음 %s→%s · 변경 %s" % (
            after["total"], before["ready_없음"], after["ready_없음"], before["claimable_없음"], after["claimable_없음"],
            before["prereq_없음"], after["prereq_없음"], len(changed)))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
