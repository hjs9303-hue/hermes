"""Small, transport-neutral user features shared by Hermes bots."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
STATE_ROOT = ROOT / "runtime" / "common_user_features"
STATE_ROOT.mkdir(parents=True, exist_ok=True)

CAPABILITIES = (
    ("chart", "종목 차트 분석"),
    ("strategy", "실전 매매 타점 브리핑"),
    ("textbook", "유튜브 투자 교재 생성"),
    ("morning", "모닝 투자 브리핑"),
    ("calendar", "구글 캘린더 일정 관리"),
    ("vision", "차트 사진 정밀 진단"),
    ("book", "책 독서 리포트"),
    ("knowledge", "저장 지식 검색"),
    ("export", "최근 결과 파일 저장"),
    ("feedback", "오류·개선 의견 접수"),
    ("jobs", "작업 상태 확인"),
)


def _path(profile: str, name: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in profile) or "default"
    directory = STATE_ROOT / safe
    directory.mkdir(parents=True, exist_ok=True)
    return directory / name


def capabilities_text() -> str:
    lines = ["헤르메스 공통 기능", ""]
    lines.extend(f"✅ {label}" for _, label in CAPABILITIES)
    return "\n".join(lines)


def remember_last(profile: str, kind: str, text: str) -> None:
    _path(profile, "last.json").write_text(
        json.dumps({"kind": kind, "text": text, "saved_at": int(time.time())}, ensure_ascii=False),
        encoding="utf-8",
    )


def last_text(profile: str) -> str:
    path = _path(profile, "last.json")
    if not path.exists():
        return "아직 저장된 결과가 없습니다."
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result = f"[{data.get('kind', '최근 결과')}]\n{data.get('text', '')}".strip()
        delivery = _latest_delivery()
        if delivery:
            result += f"\n\n파일 전달 상태: {delivery}"
        return result
    except (OSError, json.JSONDecodeError):
        return "최근 결과를 읽을 수 없습니다."


def _latest_delivery() -> str:
    path = ROOT / "runtime" / "report_delivery.jsonl"
    if not path.exists():
        return "기록 없음"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            return "기록 없음"
        item = json.loads(lines[-1])
        if item.get("ok"):
            return f"전송 완료 (메시지 ID: {item.get('message_id') or '확인됨'})"
        return f"전송 실패 ({item.get('stage', '알 수 없는 오류')})"
    except (OSError, json.JSONDecodeError):
        return "확인 불가"


def export_last(profile: str) -> Path | None:
    source = _path(profile, "last.json")
    if not source.exists():
        return None
    output = _path(profile, "last_result.md")
    output.write_text(last_text(profile) + "\n", encoding="utf-8")
    return output


def record_feedback(profile: str, text: str, *, source: str = "telegram") -> Path:
    path = _path(profile, "feedback.jsonl")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"text": text, "source": source, "saved_at": int(time.time())}, ensure_ascii=False) + "\n")
    return path


def jobs_text(profile: str) -> str:
    path = _path(profile, "jobs.json")
    if not path.exists():
        return "현재 기록된 작업이 없습니다."
    try:
        jobs = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "작업 상태를 읽을 수 없습니다."
    if not jobs:
        return "현재 기록된 작업이 없습니다."
    return "\n".join(f"{j.get('id', '?')} · {j.get('status', '알 수 없음')} · {j.get('label', '')}" for j in jobs[-10:])


def register_telegram_handlers(bot: Any, profile: str) -> None:
    """Register the five small common handlers on a TeleBot instance."""
    from telebot import types

    @bot.message_handler(commands=["capabilities", "기능"])
    async def _capabilities(message: Any) -> None:
        await bot.reply_to(message, capabilities_text())

    @bot.message_handler(commands=["last", "최근"])
    async def _last(message: Any) -> None:
        await bot.reply_to(message, last_text(profile))

    @bot.message_handler(commands=["export", "저장"])
    async def _export(message: Any) -> None:
        path = export_last(profile)
        if path is None:
            await bot.reply_to(message, "저장할 최근 결과가 없습니다.")
            return
        from scripts.hermes.report_delivery import deliver_document

        async def send_document(**kwargs: Any) -> Any:
            with path.open("rb") as handle:
                return await bot.send_document(
                    message.chat.id,
                    handle,
                    caption=kwargs.get("caption", "최근 결과 파일"),
                    visible_file_name=kwargs.get("file_name", path.name),
                )

        receipt = await deliver_document(send_document, path, file_name=path.name, attempts=3)
        if receipt.get("ok"):
            await bot.reply_to(message, f"✅ 파일 전달 완료 (메시지 ID: {receipt.get('message_id') or '확인됨'})")
        else:
            await bot.reply_to(message, "❌ 파일 전달에 실패했습니다. 잠시 후 다시 시도해주세요.")

    @bot.message_handler(commands=["feedback", "의견"])
    async def _feedback(message: Any) -> None:
        text = (message.text or "").split(maxsplit=1)
        if len(text) < 2 or not text[1].strip():
            await bot.reply_to(message, "의견 내용을 함께 입력해주세요.\n예: /feedback 차트 설명을 더 쉽게 해주세요")
            return
        record_feedback(profile, text[1].strip())
        await bot.reply_to(message, "의견을 접수했습니다.")

    @bot.message_handler(commands=["jobs", "작업"])
    async def _jobs(message: Any) -> None:
        await bot.reply_to(message, jobs_text(profile))
