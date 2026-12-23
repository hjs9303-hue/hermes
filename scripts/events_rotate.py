#!/usr/bin/env python3
"""events.jsonl 회전 — 최근 N줄만 남기고 나머지는 월별 아카이브로 (티켓 261213-42).

배경
  /mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl 이 1MB(2,500줄)를 넘어
  1분마다 읽는 쪽(muse-autochain 등)과 대시보드가 매번 큰 파일을 훑었다.

안전 원칙
  * 쓰는 쪽(브리지·여러 스크립트)이 동시에 append 한다. 그래서
    1) 읽기 전 크기(S0)를 기억하고,
    2) 최근 N줄만 담은 새 파일을 만들어 os.replace 로 바꾼 뒤,
    3) 바꾸는 사이에 옛 파일에 더 붙은 줄(S0 이후)을 새 파일 끝에 이어 붙인다.
    → 어떤 이벤트도 잃지 않는다.
  * 지우지 않는다. 남는 줄은 archive/events-YYYY-MM.jsonl 로 옮겨 적는다.
  * 같은 줄이 두 번 아카이브되지 않게 아카이브 끝부분과 대조한다.
  * 회전끼리 겹치지 않게 잠금 파일(fcntl)을 쓴다.

사용
  python3 ~/.hermes/scripts/events_rotate.py --keep 500
  python3 ~/.hermes/scripts/events_rotate.py --if-larger 1000000 --keep 500
  python3 ~/.hermes/scripts/events_rotate.py --dry-run
"""
import argparse
import fcntl
import json
import os
import time
from pathlib import Path

EVENTS_DEFAULT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
ARCHIVE_DEFAULT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/아카이브")


def month_of(line: str) -> str:
    """줄에서 YYYY-MM 을 뽑는다. ts 가 없거나 깨졌으면 이번 달."""
    try:
        ev = json.loads(line)
        ts = str(ev.get("ts") or ev.get("time") or ev.get("created") or "")
        ts = ts.strip()
        if len(ts) >= 7 and ts[4] == "-" and ts[:4].isdigit():
            return ts[:7]
    except Exception:
        pass
    return time.strftime("%Y-%m")


def _tail_set(path: Path, n: int = 60) -> set:
    """아카이브 끝 n줄(중복 방지 대조용)."""
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 256_000))
            return {x for x in f.read().decode("utf-8", "replace").splitlines()[-n:] if x.strip()}
    except Exception:
        return set()


def rotate(events: Path = EVENTS_DEFAULT, archive_dir: Path = ARCHIVE_DEFAULT,
           keep: int = 500, if_larger: int = 0, dry_run: bool = False) -> dict:
    out = {"file": str(events), "kept": 0, "archived": 0, "months": {},
           "skipped": "", "dry_run": bool(dry_run)}
    lock_path = events.parent / ".events_rotate.lock"
    if not events.exists():
        out["skipped"] = "파일 없음"
        return out
    size_now = events.stat().st_size
    out["size_before"] = size_now
    if if_larger and size_now < if_larger:
        out["skipped"] = "아직 %d바이트 미만(%d)" % (if_larger, size_now)
        return out

    lockf = open(lock_path, "a+")
    try:
        fcntl.flock(lockf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        out["skipped"] = "다른 회전이 진행 중"
        lockf.close()
        return out

    try:
        f = events.open("rb")
        data = f.read()
        s0 = len(data)                      # 우리가 읽은 시점의 끝
        lines = data.decode("utf-8", "replace").splitlines()
        lines = [ln for ln in lines if ln.strip()]
        if len(lines) <= keep:
            out["skipped"] = "줄이 %d개뿐(남길 기준 %d)" % (len(lines), keep)
            f.close()
            fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)
            lockf.close()
            return out

        old_lines, keep_lines = lines[:-keep], lines[-keep:]
        # 월별로 묶기
        groups = {}
        for ln in old_lines:
            groups.setdefault(month_of(ln), []).append(ln)

        if dry_run:
            out["kept"] = len(keep_lines)
            out["archived"] = len(old_lines)
            out["months"] = {k: len(v) for k, v in sorted(groups.items())}
            f.close()
            return out

        archive_dir.mkdir(parents=True, exist_ok=True)
        for month, rows in sorted(groups.items()):
            ap = archive_dir / ("events-%s.jsonl" % month)
            seen = _tail_set(ap)
            add = [r for r in rows if r not in seen]
            with ap.open("a", encoding="utf-8") as af:
                for r in add:
                    af.write(r + "\n")
            out["months"][month] = len(add)
            out["archived"] += len(add)

        new_text = "\n".join(keep_lines) + "\n"
        tmp = events.with_suffix(".jsonl.rotating")
        with tmp.open("w", encoding="utf-8") as tf:
            tf.write(new_text)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp, events)
        out["kept"] = len(keep_lines)

        # 회전 중에 옛 파일에 더 붙은 줄이 있으면 새 파일 끝에 이어 붙인다.
        try:
            os.lseek(f.fileno(), s0, os.SEEK_SET)
            extra = b""
            while True:
                chunk = os.read(f.fileno(), 1 << 20)
                if not chunk:
                    break
                extra += chunk
            if extra:
                text = extra.decode("utf-8", "replace")
                if not text.endswith("\n"):
                    text += "\n"
                with events.open("a", encoding="utf-8") as nf:
                    nf.write(text)
                out["carried_over"] = len([x for x in text.splitlines() if x.strip()])
        except Exception as exc:
            out["carry_over_error"] = str(exc)
        f.close()
        out["size_after"] = events.stat().st_size
        return out
    finally:
        try:
            fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            lockf.close()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="events.jsonl 회전(최근 N줄 유지 + 월별 아카이브)")
    ap.add_argument("--events", type=Path, default=EVENTS_DEFAULT)
    ap.add_argument("--archive-dir", type=Path, default=ARCHIVE_DEFAULT)
    ap.add_argument("--keep", type=int, default=500)
    ap.add_argument("--if-larger", type=int, default=0, help="이 바이트보다 클 때만 회전")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    res = rotate(a.events, a.archive_dir, a.keep, a.if_larger, a.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
