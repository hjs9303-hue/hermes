#!/usr/bin/env python3
"""
범용 NAS 텔레그램 이미지 분석기.
- 채널 목록을 canonical_paths에서 자동 로드
- 각 채널 photos/ 폴더 스캔 → 5435 중복 확인 → 비전 분석 → 저장
- 상태 파일: /tmp/nas_channel_<channel_id>_state.json
- 사용: python3 nas_universal_image_analyzer.py [channel_id] [--limit N] [--dry-run]
"""

import os
import sys
import json
import base64
import re
import time
import hashlib
import fcntl
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

import httpx
import psycopg2

# ── 경로 ──────────────────────────────────────────────────────────────
HERMES_HOME = os.environ.get("HERMES_HOME", "/home/fred9303/.hermes")
# HOME이 프로필 홈인 경우를 대비해 절대 경로 사용
if not os.path.exists(os.path.join(HERMES_HOME, "libs", "core", "__init__.py")):
    HERMES_HOME = "/home/fred9303/.hermes"
_scripts_path = os.path.join(HERMES_HOME, "scripts", "investment")
_libs_path = os.path.join(HERMES_HOME, "libs")
_libs_core_path = os.path.join(HERMES_HOME, "libs", "core")

# sys.path에 직접 추가
for _p in [_scripts_path, _libs_path, _libs_core_path]:
    if _p not in sys.path:
        sys.path.insert(0, _p)

# .pth 파일 문제로 직접 임포트
import importlib.util as _iu
def _import_from_path(name, path):
    spec = _iu.spec_from_file_location(name, path)
    mod = _iu.module_from_spec(spec)
    _iu.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.modules[name] = mod
    return mod

# libs.core.asset_mapper 임포트
_apispec = _iu.spec_from_file_location("libs.core", _libs_core_path + "/__init__.py")
_libs_core_mod = _iu.module_from_spec(_apispec)
sys.modules["libs.core"] = _libs_core_mod
_apispec.loader.exec_module(_libs_core_mod)
_asset_mapper_mod = _iu.spec_from_file_location("libs.core.asset_mapper", _libs_core_path + "/asset_mapper.py")
asset_mapper_mod = _iu.module_from_spec(_asset_mapper_mod)
sys.modules["libs.core.asset_mapper"] = asset_mapper_mod
_asset_mapper_mod.loader.exec_module(asset_mapper_mod)
AssetMapper = asset_mapper_mod.AssetMapper

# canonical_paths 임포트
_canonical_spec = _iu.spec_from_file_location("canonical_paths", _scripts_path + "/canonical_paths.py")
_canonical_mod = _iu.module_from_spec(_canonical_spec)
sys.modules["canonical_paths"] = _canonical_mod
_canonical_spec.loader.exec_module(_canonical_mod)
from canonical_paths import get_nas_root, get_channel_dir, list_channels

try:
    asset_mapper = AssetMapper()
except Exception:
    class DummyMapper:
        def normalize(self, v):
            return v.strip() if isinstance(v, str) else v
    asset_mapper = DummyMapper()

import importlib.util
# save_to_5435.py에서 libs.core.db_config를 import하므로 sys.path에 추가
import sys as _sys
if '/home/fred9303/.hermes/libs' not in _sys.path:
    _sys.path.insert(0, '/home/fred9303/.hermes/libs')
spec = importlib.util.spec_from_file_location(
    "save_to_5435",
    "/home/fred9303/.hermes/scripts/knowledge_base/save_to_5435.py",
)
save_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save_mod)
def _get_db_conn():
    return save_mod.get_connection()

# ── 상수 ──────────────────────────────────────────────────────────────
STATE_DIR = Path("/tmp")


# ── 상태 파일 ──────────────────────────────────────────────────────────
def state_path(channel_id: str) -> Path:
    return STATE_DIR / f"nas_channel_{channel_id}_state.json"


def load_state(channel_id: str) -> dict:
    p = state_path(channel_id)
    if p.exists():
        with p.open() as f:
            return json.load(f)
    return {"processed": {}, "stats": {"saved": 0, "skipped": 0, "failed": 0, "skipped_not_chart": 0}}


def save_state(channel_id: str, state: dict):
    p = state_path(channel_id)
    tmp = p.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    tmp.replace(p)


# ── 비전 분석 ─────────────────────────────────────────────────────────
def _load_nvidia_key() -> str | None:
    if not NVIDIA_KEY_PATH.exists():
        return None
    return NVIDIA_KEY_PATH.read_text().strip()


def analyze_image(image_path: Path, text_content: str) -> dict | None:
    prompt = f"""Return ONLY one JSON object and nothing else. No markdown, no Korean explanation.
Allowed keys: methodology, pattern, signal, timeframe, asset, confidence, reasoning.
Rules:
- methodology: list of strings visible in image.
- pattern: list of strings visible in image.
- signal: BUY/SELL/HOLD.
- timeframe: chart timeframe string or null.
- asset: ticker/name visible or null.
- confidence: 0..1 number.
- reasoning: 1-2 sentences, specific to image.
Example:
{{"methodology":["20일 이동평균선 지지"],"pattern":["상승 삼각형"],"signal":"BUY","timeframe":"1d","asset":"AAPL","confidence":0.8,"reasoning":"이미지에서 AAPL 차트가 확인된다."}}
Context: {text_content[:300]}
JSON:"""

    mime = "image/jpeg"
    if image_path.suffix.lower() == ".png":
        mime = "image/png"
    elif image_path.suffix.lower() == ".webp":
        mime = "image/webp"
    elif image_path.suffix.lower() == ".gif":
        mime = "image/gif"

    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    headers = {"Content-Type": "application/json"}
    payload = {
        "task": "investment_image",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            }
        ],
        "temperature": 0.2,
        "max_tokens": 1000,
    }

    # 프록시에 직접 호출 (dispatcher 우회)
    # proxy이 investment_image task를 처리하도록
    import httpx

    proxy_url = os.getenv("LLM_PROXY_URL", "http://127.0.0.1:18081/v1/chat/completions")

    try:
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0, read=60.0)) as client:
            resp = client.post(proxy_url, json=payload, timeout=60.0)
            resp.raise_for_status()
            content = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        if not content:
            print(f"[WARN] Empty response for {image_path.name}", flush=True)
            return None
        return {"raw": content, "provider": "proxy"}
    except Exception as e:
        print(f"[WARN] Proxy call failed for {image_path.name}: {type(e).__name__}", flush=True)
        return None


def extract_structured(raw: str) -> dict:
    if not raw or not isinstance(raw, str):
        return {}
    # Find ALL { ... } balanced blocks, return the first valid JSON object.
    # This handles LLM outputs like "Here is the JSON: {...}" where a naive
    # first-brace-to-last-brace span would include trailing prose or fail.
    depth = 0
    start = -1
    for i, ch in enumerate(raw):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    candidate = raw[start : i + 1]
                    try:
                        obj = json.loads(candidate)
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        pass
                    start = -1
    return {}


def normalize_asset(value) -> str | None:
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    if not v or v.lower() in ("null", "string|null", "없음", "undefined", "n/a"):
        return None
    if "|" in v or "placeholder" in v.lower():
        return None
    norm = asset_mapper.normalize(v)
    return norm if norm else v


def save_to_5435(image_path: str, text_content: str, analysis: dict | None, channel_id: str) -> dict:
    structured = extract_structured(analysis.get("raw", "")) if analysis else {}
    asset = normalize_asset(structured.get("asset"))
    confidence = structured.get("confidence", 0.5)
    if isinstance(confidence, list):
        confidence = confidence[0] if confidence else 0.5
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.5

    concept_name = f"NAS {channel_id} | {Path(image_path).name}"
    concept_id = save_mod.concept_id_from(concept_name)
    object_id = save_mod.object_id_from(concept_id)

    definition_text = text_content[:500]
    for field in ("methodology", "pattern", "signal", "timeframe", "asset", "reasoning"):
        val = structured.get(field)
        if val:
            definition_text += f"\n{field}: {val}"

    concept = {
        "concept_id": concept_id,
        "name": concept_name[:200],
        "definition": definition_text[:1500],
        "domain": "investment",
        "type": "observation_candidate",
        "aliases": [f"channel:{channel_id}", image_path],
        "tags": ["nas_image", "telegram", channel_id],
        "source_type": "telegram",
        "source_chunks": [
            {
                "source_record_id": f"nas:{channel_id}:{Path(image_path).name}",
                "document_id": image_path,
                "chunk_id": f"nas-{channel_id}-{Path(image_path).stem}",
                "source_type": "telegram",
                "source_id": f"nas:{channel_id}:{Path(image_path).name}",
                "text": text_content[:500],
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_file": str(image_path),
                "original_media": [image_path],
                "message_timestamp": "",
            }
        ],
        "evidence": [
            {
                "source_document": image_path,
                "source_type": "telegram_image",
                "claim_id": f"nas-{channel_id}-{Path(image_path).stem}",
                "text": text_content[:300],
                "confidence": confidence,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ],
        "relations": [],
        "quality": {"confidence": confidence, "source": "original_nas", "structured": bool(structured)},
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    knowledge_object = {
        "object_id": object_id,
        "concept_id": concept_id,
        "name": concept_name[:200],
        "definition": definition_text[:1500],
        "domain": "investment",
        "type": "observation_candidate",
        "aliases": [],
        "tags": concept["tags"],
        "source_chunks": concept["source_chunks"],
        "evidence": concept["evidence"],
        "relations": [],
        "quality": {"confidence": confidence, "source": "original_nas"},
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    relations = []
    if asset:
        asset_concept_id = save_mod.concept_id_from(asset)
        try:
            conn_tmp = _get_db_conn()
            cur = conn_tmp.cursor()
            cur.execute("SELECT 1 FROM concepts WHERE concept_id = %s", (asset_concept_id,))
            if cur.fetchone():
                relations.append(
                    {
                        "relation_id": save_mod.relation_id_from(concept_id, asset_concept_id, "analyzes_asset"),
                        "source_id": concept_id,
                        "target_id": asset_concept_id,
                        "relation_type": "analyzes_asset",
                        "confidence": confidence,
                        "evidence": concept["evidence"],
                        "source": "original_nas",
                        "status": "candidate",
                        "reasons": [f"asset:{asset}", f"channel:{channel_id}"],
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
        finally:
            conn_tmp.close()

    conn = _get_db_conn()
    try:
        conn.autocommit = False
        save_mod.save_concept(concept)
        save_mod._upsert_knowledge_object(conn, knowledge_object)
        for rel in relations:
            save_mod._upsert_relation(conn, rel)
        conn.commit()
        return {"status": "saved", "concept_id": concept_id, "asset": asset}
    except Exception as e:
        conn.rollback()
        return {"status": "error", "error": str(e)}
    finally:
        conn.close()


# ── 프로세스 락 ────────────────────────────────────────────────────────
class ChannelLock:
    def __init__(self, channel_id: str):
        self.channel_id = channel_id
        self.lock_path = Path(f"/tmp/nas_universal_image_analyzer_{channel_id}.lock")
        self._fd = None

    def __enter__(self):
        try:
            self._fd = open(self.lock_path, "a+")
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fd.seek(0)
            self._fd.truncate()
            self._fd.write(f"pid={os.getpid()}\nstarted={datetime.now().isoformat()}\n")
            self._fd.flush()
            return self
        except (BlockingIOError, OSError):
            existing = ""
            try:
                if self._fd:
                    self._fd.seek(0)
                    existing = self._fd.read().strip().replace("\n", ", ")
            except Exception:
                pass
            print(f"[{self.channel_id}] 이미 동일 채널의 분석 프로세스가 실행 중입니다 ({existing}). 중복 실행을 방지하기 위해 작업을 건너뜁니다.", flush=True)
            if self._fd:
                try:
                    self._fd.close()
                except Exception:
                    pass
                self._fd = None
            return None

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._fd:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                self._fd.close()
            except Exception:
                pass
            self._fd = None


# ── 채널 처리 ──────────────────────────────────────────────────────────
def process_channel(channel_id: str, limit: int | None = None, dry_run: bool = False):
    if not dry_run:
        with ChannelLock(channel_id) as lock:
            if lock is None:
                return
            try:
                from libs.core.concurrency_slot import GlobalSlotLock
                slot_ctx = GlobalSlotLock("heavy_compute", max_slots=2)
            except Exception:
                slot_ctx = None

            if slot_ctx:
                with slot_ctx as slot:
                    if slot is None:
                        print(f"[{channel_id}] 서버 전역 연산 슬롯(최대 2개)이 모두 사용 중입니다. 과부하 방지를 위해 작업을 건너뜁니다.", flush=True)
                        return
                    return _process_channel_internal(channel_id, limit=limit, dry_run=False)
            else:
                return _process_channel_internal(channel_id, limit=limit, dry_run=False)
    else:
        return _process_channel_internal(channel_id, limit=limit, dry_run=True)


def _process_channel_internal(channel_id: str, limit: int | None = None, dry_run: bool = False):
    channels = list_channels()
    ch_info = None
    for ch in channels:
        if ch["id"] == channel_id:
            ch_info = ch
            break
    if not ch_info:
        print(f"Unknown channel_id: {channel_id}")
        return

    channel_name = ch_info["name"]
    photos_dir = Path(ch_info["dir"]) / "photos"
    if not photos_dir.exists():
        print(f"No photos dir: {photos_dir}")
        return

    files = sorted(
        [p for p in photos_dir.iterdir() if p.is_file() and not p.name.endswith("_thumb.jpg")]
    )
    print(f"[{channel_id}] {channel_name}: {len(files)} images", flush=True)

    state = load_state(channel_id)
    processed = state["processed"]
    stats = state["stats"]

    todo = []
    for fp in files:
        key = str(fp)
        if key in processed:
            continue
        todo.append(fp)
        if limit and len(todo) >= limit:
            break

    print(f"[{channel_id}] todo: {len(todo)} (limit={limit})", flush=True)
    if dry_run:
        return

    for idx, fp in enumerate(todo, 1):
        text = ""
        # Try load message text from HTML if available
        html_path = Path(ch_info["dir"]) / "messages.html"
        if html_path.exists():
            text = extract_text_for_image(html_path, fp.name)

        analysis = analyze_image(fp, text)
        if not analysis:
            processed[str(fp)] = "failed"
            stats["failed"] += 1
            if idx % 5 == 0:
                print(f"[{channel_id}] {idx}/{len(todo)} failed={stats['failed']}", flush=True)
                try: save_state(channel_id, state)
                except Exception: pass
            continue

        structured = extract_structured(analysis.get("raw", ""))
        if not structured:
            processed[str(fp)] = "failed"
            stats["failed"] += 1
            if idx % 5 == 0:
                print(f"[{channel_id}] {idx}/{len(todo)} failed={stats['failed']}", flush=True)
                try: save_state(channel_id, state)
                except Exception: pass
            continue

        try:
            result = save_to_5435(str(fp), text, analysis, channel_id)
        except Exception as e:
            result = {"status": "error", "error": str(e)}
            processed[str(fp)] = "failed"
            stats["failed"] += 1
            print(f"[{channel_id}] {idx}/{len(todo)} save_error: {e}", flush=True)
            if idx % 5 == 0:
                print(f"[{channel_id}] {idx}/{len(todo)} failed={stats['failed']}", flush=True)
            try:
                save_state(channel_id, state)
            except Exception:
                pass
            continue
        if result.get("status") == "saved":
            processed[str(fp)] = "saved"
            stats["saved"] += 1
        else:
            processed[str(fp)] = "failed"
            stats["failed"] += 1
            print(f"[{channel_id}] {idx}/{len(todo)} save_failed: {result}", flush=True)
            if idx % 5 == 0:
                print(f"[{channel_id}] {idx}/{len(todo)} failed={stats['failed']}", flush=True)
            try:
                save_state(channel_id, state)
            except Exception:
                pass
        # Save state every 5 for progress tracking
        if idx % 5 == 0:
            try:
                save_state(channel_id, state)
            except Exception:
                pass

    try:
        save_state(channel_id, state)
    except Exception:
        pass
    print(f"[{channel_id}] DONE: saved={stats['saved']} failed={stats['failed']}", flush=True)
    return state


def extract_text_for_image(html_path: Path, image_name: str) -> str:
    try:
        from bs4 import BeautifulSoup
        text = html_path.read_text(errors="ignore")
        soup = BeautifulSoup(text, "html.parser")
        # crude: find image filename in message nodes and return nearby text
        for node in soup.select(".message"):
            cls = " ".join(node.get("class", []))
            if "service" in cls:
                continue
            if node.find("img"):
                img = node.find("img")
                src = img.get("src", "")
                if image_name.replace("_thumb.jpg", ".jpg") in src or image_name in src:
                    txt = node.get_text(" ", strip=True)
                    return txt[:500]
        return ""
    except Exception:
        return ""


# ── 진입점 ─────────────────────────────────────────────────────────────
def main():
    import argparse

    parser = argparse.ArgumentParser(description="NAS universal image analyzer")
    parser.add_argument("channel_id", nargs="?", help="Channel ID to process (omit for all)")
    parser.add_argument("--limit", type=int, help="Max images per channel")
    parser.add_argument("--dry-run", action="store_true", help="Count only")
    args = parser.parse_args()

    if args.channel_id:
        channels = [args.channel_id]
    else:
        channels = [ch["id"] for ch in list_channels()]

    for cid in channels:
        process_channel(cid, limit=args.limit, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
