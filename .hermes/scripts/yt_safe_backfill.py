#!/usr/bin/env python3
"""yt_safe_backfill.py — 429 차단 방지 적응형 백오프 + bgutil POT + 체크포인트 재개.

설계 정본 §3-2: 동시성 1, 시간당 18편/일일 240편 캡, 지터 6~14초,
Redis 3단계 서킷브레이커(15분→60분→6시간), bgutil :4416 POT 헬스체크,
/dev/shm/yt_stage 스테이징, DEAD_LETTER_PERMANENT 영구실패 분류.
롤백: YT_PIPE_V2=0 또는 YT_BACKOFF_V2=0 이면 서킷/쿼터 우회.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import time
import urllib.request
from pathlib import Path

MANIFEST_DB = Path(os.getenv("YT_MANIFEST_DB", str(Path.home() / ".hermes/state/yt_manifest.db")))
STAGE_ROOT = Path(os.getenv("YT_STAGE_ROOT", "/dev/shm/yt_stage"))
BGUTIL_URL = os.getenv("YT_BGUTIL_URL", "http://127.0.0.1:4416")
HOURLY_CAP = int(os.getenv("YT_HOURLY_CAP", "18"))
DAILY_CAP = int(os.getenv("YT_DAILY_CAP", "240"))
COOLDOWN_STEPS = [900, 3600, 21600]  # 15m -> 60m -> 6h

PERMANENT_ERR_PATTERNS = (
    "Private video", "Video unavailable", "This video has been removed",
    "Join this channel to get access to members-only",
    "account associated with this video has been terminated",
    "This video is no longer available",
)
RATE_LIMIT_PATTERNS = (
    "HTTP Error 429", "Too Many Requests",
    "Sign in to confirm you’re not a bot",
    "Sign in to confirm you're not a bot",
    "HTTP Error 403",
)


def env_enabled() -> bool:
    return os.getenv("YT_PIPE_V2", "1") != "0" and os.getenv("YT_BACKOFF_V2", "1") != "0"


def classify_yt_error(stderr_text: str) -> str:
    low = (stderr_text or "").lower()
    for p in PERMANENT_ERR_PATTERNS:
        if p.lower() in low:
            return "DEAD_LETTER_PERMANENT"
    for p in RATE_LIMIT_PATTERNS:
        if p.lower() in low:
            return "FAILED_429"
    return "FAILED_TRANSIENT"


def check_bgutil_alive(url: str | None = None, timeout: float = 2.0) -> bool:
    base = (url or BGUTIL_URL).rstrip("/")
    ping = base if base.endswith("/ping") else base + "/ping"
    try:
        with urllib.request.urlopen(ping, timeout=timeout) as resp:
            return resp.status < 500
    except Exception:
        return False


class AdaptiveRateLimiter:
    """Redis 공유 서킷브레이커+쿼터. prefix 로 테스트 격리 가능."""

    def __init__(self, redis_client=None, prefix: str = "yt:", hourly_cap=None, daily_cap=None):
        if redis_client is None:
            import redis  # 지연 임포트: 모듈 임포트만으로 redis 불필요

            redis_client = redis.Redis(host="127.0.0.1", port=6379, decode_responses=True,
                                       socket_connect_timeout=2, socket_timeout=2)
        self.r = redis_client
        self.prefix = prefix
        self.hourly_cap = HOURLY_CAP if hourly_cap is None else hourly_cap
        self.daily_cap = DAILY_CAP if daily_cap is None else daily_cap

    def _k(self, name: str) -> str:
        return f"{self.prefix}{name}"

    def can_proceed(self) -> tuple[bool, str]:
        if not env_enabled():
            return True, "BYPASS_ENV_OFF"
        now = int(time.time())
        cool_until = int(self.r.get(self._k("cb:cool_until")) or 0)
        if now < cool_until:
            return False, f"CIRCUIT_OPEN_REMAINING_{cool_until - now}s"
        h_key = self._k(f"quota:h:{time.strftime('%Y%m%d%H')}")
        d_key = self._k(f"quota:d:{time.strftime('%Y%m%d')}")
        if int(self.r.get(h_key) or 0) >= self.hourly_cap:
            return False, "HOURLY_CAP_REACHED"
        if int(self.r.get(d_key) or 0) >= self.daily_cap:
            return False, "DAILY_CAP_REACHED"
        return True, "OK"

    def record_success(self) -> None:
        pipe = self.r.pipeline()
        h_key = self._k(f"quota:h:{time.strftime('%Y%m%d%H')}")
        d_key = self._k(f"quota:d:{time.strftime('%Y%m%d')}")
        pipe.incr(h_key); pipe.expire(h_key, 7200)
        pipe.incr(d_key); pipe.expire(d_key, 90000)
        pipe.set(self._k("cb:streak"), 0)
        pipe.execute()

    def record_429(self, jitter: bool = True) -> int:
        streak = int(self.r.incr(self._k("cb:streak")))
        self.r.expire(self._k("cb:streak"), 86400)
        idx = min(streak - 1, len(COOLDOWN_STEPS) - 1)
        base_wait = COOLDOWN_STEPS[idx]
        wait = int(base_wait * random.uniform(0.85, 1.25)) if jitter else base_wait
        self.r.set(self._k("cb:cool_until"), int(time.time()) + wait, ex=wait + 60)
        return wait

    def acquire_worker_lock(self, ttl_sec: int = 3600) -> bool:
        """동시성 1 보장 (max_concurrency=1)."""
        return bool(self.r.set(self._k("lock:backfill_worker"), str(os.getpid()), nx=True, ex=ttl_sec))

    def release_worker_lock(self) -> None:
        try:
            if self.r.get(self._k("lock:backfill_worker")) == str(os.getpid()):
                self.r.delete(self._k("lock:backfill_worker"))
        except Exception:
            pass

    def cleanup_test_keys(self) -> None:
        for key in self.r.scan_iter(match=f"{self.prefix}*"):
            self.r.delete(key)


def ensure_manifest_db(db_path: Path | None = None) -> sqlite3.Connection:
    """yt_manifest.db WAL 스키마 보장 (CONTRACT1 정본과 동일 DDL, IF NOT EXISTS)."""
    path = Path(db_path) if db_path else MANIFEST_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS videos (
            video_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            category TEXT NOT NULL,
            channel_folder_nfc TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN (
                'QUEUED','META_DONE','VTT_DONE','OCR_DONE','SYNCED_NAS',
                'FAILED_429','FAILED_TRANSIENT','SKIPPED_FILTER','DEAD_LETTER_PERMANENT'
            )),
            stages_json TEXT NOT NULL,
            retry_count INTEGER NOT NULL DEFAULT 0,
            next_retry_at INTEGER DEFAULT NULL,
            last_error_code TEXT DEFAULT NULL,
            updated_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_videos_status_retry ON videos(status, next_retry_at);
        CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id, status);
        CREATE TABLE IF NOT EXISTS channel_aliases (
            channel_id TEXT PRIMARY KEY,
            canonical_folder_nfc TEXT NOT NULL,
            category TEXT NOT NULL,
            known_names_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived_readonly')),
            updated_at INTEGER NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def cleanup_orphan_staging(stage_root: Path | None = None, max_age_sec: int = 6 * 3600) -> int:
    """6시간 초과 고아 스테이징 청소 (설계 §4-1 헛점 4)."""
    root = Path(stage_root) if stage_root else STAGE_ROOT
    if not root.exists():
        return 0
    removed = 0
    cutoff = time.time() - max_age_sec
    for child in root.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def build_ytdlp_cmd(video_id: str, out_dir: Path, use_bgutil: bool) -> list[str]:
    ytdlp = shutil.which("yt-dlp") or str(Path.home() / ".hermes/hermes-agent/.venv/bin/yt-dlp")
    cmd = [
        ytdlp, "--skip-download", "--write-subs", "--write-auto-subs",
        "--sub-langs", "ko,ko-KR,en", "--sub-format", "vtt",
        "--sleep-requests", "2.5", "--retries", "1", "--socket-timeout", "20",
        "--no-warnings",
        "-o", str(Path(out_dir) / "%(id)s.%(ext)s"),
    ]
    if use_bgutil:
        cmd += ["--extractor-args",
                f"youtube:pot_provider=bgutil_http;bgutil_http_base_url={BGUTIL_URL}"]
    cmd.append(f"https://www.youtube.com/watch?v={video_id}")
    return cmd


def process_video_checkpointed(
    conn: sqlite3.Connection,
    limiter: AdaptiveRateLimiter,
    row: dict,
    runner=None,
    sleep_fn=None,
    stage_root: Path | None = None,
    dest_dir: Path | None = None,
    jitter_sleep: bool = True,
) -> str:
    """VTT 단계 체크포인트 처리. 이미 완료된 단계는 재요청하지 않는다."""
    runner = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False))
    sleep_fn = sleep_fn or time.sleep
    vid = row["video_id"]
    stages = json.loads(row.get("stages_json") or "{}")
    if stages.get("vtt", {}).get("ok"):
        return "SKIPPED_ALREADY_DONE"

    ok, reason = limiter.can_proceed()
    if not ok:
        return reason

    root = Path(stage_root) if stage_root else STAGE_ROOT
    stage_dir = root / vid
    stage_dir.mkdir(parents=True, exist_ok=True)
    use_bgutil = check_bgutil_alive()
    if jitter_sleep:
        sleep_fn(random.uniform(6.0, 14.0))
    proc = runner(build_ytdlp_cmd(vid, stage_dir, use_bgutil))
    if proc.returncode != 0:
        err_cls = classify_yt_error(getattr(proc, "stderr", "") or "")
        if err_cls == "FAILED_429":
            wait_s = limiter.record_429()
            next_ts = int(time.time()) + wait_s
        elif err_cls == "DEAD_LETTER_PERMANENT":
            next_ts = None
        else:
            next_ts = int(time.time()) + 1800
        conn.execute(
            "UPDATE videos SET status=?, retry_count=retry_count+1, next_retry_at=?, "
            "last_error_code=?, updated_at=? WHERE video_id=?",
            (err_cls, next_ts, (getattr(proc, "stderr", "") or "")[-200:], int(time.time()), vid),
        )
        conn.commit()
        return err_cls

    # 스테이징 산출물을 최종 폴더로 원자적 이동 (dest 지정 시)
    moved = []
    if dest_dir is not None:
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        for f in sorted(stage_dir.glob("*")):
            if f.is_file():
                tmp = dest_dir / f".{f.name}.tmp.{os.getpid()}"
                shutil.copy2(f, tmp)
                os.replace(tmp, dest_dir / f.name)
                moved.append(f.name)
    stages["vtt"] = {"ok": True, "ts": int(time.time()), "files": moved, "bgutil": use_bgutil}
    conn.execute(
        "UPDATE videos SET status='VTT_DONE', stages_json=?, next_retry_at=NULL, "
        "last_error_code=NULL, updated_at=? WHERE video_id=?",
        (json.dumps(stages, ensure_ascii=False), int(time.time()), vid),
    )
    conn.commit()
    limiter.record_success()
    return "OK"


def self_test() -> dict:
    """실 Redis(격리 prefix)+임시 SQLite+가짜 runner 합성 검증. 실 쿼터/서킷 무오염."""
    import tempfile

    results = {}
    prefix = f"yt:selftest:{os.getpid()}:"
    limiter = AdaptiveRateLimiter(prefix=prefix, hourly_cap=2, daily_cap=3)
    try:
        results["can_proceed_initial"] = limiter.can_proceed()
        limiter.record_success(); limiter.record_success()
        results["hourly_cap"] = limiter.can_proceed()  # 2/2 → HOURLY_CAP_REACHED 기대
        # 서킷 3단계 (지터 끄고 결정론 검증)
        waits = [limiter.record_429(jitter=False) for _ in range(3)]
        results["cooldown_steps"] = waits
        results["circuit_open"] = limiter.can_proceed()
        results["bgutil_alive"] = check_bgutil_alive()
        results["classify"] = {
            "429": classify_yt_error("HTTP Error 429: Too Many Requests"),
            "permanent": classify_yt_error("Private video"),
            "transient": classify_yt_error("Connection reset"),
        }
        results["worker_lock"] = limiter.acquire_worker_lock()
        results["worker_lock_second"] = limiter.acquire_worker_lock()
        limiter.release_worker_lock()
    finally:
        limiter.cleanup_test_keys()

    with tempfile.TemporaryDirectory(prefix="yt_backfill_selftest_") as td:
        td = Path(td)
        conn = ensure_manifest_db(td / "manifest.db")
        now = int(time.time())
        for vid in ("vid_ok", "vid_429", "vid_dead"):
            conn.execute(
                "INSERT INTO videos VALUES (?,?,?,?, 'QUEUED', '{}', 0, NULL, NULL, ?)",
                (vid, "UC_test", "공부", "테스트채널", now),
            )
        conn.commit()

        class FakeProc:
            def __init__(self, rc, stderr=""):
                self.returncode, self.stderr, self.stdout = rc, stderr, ""

        def make_runner(kind):
            def run(cmd):
                if kind == "ok":
                    out = Path(cmd[cmd.index("-o") + 1].replace("%(id)s", "vid_ok").replace("%(ext)s", "ko.vtt"))
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text("WEBVTT\n", encoding="utf-8")
                    return FakeProc(0)
                if kind == "429":
                    return FakeProc(1, "HTTP Error 429: Too Many Requests")
                return FakeProc(1, "Private video")
            return run

        lim2 = AdaptiveRateLimiter(prefix=f"yt:selftest2:{os.getpid()}:")
        try:
            dest = td / "dest"
            r_ok = process_video_checkpointed(
                conn, lim2, {"video_id": "vid_ok", "stages_json": "{}"},
                runner=make_runner("ok"), sleep_fn=lambda s: None,
                stage_root=td / "stage", dest_dir=dest, jitter_sleep=False)
            # 체크포인트 재개: 완료분 재요청 없음
            row = conn.execute("SELECT stages_json FROM videos WHERE video_id='vid_ok'").fetchone()
            r_again = process_video_checkpointed(
                conn, lim2, {"video_id": "vid_ok", "stages_json": row[0]},
                runner=make_runner("429"), sleep_fn=lambda s: None,
                stage_root=td / "stage", jitter_sleep=False)
            r_429 = process_video_checkpointed(
                conn, lim2, {"video_id": "vid_429", "stages_json": "{}"},
                runner=make_runner("429"), sleep_fn=lambda s: None,
                stage_root=td / "stage", jitter_sleep=False)
            # 429 서킷이 열렸으므로 영구실패 건은 서킷 차단으로 반환되는 게 정상.
            # 분류 자체는 위 classify 로 검증했고, 여기선 서킷 우선순위를 확인한다.
            r_dead_blocked = process_video_checkpointed(
                conn, lim2, {"video_id": "vid_dead", "stages_json": "{}"},
                runner=make_runner("dead"), sleep_fn=lambda s: None,
                stage_root=td / "stage", jitter_sleep=False)
            lim2.cleanup_test_keys()
            r_dead = process_video_checkpointed(
                conn, lim2, {"video_id": "vid_dead", "stages_json": "{}"},
                runner=make_runner("dead"), sleep_fn=lambda s: None,
                stage_root=td / "stage", jitter_sleep=False)
            statuses = {r[0]: r[1] for r in conn.execute("SELECT video_id, status FROM videos")}
            results["checkpoint"] = {
                "ok": r_ok, "again": r_again, "r429": r_429,
                "dead_blocked_by_circuit": r_dead_blocked, "dead": r_dead,
                "statuses": statuses,
                "dest_files": sorted(p.name for p in dest.glob("*")) if dest.exists() else [],
            }
            # 고아 스테이징 청소
            orphan = td / "stage" / "orphan_old"
            orphan.mkdir(parents=True, exist_ok=True)
            old = time.time() - 7 * 3600
            os.utime(orphan, (old, old))
            results["orphan_cleaned"] = cleanup_orphan_staging(td / "stage")
        finally:
            lim2.cleanup_test_keys()
            conn.close()

    ok = (
        results["can_proceed_initial"] == (True, "OK")
        and results["hourly_cap"] == (False, "HOURLY_CAP_REACHED")
        and results["cooldown_steps"] == COOLDOWN_STEPS
        and results["circuit_open"][0] is False
        and results["classify"] == {"429": "FAILED_429", "permanent": "DEAD_LETTER_PERMANENT",
                                     "transient": "FAILED_TRANSIENT"}
        and results["worker_lock"] is True and results["worker_lock_second"] is False
        and results["checkpoint"]["ok"] == "OK"
        and results["checkpoint"]["again"] == "SKIPPED_ALREADY_DONE"
        and results["checkpoint"]["r429"] == "FAILED_429"
        and results["checkpoint"]["dead"] == "DEAD_LETTER_PERMANENT"
        and results["checkpoint"]["statuses"].get("vid_ok") == "VTT_DONE"
        and results["orphan_cleaned"] >= 1
    )
    results["self_test_ok"] = ok
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="유튜브 안전 백필 (서킷브레이커+bgutil+체크포인트)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check", action="store_true", help="서킷/쿼터/bgutil 상태만 출력")
    ap.add_argument("--video-id", default="")
    ap.add_argument("--channel-id", default="")
    ap.add_argument("--category", default="")
    ap.add_argument("--channel-folder", default="")
    ap.add_argument("--dest-dir", default="")
    args = ap.parse_args()

    if args.self_test:
        out = self_test()
        print(json.dumps(out, ensure_ascii=False, default=str))
        return 0 if out["self_test_ok"] else 1
    if args.check:
        limiter = AdaptiveRateLimiter()
        print(json.dumps({
            "enabled": env_enabled(), "can_proceed": limiter.can_proceed(),
            "bgutil_alive": check_bgutil_alive(), "bgutil_url": BGUTIL_URL,
            "hourly_cap": HOURLY_CAP, "daily_cap": DAILY_CAP,
            "stage_root": str(STAGE_ROOT),
            "orphan_cleaned": cleanup_orphan_staging(),
        }, ensure_ascii=False))
        return 0
    if args.video_id:
        conn = ensure_manifest_db()
        now = int(time.time())
        conn.execute(
            "INSERT OR IGNORE INTO videos VALUES (?,?,?,?, 'QUEUED', '{}', 0, NULL, NULL, ?)",
            (args.video_id, args.channel_id or "unknown", args.category or "미분류",
             args.channel_folder or "unknown", now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM videos WHERE video_id=?", (args.video_id,)).fetchone()
        limiter = AdaptiveRateLimiter()
        if not limiter.acquire_worker_lock():
            print(json.dumps({"result": "SKIPPED_LOCKED"}, ensure_ascii=False))
            return 0
        try:
            cleanup_orphan_staging()
            result = process_video_checkpointed(
                conn, limiter, dict(row),
                dest_dir=Path(args.dest_dir) if args.dest_dir else None)
        finally:
            limiter.release_worker_lock()
            conn.close()
        print(json.dumps({"video_id": args.video_id, "result": result}, ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
