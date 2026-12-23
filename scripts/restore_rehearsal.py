#!/usr/bin/env python3
"""restore_rehearsal.py — 백업 복구 1명령 리허설 (261220-V3C · 0토큰)

실운영 경로를 건드리지 않는다. 임시 격리 폴더(/tmp/rehearsal_<ts>)에 최신 백업을
풀어 무결성을 검사하고 한 줄 JSON 을 출력한다.

  python3 restore_rehearsal.py                 # 최신 ~/nvme_backups/hermes_core_*.tar.zst
  python3 restore_rehearsal.py --backup <파일>
  python3 restore_rehearsal.py --full          # 전체 파일 풀기(느림, 기본은 DB+표본)
  python3 restore_rehearsal.py --keep          # 격리 폴더를 지우지 않음(기본은 정리)

검사: ① 파일 목록 수 ② .db 마다 PRAGMA integrity_check ③ 표본 파일 SHA-256 대조
실패 시 exit 1. 성공 시 exit 0.
"""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOME = Path.home()
BK_DIR = HOME / "nvme_backups"


def latest_backup(bk_dir: Path = BK_DIR):
    cands = sorted(bk_dir.glob("hermes_core_*.tar.zst"))
    return cands[-1] if cands else None


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rehearsal(backup=None, sample: int = 20, full: bool = False, keep: bool = False) -> dict:
    t0 = time.time()
    bk = Path(backup) if backup else latest_backup()
    res = {"ok": False, "backup": str(bk) if bk else None,
           "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if not bk or not bk.exists():
        res["error"] = "backup not found"
        return res
    staging = Path(tempfile.mkdtemp(prefix="rehearsal_", dir="/tmp"))
    res["staging"] = str(staging)
    try:
        ls = subprocess.run(["tar", "--zstd", "-tf", str(bk)],
                            capture_output=True, text=True, timeout=180)
        if ls.returncode != 0:
            res["error"] = "tar list failed: " + (ls.stderr or "")[-200:]
            return res
        members = [n for n in ls.stdout.splitlines() if n.strip()]
        res["files_listed"] = len(members)
        files = [m for m in members if not m.endswith("/")]
        dbs = [m for m in files if m.endswith(".db")]
        if full:
            r = subprocess.run(["tar", "--zstd", "-xf", str(bk), "-C", str(staging)],
                               capture_output=True, text=True, timeout=1200)
            sel = files
        else:
            sel = list(dict.fromkeys(dbs + files[:sample]))
            sel_file = staging / "_sel.txt"
            # GLOB 금지·이름 그대로: tar -T 는 기본으로 앞 './' 를 떼어내 못 찾는다 → --verbatim-files-from
            sel_file.write_text("\n".join(sel) + "\n", encoding="utf-8")
            r = subprocess.run(["tar", "--zstd", "--verbatim-files-from", "-xf", str(bk),
                                "-C", str(staging), "-T", str(sel_file)],
                               capture_output=True, text=True, timeout=600)
            try:
                sel_file.unlink()
            except Exception:
                pass
        if r.returncode != 0:
            res["error"] = "tar extract failed: " + (r.stderr or "")[-200:]
            return res
        res["extracted"] = len(sel)

        # ① SQLite integrity_check
        db_res, db_bad = {}, 0
        for d in dbs:
            p = staging / d
            if not p.exists():
                db_res[d] = "missing"
                db_bad += 1
                continue
            try:
                con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=15)
                q = con.execute("PRAGMA integrity_check").fetchone()[0]
                con.close()
                db_res[d] = "ok" if q == "ok" else str(q)[:80]
                if q != "ok":
                    db_bad += 1
            except Exception as e:
                db_res[d] = "err:" + str(e)[:80]
                db_bad += 1
        res["sqlite"] = db_res
        res["sqlite_bad"] = db_bad

        # ② 표본 SHA-256: 풀린 파일은 해시를, 라이브에 같은 경로가 있으면 일치 여부를 기록
        hashed = 0
        for m in sel[: max(sample, 1)]:
            p = staging / m
            if not p.is_file():
                continue
            try:
                h = sha256(p)
            except Exception:
                continue
            hashed += 1
            lp = HOME / m
            if lp.is_file():
                try:
                    res.setdefault("live_same", 0)
                    if sha256(lp) == h:
                        res["live_same"] += 1
                except Exception:
                    pass
        res["sha_sampled"] = hashed

        ok = res["files_listed"] > 0 and res["extracted"] > 0 and db_bad == 0
        res["ok"] = bool(ok)
        if not ok and "error" not in res:
            res["error"] = "integrity failed"
        return res
    finally:
        res["secs"] = round(time.time() - t0, 1)
        if not keep:
            import shutil
            shutil.rmtree(staging, ignore_errors=True)
            res["staging_removed"] = True


def main() -> int:
    ap = argparse.ArgumentParser(description="백업 복구 1명령 리허설(읽기 전용·격리)")
    ap.add_argument("--backup", default=None, help="백업 파일(.tar.zst). 기본은 최신 hermes_core")
    ap.add_argument("--sample", type=int, default=20, help="해시 샘플 파일 수(기본 20)")
    ap.add_argument("--full", action="store_true", help="전체 파일을 풀어 검사")
    ap.add_argument("--keep", action="store_true", help="격리 폴더를 남김")
    a = ap.parse_args()
    try:
        res = rehearsal(a.backup, a.sample, a.full, a.keep)
    except Exception as e:  # 어떤 경우에도 한 줄 JSON
        res = {"ok": False, "error": "exception: " + str(e)[:200],
               "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
