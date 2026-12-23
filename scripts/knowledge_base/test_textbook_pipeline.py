import sys
import asyncio
import pytest
from unittest.mock import MagicMock
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.modules.setdefault('youtube_transcript_api', MagicMock())
from youtube_transcript_api import YouTubeTranscriptApi
YouTubeTranscriptApi.fetch = lambda self, *_a, **_k: [SimpleNamespace(text="첫 자막"), SimpleNamespace(text="둘째 자막 " * 30)]
YouTubeTranscriptApi.get_transcript = lambda self, *_a, **_k: [SimpleNamespace(text="첫 자막"), SimpleNamespace(text="둘째 자막 " * 30)]

from textbook_format import format_textbook_md
from textbook_pdf import STYLE, render_pdf
from textbook_prompt import TEXTBOOK_SECTIONS, build_user_prompt
from textbook_verify import verify_result
from youtube_textbook_service import extract_video_id, fetch_and_save_transcript
import textbook_builder


@pytest.mark.parametrize("failure", [
    {"error": "invalid request", "proxy_status_code": 400},
    {"error": "authentication failed", "proxy_status_code": 401},
    {"error": "provider_budget_blocked:prompt_budget_exceeded", "provider_budget_blocked": True},
    {"error": "all candidates failed: request deadline", "proxy_status_code": 503},
    {"error": '{"detail":"proxy request deadline exceeded"}', "proxy_status_code": 504},
])
def test_textbook_does_not_reopen_terminal_dispatcher_request(monkeypatch, failure):
    calls = []

    async def fake_call(prompt, classification="general", max_tokens=None):
        calls.append(prompt)
        return failure

    monkeypatch.setattr(textbook_builder, "_call_llm_async", fake_call)
    with pytest.raises(RuntimeError, match="공통 dispatcher 호출 실패"):
        textbook_builder._call_llm("synthetic evidence")
    assert calls == ["synthetic evidence"]


@pytest.mark.parametrize("failure", [
    {"error": "temporary transport failure", "proxy_status_code": 502},
    {"error": "temporary unavailable", "proxy_status_code": 503},
    {"error": "upstream gateway timeout", "proxy_status_code": 504},
    {"choices": [{"message": {"content": ""}}]},
])
def test_textbook_retries_transient_and_empty_responses(monkeypatch, failure):
    calls = []

    async def fake_call(prompt, classification="general", max_tokens=None):
        calls.append(prompt)
        return failure if len(calls) == 1 else {"choices": [{"message": {"content": '{"content":"preserved evidence"}'}}]}

    monkeypatch.setattr(textbook_builder, "_call_llm_async", fake_call)
    assert textbook_builder._call_llm("synthetic evidence") == {"content": "preserved evidence"}
    assert calls == ["synthetic evidence", "synthetic evidence"]


def _result(size=360):
    return {
        "sections": [
            {"title": title, "content": (f"{title}의 내용입니다. " * size).strip()}
            for title in TEXTBOOK_SECTIONS
        ]
    }


def test_prompt_keeps_full_transcript():
    transcript = "앞부분의 고유 문장입니다.\n" + ("중요한 설명입니다. " * 900)
    prompt = build_user_prompt("제목", "채널", "2026-01-01", "abc", "general", transcript)
    assert f"총 {len(transcript)}자" in prompt
    assert transcript in prompt
    assert "3단계 학습 흐름 및 개념 풀이 우선" in prompt


def test_verify_rejects_short_or_misordered_textbook():
    result = _result()
    result["sections"][0]["title"], result["sections"][1]["title"] = (
        result["sections"][1]["title"], result["sections"][0]["title"]
    )
    error = verify_result("abc", result, "원문 " * 1000, "general")
    assert "순서" in error


def test_format_is_release_style():
    sample_res = _result(20)
    sample_res["sections"][1]["content"] = (
        "핵심 원리는 [04:15] 구간과 [01:20:05] 구간에서 설명됩니다.\n\n"
        "```mermaid\ngraph TD\n  A[원인] --> B[메커니즘] --> C[귀결]\n```\n"
    )
    text = format_textbook_md(
        "abc",
        {"title": "콜론: 제목", "classification": "general", "path": "/tmp/a.md"},
        sample_res,
        "3.0",
    )
    assert 'format: "release-textbook"' in text
    assert "# 콜론: 제목" in text
    assert "## 한눈에 이해하기" in text
    assert "[04:15](https://youtu.be/abc?t=255)" in text
    assert "[01:20:05](https://youtu.be/abc?t=4805)" in text
    assert "```mermaid\ngraph TD\n  A[원인] --> B[메커니즘] --> C[귀결]\n```" in text

    # 용어 사전 앵커링 검증
    sample_glossary = _result(20)
    # 2번 섹션("내용을 쉽게 풀어 설명")에 어닝 서프라이즈 언급
    sample_glossary["sections"][2]["content"] = "여기서 중요한 점은 어닝 서프라이즈가 발생했다는 사실입니다."
    # 5번 섹션("핵심적으로 알아둘 것")에 용어 정의 추가
    sample_glossary["sections"][5]["content"] = "1. 어닝 서프라이즈: 기업 실적이 예상보다 높은 현상입니다."
    glossary_text = format_textbook_md(
        "abc",
        {"title": "제목", "classification": "general", "path": "/tmp/a.md"},
        sample_glossary,
        "3.0",
    )
    assert "[어닝 서프라이즈](#term-어닝-서프라이즈)" in glossary_text
    assert '<span id="term-어닝-서프라이즈"></span>' in glossary_text



def test_pdf_renderer_command_targets_print_stylesheet(tmp_path, monkeypatch):
    source = tmp_path / "sample.md"
    source.write_text("# 제목\n\n문단입니다.", encoding="utf-8")
    calls = []
    monkeypatch.setattr("textbook_pdf.subprocess.run", lambda command, **kwargs: calls.append(command))
    output = render_pdf(source)
    assert output.suffix == ".pdf"
    assert "--css" in calls[0]
    assert str(STYLE) in calls[0]


def test_extract_video_id_accepts_only_youtube_urls():
    assert extract_video_id("https://www.youtube.com/watch?v=BVLum1kW2qo&list=x") == "BVLum1kW2qo"
    assert extract_video_id("https://youtu.be/BVLum1kW2qo?si=x") == "BVLum1kW2qo"
    assert extract_video_id("이 영상 교재로 만들어줘 https://youtu.be/BVLum1kW2qo") == "BVLum1kW2qo"
    assert extract_video_id("https://youtu.be/BVLum1kW2qo 이거 정리해줘") == "BVLum1kW2qo"
    assert extract_video_id("https://example.com/watch/BVLum1kW2qo") is None
    assert extract_video_id("일반적인 한국어 대화 문장입니다.") is None


def test_transcript_fetch_supports_current_library_api(tmp_path, monkeypatch):
    class ModernApi:
        def fetch(self, video_id, languages):
            assert video_id == "BVLum1kW2qo"
            assert languages == ["ko", "ko-KR", "en"]
            return [SimpleNamespace(text="첫 자막"), SimpleNamespace(text="둘째 자막 " * 30)]

    monkeypatch.setattr("youtube_textbook_service._YOUTUBE_DIR", tmp_path)
    monkeypatch.setattr("youtube_textbook_service.fetch_youtube_metadata", lambda _id: ("제목", "채널"))
    monkeypatch.setattr("youtube_transcript_api.YouTubeTranscriptApi", ModernApi)
    output = fetch_and_save_transcript("BVLum1kW2qo")
    assert output == tmp_path / "BVLum1kW2qo.md"
    assert "첫 자막" in output.read_text(encoding="utf-8")


def test_llm_call_has_a_bounded_timeout(monkeypatch):
    class Dispatcher:
        async def call(self, **_kwargs):
            await asyncio.sleep(1)

    monkeypatch.setattr("libs.core.llm_endpoint.dispatcher", Dispatcher())
    monkeypatch.setattr(textbook_builder, "_LLM_TIMEOUT_SECONDS", 0.01)
    try:
        textbook_builder._call_llm("test")
    except RuntimeError as exc:
        assert "응답 시간 초과" in str(exc)
    else:
        raise AssertionError("timeout must fail the bounded LLM call")


def test_llm_call_sets_textbook_output_and_proxy_budgets(monkeypatch):
    captured = {}

    class Dispatcher:
        async def call(self, **kwargs):
            captured.update(kwargs)
            return {"choices": [{"message": {"content": '{"sections": []}'}}]}

    monkeypatch.setattr("libs.core.llm_endpoint.dispatcher", Dispatcher())
    textbook_builder._call_llm("test")

    assert captured["task_type"] == "youtube_textbook"
    assert captured["max_tokens"] == textbook_builder._LLM_MAX_TOKENS
    assert captured["request_deadline_seconds"] == textbook_builder._LLM_REQUEST_DEADLINE_SECONDS
    assert captured["max_attempts"] == 5
    assert textbook_builder._LLM_TIMEOUT_SECONDS > captured["request_deadline_seconds"]


def test_large_transcripts_use_sequential_section_generation():
    assert textbook_builder._section_batch_size(18_000) == 3
    assert textbook_builder._section_batch_size(18_001) == 1


def test_transcript_chunking_preserves_every_source_character():
    source = "가나다라마바사" * 5000
    chunks = textbook_builder._split_transcript_chunks(source, max_chars=1200)
    assert "".join(chunks) == source
    assert all(len(chunk) <= 1200 for chunk in chunks)


def test_evidence_note_clipping_is_bounded():
    note = ("근거 문장입니다.\n" * 500)
    clipped = textbook_builder._clip_evidence_note(note, max_chars=3200)
    assert 0 < len(clipped) <= 3200
    assert clipped.endswith((".", "다."))


def test_evidence_digest_resumes_and_checkpoints_each_chunk(monkeypatch):
    calls = []
    saved = []

    async def fake_call(prompt, classification="general", max_tokens=None):
        calls.append((prompt, classification, max_tokens))
        return {"content": "새 근거 문장입니다."}

    monkeypatch.setattr(textbook_builder, "_call_llm_with_retry", fake_call)
    transcript = "가" * 12001
    digest, notes = asyncio.run(textbook_builder._build_evidence_digest(
        transcript,
        existing_notes=["기존 근거 문장입니다.", ""],
        note_callback=lambda index, current: saved.append((index, current)),
    ))

    assert len(notes) == 2
    assert notes[0] == "기존 근거 문장입니다."
    assert notes[1] == "새 근거 문장입니다."
    assert len(calls) == 1
    assert calls[0][2] == 1200
    assert saved == [(2, notes)]
    assert "기존 근거 문장입니다." in digest


def test_understanding_map_fallback_generates_key_moments(tmp_path, monkeypatch):
    monkeypatch.setattr(textbook_builder, "_TEXTBOOKS_DIR", tmp_path)
    video_id = "test_vid_123"
    source = {
        "title": "테스트 제목",
        "channel": "테스트 채널",
        "upload_date": "2026-10-09",
        "classification": "investment",
        "source_path": "/tmp/test.md",
        "transcript": "이 영상은 경제와 금리에 대한 분석입니다. " * 50,
    }
    monkeypatch.setattr(textbook_builder, "load_source", lambda _vid: source)
    monkeypatch.setattr(textbook_builder, "load_state", lambda: {"records": {}})

    async def mock_call(*args, **kwargs):
        return {"content": "테스트 내용 " * 30}
    monkeypatch.setattr(textbook_builder, "_call_llm_with_retry", mock_call)
    monkeypatch.setattr(textbook_builder, "render_pdf", lambda _path: tmp_path / "out.pdf")
    monkeypatch.setattr(textbook_builder, "validate_pdf", lambda _path: None)
    monkeypatch.setattr(textbook_builder, "update_record", lambda *args, **kwargs: None)

    # 실행
    textbook_builder.build_textbook_sectionwise(video_id, force=True)

    map_path = tmp_path / "investment" / "maps" / f"{video_id}_understanding_map.json"
    assert map_path.is_file()
    import json
    data = json.loads(map_path.read_text(encoding="utf-8"))
    assert data["video_id"] == video_id
    assert len(data["key_timestamps"]) >= 4
    assert any("금리" in str(item) or "시장" in str(item) or "산업" in str(item) for item in data["key_timestamps"])


def test_verify_detects_section_duplication():
    from textbook_verify import verify_result
    dup_text = "대한민국의 정유 산업은 고도화 설비와 대규모 정제 시설을 바탕으로 세계적인 경쟁력을 갖추고 있습니다. " * 12
    bad_sections = [
        {"title": t, "content": dup_text}
        for t in TEXTBOOK_SECTIONS
    ]
    err = verify_result("test_vid", {"sections": bad_sections}, dup_text * 5, "general")
    assert "과도하게 중복되었습니다" in err


def test_verify_allows_calculation_in_explanation():
    from textbook_verify import verify_result
    sections = [
        {"title": t, "content": f"{t}에 대한 고유한 설명입니다. " * 30}
        for t in TEXTBOOK_SECTIONS
    ]
    # 3번 섹션에 원문에 없는 비교 계산 예시(3억 원, 161만 원, 208만 원 등)를 포함해도 허용되어야 함
    for sec in sections:
        if sec["title"] == "내용을 쉽게 풀어 설명":
            sec["content"] = "민수와 영희는 똑같이 3억 원을 연 5% 고정금리로 30년간 빌렸습니다. 민수는 원리금균등으로 매월 161만 원을 납부하고, 영희는 원금균등으로 첫 달에 208만 원을 납부합니다. 5년 후 잔여원금을 비교하면 차이가 발생합니다. " * 6
    err = verify_result("test_vid", {"sections": sections}, "기초 배경 자막 내용입니다. " * 50, "general")
    assert err == ""


def test_verify_detects_json_leak():
    from textbook_verify import verify_result
    sections = [
        {"title": t, "content": f"{t}에 대한 정상적인 설명입니다. " * 35}
        for t in TEXTBOOK_SECTIONS
    ]
    # JSON 조각이 본문으로 누출된 경우 감지 (핵심 섹션 최소 400자 요건 충족)
    sections[2]["content"] = ("대한민국의 정유 산업은 고도화 설비와 대규모 정제 시설을 갖추고 있습니다. " * 15) + '" },\n{ "title": "핵심 주장", "content": "행복의 역치는...'
    err = verify_result("test_vid", {"sections": sections}, "기초 배경 자막 내용입니다. " * 50, "general")
    assert "JSON 구조화 데이터가 본문으로 유출" in err


def test_verify_detects_first_person_confusion():
    from textbook_verify import verify_result
    sections = [
        {"title": t, "content": f"{t}에 대한 정상적인 설명입니다. " * 35}
        for t in TEXTBOOK_SECTIONS
    ]
    # AI가 1인칭으로 화자 행세를 한 경우 감지
    sections[2]["content"] = "제가 직접 살아보니 제주도의 환경이 참 좋았습니다. " * 20
    err = verify_result("test_vid", {"sections": sections}, "기초 배경 자막 내용입니다. " * 50, "general")
    assert "화자와 AI의 목소리가 혼동된 1인칭 표현" in err
