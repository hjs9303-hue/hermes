"""Book core regression tests that do not require Telegram or external APIs."""
from __future__ import annotations

import time
import tempfile
import unittest
from pathlib import Path

from scripts.knowledge_base.book.feature import infer_purpose
from scripts.knowledge_base.book.inline import parse_callback
from scripts.knowledge_base.book import jobs
from scripts.knowledge_base.book.research_pipeline import ResearchSource, _source_identity, matches_requested_edition, _remove_video_noise, assess_research_sources, _run_until_deadline
from scripts.knowledge_base.book_report_validator import validate_report_layout_preflight
import scripts.knowledge_base.book_report_service as report_service


class BookCoreContractTests(unittest.TestCase):
    def test_natural_language_purpose(self):
        self.assertEqual(infer_purpose("투자 판단에 적용하고 싶어"), "의사결정·투자 적용 중심")
        self.assertEqual(infer_purpose("습관으로 바로 실행하고 싶어"), "실행 중심")
        self.assertEqual(infer_purpose("토론용으로 비교해줘"), "토론·비판적 이해 중심")

    def test_confirmation_callbacks_are_explicit(self):
        self.assertEqual(parse_callback("book:v1:confirm_candidate").action, "confirm_candidate")
        self.assertEqual(parse_callback("book:v1:reject_candidate").action, "reject_candidate")

    def test_reposted_same_content_is_same_source_identity(self):
        first = ResearchSource("https://youtube.com/a", "a", "video_explainer", "같은 내용의 해설", 0, "video_transcript")
        repost = ResearchSource("https://example.com/b", "b", "blog_explainer", "같은 내용의 해설", 0, "public_excerpt")
        self.assertEqual(_source_identity(first), _source_identity(repost))

    def test_annual_edition_contamination_is_rejected(self):
        self.assertTrue(matches_requested_edition("머니트렌드 2025", "머니트렌드 2025 책 리뷰"))
        self.assertFalse(matches_requested_edition("머니트렌드 2025", "머니트렌드 2026 책 요약"))

    def test_video_self_promotion_is_removed(self):
        text = "금리와 자산시장을 설명합니다. 저는 네이버 도서 인플루언서입니다. 구독과 좋아요 부탁드립니다."
        cleaned = _remove_video_noise(text)
        self.assertIn("금리와 자산시장", cleaned)
        self.assertNotIn("네이버 도서 인플루언서", cleaned)

    def test_cross_source_consensus_terms_are_exposed(self):
        sources = [
            ResearchSource("https://a.example/book", "a", "video_explainer", "금리 인하와 자산 시장의 변화가 반복되고 있습니다. " * 30, 0, "video_transcript"),
            ResearchSource("https://b.example/book", "b", "blog_explainer", "자산 시장에서 금리 인하가 중요한 변수입니다. " * 30, 0, "public_excerpt"),
        ]
        result = assess_research_sources(sources)
        self.assertIn("금리", result["consensus_terms"])

    def test_evidence_dump_is_not_a_success_report(self):
        report = report_service._evidence_only_report(
            "테스트 책",
            "\n".join(f"공개자료 {i} https://example.com/{i} 이 문장은 공개 자료에서 수집된 충분히 긴 발췌 내용이며 원문 대조가 필요합니다." for i in range(6)),
        )
        self.assertTrue(report.get("safe_mode"))

    def test_job_lease_blocks_recovery(self):
        job_id = jobs.create("book-test", "report_generation", "테스트 책", {"candidate": {}})
        try:
            self.assertTrue(jobs.claim(job_id, seconds=60))
            self.assertFalse(any(item["job_id"] == job_id for item in jobs.recoverable()))
        finally:
            jobs.update(job_id, "completed", "테스트 완료")

    def test_external_lane_respects_collection_deadline(self):
        started = time.monotonic()
        result = _run_until_deadline(lambda: (time.sleep(0.2), ["late"])[1], started + 0.02, [])
        self.assertEqual(result, [])
        self.assertLess(time.monotonic() - started, 0.12)

    def test_global_report_slots_cap_concurrency_and_release(self):
        previous_path = jobs._PATH
        with tempfile.TemporaryDirectory() as temp:
            jobs._PATH = Path(temp) / "book_jobs.sqlite3"
            try:
                first = jobs.create("slot-1", "report_generation", "첫 책")
                second = jobs.create("slot-2", "report_generation", "둘째 책")
                third = jobs.create("slot-3", "report_generation", "셋째 책")
                self.assertEqual(jobs.claim_execution_slot(first), 1)
                self.assertEqual(jobs.claim_execution_slot(second), 2)
                self.assertIsNone(jobs.claim_execution_slot(third))
                jobs.release_execution_slot(first)
                self.assertEqual(jobs.claim_execution_slot(third), 1)
            finally:
                jobs._PATH = previous_path

    def test_identical_request_flight_has_one_leader(self):
        previous_path = jobs._PATH
        with tempfile.TemporaryDirectory() as temp:
            jobs._PATH = Path(temp) / "book_jobs.sqlite3"
            try:
                first = jobs.create("flight-1", "report_generation", "같은 책")
                second = jobs.create("flight-2", "report_generation", "같은 책")
                key = jobs.request_key("같은 책", "full", "https://example.test/book")
                self.assertEqual(jobs.claim_request_flight(key, first), (True, first))
                self.assertEqual(jobs.claim_request_flight(key, second), (False, first))
                jobs.release_request_flight(key, first)
                self.assertEqual(jobs.claim_request_flight(key, second), (True, second))
            finally:
                jobs._PATH = previous_path

    def test_pdf_preflight_rejects_empty_trailing_heading(self):
        self.assertTrue(validate_report_layout_preflight("# 제목\n\n## 빈 섹션"))
        self.assertFalse(validate_report_layout_preflight("# 제목\n\n이 문장은 PDF 마지막 페이지에서도 충분히 읽을 수 있는 길이의 본문입니다."))


if __name__ == "__main__":
    unittest.main()
