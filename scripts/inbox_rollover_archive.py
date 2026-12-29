#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inbox_rollover_archive.py — 과제4(P1) 총괄함 무삭제 롤오버 아카이브.

지피티 급한 4종 패치 「과제 4」(inbox_archive_v1.py)를 N100 실정본에 배치.
  · 루트에서 오래된 HOLD_PROP_DIGEST_*.md(최신 3개·최근 24시간 제외)만 archive/YYYY-MM/ 로 이동.
  · 무조건 루트 보존: ASK_*, ORDER_*, REPLY_*, *.json, 최근 24h(mtime), 최신 다이제스트 3개, 기타 문서.
  · 처리완료 요약본은 --completed-list(JSON {"version":1,"completed_files":[...]}) 를 준 경우에만 이동.
  · 이동 전 SHA-256·원본/목적지 기록(매니페스트), 이동 후 크기/해시 재확인, 동명 충돌 시 타임스탬프 이름.
  · 삭제 0 · 1초 롤백 INBOX_ARCHIVE_V1=0
테스트: python3 inbox_rollover_archive.py --self-test all
실사용: python3 inbox_rollover_archive.py --dry-run | --apply
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import stat
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ENV = "INBOX_ARCHIVE_V1"
TZ = ZoneInfo("Asia/Seoul")
ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함")
PROTECTED_PREFIXES = ("ASK_", "ORDER_", "REPLY_")
DIGEST_PREFIX = "HOLD_PROP_DIGEST_"
KEEP_SECONDS = 24 * 60 * 60


def date_string(ts, fmt):
    return datetime.fromtimestamp(ts, TZ).strftime(fmt)


def is_digest(name):
    return name.upper().startswith(DIGEST_PREFIX) and name.lower().endswith(".md")


def is_protected(name, mtime, cutoff):
    upper = name.upper()
    return (
        upper.startswith(PROTECTED_PREFIXES)
        or name.lower().endswith(".json")
        or mtime >= cutoff
    )


def load_completed(path):
    if path is None:
        return set()
    data = json.loads(Path(path).read_text("utf-8"))
    if data.get("version") != 1:
        raise ValueError("COMPLETED_LIST_VERSION_INVALID")
    names = data.get("completed_files")
    if not isinstance(names, list):
        raise ValueError("COMPLETED_LIST_INVALID")
    for name in names:
        if (not isinstance(name, str) or Path(name).name != name
                or "\\" in name or not name.lower().endswith(".md")):
            raise ValueError("COMPLETED_FILENAME_INVALID")
    return set(names)


def scan(root):
    files = []
    with os.scandir(root) as entries:
        for entry in entries:
            s = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(s.st_mode):
                continue
            files.append({
                "name": entry.name, "size": s.st_size, "mtime": s.st_mtime,
                "mtime_ns": s.st_mtime_ns, "inode": s.st_ino, "device": s.st_dev,
            })
    return files


def totals(files):
    return {"count": len(files), "bytes": sum(f["size"] for f in files)}


def build_plan(files, keep, completed, now):
    cutoff = now - KEEP_SECONDS
    digests = sorted((f for f in files if is_digest(f["name"])),
                     key=lambda f: (f["mtime_ns"], f["name"]), reverse=True)
    newest = {f["name"] for f in digests[:keep]}
    candidates = []
    for file in files:
        name = file["name"]
        if is_protected(name, file["mtime"], cutoff):
            continue
        if name in newest:
            continue
        if is_digest(name):
            reason = "OLD_DIGEST"
        elif name in completed:
            reason = "VERIFIED_COMPLETED_SUMMARY"
        else:
            continue
        candidates.append({**file, "reason": reason, "month": date_string(file["mtime"], "%Y-%m")})
    return sorted(candidates, key=lambda f: (f["mtime_ns"], f["name"]))


def same_file(path, entry):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISREG(s.st_mode) and s.st_dev == entry["device"] and s.st_ino == entry["inode"]
            and s.st_size == entry["size"] and s.st_mtime_ns == entry["mtime_ns"])


def sha256_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def get_destination(folder, name):
    result = folder / name
    if not os.path.lexists(result):
        return result
    stamp = date_string(time.time(), "%Y%m%dT%H%M%S%f")
    original = Path(name)
    index = 0
    while True:
        suffix = f"_{stamp}" if index == 0 else f"_{stamp}_{index}"
        result = folder / (original.stem + suffix + original.suffix)
        if not os.path.lexists(result):
            return result
        index += 1


def safe_directory(path, device):
    if path.is_symlink():
        raise RuntimeError("SYMLINK_ARCHIVE_REJECTED")
    path.mkdir(exist_ok=True)
    if not path.is_dir():
        raise RuntimeError("ARCHIVE_PATH_NOT_DIRECTORY")
    if path.stat().st_dev != device:
        raise RuntimeError("CROSS_FILESYSTEM_MOVE_REJECTED")


def atomic_json(path, data):
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    directory_fd = os.open(str(path.parent), os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def dry_run(root, keep, completed, now):
    files = scan(root)
    plan = build_plan(files, keep, completed, now)
    before = totals(files)
    move_bytes = sum(p["size"] for p in plan)
    return {
        "mode": "dry-run", "root": str(root), "before": before,
        "planned_count": len(plan), "planned_bytes": move_bytes,
        "expected_after": {"count": before["count"] - len(plan), "bytes": before["bytes"] - move_bytes},
        "move_plan": plan, "moved": 0, "delete": 0,
    }


def apply_archive(root, keep, completed, now):
    archive = root / "archive"
    device = root.stat().st_dev
    safe_directory(archive, device)
    lock_path = archive / ".rollover.lock"
    if lock_path.is_symlink():
        raise RuntimeError("SYMLINK_LOCK_REJECTED")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        files = scan(root)
        plan = build_plan(files, keep, completed, now)
        manifest_path = archive / ("manifest_archive_" + date_string(now, "%Y%m%d") + ".json")
        if manifest_path.is_symlink():
            raise RuntimeError("SYMLINK_MANIFEST_REJECTED")
        if manifest_path.exists():
            journal = json.loads(manifest_path.read_text("utf-8"))
            if journal.get("version") != 1:
                raise RuntimeError("MANIFEST_VERSION_INVALID")
            if not isinstance(journal.get("runs"), list):
                raise RuntimeError("MANIFEST_RUNS_INVALID")
        else:
            journal = {"version": 1, "runs": []}
        run = {
            "run_id": date_string(time.time(), "%Y%m%dT%H%M%S%f"), "mode": "apply",
            "root": str(root), "before": totals(files), "planned_count": len(plan),
            "moved": 0, "moved_bytes": 0, "entries": [], "status": "RUNNING", "delete": 0,
        }
        journal["runs"].append(run)
        atomic_json(manifest_path, journal)
        for entry in plan:
            src = root / entry["name"]
            if not same_file(src, entry):
                run["entries"].append({"source": str(src), "status": "SKIPPED_CHANGED"})
                atomic_json(manifest_path, journal)
                continue
            target_dir = archive / entry["month"]
            safe_directory(target_dir, device)
            dst = get_destination(target_dir, entry["name"])
            checksum = sha256_file(src)
            if not same_file(src, entry):
                run["entries"].append({"source": str(src), "status": "SKIPPED_CHANGED"})
                atomic_json(manifest_path, journal)
                continue
            item = {"source": str(src), "destination": str(dst), "bytes": entry["size"],
                    "sha256": checksum, "reason": entry["reason"], "status": "PENDING"}
            run["entries"].append(item)
            atomic_json(manifest_path, journal)
            try:
                if os.path.lexists(dst):
                    raise RuntimeError("DESTINATION_COLLISION")
                if not same_file(src, entry):
                    item["status"] = "SKIPPED_CHANGED"
                    atomic_json(manifest_path, journal)
                    continue
                shutil.move(str(src), str(dst))
                if os.path.lexists(src):
                    raise RuntimeError("SOURCE_STILL_EXISTS")
                if not dst.is_file():
                    raise RuntimeError("DESTINATION_NOT_FOUND")
                if dst.stat().st_size != entry["size"]:
                    raise RuntimeError("SIZE_MISMATCH")
                if sha256_file(dst) != checksum:
                    raise RuntimeError("SHA256_MISMATCH")
                item["status"] = "MOVED"
                run["moved"] += 1
                run["moved_bytes"] += entry["size"]
            except Exception as exc:
                item["status"] = "FAILED"
                item["error"] = str(exc)
                run["status"] = "FAIL"
                atomic_json(manifest_path, journal)
                break
            atomic_json(manifest_path, journal)
        run["after"] = totals(scan(root))
        run["count_conserved"] = run["before"]["count"] == run["after"]["count"] + run["moved"]
        run["bytes_conserved"] = run["before"]["bytes"] == run["after"]["bytes"] + run["moved_bytes"]
        if run["status"] != "FAIL":
            run["status"] = "PASS" if (run["count_conserved"] and run["bytes_conserved"]) else "INVENTORY_CHANGED"
        atomic_json(manifest_path, journal)
        return {**run, "manifest": str(manifest_path)}


def run(root, keep=3, completed=None, apply=False, now=None):
    if os.getenv(ENV, "1").strip() == "0":
        return {"enabled": False, "moved": 0, "delete": 0}
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("ROOT_NOT_DIRECTORY")
    if keep < 1:
        raise ValueError("KEEP_MUST_BE_AT_LEAST_1")
    completed = set() if completed is None else completed
    now = time.time() if now is None else now
    if not apply:
        return dry_run(root, keep, completed, now)
    return apply_archive(root, keep, completed, now)


def self_test(case):
    root = Path(tempfile.mkdtemp(prefix="inbox-archive-test-"))
    now = time.time()

    def make(name, age):
        path = root / name
        path.write_text(name, encoding="utf-8")
        os.utime(path, (now - age, now - age))
        return path

    for i in range(5):
        make(f"HOLD_PROP_DIGEST_{i}.md", (6 - i) * 86400)
    make("HOLD_PROP_DIGEST_RECENT.md", 3600)
    make("REPLY_OLD.md", 7 * 86400)
    make("ASK_OLD.md", 7 * 86400)
    make("ORDER_OLD.md", 7 * 86400)
    make("state.json", 7 * 86400)
    make("IMPORTANT.md", 7 * 86400)
    make("DONE_SUMMARY.md", 7 * 86400)
    completed = {"DONE_SUMMARY.md", "REPLY_OLD.md", "ASK_OLD.md", "ORDER_OLD.md"}
    before = totals(scan(root))
    preview = run(root, completed=completed, now=now)
    assert preview["planned_count"] == 4, preview["planned_count"]
    assert preview["moved"] == 0
    assert totals(scan(root)) == before
    assert not (root / "archive").exists()

    month = date_string(now - 6 * 86400, "%Y-%m")
    collision_dir = root / "archive" / month
    collision_dir.mkdir(parents=True)
    collision = collision_dir / "HOLD_PROP_DIGEST_0.md"
    collision.write_text("ORIGINAL_ARCHIVED_FILE", encoding="utf-8")

    result = run(root, completed=completed, apply=True, now=now)
    assert result["status"] == "PASS", result["status"]
    assert result["moved"] == 4, result["moved"]
    assert result["delete"] == 0
    assert result["count_conserved"] and result["bytes_conserved"]
    assert not (root / "HOLD_PROP_DIGEST_0.md").exists()
    assert not (root / "DONE_SUMMARY.md").exists()
    assert collision.read_text("utf-8") == "ORIGINAL_ARCHIVED_FILE"
    assert len(list(collision_dir.glob("HOLD_PROP_DIGEST_0_*.md"))) == 1
    protected = ["HOLD_PROP_DIGEST_3.md", "HOLD_PROP_DIGEST_4.md", "HOLD_PROP_DIGEST_RECENT.md",
                 "REPLY_OLD.md", "ASK_OLD.md", "ORDER_OLD.md", "state.json", "IMPORTANT.md"]
    for name in protected:
        assert (root / name).is_file(), name
    doc = json.loads(Path(result["manifest"]).read_text("utf-8"))
    assert sum(x["status"] == "MOVED" for x in doc["runs"][-1]["entries"]) == 4
    if case in ("normal", "all"):
        print("PASS dry_run=0 moved=4 manifest=PASS")
        print("PASS bytes_conserved=1 collision_safe=1 delete=0")
    if case in ("negative", "all"):
        print("PASS recent_24h=KEPT newest_3=KEPT")
        print("PASS ASK=KEPT ORDER=KEPT REPLY=KEPT JSON=KEPT")
        print("PASS important_document=KEPT delete=0")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--keep", type=int, default=3)
    parser.add_argument("--completed-list", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--apply", action="store_true")
    parser.add_argument("--self-test", choices=["normal", "negative", "all"])
    args = parser.parse_args(argv)
    if args.self_test:
        self_test(args.self_test)
        return 0
    result = run(root=args.root, keep=args.keep,
                 completed=load_completed(args.completed_list), apply=args.apply)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("status") in {"FAIL", "INVENTORY_CHANGED"}:
        raise SystemExit(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
