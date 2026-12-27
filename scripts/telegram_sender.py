#!/usr/bin/env python3
"""
telegram_sender.py — 브리핑 발송 공유 함수
모든 브리핑 스크립트에서 이 모듈로 텔레그램 메시지를 보낸다.

v0.1 변경: 내부적으로 telegram_router.py(Resource Manager)를 경유한다.
호출자 코드는 변경하지 않아도 된다.
"""
from __future__ import annotations
import json
import os
import re
import sys
from pathlib import Path as _Path

import subprocess
import hashlib
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import os
from pathlib import Path

HERMES_HOME = (
    Path(os.environ["HERMES_HOME"]).expanduser().resolve()
    if os.environ.get("HERMES_HOME")
    else (Path("/home/fred9303/.hermes") if Path("/home/fred9303/.hermes").is_dir() else Path.home() / ".hermes").resolve()
)
TELEGRAM_ALERT = HERMES_HOME / "scripts" / "send_telegram_alert.py"
LANGUAGE_FILTER = HERMES_HOME / "governance/scripts/language_output_filter.py"

# 261226-1445: scripts.* 절대 import 안전 부트스트랩
# 호출자 cwd/sys.path에 따라 `from scripts.delivery_contract import ...`(222행),
# `from scripts.execution_ledger import ...`(277행), `from scripts.send_telegram_alert import ...`(35행)가
# ModuleNotFoundError: No module named 'scripts' 로 실패하던 문제의 근본 복구.
# HERMES_HOME(= scripts 패키지의 부모, scripts/__init__.py 존재)을 sys.path에 보장한다.
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

# 정본 발송기 직접 사용
try:
    from scripts.send_telegram_alert import load_token, direct_send, direct_send_file  # type: ignore
except Exception:
    load_token = None
    direct_send = None
    direct_send_file = None

# 코드블록, 인라인 코드, 파일 경로, URL, 식별자는 보존한다.
_TECH_RE = re.compile(
    r"(```[\s\S]*?```|`[^`]+`|"
    r"/[\w./-]+\.[a-zA-Z0-9]+|"
    r"https?://\S+"
    r")"
)

_EN_TERMS = re.compile(
    r"\b((?:state|status|error|detail|token|chat_id|actor|capability|decision|result|payload|action|text|path|caption|name|type|file|rule|policy|registry|runtime|module|memory|skill|cron|session|verify|verification|check|test|command|script))\b"
)

_EN_STATUS = re.compile(
    r"\b((?:failed|success|successful|denied|missing|found|created|updated|deleted|restored|completed|passed|blocked|allowed|skipped|unchanged))\b"
)


def _to_korean_sentence(text: str) -> str:
    text = _EN_TERMS.sub(r"\1(한국어)", text)
    text = _EN_STATUS.sub(r"\1(한국어)", text)
    return text


def _apply_language_filter(text: str) -> str:
    """ governance/scripts/language_output_filter.py 를 불러와 적용한다. """
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "language_output_filter", LANGUAGE_FILTER
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.apply(text)
    except Exception:
        return text


def apply_korean_output(text: str) -> str:
    """텔레그램 발송 전 텍스트를 한국어 우선으로 정돈한다.
    코드블록, 파일 경로, URL, 식별자는 보존한다.
    """
    if not text:
        return text
    matches = list(_TECH_RE.finditer(text))
    if not matches:
        return _apply_language_filter(text)
    result = []
    last_end = 0
    for m in matches:
        segment = text[last_end:m.start()]
        if segment:
            result.append(_apply_language_filter(segment))
        result.append(m.group())
        last_end = m.end()
    segment = text[last_end:]
    if segment:
        result.append(_apply_language_filter(segment))
    return "".join(result)


def _send_via_alert(text: str, chat_id: str) -> dict:
    # 실제 운영 우선: 환경변수 → send_telegram_alert.py
    env_token = os.environ.get('TELEGRAM_BOT_TOKEN')
    env_chat = os.environ.get('TELEGRAM_ADMIN_CHAT_ID') or os.environ.get('ADMIN_CHAT_ID')
    if env_token and env_chat:
        token = env_token.strip().strip('"').strip("'")
        chat_id = env_chat.strip().strip('"').strip("'")
        ok = bool(direct_send(token, chat_id, text)) if direct_send else False
        if ok:
            return {"status": "sent", "detail": "direct_send ok via env"}
        return {"status": "ERROR", "detail": "direct_send returned false via env"}
    token, _ = (load_token() if load_token else (None, None))
    if not token:
        return {"status": "ERROR", "detail": "missing telegram token"}
    ok = bool(direct_send(token, chat_id, text)) if direct_send else False
    if not ok:
        return {"status": "ERROR", "detail": "direct_send returned false"}
    return {"status": "sent", "detail": "direct_send ok"}


def _call_router(actor: str, action: str, **kwargs) -> dict:
    try:
        result = subprocess.run(
            [sys.executable, str(TELEGRAM_ALERT)],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=str(HERMES_HOME),
        )
        if result.returncode == 0 and result.stdout.strip():
            return {"status": "sent", "detail": result.stdout.strip()}
        stderr = (result.stderr or "").lower()
        if any(k in stderr for k in ["blocked", "rate limit", "timeout", "429", "403"]):
            return {
                "status": "RETRY_LATER",
                "detail": result.stderr.strip() or "transient error",
            }
        return {"status": "ERROR", "detail": result.stderr.strip() or "telegram_alert returned empty"}
    except Exception as e:
        return {"status": "ERROR", "detail": str(e)}


def _bot(token: str | None = None) -> dict:
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required; load it in the caller before importing this module.")
    return {"token": token, "chat_id": "5579592681"}


def _chat_id(chat_id: str | None = None) -> str:
    return chat_id or os.environ.get("TELEGRAM_ALLOWED_USERS") or os.environ.get("ALLOWED_USER_ID") or "5579592681"


def _profile_identity(actor: str | None, chat_id: str | None, token: str | None) -> tuple[str, str]:
    """Resolve media delivery identity without falling back to dispatch bot.

    Media must be sent by the bot handling the current conversation.  A
    generic alert bot is not a safe fallback because Telegram accepts the
    request even when the user is watching another bot chat.
    """
    profile = (
        actor
        or os.environ.get("HERMES_PROFILE")
        or os.environ.get("HERMES_BOT_PROFILE")
        or os.environ.get("TELEGRAM_PROFILE")
    )
    if not profile:
        raise RuntimeError(
            "telegram media delivery refused: active bot profile is unknown; "
            "pass actor='<profile>' or set HERMES_PROFILE"
        )
    # The profile name is a delivery authority, not a display label.  Do not
    # let an arbitrary string (or a path) create an unaudited send identity.
    profile_root = HERMES_HOME / "profiles"
    profile_dir = (profile_root / profile).resolve()
    if profile_dir.parent != profile_root.resolve() or not profile_dir.is_dir():
        raise PermissionError(
            f"telegram media delivery refused: unknown bot profile={profile}"
        )
    profile_env = profile_dir / ".env"
    profile_token = token
    profile_chat = chat_id
    if profile_env.is_file():
        for raw in profile_env.read_text(encoding="utf-8").splitlines():
            key, sep, value = raw.partition("=")
            if not sep:
                continue
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key == "TELEGRAM_BOT_TOKEN" and not profile_token:
                profile_token = value
            elif key in {"ALLOWED_USER_ID", "TELEGRAM_ALLOWED_USERS", "HERMES_HOME_CHAT_ID"} and not profile_chat:
                profile_chat = value
    if not profile_token:
        raise RuntimeError(f"telegram media delivery refused: token missing for profile={profile}")
    return profile_token, _chat_id(profile_chat)


def _verified_bot_id(token: str, expected: str | None = None) -> str:
    """Resolve Telegram identity immediately before delivery.

    A token is not considered an identity.  This prevents a valid token from
    silently sending a user artifact through the wrong profile.
    """
    request = Request(
        f"https://api.telegram.org/bot{token}/getMe?{urlencode({'_': 'identity'})}",
        method="GET",
    )
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError("telegram delivery identity verification failed") from exc
    result = payload.get("result") if isinstance(payload, dict) else None
    bot_id = str(result.get("id")) if isinstance(result, dict) and result.get("id") else ""
    if not bot_id:
        raise PermissionError("telegram token did not resolve to a bot identity")
    if expected and bot_id != str(expected):
        raise PermissionError(f"telegram bot identity mismatch: expected={expected} actual={bot_id}")
    return bot_id


def _delivery_contract(path: str, actor: str, token: str, chat_id: str) -> dict:
    from scripts.delivery_contract import validate_delivery

    target_bot_id = _verified_bot_id(token, os.environ.get("HERMES_TARGET_BOT_ID"))
    return validate_delivery(
        path,
        source_profile=actor,
        target_profile=actor,
        target_bot_id=target_bot_id,
        chat_id=chat_id,
    )


def _shift_guard_suppress(text: str) -> bool:
    """261224-GEM31: 교번 리듬 무음 창이면 일반 알림 발송을 건너뛴다(긴급 키워드 예외)."""
    try:
        import sys as _sys
        _sd = str(HERMES_HOME / "scripts")
        if _sd not in _sys.path:
            _sys.path.insert(0, _sd)
        import shift_rhythm_guard as _srg
        if _srg.should_suppress(text):
            _srg.record_suppressed("telegram_sender", str(text)[:80])
            return True
    except Exception:
        pass
    return False


def send_message(text: str, chat_id: str | None = None, token: str | None = None, actor: str = "supervisor_bot") -> None:
    if _shift_guard_suppress(text):
        return
    text = apply_korean_output(text)
    router_result = _send_via_alert(text, _chat_id(chat_id))
    if router_result.get("status") == "DENIED":
        raise PermissionError(f"telegram.send denied: {router_result}")
    if router_result.get("status") != "sent":
        raise RuntimeError(f"telegram send failed: {router_result}")


def send_photo(path: str, caption: str = "", chat_id: str | None = None, token: str | None = None, actor: str | None = None) -> None:
    caption = apply_korean_output(caption)
    profile = actor or os.environ.get("HERMES_PROFILE")
    resolved_token, resolved_chat = _profile_identity(profile, chat_id, token)
    _send_media_with_ledger(path, caption, profile, resolved_token, resolved_chat, "sendPhoto", "photo")


def send_document(path: str, caption: str = "", chat_id: str | None = None, token: str | None = None, actor: str | None = None, file_name: str = "") -> None:
    caption = apply_korean_output(caption)
    profile = actor or os.environ.get("HERMES_PROFILE")
    resolved_token, resolved_chat = _profile_identity(profile, chat_id, token)
    _send_media_with_ledger(path, caption, profile, resolved_token, resolved_chat, "sendDocument", "document", file_name)


def send_voice(path: str, caption: str = "", chat_id: str | None = None, token: str | None = None, actor: str | None = None) -> None:
    """음성 파일(ogg) 발송 — sendPhoto/sendDocument 와 같은 신원확인·원장(ledger) 경로를 탄다."""
    caption = apply_korean_output(caption)
    profile = actor or os.environ.get("HERMES_PROFILE")
    resolved_token, resolved_chat = _profile_identity(profile, chat_id, token)
    _send_media_with_ledger(path, caption, profile, resolved_token, resolved_chat, "sendVoice", "voice")


def _send_media_with_ledger(path: str, caption: str, profile: str, token: str, chat_id: str, method: str, field: str, visible_file_name: str = "") -> None:
    """Validate identity and make file delivery a durable, idempotent job."""
    from scripts.execution_ledger import claim_job, create_job, source_hash, transition
    from scripts.execution_ledger import complete_delivery, delivery_receipt_id

    file_path = _Path(path).resolve()
    digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
    delivery_name = visible_file_name or file_path.name
    key = f"telegram:{method}:{profile}:{chat_id}:{digest}:{delivery_name}"
    job = create_job("telegram_file_delivery", key, owner="telegram_sender", source_hash=source_hash(f"{profile}:{chat_id}:{method}:{digest}:{delivery_name}"))
    job, claimed = claim_job(job["job_id"])
    if not claimed:
        if job["state"] == "SUCCEEDED" and not job.get("delivery_pending"):
            return
        raise RuntimeError("delivery pending or uncertain; automatic resend blocked")
    try:
        _delivery_contract(str(file_path), profile, token, chat_id)
        if not direct_send_file:
            raise RuntimeError("telegram file sender unavailable")
        transition(job["job_id"], "RUNNING", delivery_pending=True, evidence_path=str(file_path))
        receipt = direct_send_file(token, chat_id, method, field, str(file_path), caption,
                                   visible_file_name, return_receipt=True)
        complete_delivery(job["job_id"], evidence_path=str(file_path),
                          delivery_target=f"telegram:{chat_id}",
                          receipt_ids=[delivery_receipt_id(receipt)], expected_count=1)
    except Exception as exc:
        transition(job["job_id"], "RETRYABLE", failure_class="telegram_delivery", detail=str(exc))
        raise



def get_webhook_info(token: str) -> dict | None:
    """봇 토큰의 웹훅 상태 조회 (getWebhookInfo). 실패하면 None."""
    try:
        req = Request(f"https://api.telegram.org/bot{token}/getWebhookInfo", method="GET")
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("ok"):
            return data.get("result", {})
    except Exception:
        return None
    return None


def delete_webhook(token: str) -> bool:
    """봇 토큰의 웹훅 삭제 (deleteWebhook). 성공하면 True."""
    try:
        req = Request(f"https://api.telegram.org/bot{token}/deleteWebhook", method="POST")
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return bool(data.get("ok", False))
    except Exception:
        return False
