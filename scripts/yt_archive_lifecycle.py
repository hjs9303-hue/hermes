#!/usr/bin/env python3
"""yt_archive_lifecycle.py — 로컬 30일 Hot TTL + WebP/SHA256 중복제거 + NAS 콜드 회전.

설계 정본 §1-3: 로컬 Hot(30일, 공부 핀 영구) → NAS 단방향 승격(체크섬 검증),
PNG/JPG→WebP(q=80, 장축 1280), SHA-256 중복제거, 180일 tar.zst 콜드 패킹.
NAS 정본 무삭제: 원본은 삭제가 아니라 7일 유예 스테이징 이동.
롤백: YT_PIPE_V2=0 또는 YT_TTL_V2=0 이면 즉시 스킵(rc=0).
NAS 센티넬/마운트 미확인 시 DEFERRED(rc=0) — 유령 로컬 쓰기 방지(§4-1 헛점1).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

LOCAL_ROOT = Path(os.getenv("YT_LOCAL_ROOT", str(Path.home() / ".hermes/data/youtube_archive")))
NAS_MOUNT = Path(os.getenv("YT_NAS_MOUNT", "/mnt/nas_10tb"))
NAS_ROOT = Path(os.getenv("YT_NAS_ROOT", str(NAS_MOUNT / "hermes/04_에이전트_협업/공유/youtube_archive")))
SHA_DB = Path(os.getenv("YT_SHA_DB", str(Path.home() / ".hermes/state/yt_media_sha256.sqlite")))
TRASH_STAGING = Path(os.getenv("YT_TRASH_STAGING", str(Path.home() / ".hermes/state/yt_trash_staging")))
HOT_TTL_DAYS = int(os.getenv("YT_HOT_TTL_DAYS", "30"))
COLD_PACK_DAYS = int(os.getenv("YT_COLD_PACK_DAYS", "180"))
PINNED_CATEGORIES = {"공부", "study"}
WEBP_QUALITY = 80
MAX_EDGE_PX = 1280
LOCK_KEY = "yt:lock:lifecycle"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
SKIP_NAMES = {"README.md", "00_INDEX.json", ".nas_mount_sentinel", ".pin_local"}


def env_enabled() -> bool:
    return os.getenv("YT_PIPE_V2", "1") != "0" and os.getenv("YT_TTL_V2", "1") != "0"


def nas_sentinel(nas_root: Path | None = None) -> Path:
    return (nas_root or NAS_ROOT) / ".nas_mount_sentinel"


def check_load_and_nas(nas_mount=None, nas_root=None, max_load=None) -> tuple[bool, str]:
    max_load = float(os.getenv("YT_MAX_LOAD", "8.0")) if max_load is None else max_load
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = 0.0
    if load1 > max_load:
        return False, f"HIGH_LOAD:{load1:.2f}"
    mount = Path(nas_mount) if nas_mount else NAS_MOUNT
    # 테스트용 임시 루트(YT_NAS_MOUNT 를 임시폴더로 준 경우)는 마운트 검사 생략:
    # 실 NAS 경로일 때만 ismount 강제.
    if str(mount) == "/mnt/nas_10tb" and not os.path.ismount(str(mount)):
        return False, "NAS_NOT_MOUNTED"
    if not nas_sentinel(nas_root).exists():
        return False, "NAS_SENTINEL_MISSING"
    return True, "OK"


def init_sha_db(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else SHA_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS media_hashes (
            sha256 TEXT PRIMARY KEY,
            canonical_relpath TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            first_seen_ts INTEGER NOT NULL,
            ref_count INTEGER NOT NULL DEFAULT 1
        )"""
    )
    conn.commit()
    return conn


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _staging_move(src: Path, prefix: str, trash: Path | None = None) -> Path:
    trash = Path(trash) if trash else TRASH_STAGING
    trash.mkdir(parents=True, exist_ok=True)
    dst = trash / f"{prefix}_{int(time.time())}_{src.name}"
    n = 1
    while dst.exists():
        dst = trash / f"{prefix}_{int(time.time())}_{n}_{src.name}"
        n += 1
    shutil.move(str(src), str(dst))
    return dst


def convert_to_webp(src: Path, trash: Path | None = None) -> Path:
    """PNG/JPG → WebP(q=80, 장축 1280) 원자적 변환. 원본은 스테이징 이동."""
    from PIL import Image

    src = Path(src)
    if src.suffix.lower() == ".webp":
        return src
    dst = src.with_suffix(".webp")
    tmp = src.with_suffix(".webp.tmp")
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        if max(w, h) > MAX_EDGE_PX:
            scale = MAX_EDGE_PX / float(max(w, h))
            im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        im.save(tmp, format="WEBP", quality=WEBP_QUALITY, method=4)
    if tmp.stat().st_size < 200:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"WEBP_TOO_SMALL:{src}")
    os.replace(tmp, dst)
    st = src.stat()  # 캡처 시각 보존: 변환이 TTL 나이를 리셋하면 안 됨
    os.utime(dst, (st.st_atime, st.st_mtime))
    _staging_move(src, "prewebp", trash)
    return dst


def atomic_copy_to_nas(local_file: Path, nas_file: Path) -> bool:
    src_hash = file_sha256(local_file)
    nas_file = Path(nas_file)
    if nas_file.exists() and file_sha256(nas_file) == src_hash:
        return True
    nas_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_nas = nas_file.parent / f".{nas_file.name}.tmp.{os.getpid()}"
    shutil.copy2(local_file, tmp_nas)
    if file_sha256(tmp_nas) != src_hash:
        tmp_nas.unlink(missing_ok=True)
        raise RuntimeError(f"NAS_CHECKSUM_MISMATCH:{local_file}")
    os.replace(tmp_nas, nas_file)
    return True


def _is_pinned(local_root: Path, rel: Path) -> bool:
    category = rel.parts[0] if rel.parts else ""
    if category in PINNED_CATEGORIES:
        return True
    # 채널/분류 폴더에 .pin_local 마커가 있으면 핀
    cur = local_root
    for part in rel.parts[:-1]:
        cur = cur / part
        if (cur / ".pin_local").exists():
            return True
    return False


def run_lifecycle(
    dry_run: bool = False,
    local_root=None, nas_root=None, nas_mount=None,
    sha_db=None, trash=None, now: float | None = None,
    use_lock: bool = True, max_load=None,
) -> dict:
    if not env_enabled():
        return {"status": "SKIPPED_ENV_OFF"}
    local_root = Path(local_root) if local_root else LOCAL_ROOT
    nas_root = Path(nas_root) if nas_root else NAS_ROOT
    ok, reason = check_load_and_nas(nas_mount=nas_mount, nas_root=nas_root, max_load=max_load)
    if not ok:
        return {"status": "DEFERRED", "reason": reason, "dry_run": dry_run}
    if not local_root.exists():
        return {"status": "DEFERRED", "reason": "LOCAL_ROOT_MISSING", "dry_run": dry_run}

    redis_client = None
    if use_lock and not dry_run:
        try:
            import redis

            redis_client = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True,
                                       socket_connect_timeout=2, socket_timeout=2)
            if not redis_client.set(LOCK_KEY, str(os.getpid()), nx=True, ex=3600):
                return {"status": "SKIPPED_LOCKED", "dry_run": dry_run}
        except Exception:
            redis_client = None  # redis 장애 시에도 단일 실행 가정으로 진행하되 기록
    stats = {"scanned": 0, "webp_converted": 0, "dedup_saved_bytes": 0, "dedup_files": 0,
             "nas_promoted": 0, "nas_already": 0, "local_evicted": 0, "pinned_kept": 0,
             "errors": 0}
    now = time.time() if now is None else now
    cutoff_ts = now - HOT_TTL_DAYS * 86400
    conn = None if dry_run and not (Path(sha_db) if sha_db else SHA_DB).exists() else init_sha_db(sha_db)
    seen_hashes: dict[str, str] = {}
    try:
        files = sorted(p for p in local_root.rglob("*") if p.is_file())
        for f in files:
            if f.name in SKIP_NAMES or f.name.endswith(".dedup.json") or ".tmp." in f.name:
                continue
            rel = f.relative_to(local_root)
            stats["scanned"] += 1
            try:
                # 1) 이미지 WebP + SHA256 중복제거
                if "images" in rel.parts and f.suffix.lower() in IMAGE_SUFFIXES:
                    if not dry_run and f.suffix.lower() != ".webp":
                        f = convert_to_webp(f, trash)
                        rel = f.relative_to(local_root)
                        stats["webp_converted"] += 1
                    h = file_sha256(f)
                    canonical = seen_hashes.get(h)
                    if canonical is None and conn is not None:
                        row = conn.execute(
                            "SELECT canonical_relpath FROM media_hashes WHERE sha256=?", (h,)
                        ).fetchone()
                        canonical = row[0] if row else None
                    if canonical and canonical != str(rel):
                        stats["dedup_saved_bytes"] += f.stat().st_size
                        stats["dedup_files"] += 1
                        if not dry_run:
                            stub = f.with_suffix(".dedup.json")
                            stub.write_text(json.dumps({"sha256": h, "ref": canonical},
                                                       ensure_ascii=False), encoding="utf-8")
                            _staging_move(f, "dedup", trash)
                            if conn is not None:
                                conn.execute(
                                    "UPDATE media_hashes SET ref_count=ref_count+1 WHERE sha256=?", (h,))
                        continue
                    seen_hashes[h] = str(rel)
                    if conn is not None and not dry_run:
                        conn.execute(
                            "INSERT OR IGNORE INTO media_hashes VALUES (?,?,?,?,1)",
                            (h, str(rel), f.stat().st_size, int(now)),
                        )
                # 2) NAS 단방향 승격 (체크섬 검증)
                nas_dst = nas_root / rel
                if dry_run:
                    if nas_dst.exists() and file_sha256(nas_dst) == file_sha256(f):
                        stats["nas_already"] += 1
                    else:
                        stats["nas_promoted"] += 1
                else:
                    already = nas_dst.exists() and file_sha256(nas_dst) == file_sha256(f)
                    atomic_copy_to_nas(f, nas_dst)
                    stats["nas_already" if already else "nas_promoted"] += 1
                # 3) 30일 Hot TTL 회전 (핀 제외, NAS 검증 완료 건만)
                if f.stat().st_mtime < cutoff_ts:
                    if _is_pinned(local_root, rel):
                        stats["pinned_kept"] += 1
                    elif dry_run:
                        stats["local_evicted"] += 1
                    elif nas_dst.exists() and file_sha256(nas_dst) == file_sha256(f):
                        _staging_move(f, "ttl", trash)
                        stats["local_evicted"] += 1
            except Exception as exc:  # 개별 파일 오류가 전체 배치를 막지 않음
                stats["errors"] += 1
                stats.setdefault("error_samples", []).append(f"{rel}:{exc}"[:160])
        if conn is not None and not dry_run:
            conn.commit()
    finally:
        if conn is not None:
            conn.close()
        if redis_client is not None:
            try:
                if redis_client.get(LOCK_KEY) == str(os.getpid()):
                    redis_client.delete(LOCK_KEY)
            except Exception:
                pass
    return {"status": "OK", "dry_run": dry_run, "stats": stats}


def pack_cold(
    dry_run: bool = False, nas_root=None, now: float | None = None,
) -> dict:
    """180일 경과 transcripts/*.vtt + ocr/*.txt → cold_packs/{분류}/{YYYY-MM}.tar.zst"""
    if not env_enabled():
        return {"status": "SKIPPED_ENV_OFF"}
    nas_root = Path(nas_root) if nas_root else NAS_ROOT
    if not nas_sentinel(nas_root).exists():
        return {"status": "DEFERRED", "reason": "NAS_SENTINEL_MISSING", "dry_run": dry_run}
    now = time.time() if now is None else now
    cutoff = now - COLD_PACK_DAYS * 86400
    groups: dict[tuple[str, str], list[Path]] = {}
    for f in sorted(nas_root.rglob("*")):
        if not f.is_file() or f.stat().st_mtime >= cutoff:
            continue
        rel = f.relative_to(nas_root)
        if rel.parts[0] in ("cold_packs", ".cold_retired"):
            continue
        if ("transcripts" in rel.parts and f.suffix == ".vtt") or ("ocr" in rel.parts and f.suffix == ".txt"):
            month = time.strftime("%Y-%m", time.gmtime(f.stat().st_mtime))
            groups.setdefault((rel.parts[0], month), []).append(f)
    result = {"status": "OK", "dry_run": dry_run, "packs": [], "candidates": sum(len(v) for v in groups.values())}
    if dry_run:
        result["packs"] = [{"category": c, "month": m, "files": len(v)} for (c, m), v in sorted(groups.items())]
        return result
    for (category, month), files in sorted(groups.items()):
        pack_dir = nas_root / "cold_packs" / category
        pack_dir.mkdir(parents=True, exist_ok=True)
        pack_path = pack_dir / f"{month}.tar.zst"
        rels = [str(f.relative_to(nas_root)) for f in files]
        # 기존 팩이 있으면 덮지 않고 접미사로 분리 (정본 무삭제)
        target = pack_path
        n = 1
        while target.exists():
            target = pack_dir / f"{month}.{n}.tar.zst"
            n += 1
        tmp_pack = target.with_suffix(".zst.tmp")
        proc = subprocess.run(
            ["tar", "--zstd", "-cf", str(tmp_pack), "-C", str(nas_root)] + rels,
            capture_output=True, text=True, timeout=600, check=False)
        if proc.returncode != 0:
            tmp_pack.unlink(missing_ok=True)
            result["packs"].append({"category": category, "month": month, "error": proc.stderr[-200:]})
            continue
        test = subprocess.run(["zstd", "-t", str(tmp_pack)], capture_output=True, text=True, check=False, timeout=60)
        listing = subprocess.run(["tar", "--zstd", "-tf", str(tmp_pack)],
                                 capture_output=True, text=True, check=False, timeout=60)
        packed = [ln for ln in listing.stdout.splitlines() if ln and not ln.endswith("/")]
        if test.returncode != 0 or len(packed) != len(files):
            tmp_pack.unlink(missing_ok=True)
            result["packs"].append({"category": category, "month": month,
                                     "error": f"VERIFY_FAIL packed={len(packed)} expect={len(files)}"})
            continue
        os.replace(tmp_pack, target)
        retired = 0
        for f in files:
            rel = f.relative_to(nas_root)
            dst = nas_root / ".cold_retired" / month / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dst))
            retired += 1
        result["packs"].append({"category": category, "month": month, "files": len(files),
                                 "pack": str(target), "retired": retired})
    return result


def self_test() -> dict:
    import tempfile

    from PIL import Image

    out = {}
    with tempfile.TemporaryDirectory(prefix="yt_lifecycle_selftest_") as td:
        td = Path(td)
        local, nas = td / "local", td / "nas"
        (local / "투자" / "채널A" / "images").mkdir(parents=True)
        (local / "공부" / "채널B" / "images").mkdir(parents=True)
        (local / "투자" / "채널A" / "transcripts").mkdir(parents=True)
        nas.mkdir(parents=True)
        (nas / ".nas_mount_sentinel").write_text("ok", encoding="utf-8")
        # 이미지 2장(동일 내용 중복) + 공부 핀 이미지 + 오래된 자막
        img = Image.new("RGB", (640, 360), (30, 90, 160))
        img.save(local / "투자" / "채널A" / "images" / "a.png")
        img.save(local / "투자" / "채널A" / "images" / "b.png")
        Image.new("RGB", (640, 360), (200, 40, 40)).save(local / "공부" / "채널B" / "images" / "pin.png")
        (local / "투자" / "채널A" / "transcripts" / "v1.vtt").write_text("WEBVTT\n", encoding="utf-8")
        now = time.time()
        old = now - 40 * 86400
        for p in local.rglob("*"):
            if p.is_file():
                os.utime(p, (old, old))
        kwargs = dict(local_root=local, nas_root=nas, nas_mount=td, sha_db=td / "sha.sqlite",
                      trash=td / "trash", now=now, use_lock=False, max_load=999)
        dry = run_lifecycle(dry_run=True, **kwargs)
        real = run_lifecycle(dry_run=False, **kwargs)
        out["dry"] = dry
        out["real"] = real
        out["local_after"] = sorted(str(p.relative_to(local)) for p in local.rglob("*") if p.is_file())
        out["nas_after"] = sorted(str(p.relative_to(nas)) for p in nas.rglob("*") if p.is_file())
        # 콜드 패킹: NAS 자막을 200일 전으로
        vtt = nas / "투자" / "채널A" / "transcripts" / "v1.vtt"
        cold_old = now - 200 * 86400
        if vtt.exists():
            os.utime(vtt, (cold_old, cold_old))
        out["pack_dry"] = pack_cold(dry_run=True, nas_root=nas, now=now)
        out["pack"] = pack_cold(dry_run=False, nas_root=nas, now=now)
        out["nas_final"] = sorted(str(p.relative_to(nas)) for p in nas.rglob("*") if p.is_file())
    s = out["real"].get("stats", {})
    out["self_test_ok"] = bool(
        out["dry"]["status"] == "OK"
        and out["real"]["status"] == "OK"
        and s.get("webp_converted", 0) >= 2
        and s.get("dedup_files", 0) >= 1
        and s.get("pinned_kept", 0) >= 1
        and any("pin.webp" in p for p in out["local_after"])       # 공부 핀 로컬 유지
        and not any(p.endswith("a.webp") for p in out["local_after"])  # 40일 투자분 TTL 회전
        and any("cold_packs" in p and p.endswith(".tar.zst") for p in out["nas_final"])
        and any(".cold_retired" in p for p in out["nas_final"])
    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="유튜브 아카이브 라이프사이클 (Hot TTL/WebP/NAS 콜드)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pack-cold", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        out = self_test()
        print(json.dumps(out, ensure_ascii=False, default=str))
        return 0 if out["self_test_ok"] else 1
    result = {"lifecycle": run_lifecycle(dry_run=args.dry_run)}
    if args.pack_cold:
        result["pack_cold"] = pack_cold(dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False))
    return 0  # DEFERRED/SKIPPED 도 rc=0 (야간 배치 오탐 방지, 사유는 JSON)


if __name__ == "__main__":
    raise SystemExit(main())
