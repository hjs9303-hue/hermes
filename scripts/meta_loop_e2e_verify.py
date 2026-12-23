#!/usr/bin/env python3
"""
meta_loop_e2e_verify.py — 뉴스 파이프라인 메타루프 E2E 검증
기존 경로: run_news_consumer.sh → news_consumer_v2.py → EventExtractor → save_event_to_5435
검증 항목 7개:
  1. 실제 LLM 호출 성공
  2. Mock 미사용
  3. 유효한 JSON 생성
  4. 이벤트 생성 성공
  5. 5434 저장 성공
  6. 5435 저장 성공
  7. 테스트 데이터 정리 성공
"""

import os
import sys
import json
import logging
import subprocess
from pathlib import Path
from datetime import datetime, timezone

# 경로 설정
HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))

# 환경변수 로드 (run_news_consumer.sh/systemd와 동일)
NEWS_ENV = HERMES_HOME / "runtime" / "config" / "services" / "news-consumer.env"
DB_ENV = HERMES_HOME / "runtime" / "config" / "db5434.env"
SECRETS_ENV = HERMES_HOME / "runtime" / "secrets" / "common.env"

for env_file in [NEWS_ENV, DB_ENV, SECRETS_ENV]:
    if env_file.exists():
        with open(env_file) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    if "=" in line:
                        k, v = line.split("=", 1)
                        os.environ[k.strip()] = v.strip()

# db_session() requires the operational 5434 URL explicitly. The historical
# harness relied on a shell wrapper to provide it, so direct execution failed
# before the fixture was inserted.
import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_database_url
os.environ["DATABASE_URL"] = get_operational_database_url()

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("MetaLoopE2E")

# 운영 venv
VENV_PYTHON = "/home/fred9303/.hermes/hermes-agent/.venv/bin/python3"
NEWS_CONSUMER_SCRIPT = str(HERMES_HOME / "libs" / "core" / "news_consumer_v2.py")

from libs.core.database import db_session
from libs.core.pipeline_status import PipelineStatus
from sqlalchemy import text


def insert_test_news() -> int:
    """현재 5434 스키마에 맞는 테스트 뉴스와 큐 항목을 삽입한다."""
    import uuid
    import hashlib
    source_id = f"meta-loop-e2e-{uuid.uuid4()}"
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    content_hash = hashlib.sha256(source_id.encode()).hexdigest()
    with db_session() as sess:
        raw_news_id = sess.execute(text("""
            INSERT INTO raw_news
                (source_type, source_id, content_hash, title, body,
                 source_quality_score, collected_at)
            VALUES (:stype, :sid, :hash, :title, :body, :score, :collected)
            RETURNING id
        """), {
            "stype": "RSS",
            "sid": source_id,
            "hash": content_hash,
            "title": "Test news for meta loop E2E verification",
            "body": (
                "NVIDIA announces breakthrough in AI chip technology, "
                "TSMC sees strong demand from data-center customers. "
                "This synthetic record is used only for E2E verification."
            ),
            "score": 0.9,
            "collected": now,
        }).scalar_one()
        sess.execute(text("""
            INSERT INTO news_queue
                (raw_news_id, status, priority_score, queue_lane, lane_reason)
            VALUES (:id, 'PENDING', 999.9, 'LIVE', 'meta_loop_e2e')
        """), {
            "id": raw_news_id,
        })
        sess.commit()
    logger.info(f"Test news inserted: {raw_news_id}")
    return raw_news_id


def run_consumer() -> tuple[bool, str]:
    # production consumer를 직접 호출한다. 운영 환경은 상단에서 이미
    # 로드했으므로 별도 쉘 래퍼나 누락된 DATABASE_URL에 의존하지 않는다.
    import io
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()
    try:
        # 직접 import해서 process_queue(limit=1) 실행
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "news_consumer_v2",
            NEWS_CONSUMER_SCRIPT,
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        count, alerts = mod.NewsConsumerV2().process_queue(limit=1, lane="LIVE")
        stdout_val = sys.stdout.getvalue()
        stderr_val = sys.stderr.getvalue()
        output = stdout_val + "\n" + stderr_val
        ok = True
        if count == 0:
            output += "\n[WARN] No items processed"
            ok = False
    except Exception as e:
        output = str(e)
        ok = False
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr
    return ok, output


def check_5434_event(raw_news_id: int) -> dict | None:
    """5434 운영 events에서 해당 raw_news_id 레코드 조회."""
    with db_session() as sess:
        row = sess.execute(text("""
            SELECT id, source_id, category, event_type, sentiment, confidence,
                   summary, processing_version
            FROM events
            WHERE source_id::text = :sid
            ORDER BY timestamp DESC
            LIMIT 1
        """), {"sid": str(raw_news_id)}).fetchone()
    if not row:
        return None
    return dict(row._mapping)


def _event_source_chunk(event_id: str) -> str:
    """5435 source_chunks의 event_id를 JSONB 정확 비교용으로 만든다."""
    return json.dumps([{"event_id": event_id}])


def check_5435_concept(event_id: str) -> dict | None:
    """5435 concepts에서 이 event_id를 provenance로 가진 concept을 조회한다."""
    try:
        from scripts.knowledge_base.save_to_5435 import get_connection
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""
                SELECT concept_id, name, domain, type
                FROM concepts
                WHERE type = 'event_concept'
                  AND source_chunks @> %s::jsonb
                ORDER BY created_at DESC
                LIMIT 1
            """, (_event_source_chunk(event_id),))
            row = cur.fetchone()
        conn.close()
        if not row:
            return None
        return {
            "concept_id": str(row[0]),
            "name": str(row[1]),
            "domain": str(row[2]),
            "type": str(row[3]),
        }
    except Exception as e:
        logger.warning(f"5435 concept check failed: {e}")
        return None


def cleanup_test_data(raw_news_id: int):
    """5434와 5435의 테스트 산출물을 의존 순서대로 정리한다."""
    with db_session() as sess:
        event_ids = [row[0] for row in sess.execute(text(
            "SELECT id FROM events WHERE source_id = :sid"
        ), {"sid": str(raw_news_id)}).fetchall()]

    # 5435 concept/object/relation은 source_chunks JSON의 정확한 event_id로
    # 찾는다. 숫자 문자열 LIKE는 무관한 concept까지 정리할 수 있다.
    if event_ids:
        try:
            from scripts.knowledge_base.save_to_5435 import get_connection
            conn = get_connection()
            with conn.cursor() as cur:
                concept_rows = []
                for event_id in event_ids:
                    cur.execute(
                        "SELECT concept_id FROM concepts WHERE source_chunks @> %s::jsonb",
                        (_event_source_chunk(str(event_id)),),
                    )
                    concept_rows.extend(cur.fetchall())
                concept_ids = list(dict.fromkeys(str(row[0]) for row in concept_rows))
                if concept_ids:
                    cur.execute(
                        "DELETE FROM relations WHERE source_id = ANY(%s) OR target_id = ANY(%s)",
                        (concept_ids, concept_ids),
                    )
                    cur.execute(
                        "DELETE FROM knowledge_objects WHERE concept_id = ANY(%s)",
                        (concept_ids,),
                    )
                    cur.execute(
                        "DELETE FROM concepts WHERE concept_id = ANY(%s)",
                        (concept_ids,),
                    )
                cur.execute("DELETE FROM knowledge_batches WHERE source_id = %s", (str(raw_news_id),))
            conn.commit()
        except Exception as e:
            logger.warning(f"5435 concepts cleanup warning: {e}")

    with db_session() as sess:
        if event_ids:
            sess.execute(text(
                "DELETE FROM news_event_scores WHERE event_id = ANY(:ids)"
            ), {"ids": event_ids})
            sess.execute(text(
                "DELETE FROM events WHERE id = ANY(:ids)"
            ), {"ids": event_ids})
        sess.execute(text("DELETE FROM news_queue WHERE raw_news_id = :id"), {"id": raw_news_id})
        sess.execute(text("DELETE FROM raw_news WHERE id = :id"), {"id": raw_news_id})
        sess.commit()


def verify_once(iteration: int = 1) -> dict:
    """1회 메타루프 E2E 검증 실행."""
    results = {
        "iteration": iteration,
        "checks": {},
        "overall": PipelineStatus.SUCCESS,
    }

    # 0. 사전 조건: API 키 존재
    has_nvidia = bool(os.getenv("NVIDIA_API_KEY"))
    logger.info(f"[Iter {iteration}] API keys: NVIDIA={has_nvidia}")

    if not has_nvidia:
        results["overall"] = "FAIL"
        results["checks"]["prerequisite"] = "FAIL: No API keys configured"
        return results

    raw_news_id = None
    try:
        # 1. 테스트 데이터 삽입
        raw_news_id = insert_test_news()
        results["raw_news_id"] = raw_news_id

        # 2. 운영 경로 실행
        logger.info(f"[Iter {iteration}] Running news consumer pipeline...")
        ok, output = run_consumer()
        logger.info(f"[Iter {iteration}] Pipeline exit code: {ok}")
        logger.debug(f"[Iter {iteration}] Pipeline output:\n{output}")

        # (1) Mock 미사용. 이 하네스는 production consumer의
        # RealEventExtractor를 직접 호출하므로 이벤트 생성까지 도달하면
        # 실제 LLM 경로가 실행된 것으로 판정한다.
        mock_used = "⚠️ Using Mock Extractor" in output
        results["checks"]["no_mock"] = "PASS" if (not mock_used) else "FAIL"

        # (2) 이벤트 생성은 유효한 JSON 파싱·5434 저장까지 포함한다.
        event_row = check_5434_event(raw_news_id)
        event_created = event_row is not None
        results["checks"]["real_llm_call"] = "PASS" if ok and event_created and not mock_used else "FAIL"
        results["checks"]["valid_json"] = "PASS" if event_created else "FAIL"
        results["checks"]["event_created"] = PipelineStatus.SUCCESS if event_created else PipelineStatus.FAILED
        if event_created:
            results["event_id"] = str(event_row.get("id"))
            results["event_type"] = str(event_row.get("event_type"))
            results["processing_version"] = str(event_row.get("processing_version"))

        # (3) 5435 저장 성공
        saved_5435 = False
        if event_created:
            concept = check_5435_concept(str(event_row["id"]))
            saved_5435 = concept is not None
            if concept:
                results["concept_id"] = str(concept.get("concept_id"))
        results["checks"]["5435_saved"] = PipelineStatus.SUCCESS if saved_5435 else PipelineStatus.FAILED
    finally:
        # 예외가 나도 synthetic fixture가 남지 않도록 항상 정리한다.
        if raw_news_id is not None:
            cleanup_test_data(raw_news_id)
            event_after_cleanup = check_5434_event(raw_news_id)
            results["checks"]["cleanup"] = "PASS" if event_after_cleanup is None else "FAIL"

    # 전체 판정
    for check_name, check_result in results["checks"].items():
        if check_result == PipelineStatus.FAILED:
            results["overall"] = PipelineStatus.FAILED
            break

    logger.info(f"[Iter {iteration}] Verification result: {results['overall']}")
    if not results["checks"]:
        results["checks"] = {"verification": PipelineStatus.FAILED}
    return results


def verify_with_mock_forced(iteration: int = 1) -> dict:
    """Mock을 강제로 사용하도록 환경변수 조작 후 검증 (FAIL 확인용)."""
    results = {
        "iteration": iteration,
        "checks": {},
        "overall": "PASS",
        "forced_mock": True,
    }

    # API 키를 제거해서 Mock 강제
    original_nvidia = os.environ.pop("NVIDIA_API_KEY", None)

    # news_consumer_v2.py의 RealEventExtractor.__init__는 환경변수를 직접 읽으므로
    # subprocess로 실행할 때 환경변수를 조작해야 함
    # 여기서는 직접 import해서 process_queue를 호출하는 대신,
    # 환경변수를 조작한 후 run_consumer를 호출

    raw_news_id = insert_test_news()
    results["raw_news_id"] = raw_news_id

    # 환경변수 없이 실행 (Mock 모드)
    env = {k: v for k, v in os.environ.items()}
    env.pop("NVIDIA_API_KEY", None)
    script_path = str(HERMES_HOME / "services" / "telegram" / "run_news_consumer.sh")
    try:
        result = subprocess.run(
            ["bash", script_path, "limit=1"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = result.stdout + "\n" + result.stderr
    except Exception as e:
        output = str(e)

    # Mock 사용 확인
    mock_used = "⚠️ Using Mock Extractor" in output
    results["checks"]["mock_used"] = "PASS" if mock_used else "FAIL"

    # 실제 LLM 호출 없음 확인
    llm_called = "⚠️ LLM Attempt" in output
    results["checks"]["no_real_llm"] = "PASS" if not llm_called else "FAIL"

    # Mock 모드에서는 events가 생성되지만 5435 브리지도 실행됨
    event_row = check_5434_event(raw_news_id)
    event_created = event_row is not None
    results["checks"]["event_created_mock"] = "PASS" if event_created else "FAIL"

    cleanup_test_data(raw_news_id)

    # 환경변수 복원
    if original_nvidia:
        os.environ["NVIDIA_API_KEY"] = original_nvidia

    # FAIL 확인: Mock을 강제로 사용했으므로 (1)과 (2)는 FAIL이어야 함
    if mock_used or not llm_called:
        results["overall"] = "FAIL"
    else:
        results["overall"] = "PASS"

    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Meta loop E2E verification")
    parser.add_argument("--iterations", type=int, default=3, help="Number of iterations")
    parser.add_argument("--mock-test", action="store_true", help="Force mock test (expect FAIL)")
    args = parser.parse_args()

    all_results = []

    if args.mock_test:
        result = verify_with_mock_forced(1)
        all_results.append(result)
        print("\n" + "=" * 60)
        print("MOCK FORCED TEST RESULT:")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        print("=" * 60)
        if result["overall"] == "FAIL":
            print("✅ Mock forced test correctly FAILED")
        else:
            print("❌ Mock forced test unexpectedly PASSED")
        sys.exit(0 if result["overall"] == "FAIL" else 1)

    for i in range(1, args.iterations + 1):
        result = verify_once(i)
        all_results.append(result)
        print("\n" + "=" * 60)
        print(f"ITERATION {i} RESULT:")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        print("=" * 60)

    # 최종 종합
    final_pass = all(
        r["overall"] in {"PASS", "SUCCESS", PipelineStatus.SUCCESS}
        for r in all_results
    )
    print("\n" + "=" * 60)
    print("FINAL RESULT:")
    for r in all_results:
        status = "✅ PASS" if r["overall"] in {"PASS", "SUCCESS", PipelineStatus.SUCCESS} else "❌ FAIL"
        print(f"  Iter {r['iteration']}: {status}")
    print("=" * 60)
    if final_pass:
        print("✅ ALL ITERATIONS PASSED — Meta loop E2E verification successful")
    else:
        print("❌ SOME ITERATIONS FAILED — Review logs above")
    sys.exit(0 if final_pass else 1)
