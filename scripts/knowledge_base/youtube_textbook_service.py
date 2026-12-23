"""
youtube_textbook_service.py — 유튜브 영상 URL을 받아 완결형 투자 교재(MD/PDF)를 생성하고 전달하는 서비스

CLI 사용법:
    python3 youtube_textbook_service.py <유튜브_URL_or_VideoID>
    python3 youtube_textbook_service.py dQw4w9WgXcQ
"""
from __future__ import annotations

import argparse
import asyncio
import re
import os
import sys
import json
import hashlib
import logging
import fcntl
import urllib.request
from urllib.parse import parse_qs, urlparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple, Dict, Any

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

_YOUTUBE_DIR = HERMES_HOME / "governance" / "knowledge" / "YOUTUBE"

logger = logging.getLogger("youtube_textbook_service")

from scripts.execution_ledger import claim_job, create_job, source_hash, transition
from scripts.execution_ledger import job_execution_context, latest_job, retry_terminal_job


_MAX_TRANSCRIPT_CHARS = 180_000
# The builder has its own per-request deadline.  This outer deadline prevents
# a stuck provider, PDF renderer, or thread from leaving a Telegram job open
# indefinitely.
_PIPELINE_TIMEOUT_SECONDS = int(os.environ.get("TEXTBOOK_PIPELINE_TIMEOUT_SECONDS", "900"))
_SHARED_DELIVERY_POLL_SECONDS = float(os.environ.get("TEXTBOOK_SHARED_DELIVERY_POLL_SECONDS", "5"))
_SHARED_DELIVERY_TIMEOUT_SECONDS = float(os.environ.get("TEXTBOOK_SHARED_DELIVERY_TIMEOUT_SECONDS", "1800"))


def _parse_retry_delays(raw: str) -> tuple[float, ...]:
    delays: list[float] = []
    for value in raw.split(","):
        try:
            delay = float(value.strip())
        except ValueError:
            continue
        if delay >= 0:
            delays.append(delay)
    return tuple(delays[:2])


_AUTO_RETRY_DELAYS_SECONDS = _parse_retry_delays(
    os.environ.get("TEXTBOOK_AUTO_RETRY_DELAYS_SECONDS", "15,45")
)
_BACKGROUND_TASKS: set[asyncio.Task] = set()
_DELIVERY_SUBSCRIPTIONS_PATH = HERMES_HOME / "knowledge" / "textbooks" / ".delivery_subscriptions.json"


def _update_delivery_subscriptions(mutator) -> Any:
    """Atomically mutate the durable, secret-free delivery subscriber store."""
    path = _DELIVERY_SUBSCRIPTIONS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            try:
                state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            except (OSError, json.JSONDecodeError):
                state = {}
            state.setdefault("version", 1)
            state.setdefault("subscriptions", {})
            result = mutator(state)
            temp_path = path.with_suffix(".json.tmp")
            temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temp_path.replace(path)
            return result
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _register_delivery_subscription(
    *, video_id: str, cache_key: str, title: str, delivery_target: Optional[Dict[str, Any]],
) -> str:
    target = delivery_target or {}
    bot_profile = str(target.get("bot_profile") or "").strip()
    chat_id = target.get("chat_id")
    reply_to = target.get("reply_to")
    if not bot_profile or chat_id is None:
        return ""
    subscriber_id = hashlib.sha256(
        f"{bot_profile}:{chat_id}:{reply_to}:{video_id}:{cache_key}".encode("utf-8")
    ).hexdigest()[:24]
    now = datetime.now(timezone.utc).isoformat()

    def mutate(state):
        current = state["subscriptions"].get(subscriber_id, {})
        state["subscriptions"][subscriber_id] = {
            **current,
            "subscriber_id": subscriber_id,
            "video_id": video_id,
            "cache_key": cache_key,
            "title": title,
            "bot_profile": bot_profile,
            "chat_id": chat_id,
            "reply_to": reply_to,
            "status": "pending",
            "updated_at": now,
            "created_at": current.get("created_at", now),
        }

    _update_delivery_subscriptions(mutate)
    return subscriber_id


def _set_delivery_subscription_status(subscriber_id: str, status: str, error: str = "") -> None:
    if not subscriber_id:
        return

    def mutate(state):
        record = state["subscriptions"].get(subscriber_id)
        if not record:
            return
        record["status"] = status
        record["updated_at"] = datetime.now(timezone.utc).isoformat()
        record["error"] = error

    _update_delivery_subscriptions(mutate)


def _pending_delivery_subscriptions(bot_profile: str) -> list[Dict[str, Any]]:
    found: list[Dict[str, Any]] = []

    def inspect(state):
        for record in state["subscriptions"].values():
            if record.get("bot_profile") == bot_profile and record.get("status") == "pending":
                found.append(dict(record))

    _update_delivery_subscriptions(inspect)
    return found


def _is_retryable_generation_error(error: Any) -> bool:
    error_text = str(error or "").lower()
    return any(marker in error_text for marker in (
        "응답 시간 초과", "timeout", "timed out", "deadline exceeded",
        " 429", " 503", " 504", "http 429", "http 503", "http 504",
        "all candidates failed", "provider_degraded", "degraded", "저하", "model quarantined",
        "cooldown", "rate limit", "service unavailable", "connection error",
    ))


async def _checked_callback(callback, *args, **kwargs):
    if "reply_markup" in kwargs and isinstance(kwargs["reply_markup"], dict):
        kwargs["reply_markup"] = json.dumps(kwargs["reply_markup"])
    receipt = await callback(*args, **kwargs)
    success = (
        receipt.get("success", receipt.get("ok"))
        if isinstance(receipt, dict)
        else getattr(receipt, "success", None)
    )
    if receipt is False or success is False:
        raise RuntimeError("Telegram delivery failed")
    return receipt


def _track_background_task(coro) -> asyncio.Task:
    """Keep a strong reference and surface background delivery failures."""
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)

    def _finished(done: asyncio.Task) -> None:
        _BACKGROUND_TASKS.discard(done)
        try:
            done.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Shared textbook delivery watcher failed")

    task.add_done_callback(_finished)
    return task


async def _wait_for_shared_textbook_delivery(
    *, video_id: str, cache_key: str, title: str,
    send_message_fn, send_document_fn, reply_to=None,
    subscriber_id: str = "",
    poll_seconds: Optional[float] = None,
    timeout_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """Wait on shared state and deliver the validated PDF to a duplicate requester."""
    from scripts.knowledge_base.textbook_state import load_state

    poll = _SHARED_DELIVERY_POLL_SECONDS if poll_seconds is None else max(0.0, poll_seconds)
    timeout = _SHARED_DELIVERY_TIMEOUT_SECONDS if timeout_seconds is None else max(0.0, timeout_seconds)
    deadline = asyncio.get_running_loop().time() + timeout

    while True:
        ledger_job = latest_job(cache_key)
        ledger_state = str((ledger_job or {}).get("state", ""))
        record = load_state().get("records", {}).get(video_id, {})
        pdf_path = Path(str(record.get("pdf_path", "")))
        markdown_path = Path(str(record.get("path", "")))
        if ledger_state == "SUCCEEDED" and pdf_path.is_file() and pdf_path.stat().st_size > 0:
            try:
                await _checked_callback(
                    send_document_fn,
                    file_path=str(pdf_path),
                    file_name=build_textbook_file_name(title, video_id, ext="pdf"),
                    caption=f"[{title}] 9섹션 완결 교재 (공유 작업 완료)",
                    reply_to=reply_to,
                )
                _set_delivery_subscription_status(subscriber_id, "delivered")
                try:
                    await _checked_callback(
                        send_message_fn,
                        "✅ 기다리던 검증된 정본 교재 PDF 전달을 완료했습니다.",
                        reply_to=reply_to,
                    )
                except Exception:
                    logger.exception("Shared textbook completion notice failed for %s", video_id)
                return {
                    "ok": True, "stage": "completed", "error": "",
                    "generation_status": "shared", "delivery_status": "completed",
                    "pdf_path": str(pdf_path),
                    "markdown_path": str(markdown_path) if markdown_path.is_file() else "",
                }
            except Exception as exc:
                logger.exception("Shared textbook delivery failed for %s", video_id)
                _set_delivery_subscription_status(subscriber_id, "pending", str(exc))
                return {
                    "ok": False, "stage": "delivery_failed", "error": str(exc),
                    "generation_status": "shared", "delivery_status": "failed",
                    "pdf_path": str(pdf_path), "markdown_path": "",
                }

        if ledger_state in {"FAILED_FINAL", "CANCELLED"}:
            await _checked_callback(
                send_message_fn,
                "⚠️ 기다리던 교재 생성 작업이 완료되지 못했습니다. 다시 시도해 주세요.",
                reply_to=reply_to,
                reply_markup=build_textbook_retry_buttons(video_id),
            )
            _set_delivery_subscription_status(subscriber_id, "failed", f"ledger_{ledger_state.lower()}")
            return {
                "ok": False, "stage": "generation_failed", "error": f"ledger_{ledger_state.lower()}",
                "generation_status": "failed", "delivery_status": "not_started",
                "pdf_path": "", "markdown_path": "",
            }

        if asyncio.get_running_loop().time() >= deadline:
            await _checked_callback(
                send_message_fn,
                "⚠️ 교재 생성 대기 시간이 초과되었습니다. 작업 상태를 확인한 뒤 다시 시도해 주세요.",
                reply_to=reply_to,
            )
            return {
                "ok": False, "stage": "wait_timeout", "error": "shared_delivery_timeout",
                "generation_status": "unknown", "delivery_status": "not_started",
                "pdf_path": "", "markdown_path": "",
            }
        await asyncio.sleep(poll)


async def resume_pending_textbook_deliveries(
    *, bot_profile: str, send_message_fn, send_document_fn,
) -> int:
    """Restore pending delivery watchers after a bot process restart.

    The supplied callbacks accept chat_id as their first positional argument.
    """
    subscriptions = _pending_delivery_subscriptions(bot_profile)
    for subscription in subscriptions:
        chat_id = subscription["chat_id"]
        reply_to = subscription.get("reply_to")

        async def send_message(text, reply_to=None, reply_markup=None, _chat_id=chat_id):
            return await send_message_fn(
                _chat_id, text, reply_to=reply_to, reply_markup=reply_markup,
            )

        async def send_document(*, file_path, file_name="", caption="", reply_to=None, _chat_id=chat_id):
            return await send_document_fn(
                _chat_id, file_path=file_path, file_name=file_name,
                caption=caption, reply_to=reply_to,
            )

        _track_background_task(_wait_for_shared_textbook_delivery(
            video_id=subscription["video_id"],
            cache_key=subscription["cache_key"],
            title=subscription.get("title") or subscription["video_id"],
            send_message_fn=send_message,
            send_document_fn=send_document,
            reply_to=reply_to,
            subscriber_id=subscription["subscriber_id"],
        ))
    return len(subscriptions)


def _is_pid_alive(pid: int | None) -> bool:
    """프로세스 PID가 실제로 실행 중인지 확인."""
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def classify_video(title: str, channel: str, transcript: str) -> str:
    """제목·채널·자막에서 보수적으로 교재 유형을 분류한다."""
    sample = f"{title} {channel} {transcript[:6000]}".lower()
    investment = ("주식", "투자", "증시", "금리", "환율", "etf", "실적", "코스피", "코스닥")
    mixed = ("산업", "기업", "반도체", "경제", "시장", "기술", "뉴스")
    if any(word in sample for word in investment):
        return "investment"
    if any(word in sample for word in mixed):
        return "mixed"
    return "general"


from scripts.knowledge_base.textbook_presentation import (
    extract_complete_sentences,
    build_quick_briefing_card,
    build_learning_report,
    build_clipboard_summary,
    build_textbook_action_buttons,
    build_textbook_retry_buttons,
    send_textbook_card_news,
)
_extract_complete_sentences = extract_complete_sentences


def extract_video_id(url_or_id: str) -> Optional[str]:
    """유튜브 URL, Video ID 또는 자연어 문장 속 유튜브 링크에서 11자리 video_id 추출"""
    raw = url_or_id.strip()
    if re.fullmatch(r"^[a-zA-Z0-9_-]{11}$", raw):
        return raw

    def _parse_url_candidate(text_target: str) -> Optional[str]:
        try:
            parsed = urlparse(text_target)
            host = parsed.netloc.lower().split(":", 1)[0]
            if host.startswith("www."):
                host = host[4:]
            if host == "youtu.be":
                candidate = parsed.path.strip("/").split("/", 1)[0]
            elif host in {"youtube.com", "m.youtube.com", "music.youtube.com"}:
                if parsed.path == "/watch":
                    candidate = parse_qs(parsed.query).get("v", [""])[0]
                elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
                    candidate = parsed.path.strip("/").split("/")[1]
                else:
                    candidate = ""
            else:
                return None
            return candidate if re.fullmatch(r"[0-9A-Za-z_-]{11}", candidate) else None
        except (IndexError, ValueError):
            return None

    direct_match = _parse_url_candidate(raw)
    if direct_match:
        return direct_match

    # 자연어 문장 속에 URL이 포함된 경우 탐색 (예: "이 영상 교재로 만들어줘 https://youtu.be/...")
    url_matches = re.findall(r"https?://[^\s<>\"\'\)]+", raw)
    for u in url_matches:
        candidate = _parse_url_candidate(u)
        if candidate:
            return candidate

    return None


def build_textbook_file_name(title: str, video_id: str, ext: str = "pdf") -> str:
    """언더바(_)나 특수기호 없이 자연스러운 공백의 깔끔한 한글 문서 파일명을 생성한다."""
    t = title or ""
    # 1. 채널 구분자 (| , ㅣ , ｜) 뒤의 채널명 및 태그 제거
    t = re.split(r'[\s]*[\|ㅣ｜]\s*', t)[0]
    # 2. 대괄호 [ ... ] 나 괄호 ( ... ) 태그 제거
    t = re.sub(r'\[[^\]]*\]|\([^\)]*\)', '', t)
    # 3. 낚시성 앞머리 문구 및 말줄임표 제거
    t = re.sub(r'^(?:남들은\s*뭐\s*하고\s*있었길래\.{0,3}|충격|속보|단독|경악)\s*', '', t)
    t = re.sub(r'\.{2,}', '', t)
    # 4. 언더바(_), 하이픈(-), 특수문자, 이모지 완전 제거
    t = re.sub(r'[\/\\:\*\?\"<>\|#~_!@$%^&*+\-=;]', '', t)
    t = re.sub(r'[\U00010000-\U0010ffff]', '', t)
    # 5. 자연스러운 한 칸 공백만 유지
    clean = re.sub(r'\s+', ' ', t).strip(' .,')
    if not clean:
        clean = video_id
    # 단어 단위로 40자 내외 자연스럽게 정돈
    if len(clean) > 42:
        parts = clean[:42].rsplit(' ', 1)
        clean = parts[0] if len(parts) > 1 else clean[:42]
    return f"{clean.strip(' .,')}.{ext}"


def fetch_youtube_metadata(video_id: str) -> Tuple[str, str]:
    """oEmbed API를 통해 유튜브 영상의 제목 및 채널명을 조회한다 (무료, 인증키 불필요)"""
    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
            return data.get("title", f"YouTube {video_id}"), data.get("author_name", "YouTube Channel")
    except Exception as e:
        logger.warning("Failed to fetch oEmbed metadata for %s: %s", video_id, e)
        return f"YouTube 영상 ({video_id})", "Unknown Channel"


def fetch_and_save_transcript(video_id: str) -> Optional[Path]:
    """정본 다중 경로 오케스트레이터를 통해 원문을 확보·저장한다."""
    from scripts.knowledge_base.textbook_source import is_invalid_or_blocked_transcript

    cached_file = _YOUTUBE_DIR / f"{video_id}.md"
    # 이미 검증된 원천 자막은 외부 재요청보다 먼저 재사용한다.  헤더와
    # 본문이 있는 파일만 통과시켜 빈/불완전 캐시가 영구 실패를 만들지 않게 한다.
    if cached_file.is_file():
        try:
            cached_text = cached_file.read_text(encoding="utf-8")
            cached_body = cached_text.split("## 전체 자막", 1)[-1].strip()
            is_bad, _ = is_invalid_or_blocked_transcript(cached_body)
            if not is_bad and "## 전체 자막" in cached_text:
                return cached_file
        except OSError:
            pass
    title, channel = fetch_youtube_metadata(video_id)
    from libs.youtube.extraction.youtube_extractor_orchestrator import extract_youtube_content
    extraction = extract_youtube_content(video_id)
    full_text = str(extraction.get("content") or "")
    transcript_method = str(extraction.get("used_path") or extraction.get("failure_type") or "unknown")

    is_bad, reason = is_invalid_or_blocked_transcript(full_text)
    if is_bad:
        logger.warning("Transcript validation failed for %s: %s (len=%d)", video_id, reason, len(full_text))
        return None
    if len(full_text) > _MAX_TRANSCRIPT_CHARS:
        logger.warning("Transcript exceeds safe textbook limit for %s: %d", video_id, len(full_text))
        return None

    classification = classify_video(title, channel, full_text)

    md_content = (
        f"title: {title}\n"
        f"channel: {channel}\n"
        f"category: {classification}\n\n"
        f"transcript_method: {transcript_method}\n"
        f"## 전체 자막\n"
        f"{full_text}\n"
    )

    out_file = _YOUTUBE_DIR / f"{video_id}.md"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(md_content, encoding="utf-8")
    return out_file


async def build_and_deliver_textbook(
    send_message_fn=None,
    send_document_fn=None,
    url_or_id: str = "",
    reply_to: Optional[Any] = None,
    force: bool = False,
    edit_message_fn=None,
    delivery_target: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Builder stage/path → delivery result; ok requires a delivered PDF.

    Callbacks must raise on failure or return a receipt with success=False.
    None is accepted for legacy callbacks that raise on send failure.
    """
    outcome = {
        "ok": False, "stage": "input_error", "error": "",
        "generation_status": "not_started", "delivery_status": "not_started",
        "pdf_path": "", "markdown_path": "",
    }
    if not callable(send_message_fn) or not callable(send_document_fn):
        return {**outcome, "error": "delivery_callbacks_required"}

    async def send(callback, *args, **kwargs):
        return await _checked_callback(callback, *args, **kwargs)

    async def notify(text, reply_markup=None):
        # Notification failure must not erase the generation/delivery outcome.
        # Telegram 메시지 길이 제한(4096자) 방어를 위해 3500자 안전 청크 분할 전송
        try:
            if not text:
                return
            if len(text) <= 3500:
                return await send(send_message_fn, text, reply_to=reply_to, reply_markup=reply_markup)
            else:
                chunks = []
                cur = text
                while len(cur) > 3500:
                    split_idx = cur[:3500].rfind("\n\n")
                    if split_idx == -1 or split_idx < 1500:
                        split_idx = cur[:3500].rfind("\n")
                    if split_idx == -1 or split_idx < 1000:
                        split_idx = 3500
                    chunks.append(cur[:split_idx].strip())
                    cur = cur[split_idx:].strip()
                if cur:
                    chunks.append(cur)

                last_receipt = None
                for i, chunk in enumerate(chunks):
                    # reply_markup은 마지막 청크에만 부착
                    markup = reply_markup if i == len(chunks) - 1 else None
                    last_receipt = await send(send_message_fn, chunk, reply_to=reply_to, reply_markup=markup)
                    await asyncio.sleep(0.1)
                return last_receipt
        except Exception:
            logger.exception("Textbook notification failed")
            return None

    raw_input = (url_or_id or "").strip()
    if "--force" in raw_input or "-f" in raw_input.split():
        force = True
        raw_input = raw_input.replace("--force", "").replace("-f", "").strip()

    video_id = extract_video_id(raw_input)
    if not video_id:
        await notify("❌ 올바른 유튜브 링크나 11자리 영상 ID를 입력해주세요.")
        return {**outcome, "error": "invalid_url"}

    import asyncio
    title, channel = await asyncio.to_thread(fetch_youtube_metadata, video_id)
    raw_md = _YOUTUBE_DIR / f"{video_id}.md"
    if not raw_md.is_file():
        saved_path = await asyncio.to_thread(fetch_and_save_transcript, video_id)
        if not saved_path or not Path(saved_path).is_file():
            await notify("⚠️ 영상 자막을 가져올 수 없습니다. 자막이 비활성화되었거나 자동 생성이 지원되지 않는 영상입니다.")
            return {**outcome, "stage": "transcript_missing", "error": "영상 자막을 가져올 수 없습니다."}
        raw_md = saved_path
    source_digest = hashlib.sha256(raw_md.read_bytes()).hexdigest()[:16]
    from scripts.knowledge_base.textbook_prompt import get_rule_version
    cache_key = f"textbook:{video_id}:{source_digest}:{get_rule_version()}"

    job = create_job(
        "youtube_textbook",
        cache_key,
        owner="youtube_textbook_service",
        source_hash=source_hash(f"youtube:{video_id}:{source_digest}"),
    )
    job = latest_job(cache_key) or job
    job, claimed = claim_job(job["job_id"])
    if not claimed:
        state = str(job.get("state", "UNKNOWN"))
        if state == "RUNNING":
            # PID가 사망했거나 4분(240초) 이상 지난 RUNNING 상태는 좀비 작업으로 판단하고 즉시 복구
            job_pid = job.get("pid")
            pid_dead = bool(job_pid and not _is_pid_alive(job_pid))
            try:
                occurred = datetime.fromisoformat(job.get("occurred_at", "").replace("Z", "+00:00"))
                elapsed = (datetime.now(timezone.utc) - occurred).total_seconds()
            except Exception:
                elapsed = 999999
            if pid_dead or elapsed > 240:
                reason = f"pid_{job_pid}_dead" if pid_dead else f"elapsed_{elapsed:.0f}s"
                logger.warning("Stale RUNNING job detected for %s (%s); forcing retryable transition", video_id, reason)
                transition(job["job_id"], "RETRYABLE", failure_class="stale_job_timeout", detail=f"stale_running_job_recovered:{reason}")
                job, claimed = claim_job(job["job_id"])
                if claimed:
                    await notify("🔄 중단되었던 이전 요청을 복구하여 교재 생성을 다시 시작합니다.")
            if not claimed:
                await notify("⏳ 같은 영상의 교재 생성이 이미 진행 중입니다. 완료 전송을 기다려주세요.")
                subscriber_id = _register_delivery_subscription(
                    video_id=video_id, cache_key=cache_key, title=title,
                    delivery_target=delivery_target,
                )
                _track_background_task(_wait_for_shared_textbook_delivery(
                    video_id=video_id, cache_key=cache_key, title=title,
                    send_message_fn=send_message_fn, send_document_fn=send_document_fn,
                    reply_to=reply_to,
                    subscriber_id=subscriber_id,
                ))
                return {
                    **outcome, "ok": True, "stage": "queued", "error": "",
                    "generation_status": "shared", "delivery_status": "waiting",
                }
        elif state == "SUCCEEDED":
            if force:
                logger.info("Force rebuild requested for %s; bypassing SUCCEEDED cache", video_id)
                await notify("🔄 강제 재생성 요청: 기존 캐시를 건너뛰고 교재를 전면 새로 작성합니다.")
                state = "FORCE_REBUILD"
            else:
                from scripts.knowledge_base.textbook_state import load_state
                cached = load_state().get("records", {}).get(video_id, {})
                cached_pdf = Path(str(cached.get("pdf_path", "")))
                cached_md = Path(str(cached.get("path", "")))
                if cached_pdf.is_file() and cached_pdf.stat().st_size > 0:
                    # [1단계] 텍스트 요약 리포트 선발송
                    learning_report = build_learning_report(str(cached_md), title)
                    if learning_report:
                        await notify(learning_report)

                    # [2단계] 카드뉴스 앨범 선발송
                    try:
                        chat_id = getattr(reply_to, "chat", {}).get("id", None) if isinstance(reply_to, dict) else None
                        if not chat_id and isinstance(reply_to, int):
                            chat_id = os.environ.get("ADMIN_CHAT_ID", "5579592681")
                        if chat_id:
                            await send_textbook_card_news(video_id, title, chat_id, markdown_path=str(cached_md))
                    except Exception:
                        pass

                    # [3단계] PDF 교재 파일 발송
                    doc_file_name = build_textbook_file_name(title, video_id, ext="pdf")
                    await send(
                        send_document_fn, file_path=str(cached_pdf),
                        file_name=doc_file_name,
                        caption=f"[{title}] 9섹션 완결 교재 (PDF)", reply_to=reply_to,
                    )
                    await notify("✅ 검증된 정본 교재 PDF 전달 완료.")

                    # [4단계] 후속 액션 버튼 발송
                    try:
                        action_buttons = build_textbook_action_buttons(video_id, str(cached_md))
                        if action_buttons:
                            action_text = f"🎯 *[{title}]*\n교재 학습 후 원본 영상 복습 및 관련 종목 차트 분석을 바로 확인하세요."
                            await send_message_fn(action_text, reply_to=reply_to, reply_markup={"inline_keyboard": action_buttons})
                    except Exception:
                        pass

                    return {
                        **outcome, "ok": True, "stage": "completed",
                        "generation_status": "cached", "delivery_status": "completed",
                        "pdf_path": str(cached_pdf), "markdown_path": str(cached_md),
                    }
                # A successful ledger row without an artifact is not a successful
                # user outcome.  Fall through to a linked rebuild below.
                state = "SUCCEEDED_ARTIFACT_MISSING"

        if not claimed:
            if state in {"FAILED_FINAL", "SUCCEEDED_ARTIFACT_MISSING", "CANCELLED", "FORCE_REBUILD"}:
                previous_state = state
                job, created = retry_terminal_job(job["job_id"])
                job, claimed = claim_job(job["job_id"])
                if claimed:
                    if previous_state != "FORCE_REBUILD":
                        await notify("🔄 이전 요청 결과를 보존하고 교재 생성을 다시 시도합니다.")
                elif job.get("state") == "RUNNING":
                    await notify("⏳ 같은 영상의 재시도 교재 생성이 이미 진행 중입니다. 완료 전송을 기다려주세요.")
                    subscriber_id = _register_delivery_subscription(
                        video_id=video_id, cache_key=cache_key, title=title,
                        delivery_target=delivery_target,
                    )
                    _track_background_task(_wait_for_shared_textbook_delivery(
                        video_id=video_id, cache_key=cache_key, title=title,
                        send_message_fn=send_message_fn, send_document_fn=send_document_fn,
                        reply_to=reply_to,
                        subscriber_id=subscriber_id,
                    ))
                else:
                    await notify(f"⚠️ 교재 재시도 작업을 시작하지 못했습니다: {job.get('state', previous_state)}")
                if not claimed:
                    if job.get("state") == "RUNNING":
                        return {
                            **outcome, "ok": True, "stage": "queued", "error": "",
                            "generation_status": "shared", "delivery_status": "waiting",
                        }
                    return {**outcome, "stage": "duplicate", "error": f"ledger_{str(job.get('state', previous_state)).lower()}"}
            else:
                await notify(f"⚠️ 같은 영상의 교재 요청 상태: {state}")
                return {**outcome, "stage": "duplicate", "error": f"ledger_{state.lower()}"}

    def fail(stage, error):
        outcome.update(ok=False, stage=stage, error=error)
        # Provider availability failures are transient: preserving them as
        # retryable lets a user re-submit the same source after routing/model
        # capacity recovers.  Content validation and artifact failures remain
        # terminal because the same input cannot correct them.
        # Validation, source, and artifact failures remain terminal because a
        # retry with unchanged input cannot correct them.
        retryable = stage == "generation_failed" and _is_retryable_generation_error(error)
        try:
            transition(
                job["job_id"], "RETRYABLE" if retryable else "FAILED_FINAL",
                failure_class=stage,
                detail=error,
            )
        except Exception as ledger_exc:
            logger.warning("Job failure transition skipped (%s): %s", job.get("job_id"), ledger_exc)
        return outcome

    with job_execution_context(job["job_id"]) as ctx:
        try:
            progress_msg_receipt = await notify(f"🎥 [{title}] ({channel})\n[1/5] 영상 정보 및 자막 분석 완료. 9섹션 정본 교재를 집필 중입니다...")

            from scripts.knowledge_base.textbook_builder import build_textbook_experimental
            outcome["generation_status"] = "running"
            loop = asyncio.get_running_loop()
            start_ts = loop.time()
            def on_progress(done_cnt: int, total_cnt: int, last_sec: str):
                bar = "■" * done_cnt + "□" * max(0, total_cnt - done_cnt)
                eta_str = ""
                if done_cnt > 0 and total_cnt > done_cnt:
                    elapsed = max(0.1, loop.time() - start_ts)
                    sec_per_item = elapsed / done_cnt
                    remaining_sec = int(round(sec_per_item * (total_cnt - done_cnt)))
                    eta_str = f" | 약 {remaining_sec}초 남음"
                msg = f"✍️ [{title}]\n[2/5] 9섹션 교재 집필 중... [{bar}] ({done_cnt}/{total_cnt} 완료{eta_str}: '{last_sec}')"
                async def _update_progress():
                    if callable(edit_message_fn) and progress_msg_receipt is not None:
                        try:
                            # progress_msg_receipt가 Message 객체이거나 dict인 경우 message_id 추출 지원
                            msg_id = getattr(progress_msg_receipt, "message_id", None)
                            if msg_id is None and isinstance(progress_msg_receipt, dict):
                                msg_id = progress_msg_receipt.get("message_id")
                            if msg_id:
                                await send(edit_message_fn, msg, message_id=msg_id)
                                return
                            await send(edit_message_fn, msg, reply_to=progress_msg_receipt)
                            return
                        except Exception:
                            pass
                    await notify(msg)
                asyncio.run_coroutine_threadsafe(_update_progress(), loop)

            import inspect
            sig = inspect.signature(build_textbook_experimental)
            has_progress = "progress_callback" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
            has_force = "force" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

            if has_progress and has_force:
                call_builder = lambda: build_textbook_experimental(video_id, force=force, progress_callback=on_progress)
            elif has_force:
                call_builder = lambda: build_textbook_experimental(video_id, force=force)
            elif has_progress:
                call_builder = lambda: build_textbook_experimental(video_id, progress_callback=on_progress)
            else:
                call_builder = lambda: build_textbook_experimental(video_id)

            result = None
            for attempt in range(len(_AUTO_RETRY_DELAYS_SECONDS) + 1):
                try:
                    result = await asyncio.wait_for(
                        asyncio.to_thread(call_builder),
                        timeout=_PIPELINE_TIMEOUT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    return fail(
                        "generation_failed",
                        f"교재 전체 처리 시간 초과 ({_PIPELINE_TIMEOUT_SECONDS}초)",
                    )

                result_error = result.get("error") if isinstance(result, dict) else "invalid_service_result"
                if (
                    isinstance(result, dict)
                    and result.get("stage") == "completed"
                    and not result_error
                ):
                    break
                if attempt >= len(_AUTO_RETRY_DELAYS_SECONDS) or not _is_retryable_generation_error(result_error):
                    break
                delay = _AUTO_RETRY_DELAYS_SECONDS[attempt]
                await notify(
                    f"🔄 일시적인 모델 공급자 오류를 감지했습니다. "
                    f"체크포인트를 유지한 채 {int(delay)}초 후 자동 재시도합니다 "
                    f"({attempt + 1}/{len(_AUTO_RETRY_DELAYS_SECONDS)})."
                )
                await asyncio.sleep(delay)
            if not isinstance(result, dict) or result.get("stage") != "completed" or result.get("error"):
                outcome["generation_status"] = "failed"
                error = result.get("error") if isinstance(result, dict) else None
                failed = fail("generation_failed", error or "교재 생성·검증 결과가 유효하지 않습니다.")
                await notify(
                    f"❌ 교재 생성에 실패했습니다.\n사유: {failed['error']}",
                    reply_markup=build_textbook_retry_buttons(video_id),
                )
                return failed

            outcome.update(
                generation_status="completed",
                markdown_path=result.get("path") or "",
                pdf_path=result.get("pdf_path") or "",
            )

            def artifact_exists(value):
                return bool(value) and Path(value).is_file() and Path(value).stat().st_size > 0

            if not artifact_exists(outcome["markdown_path"]):
                return fail("artifact_missing", "검증된 교재 원고 파일이 없습니다.")

            await notify(f"✍️ [{title}]\n[3/5] 9섹션 교재 집필 및 사실 검증 통과. 고화질 PDF 조판을 진행합니다...")

            # [4/5단계] 텔레그램 텍스트 학습 리포트 및 카드뉴스 선발송 (프리뷰)
            learning_report = build_learning_report(outcome["markdown_path"], title)
            if learning_report:
                await notify(f"📋 [4/5] 요약 리포트 & 카드뉴스 프리뷰\n\n{learning_report}")

            # [2단계] 카드뉴스 앨범(MediaGroup) 텔레그램 전송
            try:
                chat_id = getattr(reply_to, "chat", {}).get("id", None) if isinstance(reply_to, dict) else None
                if not chat_id and isinstance(reply_to, int):
                    # reply_to가 message_id인 경우 환경 설정의 CHAT_ID 폴백
                    chat_id = os.environ.get("ADMIN_CHAT_ID", "5579592681")
                if chat_id:
                    await send_textbook_card_news(video_id, title, chat_id, markdown_path=outcome["markdown_path"])
            except Exception:
                pass

            # [3단계] 고화질 정본 완결 교재 PDF 전송
            outcome["delivery_status"] = "running"
            if not artifact_exists(outcome["pdf_path"]):
                doc_file_name_md = build_textbook_file_name(title, video_id, ext="md")
                await send(
                    send_document_fn, file_path=outcome["markdown_path"],
                    file_name=doc_file_name_md,
                    caption=f"[{title}] 검증된 원고 (PDF 파일 누락, 부분 전달)",
                    reply_to=reply_to,
                )
                outcome["delivery_status"] = "partial"
                return fail("artifact_missing", "교재 원고만 전달했습니다. PDF 파일이 없습니다.")

            doc_file_name_pdf = build_textbook_file_name(title, video_id, ext="pdf")
            await send(
                send_document_fn, file_path=outcome["pdf_path"],
                file_name=doc_file_name_pdf,
                caption=f"[{title}] 9섹션 교재",
                reply_to=reply_to,
            )
            outcome.update(ok=True, stage="completed", delivery_status="completed")
            try:
                ctx.success(evidence_path=outcome["pdf_path"], detail="validated_textbook_pdf_delivered")
            except Exception as ledger_exc:
                # Delivery already succeeded. A ledger write failure must not
                # tell the user that the PDF failed or trigger a duplicate send.
                logger.warning("Textbook ledger success write failed: %s", ledger_exc)
                try:
                    transition(job["job_id"], "SUCCEEDED", evidence_path=outcome["pdf_path"], detail="validated_textbook_pdf_delivered")
                except Exception as fallback_exc:
                    logger.warning("Textbook ledger fallback write failed: %s", fallback_exc)

            # [5435 장기 지식 베이스 자동 흡수] 비동기 백그라운드 연동 (전달 실패 방지 분리)
            try:
                def _do_absorb():
                    try:
                        from libs.youtube.understanding.video_knowledge_absorber import absorb_video_knowledge
                        doc_text = Path(outcome["markdown_path"]).read_text(encoding="utf-8")
                        dom = outcome.get("classification") or "investment"
                        absorb_video_knowledge(video_id=video_id, understanding_doc=doc_text, video_type=dom, domain=dom)
                    except Exception as absorb_err:
                        logger.warning("5435 knowledge absorption failed for %s: %s", video_id, absorb_err)
                asyncio.create_task(asyncio.to_thread(_do_absorb))
            except Exception:
                pass
        except Exception as exc:
            logger.exception("Textbook processing failed for %s", video_id)
            if outcome["delivery_status"] == "running":
                outcome["delivery_status"] = "failed"
                return fail("delivery_failed", f"교재 생성 완료, 파일 전달 실패: {exc}")
            if outcome["generation_status"] == "running":
                outcome["generation_status"] = "failed"
            return fail("exception", str(exc))

    await notify(f"📚 [{title}]\n[5/5] 정본 교재 PDF 전달 완료. 아래 버튼으로 원본 영상 복습 및 관련 종목 분석을 확인하세요.")

    # 후속 인터랙션: 원본 영상 바로보기 및 관련 종목 차트 인라인 버튼 전송
    try:
        action_buttons = build_textbook_action_buttons(video_id, outcome["markdown_path"])
        if action_buttons:
            action_text = f"🎯 *[{title}]*\n교재 학습 후 원본 영상 복습 및 관련 종목 차트 분석을 바로 확인하세요."
            await send_message_fn(action_text, reply_to=reply_to, reply_markup={"inline_keyboard": action_buttons})
    except Exception:
        pass

    return outcome


async def process_youtube_textbook(
    url_or_id: str,
    send_message_fn=None,
    send_document_fn=None,
    reply_to=None,
    force: bool = False,
    edit_message_fn=None,
    delivery_target: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Public entry point shared by Gateway and the two CLI bots."""
    result = await build_and_deliver_textbook(
        send_message_fn=send_message_fn,
        send_document_fn=send_document_fn,
        url_or_id=url_or_id,
        reply_to=reply_to,
        force=force,
        edit_message_fn=edit_message_fn,
        delivery_target=delivery_target,
    )
    if not isinstance(result, dict):
        return {"ok": False, "stage": "contract_error", "error": "invalid_service_result",
                "generation_status": "unknown", "delivery_status": "unknown",
                "pdf_path": "", "markdown_path": ""}
    return result


def run_pipeline(url_or_id: str, force: bool = False) -> Dict[str, Any]:
    """동기 CLI 파이프라인: URL 입력 → 교재 생성 완료까지 전체를 처리한다."""
    raw_input = (url_or_id or "").strip()
    if "--force" in raw_input or "-f" in raw_input.split():
        force = True
        raw_input = raw_input.replace("--force", "").replace("-f", "").strip()

    video_id = extract_video_id(raw_input)
    if not video_id:
        return {"ok": False, "stage": "input_error", "error": "invalid_url",
                "message": "올바른 유튜브 링크나 11자리 영상 ID를 입력해주세요."}

    # 1단계: 메타조회 및 자막 저장
    title, channel = fetch_youtube_metadata(video_id)
    raw_md = _YOUTUBE_DIR / f"{video_id}.md"
    if not raw_md.is_file():
        saved_path = fetch_and_save_transcript(video_id)
        if not saved_path:
            return {"ok": False, "stage": "transcript_missing",
                    "error": "영상 자막을 가져올 수 없습니다.", "video_id": video_id}

    # 2단계: 교재 생성 (textbook_builder의 전체 파이프라인)
    from scripts.knowledge_base.textbook_builder import build_textbook_experimental
    result = build_textbook_experimental(video_id, force=force)

    if result.get("stage") != "completed":
        return {
            "ok": False,
            "stage": result.get("stage", "unknown"),
            "error": result.get("error", "교재 생성 실패"),
            "video_id": video_id,
        }

    # 3단계: 결과 요약
    return {
        "ok": True,
        "stage": "completed",
        "video_id": video_id,
        "title": title,
        "channel": channel,
        "classification": result.get("classification", "general"),
        "path": result.get("path", ""),
        "pdf_path": result.get("pdf_path", ""),
        "message": f"교재 생성 완료: {title}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="유튜브 링크를 입력하면 교재를 자동 생성합니다."
    )
    parser.add_argument("url_or_id", help="유튜브 URL 또는 11자리 영상 ID")
    parser.add_argument("--force", "-f", action="store_true", help="기존 캐시 무시하고 전면 재작성")
    args = parser.parse_args()

    # asyncio.run()으로 async build_and_deliver_textbook 대신
    # 동기 run_pipeline() 호출
    result = run_pipeline(args.url_or_id, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
