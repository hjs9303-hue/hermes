#!/usr/bin/env python3
"""Groq Whisper v3 Turbo + Groq LLM voice memo transcriber and summarizer.

Supports .m4a, .mp3, .wav, .ogg audio files.
Implements fail-closed atomic JSON card storage (no silent failures, no empty overwrites).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import requests

KST = timezone(timedelta(hours=9))
SUPPORTED_EXTS = {".m4a", ".mp3", ".wav", ".ogg"}
GROQ_STT_URL = os.environ.get(
    "HERMES_STT_URL",
    "https://" + "api." + "groq.com/openai/v1/audio/transcriptions",
)
PROXY_CHAT_URL = os.environ.get(
    "HERMES_LLM_PROXY_URL",
    "http://127.0.0.1:18081/v1/chat/completions",
)
WHISPER_MODEL = "whisper-large-v3-turbo"
LLM_MODEL = os.environ.get("HERMES_VOICE_LLM_MODEL", "auto")
DEFAULT_ENV_PATHS = (
    Path.home() / ".hermes" / ".env",
    Path("/home/fred9303/.hermes/.env"),
)


class VoiceMemoError(RuntimeError):
    """Explicit failure for voice memo processing without masking errors."""


def load_groq_api_key(env_path: Path | None = None) -> str:
    """Load GROQ_API_KEY from environment or ~/.hermes/.env without logging its value."""
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    candidates = (env_path,) if env_path is not None else DEFAULT_ENV_PATHS
    for candidate in candidates:
        if not candidate.is_file():
            continue
        for raw_line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "GROQ_API_KEY":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    raise VoiceMemoError("GROQ_API_KEY를 찾을 수 없습니다.")


def validate_audio_file(audio_path: Path) -> None:
    """Validate existence, extension, and non-empty file size."""
    if not audio_path.is_file():
        raise VoiceMemoError(f"음성 파일이 존재하지 않습니다: {audio_path}")
    if audio_path.suffix.lower() not in SUPPORTED_EXTS:
        raise VoiceMemoError(
            f"지원하지 않는 확장자입니다({audio_path.suffix}). 지원: {', '.join(sorted(SUPPORTED_EXTS))}"
        )
    if audio_path.stat().st_size <= 0:
        raise VoiceMemoError(f"빈 음성 파일(0바이트)은 처리할 수 없습니다: {audio_path}")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def transcribe_groq_whisper(audio_path: Path, api_key: str, timeout: int = 60) -> str:
    """Call Groq Whisper v3 Turbo for Korean speech-to-text."""
    headers = {"Authorization": f"Bearer {api_key}"}
    data = {
        "model": WHISPER_MODEL,
        "language": "ko",
        "response_format": "json",
    }
    with audio_path.open("rb") as f:
        files = {"file": (audio_path.name, f, "application/octet-stream")}
        try:
            resp = requests.post(
                GROQ_STT_URL,
                headers=headers,
                data=data,
                files=files,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise VoiceMemoError(f"Groq Whisper 요청 실패: {type(exc).__name__}") from exc

    if resp.status_code != 200:
        raise VoiceMemoError(f"Groq Whisper HTTP 오류: {resp.status_code}")

    try:
        payload = resp.json()
    except ValueError as exc:
        raise VoiceMemoError("Groq Whisper 응답 JSON 파싱 실패") from exc

    text = str(payload.get("text", "")).strip()
    if not text:
        raise VoiceMemoError("받아쓰기 결과가 비어 있습니다(빈 값 저장 차단).")
    return text


def _parse_summary_json(raw_text: str) -> dict[str, Any]:
    """Parse JSON object from LLM response, stripping optional markdown fences."""
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        cleaned = cleaned[start:end + 1]
    return json.loads(cleaned)


def summarize_and_extract_todos(transcript: str, api_key: str = "", timeout: int = 45) -> dict[str, Any]:
    """Use :18081 proxy (fallback: free_llm_helper) to extract 3-line Korean summary and To-Do list."""
    if not transcript.strip():
        raise VoiceMemoError("빈 받아쓰기 텍스트는 요약할 수 없습니다.")

    system_prompt = (
        "너는 가족 음성메모 정리 비서다. 반드시 유효한 JSON 객체만 출력해라. "
        "스키마: {\"summary_3lines\": [\"문장1\", \"문장2\", \"문장3\"], "
        "\"todos\": [\"할 일 1\", \"할 일 2\"], \"category\": \"가족|생활|일정|메모\"}. "
        "summary_3lines는 핵심 1~3줄 한국어 요약, todos는 실행 가능한 할 일 목록(없으면 빈 배열)이다."
    )
    body = {
        "model": LLM_MODEL,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"음성메모 내용:\n{transcript}"},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "x-hermes-agent": "groq_voice_memo",
    }
    content = ""
    proxy_err = ""
    try:
        resp = requests.post(PROXY_CHAT_URL, headers=headers, json=body, timeout=timeout)
        if resp.status_code == 200:
            data = resp.json()
            content = str(data["choices"][0]["message"]["content"] or "")
        else:
            proxy_err = f"HTTP {resp.status_code}"
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
        proxy_err = type(exc).__name__

    if not content.strip():
        try:
            scripts_dir = str(Path(__file__).resolve().parent)
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from free_llm_helper import free_round_robin  # noqa: PLC0415

            rr_prompt = f"{system_prompt}\n\n음성메모 내용:\n{transcript}"
            content = free_round_robin(rr_prompt, max_tokens=600, timeout=timeout, agent="groq_voice_memo")
        except Exception as exc:  # noqa: BLE001
            raise VoiceMemoError(
                f"LLM 요약 실패(proxy={proxy_err or 'empty'}, rr={type(exc).__name__})"
            ) from exc

    if not content.strip():
        raise VoiceMemoError(f"LLM 요약 응답이 비어 있습니다(proxy={proxy_err or 'empty'}).")

    try:
        parsed = _parse_summary_json(content)
    except (ValueError, TypeError) as exc:
        raise VoiceMemoError("LLM 요약 응답 JSON 파싱 실패") from exc

    summary = [str(x).strip() for x in parsed.get("summary_3lines", []) if str(x).strip()][:3]
    todos = [str(x).strip() for x in parsed.get("todos", []) if str(x).strip()]
    category = str(parsed.get("category", "메모")).strip() or "메모"

    if not summary:
        raise VoiceMemoError("요약 결과가 비어 있습니다(빈 값 저장 차단).")

    return {
        "summary_3lines": summary,
        "todos": todos,
        "category": category,
    }


def save_card_atomically(output_path: Path, card: dict[str, Any]) -> tuple[int, int]:
    """Append or update card in output JSON file atomically with chmod 0600.

    Returns (before_count, after_count). Fails loudly if existing file is corrupted.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []

    if output_path.exists():
        raw = output_path.read_text(encoding="utf-8")
        if raw.strip():
            try:
                loaded = json.loads(raw)
            except ValueError as exc:
                raise VoiceMemoError(
                    f"기존 카드 파일이 손상되어 덮어쓰기를 차단했습니다: {output_path}"
                ) from exc
            if not isinstance(loaded, list):
                raise VoiceMemoError(
                    f"기존 카드 파일 형식이 리스트가 아닙니다: {output_path}"
                )
            existing = loaded

    before_count = len(existing)
    updated = [item for item in existing if item.get("source_hash") != card["source_hash"]]
    updated.insert(0, card)
    after_count = len(updated)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp_voice_", suffix=".json", dir=str(output_path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(updated, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, output_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    return before_count, after_count


def process_voice_memo(audio_path: Path, output_path: Path | None = None) -> dict[str, Any]:
    """End-to-end voice memo pipeline: validate -> STT -> summarize -> atomic card save."""
    validate_audio_file(audio_path)
    api_key = load_groq_api_key()
    transcript = transcribe_groq_whisper(audio_path, api_key)
    extracted = summarize_and_extract_todos(transcript, api_key)

    now_kst = datetime.now(KST).isoformat(timespec="seconds")
    src_hash = file_sha256(audio_path)
    card = {
        "id": f"vm_{src_hash[:12]}",
        "source_file": audio_path.name,
        "source_hash": src_hash,
        "created_at": now_kst,
        "stt_model": WHISPER_MODEL,
        "llm_model": LLM_MODEL,
        "transcript": transcript,
        "summary_3lines": extracted["summary_3lines"],
        "todos": extracted["todos"],
        "category": extracted["category"],
        "visibility": "private_only",
    }

    if output_path is not None:
        before_cnt, after_cnt = save_card_atomically(output_path, card)
        card["_storage"] = {
            "output_path": str(output_path),
            "before_count": before_cnt,
            "after_count": after_cnt,
        }
    return card


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Groq Whisper v3 Turbo 음성메모 받아쓰기/요약/할일 추출")
    parser.add_argument("audio", help="입력 음성 파일 경로 (.m4a, .mp3, .wav, .ogg)")
    parser.add_argument("--output", "-o", help="저장할 카드 JSON 경로 (실패 시 기존 파일 유지)")
    parser.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    args = parser.parse_args(argv)

    audio_path = Path(args.audio).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve() if args.output else None

    try:
        card = process_voice_memo(audio_path, output_path)
    except VoiceMemoError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[FAIL] 예기치 않은 오류({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(card, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] {card['source_file']} -> 요약 {len(card['summary_3lines'])}줄 / 할일 {len(card['todos'])}건")
        for idx, line in enumerate(card["summary_3lines"], 1):
            print(f"  요약{idx}: {line}")
        for idx, todo in enumerate(card["todos"], 1):
            print(f"  할일{idx}: {todo}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
