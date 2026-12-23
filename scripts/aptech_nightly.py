#!/usr/bin/env python3
"""앱테크 자정 정리 타이머 (티켓 261212-216).

매일 00:05 KST 에 돌아 NAS 의 앱테크 상태를 읽어 rollup_<who>.json 을 다시 쓴다.
집계 외에 하는 일:
  - daily/ 스냅샷이 90일 넘은 것 정리
  - rollup 에 '이번 달 합계'와 '오늘 합계'(자정 직후라 0원부터)를 남긴다
자동 로그인·자동 참여는 하지 않는다. 사람이 누른 기록만 읽는다.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/services/runtime/dashboard")

KST = timezone(timedelta(hours=9))
KEEP_DAYS = 90


def main() -> int:
    # 261220-1402: 도움말·모르는 인자에서는 집계·스냅샷 삭제를 실행하지 않는다
    argparse.ArgumentParser(description="앱테크 자정 정리 (인자 없음, 타이머 실행)").parse_args()
    try:
        import aptech_store as store
    except Exception as exc:  # noqa: BLE001
        print("IMPORT_FAIL: %s" % exc)
        return 1

    res = store.rollup_all()
    # 261220-1726C: 모양이 깨졌거나 건수가 어긋난 집계로는 스냅샷을 지우지 않는다
    items = res.get("items") if isinstance(res, dict) else None
    count = res.get("count") if isinstance(res, dict) else None
    shape_ok = (isinstance(items, list) and isinstance(count, int) and not isinstance(count, bool)
                and count == len(items) and count > 0
                and all(isinstance(i, dict) and (i.get("summary") is None or isinstance(i.get("summary"), dict))
                        for i in items)
                and isinstance(res.get("root") or getattr(store, "STORE_DIR", None), (str, Path)))
    if not shape_ok:
        print(json.dumps({"ok": False, "people": count if isinstance(count, int) else 0,
                          "error": "집계 결과 모양 깨짐 또는 건수 불일치, 스냅샷 정리하지 않음"},
                         ensure_ascii=False), file=sys.stderr)
        return 1
    root = Path(res.get("root") or store.STORE_DIR)
    failed = [i for i in items if not i.get("ok", True)]
    if failed:
        print(json.dumps({"ok": False, "people": res.get("count", 0),
                          "failed": [i.get("who") for i in failed],
                          "error": "집계 대상 0명 또는 일부 실패, 스냅샷 정리하지 않음"},
                         ensure_ascii=False), file=sys.stderr)
        return 1

    # 오래된 일별 스냅샷 정리
    removed = 0
    prune_failed = []
    cutoff = (datetime.now(KST) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    daily = root / "daily"
    if daily.is_dir():
        for f in daily.glob("*.json"):
            stamp = f.name[:10]
            try:
                datetime.strptime(stamp, "%Y-%m-%d")
            except ValueError:
                continue
            if stamp < cutoff:
                try:
                    f.unlink()
                    removed += 1
                except Exception as exc:
                    prune_failed.append({"file": f.name, "error": str(exc)[:120]})
    if prune_failed:
        print(json.dumps({"ok": False, "people": res.get("count", 0),
                          "pruned_snapshots": removed, "prune_failed": prune_failed,
                          "error": "오래된 스냅샷 삭제 실패"}, ensure_ascii=False), file=sys.stderr)
        return 1

    out = {
        "ok": True,
        "ran_at": datetime.now(KST).isoformat(timespec="seconds"),
        "people": res.get("count", 0),
        "pruned_snapshots": removed,
        "root": str(root),
        "items": [{"who": i.get("who"), "month_amount": (i.get("summary") or {}).get("month_amount"),
                   "ok": i.get("ok", True)} for i in res.get("items", [])],
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
