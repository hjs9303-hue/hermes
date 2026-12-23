import asyncio
from pathlib import Path

import youtube_textbook_service as service


def test_delivers_validated_pdf_end_to_end(tmp_path, monkeypatch):
    pdf = tmp_path / "textbook.pdf"
    markdown = tmp_path / "textbook.md"
    pdf.write_bytes(b"%PDF-test")
    markdown.write_text("# validated textbook", encoding="utf-8")
    transitions, messages, documents = [], [], []

    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "job-1"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "job-1", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: transitions.append((args, kwargs)))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "테스트 채널"))
    source = tmp_path / "source.md"
    source.write_text("title: 테스트\ncategory: general\n\n## 전체 자막\n" + "원본 내용 " * 50, encoding="utf-8")
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    def build(_id):
        return {"stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf)}

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", build)

    async def send_message(text, **kwargs):
        messages.append((text, kwargs))

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service.process_youtube_textbook(
        "https://youtu.be/BVLum1kW2qo", send_message, send_document, reply_to=42,
    ))

    assert result["ok"] is True
    assert result["stage"] == "completed"
    assert result["delivery_status"] == "completed"
    assert documents == [{
        "file_path": str(pdf), "file_name": "테스트 영상.pdf",
        "caption": "[테스트 영상] 9섹션 교재", "reply_to": 42,
    }]
    assert transitions[-1][0][1] == "SUCCEEDED"
    assert any("PDF 전달 완료" in text for text, _ in messages)


def test_invalid_url_never_starts_generation():
    messages = []

    async def send_message(text, **kwargs):
        messages.append(text)

    async def send_document(**kwargs):
        raise AssertionError("document delivery must not be called")

    result = asyncio.run(service.process_youtube_textbook(
        "https://example.com/watch/BVLum1kW2qo", send_message, send_document,
    ))

    assert result["ok"] is False
    assert result["stage"] == "input_error"
    assert result["error"] == "invalid_url"
    assert messages == ["❌ 올바른 유튜브 링크나 11자리 영상 ID를 입력해주세요."]


def test_generation_timeout_is_left_retryable(tmp_path, monkeypatch):
    transitions = []
    monkeypatch.setattr(service, "_AUTO_RETRY_DELAYS_SECONDS", ())
    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "job-1"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "job-1", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: transitions.append((args, kwargs)))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "테스트 채널"))
    source = tmp_path / "source.md"
    source.write_text("원본", encoding="utf-8")
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", lambda _id: {
        "stage": "LLM", "error": "공통 dispatcher 호출 실패: LLM 응답 시간 초과 (120초)",
    })

    async def send_message(*_args, **_kwargs):
        return None

    async def send_document(**_kwargs):
        raise AssertionError("delivery must not run")

    result = asyncio.run(service.process_youtube_textbook(
        "BVLum1kW2qo", send_message, send_document,
    ))

    assert result["stage"] == "generation_failed"
    assert transitions[-1][0][1] == "RETRYABLE"


def test_quarantined_provider_failure_is_left_retryable(tmp_path, monkeypatch):
    transitions = []
    monkeypatch.setattr(service, "_AUTO_RETRY_DELAYS_SECONDS", ())
    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "job-1"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "job-1", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: transitions.append((args, kwargs)))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "테스트 채널"))
    source = tmp_path / "source.md"
    source.write_text("원본", encoding="utf-8")
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", lambda _id: {
        "stage": "LLM",
        "error": '공통 dispatcher 호출 실패: {"detail":"all candidates failed: model quarantined"}',
    })

    async def send_message(*_args, **_kwargs):
        return None

    async def send_document(**_kwargs):
        raise AssertionError("delivery must not run")

    result = asyncio.run(service.process_youtube_textbook(
        "BVLum1kW2qo", send_message, send_document,
    ))

    assert result["stage"] == "generation_failed"
    assert transitions[-1][0][1] == "RETRYABLE"


def test_running_duplicate_is_queued_for_shared_delivery(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text("원본 내용 " * 50, encoding="utf-8")
    running = {
        "job_id": "running-job", "state": "RUNNING",
        "pid": service.os.getpid(),
        "occurred_at": service.datetime.now(service.timezone.utc).isoformat(),
    }
    scheduled = []

    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: running)
    monkeypatch.setattr(service, "latest_job", lambda _key: running)
    monkeypatch.setattr(service, "claim_job", lambda _id: (running, False))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("공유 테스트", "채널"))
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)
    monkeypatch.setattr(service, "_DELIVERY_SUBSCRIPTIONS_PATH", tmp_path / "subscriptions.json")

    def track(coro):
        scheduled.append(coro)
        coro.close()

    monkeypatch.setattr(service, "_track_background_task", track)

    async def send_message(*_args, **_kwargs):
        return None

    async def send_document(**_kwargs):
        raise AssertionError("queued request must not send before completion")

    result = asyncio.run(service.process_youtube_textbook(
        "BVLum1kW2qo", send_message, send_document, reply_to=77,
        delivery_target={
            "bot_profile": "hermes_codex_bot", "chat_id": 1234, "reply_to": 77,
        },
    ))

    assert result["ok"] is True
    assert result["stage"] == "queued"
    assert result["generation_status"] == "shared"
    assert result["delivery_status"] == "waiting"
    assert len(scheduled) == 1
    stored = service.json.loads((tmp_path / "subscriptions.json").read_text(encoding="utf-8"))
    subscription = next(iter(stored["subscriptions"].values()))
    assert subscription["status"] == "pending"
    assert subscription["bot_profile"] == "hermes_codex_bot"
    assert subscription["chat_id"] == 1234


def test_shared_delivery_watcher_sends_completed_pdf(tmp_path, monkeypatch):
    pdf = tmp_path / "shared.pdf"
    markdown = tmp_path / "shared.md"
    pdf.write_bytes(b"%PDF-shared")
    markdown.write_text("# shared", encoding="utf-8")
    documents, messages = [], []

    import scripts.knowledge_base.textbook_state as textbook_state
    monkeypatch.setattr(textbook_state, "load_state", lambda: {"records": {
        "BVLum1kW2qo": {"pdf_path": str(pdf), "path": str(markdown)},
    }})
    monkeypatch.setattr(service, "latest_job", lambda _key: {"state": "SUCCEEDED"})

    async def send_message(text, **kwargs):
        messages.append((text, kwargs))

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service._wait_for_shared_textbook_delivery(
        video_id="BVLum1kW2qo", cache_key="cache-key", title="공유 테스트",
        send_message_fn=send_message, send_document_fn=send_document,
        reply_to=77, poll_seconds=0, timeout_seconds=0,
    ))

    assert result["ok"] is True
    assert result["delivery_status"] == "completed"
    assert documents[0]["file_path"] == str(pdf)
    assert documents[0]["reply_to"] == 77
    assert any("전달을 완료" in text for text, _ in messages)


def test_shared_delivery_never_uses_stale_pdf_while_ledger_running(tmp_path, monkeypatch):
    pdf = tmp_path / "stale.pdf"
    pdf.write_bytes(b"%PDF-stale")
    messages, documents = [], []

    import scripts.knowledge_base.textbook_state as textbook_state
    monkeypatch.setattr(textbook_state, "load_state", lambda: {"records": {
        "BVLum1kW2qo": {"pdf_path": str(pdf), "path": ""},
    }})
    monkeypatch.setattr(service, "latest_job", lambda _key: {"state": "RUNNING"})

    async def send_message(text, **_kwargs):
        messages.append(text)

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service._wait_for_shared_textbook_delivery(
        video_id="BVLum1kW2qo", cache_key="cache-key", title="새 작업",
        send_message_fn=send_message, send_document_fn=send_document,
        poll_seconds=0, timeout_seconds=0,
    ))

    assert result["stage"] == "wait_timeout"
    assert documents == []
    assert any("대기 시간이 초과" in message for message in messages)


def test_shared_pdf_success_is_not_rolled_back_by_notice_failure(tmp_path, monkeypatch):
    pdf = tmp_path / "shared.pdf"
    pdf.write_bytes(b"%PDF-shared")
    monkeypatch.setattr(service, "_DELIVERY_SUBSCRIPTIONS_PATH", tmp_path / "subscriptions.json")
    subscriber_id = service._register_delivery_subscription(
        video_id="BVLum1kW2qo", cache_key="cache-key", title="전달 계약",
        delivery_target={
            "bot_profile": "hermes_codex_bot", "chat_id": 1234, "reply_to": 77,
        },
    )

    import scripts.knowledge_base.textbook_state as textbook_state
    monkeypatch.setattr(textbook_state, "load_state", lambda: {"records": {
        "BVLum1kW2qo": {"pdf_path": str(pdf), "path": ""},
    }})
    monkeypatch.setattr(service, "latest_job", lambda _key: {"state": "SUCCEEDED"})

    async def send_message(*_args, **_kwargs):
        raise RuntimeError("notice failed")

    async def send_document(**_kwargs):
        return None

    result = asyncio.run(service._wait_for_shared_textbook_delivery(
        video_id="BVLum1kW2qo", cache_key="cache-key", title="전달 계약",
        send_message_fn=send_message, send_document_fn=send_document,
        reply_to=77, subscriber_id=subscriber_id,
        poll_seconds=0, timeout_seconds=0,
    ))

    assert result["ok"] is True
    stored = service.json.loads((tmp_path / "subscriptions.json").read_text(encoding="utf-8"))
    assert stored["subscriptions"][subscriber_id]["status"] == "delivered"


def test_resume_pending_delivery_restores_watcher(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_DELIVERY_SUBSCRIPTIONS_PATH", tmp_path / "subscriptions.json")
    subscriber_id = service._register_delivery_subscription(
        video_id="BVLum1kW2qo", cache_key="cache-key", title="복구 테스트",
        delivery_target={
            "bot_profile": "hermes_codex_bot", "chat_id": 1234, "reply_to": 77,
        },
    )
    scheduled = []

    def track(coro):
        scheduled.append(coro)
        coro.close()

    monkeypatch.setattr(service, "_track_background_task", track)

    async def send_message(*_args, **_kwargs):
        return None

    async def send_document(*_args, **_kwargs):
        return None

    count = asyncio.run(service.resume_pending_textbook_deliveries(
        bot_profile="hermes_codex_bot",
        send_message_fn=send_message,
        send_document_fn=send_document,
    ))

    assert subscriber_id
    assert count == 1
    assert len(scheduled) == 1


def test_transient_provider_error_is_retried_then_delivered(tmp_path, monkeypatch):
    pdf = tmp_path / "retry.pdf"
    markdown = tmp_path / "retry.md"
    pdf.write_bytes(b"%PDF-retry")
    markdown.write_text("# retried", encoding="utf-8")
    source = tmp_path / "source.md"
    source.write_text("원본 내용 " * 50, encoding="utf-8")
    calls, documents, messages = [], [], []

    monkeypatch.setattr(service, "_AUTO_RETRY_DELAYS_SECONDS", (0,))
    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "retry-job"})
    monkeypatch.setattr(service, "latest_job", lambda _key: {"job_id": "retry-job", "state": "RECEIVED"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "retry-job", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("재시도 테스트", "채널"))
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    import scripts.knowledge_base.textbook_builder as builder

    def build(_id):
        calls.append(_id)
        if len(calls) == 1:
            return {"stage": "LLM", "error": "all candidates failed: HTTP 503"}
        return {"stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf)}

    monkeypatch.setattr(builder, "build_textbook_experimental", build)

    async def send_message(text, **_kwargs):
        messages.append(text)

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service.process_youtube_textbook(
        "BVLum1kW2qo", send_message, send_document,
    ))

    assert result["ok"] is True
    assert len(calls) == 2
    assert len(documents) == 1
    assert any("자동 재시도" in message for message in messages)


def test_failed_final_request_is_reopened_and_delivered(tmp_path, monkeypatch):
    """A prior terminal failure must never permanently block a new user request."""
    pdf = tmp_path / "textbook.pdf"
    markdown = tmp_path / "textbook.md"
    pdf.write_bytes(b"%PDF-test")
    markdown.write_text("# validated textbook", encoding="utf-8")
    source = tmp_path / "source.md"
    source.write_text("원본 내용 " * 50, encoding="utf-8")
    messages, documents, transitions = [], [], []
    base = {"job_id": "failed-job", "state": "FAILED_FINAL"}
    retry = {"job_id": "retry-job", "state": "RECEIVED", "retry_of": "failed-job"}

    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: base)
    monkeypatch.setattr(service, "claim_job", lambda job_id: (
        ({"job_id": job_id, "state": "RUNNING"}, True) if job_id == "retry-job"
        else (base, False)
    ))
    monkeypatch.setattr(service, "retry_terminal_job", lambda _id: (retry, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: transitions.append((args, kwargs)))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "테스트 채널"))
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)
    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", lambda _id: {
        "stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf),
    })

    async def send_message(text, **_kwargs):
        messages.append(text)

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service.process_youtube_textbook("BVLum1kW2qo", send_message, send_document))

    assert result["ok"] is True
    assert documents[0]["file_path"] == str(pdf)
    assert any("다시 시도" in message for message in messages)
    assert transitions[-1][0][1] == "SUCCEEDED"


def test_link_only_auto_trigger_acceptance_boundary():
    assert service.extract_video_id("https://www.youtube.com/watch?v=BVLum1kW2qo") == "BVLum1kW2qo"
    assert service.extract_video_id("https://youtu.be/BVLum1kW2qo?si=abc") == "BVLum1kW2qo"
    assert service.extract_video_id("BVLum1kW2qo") == "BVLum1kW2qo"
    assert service.extract_video_id("이 링크 교재로 만들어줘 https://youtu.be/BVLum1kW2qo") == "BVLum1kW2qo"
    assert service.extract_video_id("https://example.com/watch/BVLum1kW2qo") is None
    assert service.extract_video_id("일반 대화 텍스트입니다.") is None


def test_learning_report_only_summarizes_validated_sections(tmp_path):
    source = tmp_path / "validated.md"
    source.write_text(
        "# 제목\n\n## 핵심 주장\n원고에 있는 주장입니다.\n\n"
        "## 핵심적으로 알아둘 것\n원고에 있는 주의점입니다.\n\n"
        "## 한계와 생각할 점\n원고에 있는 한계입니다.\n\n## 복습\n원고 복습입니다.\n",
        encoding="utf-8",
    )
    report = service.build_learning_report(str(source), "테스트 영상")
    assert "원고에 있는 주장입니다." in report
    assert "원고에 있는 주의점입니다." in report
    assert "원고에 있는 한계입니다." in report
    assert "원고 복습입니다." in report


def test_force_flag_bypasses_succeeded_cache(tmp_path, monkeypatch):
    """force=True or --force in input must bypass SUCCEEDED cache and regenerate."""
    pdf = tmp_path / "textbook.pdf"
    markdown = tmp_path / "textbook.md"
    pdf.write_bytes(b"%PDF-test")
    markdown.write_text("# validated textbook", encoding="utf-8")
    source = tmp_path / "source.md"
    source.write_text("title: 테스트\ncategory: general\n\n## 전체 자막\n" + "원본 내용 " * 50, encoding="utf-8")
    messages, documents, transitions = [], [], []

    succeeded_job = {"job_id": "job-succeeded", "state": "SUCCEEDED"}
    retry_job = {"job_id": "job-retry", "state": "RECEIVED", "retry_of": "job-succeeded"}

    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: succeeded_job)
    monkeypatch.setattr(service, "claim_job", lambda jid: (
        ({"job_id": jid, "state": "RUNNING"}, True) if jid == "job-retry"
        else (succeeded_job, False)
    ))
    monkeypatch.setattr(service, "retry_terminal_job", lambda _id: (retry_job, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: transitions.append((args, kwargs)))
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("강제 테스트 영상", "테스트 채널"))
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    builder_called = []
    def build_mock(vid, force=False):
        builder_called.append((vid, force))
        return {"stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf)}

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", build_mock)

    async def send_message(text, **_kwargs):
        messages.append(text)

    async def send_document(**kwargs):
        documents.append(kwargs)

    result = asyncio.run(service.process_youtube_textbook(
        "--force BVLum1kW2qo", send_message, send_document
    ))

    assert result["ok"] is True
    assert result["generation_status"] == "completed"
    assert any("강제 재생성 요청" in m for m in messages)
    assert builder_called == [("BVLum1kW2qo", True)]
    assert transitions[-1][0][1] == "SUCCEEDED"


def test_notify_chunks_long_messages(tmp_path, monkeypatch):
    """Messages exceeding 3500 chars must be chunked safely for Telegram delivery."""
    pdf = tmp_path / "textbook.pdf"
    markdown = tmp_path / "textbook.md"
    pdf.write_bytes(b"%PDF-test")
    markdown.write_text("# validated textbook", encoding="utf-8")
    source = tmp_path / "source.md"
    source.write_text("title: 테스트\ncategory: general\n\n## 전체 자막\n" + "원본 내용 " * 50, encoding="utf-8")

    messages = []
    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "job-chunk"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "job-chunk", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "테스트 채널"))
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    # 4000자 초과의 긴 학습 리포트 모킹
    long_report = ("매우 긴 학습 내용입니다. " * 300) + "\n\n" + ("두 번째 단락입니다. " * 200)
    monkeypatch.setattr(service, "build_learning_report", lambda *args, **kwargs: long_report)

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", lambda _id: {
        "stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf),
    })

    async def send_message(text, **_kwargs):
        messages.append(text)

    async def send_document(**_kwargs):
        pass

    result = asyncio.run(service.process_youtube_textbook("BVLum1kW2qo", send_message, send_document))
    assert result["ok"] is True
    # 3500자 이하 청크로 분할되어 개별 발송되었는지 검증
    assert len(messages) >= 3
    assert all(len(m) <= 3500 for m in messages)


def test_clipboard_summary_and_action_buttons(tmp_path, monkeypatch):
    """build_clipboard_summary creates a clean summary and tbcopy button is present."""
    markdown = tmp_path / "textbook.md"
    markdown.write_text(
        "---\ntitle: 테스트 교재\n---\n\n"
        "## 핵심 주장\n비트코인과 이더리움의 플랫폼 차이가 핵심이다.\n\n"
        "## 핵심 논리\n원인과 메커니즘을 통해 설명된다.\n\n"
        "## 핵심적으로 알아둘 것\n튜링 완전성이 중요하다.\n\n"
        "## 화자의 전망과 주장\n디파이 생태계가 확장될 것이다.\n",
        encoding="utf-8",
    )
    summary = service.build_clipboard_summary(str(markdown), "테스트 교재")
    assert "📋 **[테스트 교재] 핵심 요약 노트**" in summary
    assert "1. 핵심 결론" in summary
    assert "비트코인과 이더리움의 플랫폼 차이" in summary
    assert "튜링 완전성이 중요하다" in summary

    buttons = service.build_textbook_action_buttons("vid12345678", str(markdown))
    flattened = [btn for row in buttons for btn in row]
    tbcopy_btns = [b for b in flattened if b.get("callback_data") == "tbcopy:vid12345678"]
    assert len(tbcopy_btns) == 1
    assert "1초 요약 복사" in tbcopy_btns[0]["text"]

    tbdownload_btns = [b for b in flattened if b.get("callback_data") == "tbdownload:vid12345678"]
    assert len(tbdownload_btns) == 1
    assert "PDF 다운로드" in tbdownload_btns[0]["text"]

    # textbook_extras.get_clipboard_summary_message 검증
    from scripts.knowledge_base.textbook_extras import (
        get_clipboard_summary_message,
        get_related_textbooks,
        get_textbook_pdf_info,
    )
    import scripts.knowledge_base.textbook_extras as extras
    other_md = tmp_path / "other.md"
    other_md.write_text("# 다른 투자 교재\n\n내용", encoding="utf-8")
    sample_pdf = tmp_path / "test.pdf"
    sample_pdf.write_bytes(b"%PDF-sample")
    extras_state = {
        "records": {
            "vid12345678": {
                "path": str(markdown),
                "pdf_path": str(sample_pdf),
                "stage": "completed",
                "classification": "investment",
                "updated_at": "2026-10-09T10:00:00Z"
            },
            "vid_other": {"path": str(other_md), "stage": "completed", "classification": "investment", "updated_at": "2026-10-09T10:00:00Z"},
        }
    }
    extras._read_state = lambda: extras_state
    monkeypatch.setattr(extras, "_TEXTBOOKS_DIR", tmp_path)
    msg_res = get_clipboard_summary_message("vid12345678")
    assert "📋 **[테스트 교재] 핵심 요약 노트**" in msg_res["text"]
    assert len(msg_res["inline_keyboard"]) == 1
    assert msg_res["inline_keyboard"][0][1]["callback_data"] == "tbview:vid12345678"

    pdf_info = get_textbook_pdf_info("vid12345678")
    assert pdf_info is not None
    assert pdf_info["pdf_path"] == str(sample_pdf)
    assert "테스트 교재.pdf" in pdf_info["file_name"]

    related = get_related_textbooks("vid12345678", n=3)
    assert len(related) >= 1
    assert any(r["video_id"] == "vid_other" for r in related)


def test_progress_callback_edits_existing_message(tmp_path, monkeypatch):
    """When edit_message_fn is passed, on_progress edits the status message in-place."""
    pdf = tmp_path / "textbook.pdf"
    markdown = tmp_path / "textbook.md"
    pdf.write_bytes(b"%PDF-test")
    markdown.write_text("# validated textbook", encoding="utf-8")
    sent_messages, edited_messages = [], []

    monkeypatch.setattr(service, "create_job", lambda *args, **kwargs: {"job_id": "job-progress"})
    monkeypatch.setattr(service, "claim_job", lambda _id: ({"job_id": "job-progress", "state": "RUNNING"}, True))
    monkeypatch.setattr(service, "transition", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "fetch_youtube_metadata", lambda _id: ("테스트 영상", "채널"))
    source = tmp_path / "source.md"
    source.write_text("title: 테스트\ncategory: general\n\n## 전체 자막\n" + "원본 내용 " * 50, encoding="utf-8")
    monkeypatch.setattr(service, "fetch_and_save_transcript", lambda _id: source)
    monkeypatch.setattr(service, "_YOUTUBE_DIR", tmp_path)

    def fake_build(video_id, force=False, progress_callback=None):
        if callable(progress_callback):
            progress_callback(3, 9, "핵심 주장")
            progress_callback(9, 9, "실전 액션 플랜")
        return {"stage": "completed", "error": "", "path": str(markdown), "pdf_path": str(pdf)}

    import scripts.knowledge_base.textbook_builder as builder
    monkeypatch.setattr(builder, "build_textbook_experimental", fake_build)

    class FakeMsg:
        message_id = 9999

    async def send_message(text, **kwargs):
        sent_messages.append((text, kwargs))
        return FakeMsg()

    async def edit_message(text, **kwargs):
        edited_messages.append((text, kwargs))
        return FakeMsg()

    async def send_document(**kwargs):
        pass

    result = asyncio.run(service.process_youtube_textbook(
        "https://youtu.be/BVLum1kW2qo",
        send_message_fn=send_message,
        send_document_fn=send_document,
        edit_message_fn=edit_message,
        reply_to=42,
    ))

    assert result["ok"] is True
    assert len(edited_messages) == 2
    assert "[■■■□□□□□□]" in edited_messages[0][0]
    assert "3/9 완료" in edited_messages[0][0]
    assert "약" in edited_messages[0][0] and "초 남음" in edited_messages[0][0]
    assert "핵심 주장" in edited_messages[0][0]
    assert edited_messages[0][1]["message_id"] == 9999
    assert "[■■■■■■■■■]" in edited_messages[1][0]
    assert "(9/9 완료: '실전 액션 플랜')" in edited_messages[1][0]
    assert edited_messages[1][1]["message_id"] == 9999


def test_card_news_and_briefing_completeness(tmp_path):
    """카드뉴스 캡션과 브리핑 리포트가 문장 중간 절단이나 '…' 없이 온전히 완결되는지 검증."""
    markdown = tmp_path / "sample.md"
    markdown.write_text(
        "---\nvideo_id: test123\n---\n\n"
        "## 핵심 주장\n"
        "금리 인하기에는 단기 채권보다 장기 채권의 가격 상승 탄력이 훨씬 큽니다. "
        "따라서 듀레이션이 긴 채권형 상품을 선제적으로 분할 매수하는 것이 유리합니다. "
        "다만 예상보다 인플레이션이 장기화될 경우 변동성에 유의해야 합니다.\n\n"
        "## 핵심 논리\n"
        "[인과 관계 요약 구조]\n"
        "- 기준금리 인하 -> 시장 실질금리 하락 -> 장기 채권 잔존 만기 프리미엄 극대화\n"
        "- 인플레이션 반등 -> 조기 금리 동결 -> 단기 조정 리스크 발생\n\n"
        "## 핵심적으로 알아둘 것\n"
        "1. 채권 듀레이션의 기본 개념\n"
        "- 듀레이션이 길수록 금리 변화에 따른 채권 가격의 민감도가 기하급수적으로 커집니다.\n"
        "- 만기 10년 이상 장기국채는 1%p 금리 하락 시 약 8~10% 수준의 자본차익을 기대할 수 있습니다.\n\n"
        "## 화자의 전망과 주장\n"
        "연준의 통화정책 전환 국면에서 채권 투자는 안정성과 수익성을 동시에 노릴 수 있는 기회입니다. "
        "하반기 경기 둔화 지표가 가시화되면 금리 인하 속도가 빨라질 것으로 예상됩니다.\n\n"
        "## 한계와 생각할 점\n"
        "채권 투자 시 환율 변동성과 미국 경기 둔화 속도의 차이를 면밀히 추적해야 합니다.\n\n"
        "## 복습\n"
        "1. 질문: 장기 채권 매수 시 가장 주의해야 할 매크로 지표는 무엇인가요?\n"
        "해설: 소비자물가지수(CPI)와 고용 지표 추이를 지속적으로 확인해야 합니다.\n",
        encoding="utf-8",
    )

    # 1. 퀵 브리핑 카드 완결성 검증
    quick_card = service.build_quick_briefing_card(str(markdown), "채권 투자 전략")
    assert "…" not in quick_card
    assert not quick_card.endswith("...")
    assert "장기 채권의 가격 상승 탄력이 훨씬 큽니다." in quick_card

    # 2. 학습 리포트 완결성 검증
    report = service.build_learning_report(str(markdown), "채권 투자 전략")
    assert "…" not in report
    assert not report.endswith("...")

    # 3. 카드뉴스 캡션 완결성 검증
    images_dir = service.HERMES_HOME / "knowledge" / "textbooks" / "images" / "test123"
    images_dir.mkdir(parents=True, exist_ok=True)
    img1 = images_dir / "moment_01.jpg"
    img2 = images_dir / "moment_02.jpg"
    img1.write_bytes(b"\xff\xd8\xff\xe0test")
    img2.write_bytes(b"\xff\xd8\xff\xe0test")

    captured_captions = []

    class MockResp:
        async def json(self):
            return {"ok": True}

    class MockSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def post(self, url, data=None, **_kwargs):
            for field in data._fields:
                if field[0]["name"] == "caption":
                    captured_captions.append(field[2])
            class MockCtx:
                async def __aenter__(self):
                    return MockResp()
                async def __aexit__(self, *args):
                    pass
            return MockCtx()

    import aiohttp
    orig_session = aiohttp.ClientSession
    aiohttp.ClientSession = MockSession
    try:
        ok = asyncio.run(service.send_textbook_card_news(
            "test123", "채권 투자 전략", 12345678, "mock_token", str(markdown)
        ))
        assert ok is True
        assert len(captured_captions) == 2
        for cap in captured_captions:
            assert "…" not in cap
            assert not cap.endswith("...")
            # 문장 중간이 잘려 콤마나 불완전 조사 등으로 끝나지 않는지 검증
            assert cap.strip()[-1] not in ",:;-~^"
            # 마지막 줄이 원본 마크다운의 온전한 줄/문장 단위인지 확인
            last_line = cap.strip().splitlines()[-1]
            assert any(last_line in markdown.read_text(encoding="utf-8") for _ in [1]) or last_line.endswith((".", "!", "?"))
    finally:
        aiohttp.ClientSession = orig_session
        if img1.is_file():
            img1.unlink()
        if img2.is_file():
            img2.unlink()
        if images_dir.is_dir():
            images_dir.rmdir()
