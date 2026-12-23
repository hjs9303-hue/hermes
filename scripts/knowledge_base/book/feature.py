"""모든 봇이 등록해서 사용하는 독서 기능의 단일 정본."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from .command_router import BookCommandRouter, BookRequest
from .inline import button_layout, candidate_callback, mode_layout, more_layout, parse_callback, result_layout
from . import session
from . import jobs
from scripts.hermes.report_delivery import deliver_document
from scripts.knowledge_base.book.contract import completion_result, verified_receipt
from scripts.knowledge_base.book.identity import select_book_candidate

logger = logging.getLogger("hermes.book")


def infer_purpose(text: str) -> str:
    value = (text or "").casefold()
    if any(word in value for word in ("투자", "돈", "시장", "주식", "경제")):
        return "의사결정·투자 적용 중심"
    if any(word in value for word in ("토론", "비교", "비판", "논쟁")):
        return "토론·비판적 이해 중심"
    if any(word in value for word in ("실행", "적용", "습관", "실천")):
        return "실행 중심"
    return "이해 중심"


def command_title(text: str) -> str:
    return re.sub(r"^/(?:book|독서)(?:@[A-Za-z0-9_]+)?\s*", "", text or "", count=1).strip()


async def dispatch_message(feature: "BookFeature | None", message: Any) -> bool:
    """Shared catch-all routing used by every bot adapter."""
    if feature is None:
        return False
    prompt = (message.text or "").strip()
    if re.match(r"^/(?:book|독서)(?:@[A-Za-z0-9_]+)?(?:\s|$)", prompt, re.IGNORECASE):
        logger.info("BOOK_RECEIVED chat_id=%s command=%s", message.chat.id, prompt.split()[0])
        await feature.start(message)
        return True
    state = feature.state_get(message.chat.id)
    if prompt in {"/cancel", "/취소"}:
        if state.get("action") not in {None, "home", "completed"}:
            feature.cancel_job(message.chat.id)
            await feature.bot.reply_to(message, "독서 요청을 취소했습니다.")
            return True
        # 상태가 비어 있어도 dispatch에서 처리했으므로 False 반환하여
        # 봇 고유 핸들러(예: cmd_cancel)에 넘기지 않도록 차단한다.
        return False
    if state.get("action") in {"await_title", "searching", "await_material", "search", "chat_question", "note_title", "compare_first", "note_input", "compare_second"}:
        await feature.text_input(message)
        return True
    return False


def gateway_router(profile: str) -> BookCommandRouter:
    """Gateway 프로필도 직접 봇과 같은 공통 라우터를 사용한다."""
    return BookCommandRouter(profile)


def keyboard(types: Any) -> Any:
    markup = types.InlineKeyboardMarkup(row_width=2)
    for row in button_layout():
        markup.row(*[
            types.InlineKeyboardButton(label, callback_data=data)
            for label, data in row
        ])
    return markup


def layout_keyboard(types: Any, layout: list[list[tuple[str, str]]]) -> Any:
    markup = types.InlineKeyboardMarkup(row_width=2)
    for row in layout:
        markup.row(*[types.InlineKeyboardButton(label, callback_data=data) for label, data in row])
    return markup


class BookFeature:
    """Telegram 봇에 주입하는 공통 독서 기능.

    봇은 Telegram API 객체와 권한 함수만 제공하고, 책 처리 로직은 이곳에 둔다.
    """

    def __init__(self, bot: Any, profile: str, is_authorized):
        self.bot = bot
        self.profile = profile
        self.is_authorized = is_authorized
        self.router = BookCommandRouter(profile)
        self._jobs: dict[str, asyncio.Task] = {}
        self._lookup_jobs: dict[str, asyncio.Task] = {}

    def state_key(self, chat_id: str | int) -> str:
        return session.scope_key(self.profile, "telegram", chat_id)

    def state_get(self, chat_id: str | int) -> dict:
        state = session.get(self.state_key(chat_id), legacy_key=str(chat_id))
        if state:
            return state
        pending = jobs.latest_awaiting_material(chat_id, self.profile)
        if not pending:
            return {}
        payload = pending.get("payload") if isinstance(pending.get("payload"), dict) else {}
        return self.state_put(
            chat_id,
            action="await_material",
            title=str(pending.get("title") or ""),
            mode="grounded",
            candidate=payload.get("candidate"),
            purpose=str(payload.get("purpose") or "이해 중심"),
            user_id=str(payload.get("user_id") or chat_id),
            restored_from_job=str(pending.get("job_id") or ""),
        )

    def state_put(self, chat_id: str | int, **values: Any) -> dict:
        return session.put(self.state_key(chat_id), **values)

    def state_clear(self, chat_id: str | int) -> None:
        self.cancel_job(chat_id)
        session.clear(self.state_key(chat_id), legacy_key=str(chat_id))

    def cancel_job(self, chat_id: str | int) -> None:
        key = str(chat_id)
        job = self._jobs.pop(key, None)
        if job and not job.done():
            job.cancel()
        lookup = self._lookup_jobs.pop(key, None)
        if lookup and not lookup.done():
            lookup.cancel()
        jobs.cancel_for_chat(chat_id, self.profile)
        session.clear(self.state_key(chat_id), legacy_key=str(chat_id))

    def _start_candidate_lookup(self, chat_id: int, title: str, reply_to: Any = None) -> None:
        key = str(chat_id)
        previous = self._lookup_jobs.get(key)
        if previous and not previous.done():
            return
        task = asyncio.create_task(self._run_candidate_lookup(chat_id, title, reply_to))
        self._lookup_jobs[key] = task
        task.add_done_callback(lambda _: self._lookup_jobs.pop(key, None))

    async def _run_candidate_lookup(self, chat_id: int, title: str, reply_to: Any = None) -> None:
        job_id = jobs.create(chat_id, "candidate_lookup", title)
        jobs.update(job_id, "running", "도서 후보·판본 확인")
        jobs.checkpoint(job_id, "candidate_lookup_started")
        try:
            await self._request_candidates(chat_id, title, reply_to=reply_to)
            jobs.checkpoint(job_id, "candidate_lookup_finished")
            jobs.update(job_id, "completed", "후보 확인 완료")
        except asyncio.CancelledError:
            jobs.update(job_id, "cancelled", "사용자 취소")
            logger.info("BOOK_LOOKUP_CANCELLED chat_id=%s", chat_id)
        except Exception as exc:
            jobs.update(job_id, "failed", "후보 검색 실패", str(exc))
            logger.exception("BOOK_LOOKUP_FAILED chat_id=%s: %s", chat_id, exc)
            self.state_put(chat_id, action="await_title")
            await self.bot.send_message(chat_id, "⚠️ 책 후보 검색 중 오류가 발생했습니다. 제목이나 저자를 조금 더 구체적으로 입력해 주세요.")

    def _start_generation(self, chat_id: int, request: BookRequest, status_msg: Any = None) -> None:
        key = str(chat_id)
        previous = self._jobs.get(key)
        if previous and not previous.done():
            return
        task = asyncio.create_task(self._run_generation(chat_id, request, status_msg=status_msg))
        self._jobs[key] = task
        task.add_done_callback(lambda _: self._jobs.pop(key, None))

    async def _run_generation(self, chat_id: int, request: BookRequest, status_msg: Any = None) -> None:
        job_id = jobs.create(chat_id, "report_generation", request.title, {
            "profile": self.profile,
            "mode": request.mode,
            "candidate": request.candidate,
            "source_material": request.source_material,
            "sync_knowledge": request.sync_knowledge,
            "purpose": request.purpose,
            "user_id": request.user_id,
        })
        jobs.checkpoint(job_id, "request_accepted", {"title": request.title, "mode": request.mode})

        async def _update_progress(step_text: str):
            if status_msg is not None:
                try:
                    msg_id = getattr(status_msg, "message_id", None)
                    if msg_id and hasattr(self.bot, "edit_message_text"):
                        await self.bot.edit_message_text(
                            chat_id=chat_id,
                            message_id=msg_id,
                            text=step_text,
                        )
                except Exception:
                    pass

        request_flight_key = ""
        request_flight_leader = False
        try:
            request_key = jobs.request_key(
                request.title, request.mode,
                str((request.candidate or {}).get("url") or ""), request.source_material, user_id=request.user_id,
            )
            leader, leader_job_id = jobs.claim_request_flight(request_key, job_id)
            request_flight_key = request_key
            request_flight_leader = leader
            if not leader:
                waited = 0
                while True:
                    status, error = jobs.job_status(leader_job_id)
                    if status == "completed":
                        leader_stage = jobs.completed_stages(leader_job_id).get("report_pipeline_finished", {}).get("result", {})
                        shared = await self.router.recover(str((leader_stage.get("saved") or {}).get("local_path") or ""), request.user_id)
                        if shared.get("ok"):
                            jobs.checkpoint(job_id, "shared_report_reused", {"leader_job_id": leader_job_id})
                            await _update_progress(f"📖 『{request.title}』\n\n✅ 동일 판본의 검증된 리포트를 공유해 전달합니다.")
                            delivery = await self._send_result(chat_id, shared, keep_state=True)
                            if delivery.get("ok"):
                                jobs.checkpoint(job_id, "delivery_verified", delivery)
                                jobs.update(job_id, "completed", "공유 리포트 전달 완료")
                            else:
                                jobs.update(job_id, "failed", "공유 리포트 전달 실패", str(delivery.get("error") or "첨부 영수증 없음"))
                            return
                        error = shared.get("message") or error
                        status = "failed"
                    if status in {"failed", "cancelled", "missing", "awaiting_material"}:
                        jobs.update(job_id, "failed", "공유 생성 실패", error or "앞선 동일 요청이 완료되지 않았습니다.")
                        await self._send_result(chat_id, {"ok": False, "message": error or "동일 판본 생성이 실패했습니다. 잠시 후 다시 시도해 주세요."}, keep_state=True)
                        return
                    if waited % 5 == 0:
                        await _update_progress(f"📖 『{request.title}』\n\n⏳ 동일 판본을 다른 요청에서 생성 중입니다. 검증 완료 후 같은 리포트를 전달합니다.")
                    await asyncio.sleep(1)
                    waited += 1

            slot = None
            wait_seconds = 0
            while slot is None:
                slot = jobs.claim_execution_slot(job_id)
                if slot is None:
                    jobs.update(job_id, "queued", "생성 대기열")
                    if wait_seconds % 5 == 0:
                        position = jobs.queue_position(job_id)
                        await _update_progress(
                            f"📖 『{request.title}』\n\n⏳ 생성 대기열 {position}번째입니다. 앞선 리포트가 끝나면 자동으로 시작합니다."
                        )
                    await asyncio.sleep(1)
                    wait_seconds += 1
            jobs.update(job_id, "running", f"공개 근거 수집 · 전역 슬롯 {slot}")
            jobs.checkpoint(job_id, "queue_wait_finished", {"slot": slot})
            jobs.checkpoint(job_id, "research_started")

            async def _slot_heartbeat():
                while True:
                    await asyncio.sleep(60)
                    jobs.refresh_execution_slot(job_id)

            heartbeat_task = asyncio.create_task(_slot_heartbeat())
            await _update_progress(f"📖 『{request.title}』\n\n⏳ 1단계: 공개 근거 및 핵심 서지 수집 중...")
            loop = asyncio.get_running_loop()
            progress_text = {
                "research_started": f"📖 『{request.title}』\n\n⏳ 1단계: 공개 근거 및 핵심 서지 수집 중...",
                "research_completed": f"📖 『{request.title}』\n\n✅ 공개 근거 수집을 마쳤습니다.",
                "writing_started": f"📖 『{request.title}』\n\n⏳ 2단계: 확인된 근거로 핵심 논지와 통찰을 집필 중...",
                "writing_completed": f"📖 『{request.title}』\n\n✅ 집필 응답을 받았습니다.",
                "validation_started": f"📖 『{request.title}』\n\n⏳ 3단계: 근거·구조를 검증하고 리포트를 렌더링 중...",
                "saving_started": f"📖 『{request.title}』\n\n⏳ 4단계: 검증된 리포트와 PDF를 저장 중...",
            }

            def _on_progress(event: str) -> None:
                text = progress_text.get(event)
                if text:
                    loop.call_soon_threadsafe(asyncio.create_task, _update_progress(text))

            try:
                result = await self.router.generate(request, progress_callback=_on_progress)
            finally:
                heartbeat_task.cancel()

            jobs.checkpoint(job_id, "report_pipeline_finished", {"ok": bool(result.get("ok")), "message": result.get("message", ""), "saved": result.get("saved", {})})
            if result.get("chapter_failures"):
                jobs.checkpoint(job_id, "chapter_repair_pending", {
                    "failures": result["chapter_failures"],
                    "completed_chapters": result.get("completed_chapters", []),
                    "retryable": bool(result.get("retryable")),
                })
            if result.get("ok"):
                jobs.update(job_id, "running", "리포트 검증·저장")
            elif result.get("needs_material"):
                jobs.update(job_id, "awaiting_material", "장별 원문 자료 대기", result.get("message", ""))
            else:
                jobs.update(job_id, "failed", "근거 또는 생성 실패", result.get("message", ""))
            
            if result.get("ok"):
                await _update_progress(f"📖 『{request.title}』\n\n교재 파일을 생성했습니다. 전달과 지식 저장 결과를 확인합니다.")
            
            delivery = await self._send_result(chat_id, result, keep_state=True)
            delivery_outcome = delivery.get("outcome") if isinstance(delivery.get("outcome"), dict) else {}
            if result.get("ok") and delivery.get("ok"):
                jobs.checkpoint(job_id, "delivery_verified", delivery)
                jobs.update(job_id, "completed", "리포트·PDF 전달 확인")
            elif result.get("ok") and delivery_outcome.get("status") == "PARTIAL":
                jobs.checkpoint(job_id, "partial_delivery_verified", delivery)
                jobs.update(
                    job_id, "awaiting_material", "부분 교재 전달·추가 장 근거 보강 필요",
                    str(delivery_outcome.get("message") or "책 전체 범위 미완성"),
                )
                if request_flight_leader:
                    jobs.release_request_flight(request_flight_key, job_id)
            elif result.get("ok"):
                jobs.checkpoint(job_id, "completion_pending", delivery)
                jobs.update(job_id, "failed", "최종 완료 검증 실패", str(delivery.get("error") or "전달 영수증 없음"))
            elif request_flight_leader:
                jobs.release_request_flight(request_flight_key, job_id)
        except asyncio.CancelledError:
            jobs.update(job_id, "cancelled", "사용자 취소")
            if request_flight_leader:
                jobs.release_request_flight(request_flight_key, job_id)
            logger.info("BOOK_JOB_CANCELLED chat_id=%s", chat_id)
        except Exception as exc:
            jobs.update(job_id, "failed", "생성 예외", str(exc))
            if request_flight_leader:
                jobs.release_request_flight(request_flight_key, job_id)
            logger.exception("BOOK_JOB_FAILED chat_id=%s: %s", chat_id, exc)
            self.state_put(chat_id, action="await_title")
            await self.bot.send_message(chat_id, "⚠️ 독서 리포트 생성 중 오류가 발생했습니다. 다시 시도해 주세요.")
        finally:
            jobs.release_execution_slot(job_id)

    async def recover_jobs(self) -> None:
        """Resume persisted jobs after a bot process restart."""
        for item in jobs.recoverable():
            payload = item.get("payload") or {}
            # NAS imports are consumed by book_pipeline's scheduled worker.
            # They have no Telegram chat and must never be mistaken for a bot
            # recovery job after a restart.
            if payload.get("profile") == "nas_scanner":
                continue
            if not jobs.claim(item["job_id"]):
                continue
            try:
                chat_id = int(item["chat_id"])
            except (TypeError, ValueError):
                jobs.update(item["job_id"], "failed", "재시작 복구 불가", "Telegram 채팅 식별자가 없습니다.")
                continue
            if item["kind"] == "candidate_lookup":
                self.state_put(chat_id, action="searching", query=item["title"])
                self._start_candidate_lookup(chat_id, item["title"])
                continue
            if item["kind"] == "report_generation" and payload.get("candidate"):
                request = BookRequest(
                    item["title"], payload.get("mode", "full"),
                    payload.get("source_material", ""),
                    bool(payload.get("sync_knowledge", False)),
                    payload.get("candidate"),
                    payload.get("purpose", "이해 중심"),
                    str(payload.get("user_id") or chat_id),
                )
                self.state_put(chat_id, action="generating", title=item["title"])
                self._start_generation(chat_id, request)
                continue
            jobs.update(item["job_id"], "failed", "재시작 복구 불가", "필수 작업 정보가 없습니다.")

    def is_waiting_for_text(self, chat_id: str | int) -> bool:
        return self.state_get(chat_id).get("action") == "await_title"

    async def start(self, message: Any) -> None:
        if not self.is_authorized(message.from_user.id):
            return
        title = command_title(message.text)
        user_id = str(message.from_user.id)
        if not title:
            self.state_put(message.chat.id, action="await_title", user_id=user_id)
            await self.bot.reply_to(
                message,
                "📚 독서 리포트\n책 제목을 입력해 주세요. 저자나 출판사를 함께 쓰면 판본 확인이 더 정확합니다.",
                reply_markup=self._start_keyboard(),
            )
            return
        self.state_put(message.chat.id, action="searching", title=title, query=title, user_id=user_id)
        await self.bot.reply_to(message, "🔎 책 후보와 판본 정보를 확인하고 있습니다. 잠시만 기다려 주세요.")
        self._start_candidate_lookup(message.chat.id, title)

    def _start_keyboard(self):
        from scripts.knowledge_base.book.inline import core_button_layout
        markup = self._types().InlineKeyboardMarkup(row_width=2)
        for row in core_button_layout():
            markup.add(*[self._types().InlineKeyboardButton(label, callback_data=data) for label, data in row])
        return markup

    async def callback(self, call: Any) -> None:
        logger.info("BOOK_CALLBACK_RECEIVED chat_id=%s data=%s", call.message.chat.id, call.data)
        if not self.is_authorized(call.from_user.id):
            await self.bot.answer_callback_query(call.id, "권한이 없습니다.")
            return
        self.state_put(call.message.chat.id, user_id=str(call.from_user.id))
        action = parse_callback(call.data or "")
        state = self.state_get(call.message.chat.id)
        if not action:
            await self.bot.answer_callback_query(call.id, "책 요청이 만료되었습니다.")
            return
        # A report generation can take a while when the model route is under
        # load.  Telegram users commonly tap an inline button again while the
        # spinner is visible; without this guard every tap starts another
        # expensive search/LLM job for the same chat.
        if state.get("action") == "generating" and action.action in {"candidate", "mode", "refresh", "retry"}:
            await self.bot.answer_callback_query(call.id, "이미 리포트를 생성하고 있습니다.")
            return
        if action.action == "recover":
            await self.bot.answer_callback_query(call.id, "저장된 교재로 복구합니다.")
            if state.get("action") == "recovering":
                return
            self.state_put(call.message.chat.id, action="recovering")
            result = await self.router.recover(str(state.get("report_local_path") or ""), str(call.from_user.id))
            await self._send_result(call.message.chat.id, result, keep_state=True)
            return
        if action.action == "home":
            await self.bot.answer_callback_query(call.id, "새 리포트")
            self.state_put(call.message.chat.id, action="await_title")
            await self.bot.send_message(call.message.chat.id, "📚 독서 리포트\n책 제목을 입력해 주세요.")
            return
        if action.action == "read":
            await self.bot.answer_callback_query(call.id, "새 책 읽기")
            self.state_put(call.message.chat.id, action="await_title")
            await self.bot.send_message(call.message.chat.id, "📖 책 제목을 입력해 주세요. 저자나 출판사를 함께 쓰면 더 정확합니다.")
            return
        if action.action == "cancel":
            await self.bot.answer_callback_query(call.id, "취소했습니다.")
            self.state_clear(call.message.chat.id)
            await self.bot.send_message(call.message.chat.id, "독서 요청을 취소했습니다.")
            return
        if action.action == "library":
            await self.bot.answer_callback_query(call.id, "서재를 엽니다.")
            rows = await self.router.library()
            if not rows:
                await self.bot.send_message(call.message.chat.id, "📚 내 서재\n아직 저장된 리포트가 없습니다.")
                return
            self.state_put(call.message.chat.id, library_rows=rows[:30], action="library")
            markup = self._types().InlineKeyboardMarkup(row_width=1)
            for index, row in enumerate(rows[:30]):
                markup.add(self._types().InlineKeyboardButton(f"📖 {row['title']} — {row['author'] or '저자 미확인'}", callback_data=f"book:v1:library_item:{index}"))
            await self.bot.send_message(call.message.chat.id, "📚 내 서재\n책을 선택하세요.", reply_markup=markup)
            return
        if action.action == "library_item":
            rows = state.get("library_rows") or []
            try:
                row = rows[int(action.value)]
            except (ValueError, IndexError, TypeError):
                await self.bot.answer_callback_query(call.id, "서재 항목이 만료되었습니다.", show_alert=True)
                return
            pdf_path = str(row.get("pdf_path") or "")
            result = await self.router.saved_report(
                str(Path(pdf_path).parent) if pdf_path else "", str(call.from_user.id),
            )
            if not result.get("ok"):
                await self.bot.answer_callback_query(call.id, "저장본 확인에 실패했습니다.")
                await self.bot.send_message(call.message.chat.id, result.get("message", "검증된 저장본이 없습니다."))
                return
            report_text = result["report"]
            pdf_path = result["saved"]["pdf_path"]
            await self.bot.answer_callback_query(call.id, "검증된 저장본을 불러왔습니다.")
            self.state_put(call.message.chat.id, title=result["meta"]["title"], action="home",
                report_local_path=result["saved"]["local_path"], report_pdf_path=pdf_path,
                report_md_path=result["saved"]["markdown_path"])

            markup = self._types().InlineKeyboardMarkup(row_width=2)
            if pdf_path and Path(pdf_path).is_file():
                markup.add(self._types().InlineKeyboardButton("📄 PDF 다시 받기", callback_data="book:v1:resend_pdf"))
            markup.add(self._types().InlineKeyboardButton("🏠 Book 홈", callback_data="book:v1:home"))

            await self._send_long_message(call.message.chat.id, report_text or "저장된 리포트를 찾지 못했습니다.", reply_markup=markup)

            if pdf_path and Path(pdf_path).is_file():
                title = row.get("title", "리포트")
                with open(pdf_path, "rb") as f:
                    receipt = await self.bot.send_document(
                        call.message.chat.id, f,
                        caption=f"📄 『{title}』 독서 리포트",
                        visible_file_name=Path(pdf_path).name,
                    )
                if not verified_receipt(receipt):
                    await self.bot.send_message(call.message.chat.id, "❌ 저장본 전달 영수증을 확인하지 못했습니다.")
            return
        if action.action in {"resend_pdf", "resend_md"}:
            await self.bot.answer_callback_query(call.id, "파일을 다시 전달합니다.")
            state_path = state.get("report_pdf_path" if action.action == "resend_pdf" else "report_md_path")
            result = await self.router.saved_report(
                str(Path(state_path).parent) if state_path else "", str(call.from_user.id),
            )
            if not result.get("ok"):
                await self.bot.send_message(call.message.chat.id, result.get("message", "❌ 저장본 검증에 실패했습니다."))
                return
            key = "pdf_path" if action.action == "resend_pdf" else "markdown_path"
            artifact = Path(result["saved"][key])
            if artifact.resolve() != Path(str(state_path)).resolve():
                await self.bot.send_message(call.message.chat.id, "❌ 요청 파일과 검증된 저장본이 다릅니다.")
                return
            from scripts.hermes.report_delivery import deliver_document

            async def send_document(**kwargs):
                with artifact.open("rb") as handle:
                    response = await self.bot.send_document(
                        call.message.chat.id, handle,
                        caption=kwargs.get("caption", "최근 리포트"),
                        visible_file_name=kwargs.get("file_name", artifact.name),
                    )
                    if not verified_receipt(response):
                        raise RuntimeError("파일 재전송 영수증을 확인하지 못했습니다.")
                    return response

            receipt = await deliver_document(send_document, artifact, file_name=artifact.name)
            await self.bot.send_message(
                call.message.chat.id,
                "✅ 파일을 다시 전달했습니다." if receipt.get("ok") else "❌ 파일 재전송에 실패했습니다.",
            )
            return
        if action.action == "search":
            await self.bot.answer_callback_query(call.id, "검색어를 입력해 주세요.")
            self.state_put(call.message.chat.id, action="search")
            await self.bot.send_message(call.message.chat.id, "🔎 검색할 책 제목이나 저자를 입력해 주세요.")
            return
        if action.action == "review" or (action.action == "connect" and not state.get("title")):
            await self.bot.answer_callback_query(call.id, "책 제목을 입력해 주세요.")
            self.state_put(call.message.chat.id, action="await_title", purpose=action.action, mode="full")
            await self.bot.send_message(call.message.chat.id, "📖 복습할 책 제목을 입력해 주세요." if action.action == "review" else "🔗 연결할 책 제목을 입력해 주세요.")
            return
        if action.action in {"review_correct", "review_wrong"}:
            queue = state.get("review_queue") or []
            if not queue:
                await self.bot.answer_callback_query(call.id, "복습이 끝났습니다.")
                return
            from scripts.knowledge_base import save_to_5435 as store
            concept_id = queue[0]
            result = "correct" if action.action == "review_correct" else "incorrect"
            await asyncio.to_thread(store.update_learning_state, concept_id, str(state.get("user_id") or call.from_user.id), result)
            queue = queue[1:]
            self.state_put(call.message.chat.id, review_queue=queue, action="review_answer")
            await self.bot.answer_callback_query(call.id, "학습 상태를 저장했습니다.")
            if queue:
                await self.bot.send_message(call.message.chat.id, f"다음 개념을 설명해 보세요.\n개념 ID: {queue[0]}", reply_markup=self._review_buttons())
            else:
                self.state_put(call.message.chat.id, action="completed")
                await self.bot.send_message(call.message.chat.id, "✅ 복습 완료\nlearning_states에 결과를 저장했습니다.")
            return
        if action.action in {"recommend", "stats", "more"}:
            await self.bot.answer_callback_query(call.id, "독서 허브 기능")
            rows = await self.router.library()
            if action.action == "more":
                await self.bot.send_message(call.message.chat.id, "⋯ 독서 도구", reply_markup=layout_keyboard(self._types(), more_layout()))
                return
            if action.action == "stats":
                def _stats():
                    from scripts.knowledge_base import save_to_5435 as store
                    with store.get_connection() as conn:
                        with conn.cursor() as cur:
                            cur.execute("SELECT COUNT(*) FROM concepts WHERE source_type='book'")
                            concepts = cur.fetchone()[0]
                            cur.execute("SELECT COUNT(*) FROM relations WHERE source='manual' AND evidence::text LIKE '%source_type%book%'")
                            relations = cur.fetchone()[0]
                            cur.execute("SELECT COUNT(*) FROM learning_states ls JOIN concepts c USING (concept_id) WHERE c.source_type='book'")
                            states = cur.fetchone()[0]
                    return concepts, relations, states
                concepts, relations, states = await asyncio.to_thread(_stats)
                text = f"📊 독서 기록\n등록 도서: {len(rows)}권\n추출 개념: {concepts}개\n지식 연결: {relations}개\n학습 상태: {states}개"
            elif action.action == "recommend":
                def _weak_concepts():
                    from scripts.knowledge_base import save_to_5435 as store
                    with store.get_connection() as conn:
                        with conn.cursor() as cur:
                            cur.execute("""
                                SELECT c.name, COALESCE(ls.mastery_level, 0)
                                FROM concepts c LEFT JOIN learning_states ls
                                  ON ls.concept_id=c.concept_id AND ls.user_id=%s
                                WHERE c.source_type='book'
                                ORDER BY COALESCE(ls.mastery_level, 0) ASC, c.name LIMIT 5
                            """, (str(state.get("user_id") or call.from_user.id),))
                            return cur.fetchall()
                weak = await asyncio.to_thread(_weak_concepts)
                # The knowledge store can retain equivalent phrasing from
                # separate reports.  Recommending both feels like a broken
                # library, so keep the weakest instance of each normalized
                # concept label.
                unique = []
                seen = set()
                for name, mastery in weak:
                    key = re.sub(r"[^0-9a-z가-힣]", "", str(name).casefold())
                    if key and key not in seen:
                        seen.add(key)
                        unique.append((name, mastery))
                items = "\n".join(f"• {name} (이해도 {round(float(mastery) * 100)}%)" for name, mastery in unique[:5])
                text = "⭐ 개인화 추천\n" + ("먼저 보강할 개념:\n" + items if items else "아직 추천할 책 지식이 없습니다.")
            else:
                text = "⋯ 더보기\n서재 검색과 메모 기능"
            await self.bot.send_message(call.message.chat.id, text, reply_markup=keyboard(self._types()))
            return
        if action.action in {"continue", "review_today", "note", "compare"}:
            await self.bot.answer_callback_query(call.id, "독서 도구")
            if action.action == "review_today":
                def _due():
                    from scripts.knowledge_base import save_to_5435 as store
                    with store.get_connection() as conn:
                        with conn.cursor() as cur:
                            cur.execute("""
                                SELECT c.concept_id, c.name
                                FROM learning_states ls JOIN concepts c USING (concept_id)
                                WHERE c.source_type='book' AND ls.user_id=%s
                                  AND (ls.next_review_at IS NULL OR ls.next_review_at <= now())
                                ORDER BY COALESCE(ls.next_review_at, now()) ASC LIMIT 10
                            """, (str(state.get("user_id") or call.from_user.id),))
                            return cur.fetchall()
                due = await asyncio.to_thread(_due)
                if due:
                    queue = [row[0] for row in due]
                    self.state_put(call.message.chat.id, review_queue=queue, action="review_answer")
                    await self.bot.send_message(call.message.chat.id, f"🧠 오늘 복습\n{due[0][1]}의 핵심 의미를 설명해 보세요.", reply_markup=self._review_buttons())
                else:
                    await self.bot.send_message(call.message.chat.id, "✅ 오늘 복습할 책 개념이 없습니다.", reply_markup=keyboard(self._types()))
            elif action.action == "continue":
                await self.bot.send_message(call.message.chat.id, "▶️ 이어 읽기\n최근 서재의 마지막 학습 지점을 불러오는 기능입니다.", reply_markup=keyboard(self._types()))
            elif action.action == "note":
                self.state_put(call.message.chat.id, action="note_title")
                await self.bot.send_message(call.message.chat.id, "📝 메모를 남길 책 제목을 입력해 주세요.")
            else:
                self.state_put(call.message.chat.id, action="compare_first")
                await self.bot.send_message(call.message.chat.id, "⚖️ 비교할 첫 번째 책 제목을 입력해 주세요.")
            return
        if action.action == "refresh":
            if not state.get("title") or state.get("mode") not in {"quick", "full"}:
                await self.bot.answer_callback_query(call.id, "다시 생성할 책을 찾지 못했습니다.", show_alert=True)
                return
            await self.bot.answer_callback_query(call.id, "최신 정보로 다시 생성합니다.")
            self.state_put(call.message.chat.id, action="generating")
            status_msg = await self.bot.send_message(call.message.chat.id, f"📖 {state['title']} 리포트를 다시 생성 대기열에 등록했습니다.")
            self._start_generation(call.message.chat.id, BookRequest(state["title"], state["mode"], user_id=str(state.get("user_id") or call.from_user.id)), status_msg=status_msg)
            return
        if action.action == "retry":
            if state.get("action") != "retry_ready" or not state.get("title"):
                await self.bot.answer_callback_query(call.id, "재시도 요청이 만료되었습니다. 책 제목을 다시 입력해 주세요.", show_alert=True)
                return
            await self.bot.answer_callback_query(call.id, "보존한 근거로 집필을 다시 시도합니다.")
            title = str(state["title"])
            mode = str(state.get("mode") or "full")
            candidate = state.get("candidate") if isinstance(state.get("candidate"), dict) else None
            self.state_put(call.message.chat.id, action="generating")
            status_msg = await self.bot.send_message(
                call.message.chat.id,
                f"📖 『{title}』\n\n⏳ 보존한 공개 근거를 재사용해 집필을 다시 시작합니다.",
            )
            self._start_generation(
                call.message.chat.id,
                BookRequest(title, mode, candidate=candidate, purpose=str(state.get("purpose") or infer_purpose(title)), user_id=str(state.get("user_id") or call.from_user.id)),
                status_msg=status_msg,
            )
            return
        if action.action in {"concepts", "connect"}:
            title = state.get("title")
            if not title:
                await self.bot.answer_callback_query(call.id, "책 요청이 만료되었습니다.", show_alert=True)
                return
            await self.bot.answer_callback_query(call.id, "5435 지식을 검색합니다.")
            from scripts.knowledge_base.knowledge_search import search_5435
            result = await asyncio.to_thread(search_5435, title, 12)
            concepts = [row for row in result.get("concepts", []) if row.get("source_type") == "book"]
            book_ids = {row.get("concept_id") for row in concepts}
            relations = [row for row in result.get("relations", []) if row.get("source_id") in book_ids or row.get("target_id") in book_ids]
            if action.action == "concepts":
                lines = [f"• {row.get('name')} — {row.get('definition') or '정의 없음'}" for row in concepts[:10]]
                text = "🧠 저장된 핵심개념\n" + ("\n".join(lines) if lines else "연결된 개념을 찾지 못했습니다.")
            else:
                lines = [f"• {row.get('source_name')} → {row.get('target_name')} ({row.get('relation_type')})" for row in relations[:10]]
                text = "🔗 기존 지식 연결\n" + ("\n".join(lines) if lines else "아직 표시할 관계가 없습니다.")
            await self.bot.send_message(call.message.chat.id, text)
            return
        if action.action == "chat":
            if state.get("title"):
                await self.bot.answer_callback_query(call.id, "질문을 입력해 주세요.")
                self.state_put(call.message.chat.id, action="chat_question", title=state["title"])
                await self.bot.send_message(call.message.chat.id, f"💬 {state['title']}에 대해 질문해 주세요.")
            else:
                await self.bot.answer_callback_query(call.id, "책 제목을 입력해 주세요.")
                self.state_put(call.message.chat.id, action="await_title", purpose="chat")
                await self.bot.send_message(call.message.chat.id, "💬 대화할 책 제목을 입력해 주세요.")
            return
        if action.action == "candidate":
            if state.get("action") not in {"await_candidate", "searching"}:
                await self.bot.answer_callback_query(call.id, "판본 선택이 만료되었습니다. 다시 책 제목을 입력해 주세요.", show_alert=True)
                return
            candidates = state.get("candidates") or []
            try:
                candidate = candidates[int(action.value)]
            except (ValueError, IndexError, TypeError):
                await self.bot.answer_callback_query(call.id, "후보가 만료되었습니다.", show_alert=True)
                return
            title = candidate.get("title") or state.get("title")
            meta = candidate.get("book_meta") if isinstance(candidate.get("book_meta"), dict) else {}
            detail = " · ".join(str(meta.get(k)) for k in ("author", "publisher", "year", "isbn") if meta.get(k))
            
            self.state_put(call.message.chat.id, action="generating", title=title, candidate=candidate)
            await self.bot.answer_callback_query(call.id, "도서를 선택했습니다.")
            status_msg = await self.bot.send_message(
                call.message.chat.id,
                f"📖 『{title}』{f' ({detail})' if detail else ''}을(를) 선택했습니다. 자료를 모아 독서 리포트를 생성합니다.",
            )
            self._start_generation(
                call.message.chat.id,
                BookRequest(title, "full", candidate=candidate, purpose=state.get("purpose", infer_purpose(title)), user_id=str(state.get("user_id") or call.from_user.id)),
                status_msg=status_msg,
            )
            return
        if action.action == "reject_candidate":
            await self.bot.answer_callback_query(call.id, "다시 찾겠습니다.")
            self.state_put(call.message.chat.id, action="await_title")
            await self.bot.send_message(call.message.chat.id, "알겠습니다. 책 제목, 저자, 줄거리나 기억나는 단서를 다시 알려 주세요.")
            return
        if action.action == "confirm_candidate":
            if state.get("action") != "await_confirmation" or not state.get("candidate"):
                await self.bot.answer_callback_query(call.id, "확인할 후보가 만료되었습니다.", show_alert=True)
                return
            title = state.get("title")
            candidate = state.get("candidate")
            self.state_put(call.message.chat.id, action="generating")
            await self.bot.answer_callback_query(call.id, "확인했습니다.")
            await self.bot.send_message(call.message.chat.id, f"📖 {title}로 확정했습니다. 자료를 모아 리포트를 생성합니다.")
            self._start_generation(call.message.chat.id, BookRequest(title, "full", candidate=candidate, purpose=state.get("purpose", "이해 중심"), user_id=str(state.get("user_id") or call.from_user.id)))
            return
        if action.action != "mode":
            await self.bot.answer_callback_query(call.id, "지원하지 않는 버튼입니다.")
            return
        if not state.get("title"):
            await self.bot.answer_callback_query(call.id, "책 제목을 입력해 주세요.")
            self.state_put(call.message.chat.id, action="await_title", mode=action.value)
            await self.bot.send_message(call.message.chat.id, "📖 책 제목을 입력해 주세요.")
            return
        if action.value == "grounded":
            await self.bot.answer_callback_query(call.id, "자료를 입력해 주세요.")
            self.state_put(call.message.chat.id, action="await_material", mode="grounded")
            await self.bot.send_message(call.message.chat.id, "📎 원문·목차·메모를 200자 이상 보내주세요.")
            return
        # A title supplied directly as `/book 데미안` used to bypass edition
        # confirmation entirely.  Use the exact same gate as typed titles.
        await self.bot.answer_callback_query(call.id, "판본을 확인합니다.")
        candidates = await self.router.candidates(state["title"])
        if not candidates:
            self.state_put(call.message.chat.id, action="mode", title=state["title"], mode=action.value)
            await self.bot.send_message(call.message.chat.id, "신뢰할 수 있는 판본 정보를 찾지 못했습니다. 저자나 출판사를 함께 입력해 주세요.")
            return
        self.state_put(call.message.chat.id, title=state["title"], mode=action.value, candidates=candidates, action="await_candidate")
        markup = self._types().InlineKeyboardMarkup(row_width=1)
        for index, candidate in enumerate(candidates[:5]):
            markup.add(self._types().InlineKeyboardButton((candidate.get("label") or state["title"])[:60], callback_data=candidate_callback(index)))
        await self.bot.send_message(call.message.chat.id, "🔎 검색된 책 후보입니다. 정확한 판본을 선택해 주세요.", reply_markup=markup)

    async def text_input(self, message: Any) -> None:
        """인라인 버튼으로 시작한 뒤 입력되는 제목·검색어를 처리한다."""
        if not self.is_authorized(message.from_user.id):
            return
        chat_id = message.chat.id
        state = self.state_get(chat_id)
        if state.get("action") == "await_title":
            title = (message.text or "").strip()
            if not title:
                await self.bot.reply_to(message, "책 제목을 입력해 주세요.")
                return
            self.state_put(chat_id, action="searching", title=title, query=title)
            await self.bot.reply_to(message, "🔎 책 후보와 판본 정보를 확인하고 있습니다. 잠시만 기다려 주세요.")
            self._start_candidate_lookup(chat_id, title)
            return
        elif state.get("action") == "note_title":
            self.state_put(chat_id, title=(message.text or "").strip(), action="note_input")
            await self.bot.reply_to(message, "📝 메모 내용을 입력해 주세요.")
        elif state.get("action") == "compare_first":
            self.state_put(chat_id, first_title=(message.text or "").strip(), action="compare_second")
            await self.bot.reply_to(message, "⚖️ 두 번째 책 제목을 입력해 주세요.")
        elif state.get("action") == "note_input":
            note_path = Path("/home/fred9303/.hermes/runtime/book_notes.json")
            try:
                notes = json.loads(note_path.read_text(encoding="utf-8")) if note_path.exists() else {}
                notes.setdefault(state.get("title", ""), []).append({"text": (message.text or "").strip()})
                note_path.parent.mkdir(parents=True, exist_ok=True)
                note_path.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")
                await self.bot.reply_to(message, "📝 메모를 저장했습니다.")
            except Exception as exc:
                await self.bot.reply_to(message, f"메모 저장에 실패했습니다: {exc}")
            self.state_put(chat_id, action="completed")
        elif state.get("action") == "compare_second":
            from scripts.knowledge_base.knowledge_search import search_5435
            second = (message.text or "").strip()
            first_result, second_result = await asyncio.gather(
                asyncio.to_thread(search_5435, state.get("first_title", ""), 30),
                asyncio.to_thread(search_5435, second, 30),
            )
            first = {str(row.get("name", "")).casefold(): row.get("name") for row in first_result.get("concepts", []) if row.get("source_type") == "book"}
            second_names = {str(row.get("name", "")).casefold(): row.get("name") for row in second_result.get("concepts", []) if row.get("source_type") == "book"}
            common = [first[key] for key in first.keys() & second_names.keys()]
            text = "\n".join(f"• {name}" for name in common[:15]) or "공통으로 저장된 개념을 찾지 못했습니다."
            await self.bot.reply_to(message, f"⚖️ 책 비교\n{state.get('first_title')} ↔ {second}\n\n공통 개념:\n{text}")
            self.state_put(chat_id, action="completed")
        elif state.get("action") == "await_material":
            material = (message.text or "").strip()
            if len(material) < 200:
                await self.bot.reply_to(message, "정밀 독파에는 목차·메모·원문 발췌를 200자 이상 보내주세요.")
                return
            self.state_put(chat_id, action="generating")
            result = await self.router.generate(BookRequest(state["title"], "grounded", material, user_id=str(state.get("user_id") or message.from_user.id)))
            await self._send_result(chat_id, result, keep_state=True)
        elif state.get("action") == "search":
            query = (message.text or "").strip()
            self.state_clear(chat_id)
            matched = await self.router.library(query)
            text = "\n".join(f"- {r['title']} — {r['author'] or '저자 미확인'}" for r in matched[:30]) or "검색 결과가 없습니다."
            await self.bot.reply_to(message, "🔎 서재 검색 결과\n" + text)
        elif state.get("action") == "chat_question":
            question = (message.text or "").strip()
            if not question:
                await self.bot.reply_to(message, "질문을 입력해 주세요.")
                return
            current_title = state.get("title", "")
            answer = await self.router.answer_question(current_title, question)
            # Keep action as chat_question so user can have a multi-turn conversation
            self.state_put(chat_id, action="chat_question", title=current_title)
            markup = self._types().InlineKeyboardMarkup(row_width=2)
            markup.add(
                self._types().InlineKeyboardButton("🏠 Book 홈", callback_data="book:v1:home"),
            )
            await self._send_long_message(chat_id, f"💬 『{current_title}』 파트너 답변:\n\n{answer}\n\n계속해서 추가 질문이나 반론을 입력하시면 이어 대화할 수 있습니다.", reply_markup=markup)

    async def document_input(self, message: Any) -> None:
        """Extract a user-owned reading source for grounded book analysis."""
        if not self.is_authorized(message.from_user.id):
            return
        chat_id = message.chat.id
        state = self.state_get(chat_id)
        if state.get("action") != "await_material" or not state.get("title"):
            return
        document = message.document
        suffix = Path(document.file_name or "").suffix.casefold()
        if suffix not in {".txt", ".md", ".pdf", ".epub"}:
            await self.bot.reply_to(message, "정밀 독파 자료는 TXT·MD·PDF·EPUB 파일을 지원합니다.")
            return
        try:
            info = await self.bot.get_file(document.file_id)
            payload = await self.bot.download_file(info.file_path)
            if suffix in {".txt", ".md"}:
                material = payload.decode("utf-8", errors="replace")
            elif suffix == ".pdf":
                converted = subprocess.run(["pdftotext", "-layout", "-", "-"], input=payload, capture_output=True, timeout=30, check=False)
                material = converted.stdout.decode("utf-8", errors="replace") if converted.returncode == 0 else ""
            else:
                with zipfile.ZipFile(__import__("io").BytesIO(payload)) as archive:
                    parts = []
                    for name in archive.namelist():
                        if name.casefold().endswith((".xhtml", ".html", ".htm", ".txt")):
                            raw = archive.read(name).decode("utf-8", errors="replace")
                            parts.append(re.sub(r"<[^>]+>", " ", raw))
                    material = "\n".join(parts)
        except Exception as exc:
            await self.bot.reply_to(message, f"자료를 읽지 못했습니다: {exc}")
            return
        material = re.sub(r"\s+", " ", material).strip()
        if len(material) < 200:
            await self.bot.reply_to(message, "추출된 자료가 200자보다 짧습니다. 본문이나 목차가 포함된 파일을 보내주세요.")
            return
        self.state_put(chat_id, action="generating")
        result = await self.router.generate(BookRequest(
            state["title"], "grounded", material,
            candidate=state.get("candidate"),
            purpose=str(state.get("purpose") or "이해 중심"),
            user_id=str(state.get("user_id") or message.from_user.id),
        ))
        await self._send_result(chat_id, result, keep_state=True)

    def _review_buttons(self):
        markup = self._types().InlineKeyboardMarkup(row_width=2)
        markup.add(
            self._types().InlineKeyboardButton("✅ 맞음", callback_data="book:v1:review_correct"),
            self._types().InlineKeyboardButton("❌ 틀림", callback_data="book:v1:review_wrong"),
        )
        return markup

    async def _send_result(self, chat_id: int, result: dict, keep_state: bool = False) -> dict:
        if not result.get("ok") and result.get("error_code") == "BOOK_CONTENT_EVIDENCE_REQUIRED":
            state = self.state_get(chat_id)
            title = state.get("title") or state.get("query")
            self.state_put(chat_id, action="await_material", title=title, mode="grounded")
            await self.bot.send_message(
                chat_id,
                f"📚 『{title or '선택한 책'}』 조사 결과\n\n"
                "판본은 확인했지만 서로 구별되는 핵심 논지를 깊게 설명할 근거가 부족합니다. "
                "불완전한 리포트는 저장하지 않았습니다.\n\n"
                "합법적으로 보유한 PDF·EPUB·본문 발췌·독서 메모를 보내주시면, "
                "선택한 판본과 보존한 조사 결과에 합쳐 생성을 이어갑니다.",
            )
            return {
                "ok": False, "stage": "awaiting_material", "needs_material": True,
                "error": str(result.get("message") or "내용 근거 보강 대기"),
            }
        if not result.get("ok") and (
            result.get("error_code") == "BOOK_CHAPTER_EVIDENCE_REQUIRED"
            or "본문성 공개 자료" in str(result.get("message") or "")
        ):
            state = self.state_get(chat_id)
            title = state.get("title") or state.get("query")
            self.state_put(chat_id, action="await_material", title=title, mode="grounded")
            coverage = result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
            toc_count = int(coverage.get("toc_count") or len(coverage.get("chapters") or []))
            grounded = int(coverage.get("chapter_grounded") or 0)
            supported = int(coverage.get("topic_supported") or 0)
            await self.bot.send_message(
                chat_id,
                f"📚 『{title or '선택한 책'}』 조사 결과\n\n"
                f"목차 확인: {toc_count}개\n장 본문 직접 확인: {grounded}개\n주제만 확인: {supported}개\n\n"
                "장 내용을 확인하지 못한 상태에서 긴 요약본을 교재처럼 발행하지 않았습니다. "
                "합법적으로 보유한 PDF·EPUB·본문 발췌·독서 메모를 보내주시면, "
                "보존한 판본·목차·공개 근거에 합쳐 장별 심층 교재 생성을 이어갑니다.",
            )
            return {"ok": False, "stage": "awaiting_material", "needs_material": True, "error": str(result.get("message") or "장별 근거 대기")}
        if not result.get("ok"):
            logger.error("BOOK_ERROR chat_id=%s message=%s", chat_id, result.get("message"))
            retryable_writer_failure = (
                bool(result.get("retryable"))
                and str(result.get("error_code") or "") in {"BOOK_WRITER_UNAVAILABLE", "BOOK_CHAPTER_WRITER_INCOMPLETE"}
            )
            if keep_state:
                self.state_put(chat_id, action="retry_ready" if retryable_writer_failure else "await_title")
            if retryable_writer_failure:
                retry_markup = layout_keyboard(self._types(), [
                    [("🔄 보존한 근거로 다시 집필", "book:v1:retry")],
                    [("🏠 Book 홈", "book:v1:home")],
                ])
                await self.bot.send_message(
                    chat_id,
                    "⚠️ " + result.get("message", "독서 리포트 생성에 실패했습니다.")
                    + "\n\n근거 수집 결과는 보존했습니다. 아래 버튼으로 같은 판본의 집필만 다시 시도할 수 있습니다.",
                    reply_markup=retry_markup,
                )
                return {"ok": False, "stage": "writer", "error": str(result.get("message") or "집필 실패"), "retryable": True}
            await self.bot.send_message(chat_id, "⚠️ " + result.get("message", "독서 리포트 생성에 실패했습니다."))
            return {"ok": False, "stage": "generation", "error": str(result.get("message") or "생성 실패")}
        sections = (result.get("meta") or {}).get("report_sections") or {}
        partial_outcome = completion_result(result, delivered=False)
        if sections.get("release_scope") == "partial_textbook" and partial_outcome.get("status") == "PARTIAL":
            outcome = partial_outcome
            self.state_put(chat_id, action="await_material", outcome=outcome,
                           report_local_path=str((result.get("saved") or {}).get("local_path") or ""))
            await self.bot.send_message(
                chat_id,
                "📚 " + outcome["message"] + "\n\n"
                "확인된 장과 근거는 체크포인트 및 5435에 보존했습니다. "
                "부분본을 최종 교재처럼 보내지 않고, 다음 보강에서 미확인 장부터 이어갑니다.",
            )
            return {"ok": False, "stage": "coverage", "outcome": outcome,
                    "delivered": 0, "expected": 2, "error": outcome["message"]}
        brief = sections.get("three_minute_brief") or {}
        takeaways = sections.get("takeaways") or []
        actions = sections.get("actions") or []
        if brief and brief.get("answer"):
            lines = [
                f"⚡ 3분 핵심 요약 카드\n",
                f"📌 문제의식: {brief.get('problem')}",
                f"💡 핵심 해설: {brief.get('answer')}",
                f"🔍 핵심 이유: {brief.get('why')}",
                f"🎯 실행 방향: {brief.get('reader_move')}",
            ]
            if takeaways:
                takeaway_bullets = "\n".join(f"  • {item}" for item in takeaways[:3])
                lines.append(f"\n🧠 핵심 통찰:\n{takeaway_bullets}")
            if actions:
                action_bullets = "\n".join(f"  • {item}" for item in actions[:3])
                lines.append(f"\n🚀 실전 적용 액션:\n{action_bullets}")
            lines.append("\n⏳ 상세 분석 및 PDF 리포트를 곧이어 전달합니다...")
            brief_text = "\n".join(lines)
            await self.bot.send_message(chat_id, brief_text)

        saved = result.get("saved") or {}
        # The user's requested product is the PDF. Sending the complete
        # Markdown body as dozens of Telegram messages before the file makes
        # the flow noisy and can delay the actual artifact. The canonical text
        # remains attached as a document below.
        self.state_put(chat_id, report_local_path=str(saved.get("local_path") or ""))
        title = str((result.get("meta") or {}).get("title") or self.state_get(chat_id).get("title") or "독서")
        # Telegram does not expose local paths from a text message.  Deliver
        # the two durable artifacts as real documents, and fail loudly if the
        # saved result points at a missing file instead of claiming success.
        artifacts = [
            (saved.get("pdf_path"), "📄 독서 리포트 PDF", f"{title}_독서리포트.pdf"),
            (str(Path(str(saved.get("local_path") or "")) / "리포트.md"), "📝 독서 리포트 Markdown", f"{title}_독서리포트.md"),
        ]
        delivered = 0
        delivery_paths = {}
        for raw_path, caption, file_name in artifacts:
            artifact = Path(str(raw_path or ""))
            if not artifact.is_file():
                logger.error("BOOK_ARTIFACT_MISSING chat_id=%s path=%s", chat_id, artifact)
                continue
            async def send_document(**kwargs):
                with artifact.open("rb") as handle:
                    receipt = await self.bot.send_document(
                        chat_id, handle,
                        caption=kwargs.get("caption", caption),
                        visible_file_name=kwargs.get("file_name", file_name),
                    )
                    if not verified_receipt(receipt):
                        raise RuntimeError("파일 전송 성공 영수증을 확인하지 못했습니다")
                    return receipt

            receipt = await deliver_document(
                send_document, artifact, caption=caption,
                file_name=file_name, attempts=3,
            )
            if receipt.get("ok"):
                delivered += 1
                if artifact.suffix.lower() == ".pdf":
                    delivery_paths["report_pdf_path"] = str(artifact)
                elif artifact.suffix.lower() in {".md", ".markdown"}:
                    delivery_paths["report_md_path"] = str(artifact)
                logger.info("BOOK_DELIVERY_RECEIPT chat_id=%s path=%s message_id=%s", chat_id, artifact, receipt.get("message_id"))
            else:
                logger.error("BOOK_DELIVERY_FAILED chat_id=%s path=%s detail=%s", chat_id, artifact, receipt)
        if delivered == 0:
            await self.bot.send_message(chat_id, "⚠️ 리포트는 생성됐지만 첨부파일을 찾지 못했습니다. 저장 경로를 확인해 주세요.")
            self.state_put(chat_id, action="delivery_failed", title=title, **delivery_paths)
            return {"ok": False, "stage": "delivery", "delivered": 0, "expected": len(artifacts), "error": "첨부파일 전달 영수증 없음"}
        expected = len(artifacts)
        rows = [[("🔄 저장본으로 복구", "book:v1:recover")]]
        if delivered < expected:
            rows.append([
                ("📄 파일 다시 보내기", "book:v1:resend_pdf"),
                ("📝 원고 다시 보내기", "book:v1:resend_md"),
            ])
        rows.append([("🔄 내용 새로 분석", "book:v1:refresh"), ("🏠 독서 홈", "book:v1:home")])
        result_markup = layout_keyboard(self._types(), rows)
        assessment = ((result.get("meta") or {}).get("report_sections") or {}).get("material_assessment") or {}
        evidence_level = str(assessment.get("level") or "D").upper()
        evidence_label = {
            "A": "원문 기반",
            "B": "구조 자료 기반",
            "C": "공개 자료 기반",
            "D": "근거 부족",
        }.get(evidence_level, "확인 필요")
        if delivered < expected:
            status_text = f"⚠️ 리포트 생성 완료 ({evidence_label})\n일부 파일 전송에 실패했습니다. 아래 버튼으로 다시 보내거나 내용을 새로 분석할 수 있습니다."
        else:
            outcome = completion_result(result, delivered=True)
            status_text = ("✅ " if outcome["complete"] else "⚠️ ") + outcome["message"]
        await self.bot.send_message(chat_id, status_text, reply_markup=result_markup)
        logger.info("BOOK_RESPONSE_SENT chat_id=%s delivered=%s expected=%s", chat_id, delivered, expected)
        if delivered < expected:
            self.state_put(chat_id, action="delivery_failed", title=title, **delivery_paths)
            return {"ok": False, "stage": "delivery", "delivered": delivered, "expected": expected, "error": "일부 첨부파일 전달 실패", "paths": delivery_paths}
        outcome = completion_result(result, delivered=True)
        if not outcome["complete"]:
            action = "await_material" if outcome.get("status") == "PARTIAL" else "knowledge_pending"
            self.state_put(chat_id, action=action, title=title, outcome=outcome, **delivery_paths)
            return {"ok": False, "stage": outcome["stage"], "outcome": outcome, "delivered": delivered, "expected": expected, "error": outcome["message"], "paths": delivery_paths}
        if keep_state:
            current = self.state_get(chat_id)
            self.state_put(chat_id, action="completed", outcome=outcome, title=current.get("title", ""), mode=current.get("mode", "full"), **delivery_paths)
        else:
            self.state_put(chat_id, action="completed", outcome=outcome, title=title, **delivery_paths)
        return {"ok": True, "stage": "delivery", "outcome": outcome, "delivered": delivered, "expected": expected, "paths": delivery_paths}

    def _types(self):
        import telebot.types as types
        return types

    async def _request_candidates(self, chat_id: int, title: str, reply_to: Any = None) -> None:
        """Auto-select a clear edition; ask only when identity remains ambiguous."""
        candidates = await self.router.candidates(title)
        sender = self.bot.reply_to if reply_to is not None else self.bot.send_message
        target = reply_to if reply_to is not None else chat_id
        decision = select_book_candidate(title, candidates)
        if decision["action"] == "not_found":
            self.state_put(chat_id, action="await_title", query=title)
            await sender(target, "책을 정확히 찾지 못했습니다. 저자 이름이나 ISBN을 함께 알려주세요.")
            return
        if decision["action"] == "selected":
            candidate = decision["candidate"]
            canonical_title = (candidate.get("book_meta") or {}).get("title") or candidate["title"]
            user_id = str(self.state_get(chat_id).get("user_id") or chat_id)
            self.state_put(chat_id, action="generating", title=canonical_title, candidate=candidate, selection_reason=decision["reason"])
            meta = candidate["book_meta"]
            message = await sender(target, f"📖 『{canonical_title}』 · {meta['author']} · {meta['publisher']}\n이 책으로 자료 조사와 교재 작성을 시작합니다.")
            self._start_generation(chat_id, BookRequest(canonical_title, "full", candidate=candidate, purpose=infer_purpose(title), user_id=user_id), status_msg=message)
            return
        candidates = decision["candidates"]

        self.state_put(
            chat_id,
            title=title,
            query=title,
            candidates=candidates,
            action="await_candidate",
            purpose=infer_purpose(title),
        )
        markup = self._types().InlineKeyboardMarkup(row_width=1)
        for index, candidate in enumerate(candidates[:5]):
            label = candidate.get("label") or candidate.get("title") or title
            markup.add(self._types().InlineKeyboardButton(f"📖 {label[:55]}", callback_data=candidate_callback(index)))
        markup.add(self._types().InlineKeyboardButton("❌ 취소", callback_data="book:v1:cancel"))

        await sender(target, decision.get("question", "어느 책인지 확인이 필요합니다. 아래에서 골라주세요."), reply_markup=markup)

    async def _send_long_message(self, chat_id: int, text: str, reply_markup: Any = None) -> None:
        """Respect Telegram's 4096-character limit without cutting a report."""
        text = text or "내용이 없습니다."
        chunks = []
        remaining = text
        while len(remaining) > 4000:
            split_at = max(remaining.rfind("\n", 0, 4000), remaining.rfind(". ", 0, 4000))
            if split_at < 1000:
                split_at = 4000
            chunks.append(remaining[:split_at].rstrip())
            remaining = remaining[split_at:].lstrip()
        chunks.append(remaining)
        for index, chunk in enumerate(chunks):
            await self.bot.send_message(chat_id, chunk, reply_markup=reply_markup if index == len(chunks) - 1 else None)


def register_book_feature(bot: Any, profile: str, is_authorized) -> BookFeature:
    """공통 기능 등록용 단일 API. python-telegram-bot v20+ (Application) 및 telebot(AsyncTeleBot) 모두 지원."""
    feature = BookFeature(bot, profile, is_authorized)
    
    # python-telegram-bot v20+ (Application) API
    if hasattr(bot, "add_handler"):
        from telegram.ext import CommandHandler, MessageHandler, CallbackQueryHandler, filters
        # English command only (Telegram only allows ASCII for bot commands)
        bot.add_handler(CommandHandler("book", feature.start))
        # Korean "독서" handled via text filter
        bot.add_handler(MessageHandler(
            filters.Regex(r"^/(독서)(?:@\w+)?\s") & ~filters.COMMAND,
            feature.start
        ))
        bot.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            feature.text_input
        ))
        bot.add_handler(MessageHandler(
            filters.Document.ALL,
            feature.document_input
        ))
        bot.add_handler(CallbackQueryHandler(
            feature.callback,
            pattern=r"^book:v1:"
        ))
    # telebot (AsyncTeleBot) API
    elif hasattr(bot, "register_message_handler"):
        bot.register_message_handler(feature.start, commands=["book", "독서"])
        bot.register_message_handler(
            feature.text_input,
            func=lambda message: feature.is_waiting_for_text(message.chat.id),
            content_types=["text"],
        )
        bot.register_message_handler(
            feature.document_input,
            content_types=["document"],
        )
        bot.register_callback_query_handler(feature.callback, func=lambda call: (call.data or "").startswith("book:v1:"))
    
    return feature
