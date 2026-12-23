#!/usr/bin/env python3
"""state_db_vacuum.py — state.db 비활성 메시지 삭제 + VACUUM + WAL 체크포인트

각 봇 프로필의 state.db에서 active=0 또는 compacted=1인 메시지를 삭제하고
VACUUM으로 공간을 회수한다. 주기적 크론 실행용.
"""

import os
import sys
import sqlite3
import pathlib
import argparse


def _normalized_hermes_home() -> pathlib.Path:
    home = pathlib.Path(os.environ.get("HERMES_HOME", "")).expanduser().resolve()
    parts = home.parts
    if ".hermes" in parts and "profiles" in parts:
        try:
            idx = parts.index(".hermes")
            return pathlib.Path(*parts[: idx + 1])
        except ValueError:
            pass
    return home


HERMES_HOME = _normalized_hermes_home()
DB_DIR = HERMES_HOME / "runtime" / "state"

PROFILES = [
    "jiwoo_hermes_bot",
    "jiwoo_investing_bot",
    "hermes_gpt12_bot",
    "hermes_gpt4_bot",
    "hermes_gpt3_bot",
    "supervisor_bot",
]


def get_message_stats(db_path: pathlib.Path) -> dict:
    """메시지 통계 조회"""
    con = sqlite3.connect(str(db_path))
    try:
        cur = con.execute("""
            SELECT 
                COUNT(*) as total,
                SUM(CASE WHEN active=1 THEN 1 ELSE 0 END) as active,
                SUM(CASE WHEN active=0 OR compacted=1 THEN 1 ELSE 0 END) as inactive
            FROM messages
        """)
        row = cur.fetchone()
        return {"total": row[0], "active": row[1], "inactive": row[2]}
    finally:
        con.close()


def get_db_size_mb(db_path: pathlib.Path) -> float:
    """DB 파일 크기 (MB)"""
    return db_path.stat().st_size / (1024 * 1024)


def vacuum_profile(profile: str, dry_run: bool = False) -> dict:
    """단일 프로필 state.db 정리"""
    db_path = DB_DIR / profile / "state.db"
    if not db_path.exists():
        return {"profile": profile, "status": "not_found"}

    stats_before = get_message_stats(db_path)
    size_before = get_db_size_mb(db_path)

    if dry_run:
        print(f"[{profile}] DRY-RUN: would delete {stats_before['inactive']} inactive messages")
        return {
            "profile": profile,
            "status": "dry_run",
            "inactive_count": stats_before["inactive"],
            "size_before_mb": round(size_before, 1),
        }

    con = sqlite3.connect(str(db_path))
    try:
        # 비활성 메시지 삭제
        deleted = con.execute("DELETE FROM messages WHERE active=0 OR compacted=1").rowcount
        con.commit()
        print(f"[{profile}] Deleted {deleted} inactive messages")

        # VACUUM
        con.execute("VACUUM")
        print(f"[{profile}] VACUUM completed")

        # WAL 체크포인트
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        print(f"[{profile}] WAL checkpoint completed")

    except Exception as e:
        print(f"[{profile}] ERROR: {e}", file=sys.stderr)
        return {"profile": profile, "status": "error", "error": str(e)}
    finally:
        con.close()

    stats_after = get_message_stats(db_path)
    size_after = get_db_size_mb(db_path)

    return {
        "profile": profile,
        "status": "ok",
        "deleted": deleted,
        "size_before_mb": round(size_before, 1),
        "size_after_mb": round(size_after, 1),
        "saved_mb": round(size_before - size_after, 1),
        "messages_before": stats_before["total"],
        "messages_after": stats_after["total"],
    }


def main():
    parser = argparse.ArgumentParser(description="state.db 비활성 메시지 정리 + VACUUM")
    parser.add_argument("--dry-run", action="store_true", help="실제 삭제 없이 시뮬레이션만 수행")
    parser.add_argument("--profiles", nargs="+", default=PROFILES, help="대상 프로필 목록")
    args = parser.parse_args()

    print(f"HERMES_HOME: {HERMES_HOME}")
    print(f"DB_DIR: {DB_DIR}")
    print(f"Target profiles: {args.profiles}")
    print(f"Dry run: {args.dry_run}")
    print("-" * 60)

    results = []
    total_saved = 0.0

    for profile in args.profiles:
        result = vacuum_profile(profile, dry_run=args.dry_run)
        results.append(result)
        if result.get("saved_mb"):
            total_saved += result["saved_mb"]
        print()

    print("-" * 60)
    print("SUMMARY")
    print("-" * 60)
    for r in results:
        if r["status"] == "ok":
            print(f"  {r['profile']}: {r['size_before_mb']}MB -> {r['size_after_mb']}MB (saved {r['saved_mb']}MB, deleted {r['deleted']} msgs)")
        elif r["status"] == "dry_run":
            print(f"  {r['profile']}: DRY-RUN - would delete {r['inactive_count']} inactive msgs ({r['size_before_mb']}MB)")
        elif r["status"] == "not_found":
            print(f"  {r['profile']}: NOT FOUND")
        else:
            print(f"  {r['profile']}: ERROR - {r.get('error', 'unknown')}")

    if not args.dry_run:
        print(f"\nTotal space saved: {total_saved:.1f} MB")


if __name__ == "__main__":
    main()