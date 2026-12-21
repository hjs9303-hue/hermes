#!/usr/bin/env python3
"""yt_gen_handoff_docs.py — 00_INDEX.json(yt_index/v2) + README.md 자동 생성 + manifest 초기화.

설계 정본 §2: 수동 편집 금지, 00_INDEX.json에서 README 렌더링.
기존 00_INDEX.json 의 channels 목록은 호환을 위해 그대로 보존한다.
롤백: YT_HANDOFF_CONTRACT_V2=0 / YT_PIPE_V2=0 이면 생성 스킵(rc=0).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path

LOCAL_ROOT = Path(os.getenv("YT_LOCAL_ROOT", str(Path.home() / ".hermes/data/youtube_archive")))
NAS_MOUNT = Path(os.getenv("YT_NAS_MOUNT", "/mnt/nas_10tb"))
NAS_ROOT = Path(os.getenv("YT_NAS_ROOT", str(NAS_MOUNT / "hermes/04_에이전트_협업/공유/youtube_archive")))
SSOT = Path(os.getenv("YT_CHANNELS_SSOT",
                      str(NAS_MOUNT / "hermes/04_에이전트_협업/공유/yt_watch_channels_core.json")))
MANIFEST_DB = Path(os.getenv("YT_MANIFEST_DB", str(Path.home() / ".hermes/state/yt_manifest.db")))
KST = timezone(timedelta(hours=9))


def env_enabled() -> bool:
    return os.getenv("YT_PIPE_V2", "1") != "0" and os.getenv("YT_HANDOFF_CONTRACT_V2", "1") != "0"


def sha256_file(p: Path) -> str | None:
    if not p.exists():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    with tmp.open("r+b") as f:
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_existing_channels(root: Path) -> list:
    idx = root / "00_INDEX.json"
    if idx.exists():
        try:
            data = json.loads(idx.read_text(encoding="utf-8"))
            if isinstance(data.get("channels"), list):
                return data["channels"]
        except (json.JSONDecodeError, OSError):
            pass
    return []


def build_index(storage_role: str, channels: list) -> dict:
    return {
        "schema_version": "yt_index/v2",
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "storage_role": storage_role,
        "canonical_paths": {
            "channels_ssot": str(SSOT),
            "channels_ssot_sha256": sha256_file(SSOT),
            "local_hot_root": str(LOCAL_ROOT),
            "nas_cold_root": str(NAS_ROOT),
            "nas_sentinel": str(NAS_ROOT / ".nas_mount_sentinel"),
            "manifest_db": str(MANIFEST_DB),
            "manifest_jsonl": str(LOCAL_ROOT / "manifest.jsonl"),
            "staging_root": "/dev/shm/yt_stage",
        },
        "write_policy": {
            "workers_write_only_to": "local_hot_root",
            "nas_writer_exclusively": "yt_archive_lifecycle.py",
            "direct_delete_forbidden": True,
            "pinned_categories_no_ttl": ["공부"],
            "hot_ttl_days": 30,
            "cold_pack_days": 180,
        },
        "directory_key_contract": {
            "unicode_norm": "NFC",
            "immutable_key": "channel_id",
            "folder_resolution": "channel_id_map_first_then_legacy_korean_folder",
            "legacy_compat_preserved": True,
        },
        "env_switches": {
            "YT_PIPE_V2": {"default": "1", "off_effect": "모든 V2 게이트·TTL·OCR2단 비활성화, 기존 V1 복귀"},
            "YT_TTL_V2": {"default": "1", "off_effect": "야간 로컬->NAS 회전 및 WebP 변환 중지"},
            "YT_OCR_GATE_V2": {"default": "1", "off_effect": "2단 도식 판별 비활성화, 기존 tesseract 단독 실행"},
            "YT_BACKOFF_V2": {"default": "1", "off_effect": "Redis 서킷브레이커/적응형 백오프 비활성화"},
            "YT_HANDOFF_CONTRACT_V2": {"default": "1", "off_effect": "프리플라이트 강제 차단 대신 경고만"},
        },
        "agent_hard_rules": [
            "NEVER write directly to nas_cold_root from capture/backfill workers",
            "NEVER run os.remove/rm on archive files without checksum-verified NAS promotion",
            "NEVER skip yt_preflight_check.py before running capture or backfill",
            "NEVER edit README.md manually; regenerate via yt_gen_handoff_docs.py",
            "ALWAYS check yt_manifest.db video_id status before fetching from YouTube",
        ],
        "total_channels": len(channels),
        "channels": channels,
    }


def render_readme(index: dict) -> str:
    role = "LOCAL HOT CACHE (최근 30일 + 공부 핀)" if index["storage_role"] == "local_hot_cache" \
        else "NAS COLD CANONICAL (단일 정본, 야간 배치만 쓰기)"
    cp = index["canonical_paths"]
    return f"""<!-- AUTO-GENERATED FROM 00_INDEX.json — DO NOT EDIT MANUALLY -->
# YouTube Archive 안내 지도 (다음 세션 에이전트 필독)

- **저장소 역할**: {role}
- **스키마**: {index['schema_version']} · 생성 {index['generated_at']}
- **채널 정본(SSOT)**: `{cp['channels_ssot']}` (sha256 `{cp['channels_ssot_sha256']}`)
- **로컬 Hot**: `{cp['local_hot_root']}` · **NAS Cold**: `{cp['nas_cold_root']}`
- **매니페스트**: `{cp['manifest_db']}` (SQLite WAL) · 스테이징 `{cp['staging_root']}`

## 새 에이전트 30초 진입 절차
1. `python3 ~/.hermes/scripts/yt_preflight_check.py --role worker` 통과 확인
2. 이 폴더의 `00_INDEX.json` 확인 (역할·경로·스위치)
3. 수집 전 `yt_manifest.db`에서 video_id 상태 조회 (중복 수집 방지)

## 하드 룰
- 워커는 로컬 Hot에만 쓴다. NAS 정본 쓰기는 `yt_archive_lifecycle.py` 야간 배치 전용.
- 체크섬 검증 없는 삭제 금지 (스테이징 이동만).
- 공부 분류는 TTL 핀(영구 로컬 유지). 그 외 로컬 30일, NAS 180일 콜드 패킹.

## 즉시 롤백
```bash
YT_PIPE_V2=0  # 전체 V2 OFF, 기존 V1 복귀
```
"""


def init_manifest_db() -> dict:
    MANIFEST_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(MANIFEST_DB), timeout=10.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS videos (
                video_id TEXT PRIMARY KEY, channel_id TEXT NOT NULL,
                category TEXT NOT NULL, channel_folder_nfc TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN (
                    'QUEUED','META_DONE','VTT_DONE','OCR_DONE','SYNCED_NAS',
                    'FAILED_429','FAILED_TRANSIENT','SKIPPED_FILTER','DEAD_LETTER_PERMANENT')),
                stages_json TEXT NOT NULL, retry_count INTEGER NOT NULL DEFAULT 0,
                next_retry_at INTEGER DEFAULT NULL, last_error_code TEXT DEFAULT NULL,
                updated_at INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_videos_status_retry ON videos(status, next_retry_at);
            CREATE INDEX IF NOT EXISTS idx_videos_channel ON videos(channel_id, status);
            CREATE TABLE IF NOT EXISTS channel_aliases (
                channel_id TEXT PRIMARY KEY, canonical_folder_nfc TEXT NOT NULL,
                category TEXT NOT NULL, known_names_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived_readonly')),
                updated_at INTEGER NOT NULL);
            """
        )
        aliases = 0
        if SSOT.exists():
            try:
                data = json.loads(SSOT.read_text(encoding="utf-8"))
                rows = data if isinstance(data, list) else data.get("channels", [])
                now = int(datetime.now(KST).timestamp())
                for ch in rows:
                    if not isinstance(ch, dict):
                        continue
                    cid = ch.get("channel_id") or ch.get("id")
                    name = ch.get("title") or ch.get("name") or ""
                    if not cid or not name:
                        continue
                    folder = unicodedata.normalize(
                        "NFC", ch.get("rel_dir", name).split("/")[-1].replace(" ", "_"))
                    conn.execute(
                        "INSERT OR IGNORE INTO channel_aliases VALUES (?,?,?,?,?,?)",
                        (cid, folder, ch.get("cat") or ch.get("category") or "미분류",
                         json.dumps([name], ensure_ascii=False),
                         ch.get("status", "active") if ch.get("status") in ("active", "archived_readonly") else "active",
                         now))
                    aliases += 1
            except (json.JSONDecodeError, OSError):
                pass
        conn.commit()
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        quick = conn.execute("PRAGMA quick_check;").fetchone()[0]
        return {"db": str(MANIFEST_DB), "journal_mode": mode, "quick_check": quick,
                "aliases_seen": aliases}
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="유튜브 핸드오프 계약 문서 생성")
    ap.add_argument("--init-sentinel", action="store_true",
                    help="NAS 마운트 확인 후 센티넬 파일 생성")
    ap.add_argument("--local-only", action="store_true")
    args = ap.parse_args()
    if not env_enabled():
        print(json.dumps({"status": "SKIPPED_ENV_OFF"}, ensure_ascii=False))
        return 0
    channels = load_existing_channels(LOCAL_ROOT)
    out = {"status": "OK", "channels_preserved": len(channels)}
    local_index = build_index("local_hot_cache", channels)
    atomic_write(LOCAL_ROOT / "00_INDEX.json", json.dumps(local_index, ensure_ascii=False, indent=2))
    atomic_write(LOCAL_ROOT / "README.md", render_readme(local_index))
    out["local"] = str(LOCAL_ROOT)
    out["manifest"] = init_manifest_db()
    if not args.local_only:
        if str(NAS_MOUNT) == "/mnt/nas_10tb" and not os.path.ismount(str(NAS_MOUNT)):
            out["nas"] = "DEFERRED_NAS_NOT_MOUNTED"
        elif not NAS_ROOT.exists():
            out["nas"] = "DEFERRED_NAS_ROOT_MISSING"
        else:
            if args.init_sentinel and not (NAS_ROOT / ".nas_mount_sentinel").exists():
                atomic_write(NAS_ROOT / ".nas_mount_sentinel",
                             f"yt archive sentinel {datetime.now(KST).isoformat()}\n")
                out["sentinel_created"] = True
            nas_index = build_index("nas_cold_canonical", channels)
            atomic_write(NAS_ROOT / "00_INDEX.json", json.dumps(nas_index, ensure_ascii=False, indent=2))
            atomic_write(NAS_ROOT / "README.md", render_readme(nas_index))
            out["nas"] = str(NAS_ROOT)
            out["sentinel_exists"] = (NAS_ROOT / ".nas_mount_sentinel").exists()
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
