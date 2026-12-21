#!/usr/bin/env python3
"""yt_free_vision_refiner.py — Stage 2 무료 비전 0토큰 야간 배치 워커 (261221-YT-VISION-REFINE1)

ocr_refine_queue.jsonl (Stage 1 OCR 게이트가 적재한 PENDING 잡)을 소비해
유료/무료 비전 모델로 수식·도식 설명을 정제해 원본 OCR md 하단에
`## [Stage2 정제]` 블록만 덧붙인다. Stage 1 원문은 절대 수정하지 않는다.

규칙:
  - 일일 무료 쿼터 하드 캡 150장 (NVIDIA NIM Vision + Gemini Free Tier 합산)
  - 우선순위: 공부 축 수식(MATH_SLIDE_REFINE) 1순위 → 투자 차트 도식 2순위
  - 429 / 타임아웃 → 잡을 PENDING 으로 유지하고 다음 날로 이월 (파이프라인 중단 0)
  - 롤백: YT_OCR_GATE_V2=0 또는 YT_PIPE_V2=0 또는 YT_VISION_REFINE_V2=0 이면 즉시 OFF

사용:
  python3 ~/.hermes/scripts/yt_free_vision_refiner.py --dry-run
  python3 ~/.hermes/scripts/yt_free_vision_refiner.py            # 1회 배치 실행
  python3 ~/.hermes/scripts/yt_free_vision_refiner.py --max 10
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import date
from pathlib import Path

HOME = Path.home()
STATE_DIR = Path(os.getenv("YT_VISION_STATE_DIR", str(HOME / ".hermes/state")))
QUEUE_PATH = Path(os.getenv("YT_REFINE_QUEUE", str(STATE_DIR / "ocr_refine_queue.jsonl")))
QUOTA_FILE = STATE_DIR / "yt_free_vision_quota.json"
LOCK_FILE = STATE_DIR / "yt_free_vision_refiner.lock"

DAILY_CAP = int(os.getenv("YT_VISION_DAILY_CAP", "150"))
VISION_ENDPOINT = os.getenv("YT_VISION_ENDPOINT", "http://127.0.0.1:8090/vision")
VISION_TIMEOUT = int(os.getenv("YT_VISION_TIMEOUT", "90"))
BRIDGE_TOKEN = os.getenv("PICKLE_BRIDGE_TOKEN", "")

MARKER = "## [Stage2 정제]"


def env_enabled() -> bool:
    for k in ("YT_PIPE_V2", "YT_OCR_GATE_V2", "YT_VISION_REFINE_V2"):
        if os.getenv(k, "1") == "0":
            return False
    return True


def _load_quota() -> dict:
    try:
        d = json.loads(QUOTA_FILE.read_text(encoding="utf-8"))
        if d.get("date") == date.today().isoformat():
            return d
    except Exception:
        pass
    return {"date": date.today().isoformat(), "used": 0}


def _save_quota(q: dict) -> None:
    try:
        QUOTA_FILE.parent.mkdir(parents=True, exist_ok=True)
        QUOTA_FILE.write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _read_queue() -> list[dict]:
    if not QUEUE_PATH.exists():
        return []
    jobs = []
    for line in QUEUE_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            jobs.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return jobs


def _write_queue(jobs: list[dict]) -> None:
    tmp = QUEUE_PATH.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in jobs), encoding="utf-8")
    os.replace(tmp, QUEUE_PATH)


def _priority(job: dict) -> tuple:
    """공부 수식 1순위, 투자 도식 2순위, 나머지 뒤. 오래된 것 먼저."""
    cls = job.get("class", "")
    cat = job.get("category", "")
    if cls == "MATH_SLIDE_REFINE" or cat == "공부":
        rank = 0
    elif cat == "투자":
        rank = 1
    else:
        rank = 2
    return (rank, int(job.get("ts") or 0))


def _prompt(job: dict) -> str:
    cls = job.get("class", "")
    if cls == "MATH_SLIDE_REFINE":
        return (
            "이 이미지는 강의 슬라이드의 수식입니다. 수식을 LaTeX 로 정확히 복원하고, "
            "기호(분수·첨자·그리스문자)가 깨지지 않게 적어 주세요. "
            "설명은 3줄 이내. 한국어로."
        )
    return (
        "이 이미지는 강의 도식/차트입니다. 무엇을 보여주는지 3줄로 설명하고, "
        "축·범례·핵심 수치가 보이면 그대로 적어 주세요. 한국어로."
    )


def _call_vision(img_path: str, prompt: str) -> tuple[str, int]:
    """로컬 브리지 /vision 호출. 반환: (text, status). 실패 시 (\"\", status)."""
    payload = json.dumps({"image_path": img_path, "prompt": prompt}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if BRIDGE_TOKEN:
        headers["Authorization"] = "Bearer " + BRIDGE_TOKEN
    req = urllib.request.Request(VISION_ENDPOINT, data=payload, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=VISION_TIMEOUT) as r:
            raw = r.read().decode("utf-8", "replace").strip()
            # 브리지 /vision 은 JSON({"text": ...}) 또는 평문을 돌려준다.
            try:
                j = json.loads(raw)
                if isinstance(j, dict):
                    for k in ("text", "content", "result", "message"):
                        v = j.get(k)
                        if isinstance(v, str) and v.strip():
                            return v.strip(), r.status
                        if isinstance(v, dict):
                            for k2 in ("content", "text"):
                                if isinstance(v.get(k2), str):
                                    return v[k2].strip(), r.status
            except Exception:
                pass
            return raw, r.status
    except urllib.error.HTTPError as e:
        return "", e.code
    except Exception:
        return "", 0


def _append_stage2(ocr_md: Path, text: str, src_img: str) -> bool:
    if not ocr_md.exists():
        return False
    cur = ocr_md.read_text(encoding="utf-8", errors="replace")
    if MARKER in cur:
        return False  # 이미 정제됨
    block = "\n%s\n- 원본 이미지: `%s`\n%s\n" % (MARKER, src_img, text)
    ocr_md.write_text(cur.rstrip("\n") + "\n" + block, encoding="utf-8")
    return True


def run(limit: int | None = None, dry: bool = False) -> int:
    if not env_enabled():
        print("[vision-refiner] OFF (env)")
        return 0
    jobs = _read_queue()
    pending = [j for j in jobs if j.get("status") == "PENDING"]
    pending.sort(key=_priority)

    q = _load_quota()
    remaining = max(0, DAILY_CAP - int(q.get("used", 0)))
    todo = pending[: (limit if limit is not None else remaining)]

    print("[vision-refiner] queue=%d pending=%d quota_used=%d/%d todo=%d dry=%s"
          % (len(jobs), len(pending), q.get("used", 0), DAILY_CAP, len(todo), dry))

    if dry:
        for j in todo[:5]:
            print("  - %s | %s | %s | %s" % (j.get("video_id"), j.get("class"), j.get("category"), j.get("img_path")))
        return 0

    if remaining <= 0:
        print("[vision-refiner] 일일 상한 도달 — 다음 날 이월")
        return 0

    done_ids = []
    for j in todo:
        img = j.get("img_path") or ""
        ocr_md = Path(j.get("ocr_md") or "")
        if not img or not Path(img).exists():
            j["status"] = "MISSING_SOURCE"
            j["note"] = "img_path 없음"
            continue
        text, status = _call_vision(img, _prompt(j))
        if status == 429:
            print("[vision-refiner] 429 — 나머지 이월")
            break
        if not text or status >= 400 or status == 0:
            j["note"] = "vision fail status=%s" % status
            j["retry_count"] = int(j.get("retry_count", 0)) + 1
            continue  # PENDING 유지
        if _append_stage2(ocr_md, text, img):
            j["status"] = "DONE"
            j["done_ts"] = int(time.time())
            q["used"] = int(q.get("used", 0)) + 1
            done_ids.append(j.get("video_id"))
        else:
            j["status"] = "SKIP"
        if q["used"] >= DAILY_CAP:
            print("[vision-refiner] 일일 상한 도달")
            break

    _save_quota(q)
    if done_ids:
        _write_queue(jobs)
    print("[vision-refiner] refined=%d used_today=%d" % (len(done_ids), q["used"]))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max", type=int, default=None)
    a = ap.parse_args()
    return run(limit=a.max, dry=a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
