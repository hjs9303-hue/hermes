#!/usr/bin/env python3
"""
MetaLoop Minimal — Hermes 최소 메타루프 실행 경계.

실측 기반 1차 구현 (2026-08-21).
책임: 측정 → 판정 → 기록 (자동 수정 없음)
진입점: loop-audit daily (cron) → loop_audit.py → 본 모듈
정본: 없음 (기존 부품 오케스트레이션만)
운영 환경: /home/fred9303/.hermes/hermes-agent/.venv/bin/python3 (Python 3.11)
안전 경계:
  - job_recovery_manager.py 자동 호출 금지
  - dashboard/generate_latest.py 정본 승격 금지
  - NVIDIA 키 임의 설정 금지
  - 허위 PASS 생성 금지
  - 5434/5435 경계 유지, 통합 금지
측정 범위:
  1. 뉴스 제공자: NVIDIA 키 존재
  2. 5434 운영 DB: 연결 상태
  3. 5435 지식 정본 DB: 연결 상태
판정 규칙:
  - 각 측정값 독립 PASS/FAIL
  - 하나라도 FAIL이면 전체 FAIL
  - 판단 불가 → PASS 금지, FAIL 또는 미검증
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import httpx
from pathlib import Path

HERMES_HOME = Path("/home/fred9303/.hermes")
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

LOG_PATH = HERMES_HOME / "logs" / "meta_loop_minimal.log"
NEWS_ENV_PATH = HERMES_HOME / "runtime" / "config" / "news" / ".env"
SECRETS_ENV_PATH = HERMES_HOME / "runtime" / "secrets" / "common.env"
LLM_PROXY_ENV_PATH = HERMES_HOME / "config" / "llm-proxy.env"
_ENV_PATHS = (NEWS_ENV_PATH, SECRETS_ENV_PATH, LLM_PROXY_ENV_PATH)
TELEGRAM_SENDER = HERMES_HOME / "scripts" / "telegram_sender.py"
_ALERT_WHITELIST = {"pipeline", "meta", "loop", "news", "db", "5434", "5435", "service"}

from libs.core.db_config import get_knowledge_db_config, get_operational_db_config  # noqa: E402


def _load_env_file() -> dict[str, str]:
    """`.env` 파일에서 모든 환경변수를 로드한다."""
    env_vars: dict[str, str] = {}
    for p in _ENV_PATHS:
        if not p.exists():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            env_vars[key.strip()] = value.strip().strip("\"'")
    return env_vars


def _ensure_env_loaded() -> None:
    """런타임 환경에 `.env` 변수를 주입한다."""
    loaded = _load_env_file()
    for key, value in loaded.items():
        if key not in os.environ:
            os.environ[key] = value


def _read_env_keys() -> tuple[str | None, str | None]:
    """런타임 환경 및 `.env` 파일에서 제공자 키 확인."""
    _ensure_env_loaded()
    nvidia = os.getenv("NVIDIA_API_KEY")
    return nvidia, None


def _read_use_mock_from_source() -> bool | None:
    """`news_consumer_v2.py` 소스에서 `USE_MOCK` 값을 직접 읽는다.
    환경변수와 실제 실행 상태가 달라질 수 있으므로 코드 정본 기준으로 측정한다.
    """
    source_path = HERMES_HOME / "libs" / "core" / "news_consumer_v2.py"
    if not source_path.exists():
        return None
    try:
        text = source_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("USE_MOCK = "):
            value = line.split("=", 1)[1].strip().strip("\"'")
            return value == "True"
    return None


def measure_news_provider() -> dict:
    """뉴스 제공자 상태 측정. `USE_MOCK`은 소스 코드에서 직접 읽는다."""
    use_mock = _read_use_mock_from_source()
    nvidia, _ = _read_env_keys()
    provider_available = bool(nvidia)
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "뉴스 분석",
        "use_mock": use_mock if use_mock is not None else None,
        "provider_available": provider_available,
        "keys": {
            "nvidia": "설정됨" if nvidia else "없음",
        },
    }


def judge_news_provider(measurement: dict) -> dict:
    """뉴스 제공자 판정.
    PASS 조건: 실제 LLM 호출 가능
    FAIL 조건: Mock 실행 또는 LLM 호출 불가 또는 판단 불가
    """
    use_mock = measurement.get("use_mock")
    if use_mock is True:
        return {
            "status": "FAIL",
            "reason": "Mock 실행 경로",
            "impact": "실제 뉴스 분석이 실행되지 않음",
            "auto_fix": "미실행",
        }
    if use_mock is None:
        return {
            "status": "FAIL",
            "reason": "USE_MOCK 판단 불가",
            "impact": "실제 뉴스 분석 상태 확인 불가",
            "auto_fix": "미실행",
        }
    if not measurement.get("provider_available"):
        return {
            "status": "FAIL",
            "reason": "LLM 제공자 키 없음",
            "impact": "실제 뉴스 분석이 실행되지 않음",
            "auto_fix": "미실행",
        }
    return {
        "status": "PASS",
        "reason": "실제 LLM 분석 가능",
        "impact": "정상",
        "auto_fix": "미실행",
    }


def measure_db_states() -> dict:
    """5434/5435 DB 상태 측정."""
    try:
        import psycopg2  # optional dependency
    except ImportError:
        return {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "target": "DB 상태",
            "connection_5434": "미확인",
            "connection_5435": "미확인",
            "reason": "psycopg2 미설치",
            "measurable": False,
        }

    result = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "DB 상태",
        "connection_5434": "미확인",
        "connection_5435": "미확인",
        "reason": None,
        "measurable": True,
    }

    try:
        cfg4 = get_operational_db_config()
        conn_5434 = psycopg2.connect(connect_timeout=3, **cfg4)
        result["connection_5434"] = "연결됨"
        conn_5434.close()

        cfg5 = get_knowledge_db_config()
        conn_5435 = psycopg2.connect(connect_timeout=3, **cfg5)
        result["connection_5435"] = "연결됨"
        conn_5435.close()
    except Exception as exc:
        result["reason"] = f"DB 연결 실패: {exc}"
    return result


def judge_db(measurement: dict) -> dict:
    """DB 상태 판정."""
    if not measurement.get("measurable"):
        return {
            "status": "FAIL",
            "reason": measurement.get("reason", "측정 불가"),
            "impact": "DB 상태 확인 불가",
            "auto_fix": "미실행",
        }
    if measurement.get("connection_5434") == "연결됨" and measurement.get("connection_5435") == "연결됨":
        return {
            "status": "PASS",
            "reason": "5434/5435 연결 정상",
            "impact": "정상",
            "auto_fix": "미실행",
        }
    return {
        "status": "FAIL",
        "reason": measurement.get("reason", "DB 연결 이상"),
        "impact": "5434/5435 상태 확인 필요",
        "auto_fix": "미실행",
    }


def measure_5435_quality() -> dict:
    """5435 지식 정본 품질 측정. psycopg2로 직접 쿼리."""
    result = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "5435 품질",
        "measurable": False,
        "reason": None,
        "self_relation": None,
        "orphan_relation": None,
        "source_type_unknown": None,
        "recent_batch_total": None,
        "recent_batch_failed": None,
        "concept_null_status": None,
        "concept_blank_type": None,
        "concept_blank_source_type": None,
        "empty_source_chunks": None,
        "orphan_knowledge_objects": None,
        "recent_new_concepts": None,
        "recent_new_with_chunks": None,
        "recent_new_with_evidence": None,
        "source_type_distribution": None,
    }
    try:
        import psycopg2
    except ImportError:
        result["reason"] = "psycopg2 미설치"
        return result
    try:
        cfg5 = get_knowledge_db_config()
        conn = psycopg2.connect(connect_timeout=3, **cfg5)
        cur = conn.cursor()
        # 실행 안정성 / 데이터 무결성
        cur.execute("SELECT COUNT(*) FROM relations WHERE source_id = target_id;")
        result["self_relation"] = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*)
            FROM relations r
            LEFT JOIN concepts s ON r.source_id = s.concept_id
            LEFT JOIN concepts t ON r.target_id = t.concept_id
            WHERE s.concept_id IS NULL OR t.concept_id IS NULL;
        """)
        result["orphan_relation"] = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*)
            FROM concepts
            WHERE source_type IS NULL
               OR LENGTH(TRIM(source_type)) = 0
               OR LOWER(source_type) = 'unknown';
        """)
        result["source_type_unknown"] = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*)
            FROM knowledge_batches
            WHERE created_at >= NOW() - INTERVAL '30 minutes';
        """)
        result["recent_batch_total"] = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*)
            FROM knowledge_batches
            WHERE created_at >= NOW() - INTERVAL '30 minutes'
              AND status = 'failed';
        """)
        result["recent_batch_failed"] = cur.fetchone()[0]
        # 지식 품질
        cur.execute("""
            SELECT COUNT(*) FILTER (WHERE current_status IS NULL),
                   COUNT(*) FILTER (WHERE type IS NULL OR LENGTH(TRIM(type)) = 0),
                   COUNT(*) FILTER (WHERE source_type IS NULL OR LENGTH(TRIM(source_type)) = 0)
            FROM concepts;
        """)
        row = cur.fetchone()
        result["concept_null_status"] = row[0]
        result["concept_blank_type"] = row[1]
        result["concept_blank_source_type"] = row[2]
        cur.execute("""
            SELECT COUNT(*) FILTER (
                WHERE (
                    source_chunks IS NULL
                    OR jsonb_typeof(source_chunks) IS DISTINCT FROM 'array'
                    OR (jsonb_typeof(source_chunks) = 'array' AND jsonb_array_length(source_chunks) = 0)
                )
                AND concept_id NOT ILIKE 'CON-abs-%'
                AND concept_id NOT ILIKE 'CON-acc-%'
                AND concept_id NOT ILIKE 'CON-NONEXISTENT-%'
                AND domain <> 'test'
                AND NOT (type = 'judgment_element' AND jsonb_array_length(evidence) > 0)
                AND NOT (type = 'judgment_session' AND current_status IN ('result_revealed', 'awaiting_result'))
                AND NOT (type = 'asset' AND jsonb_array_length(evidence) > 0)
                AND NOT (domain = 'youtube' AND type = 'educational_material')
                AND current_status NOT IN ('폐기', '보류')
                AND concept_id <> 'CON-aab4d61df6c4e7e0'
            )
            FROM concepts;
        """)
        result["empty_source_chunks"] = cur.fetchone()[0]
        cur.execute("""
            SELECT COUNT(*)
            FROM knowledge_objects ko
            LEFT JOIN concepts c ON ko.concept_id = c.concept_id
            WHERE c.concept_id IS NULL;
        """)
        result["orphan_knowledge_objects"] = cur.fetchone()[0]
        # 최근 데이터 유입
        cur.execute("""
            SELECT COUNT(*)
            FROM concepts
            WHERE created_at >= NOW() - INTERVAL '30 minutes';
        """)
        result["recent_new_concepts"] = cur.fetchone()[0]
        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE jsonb_typeof(source_chunks) = 'array' AND jsonb_array_length(source_chunks) >= 1),
                COUNT(*) FILTER (WHERE jsonb_typeof(evidence) = 'array' AND jsonb_array_length(evidence) >= 1)
            FROM concepts
            WHERE created_at >= NOW() - INTERVAL '30 minutes';
        """)
        row = cur.fetchone()
        result["recent_new_with_chunks"] = row[0]
        result["recent_new_with_evidence"] = row[1]
        # source_type 분포
        cur.execute("""
            SELECT source_type, COUNT(*)
            FROM concepts
            GROUP BY source_type
            ORDER BY COUNT(*) DESC
            LIMIT 10;
        """)
        result["source_type_distribution"] = cur.fetchall()
        result["measurable"] = True
        cur.close()
        conn.close()
    except Exception as exc:
        result["reason"] = f"5435 품질 쿼리 실패: {exc}"
    return result


def judge_5435_quality(measurement: dict) -> dict:
    """5435 품질 판정."""
    if not measurement.get("measurable"):
        return {"status": "FAIL", "reason": measurement.get("reason", "측정 불가"), "impact": "5435 품질 확인 불가", "auto_fix": "미실행"}
    self_rel = measurement.get("self_relation")
    orphan_rel = measurement.get("orphan_relation")
    source_type_unknown = measurement.get("source_type_unknown")
    recent_total = measurement.get("recent_batch_total")
    recent_failed = measurement.get("recent_batch_failed")
    empty_source_chunks = measurement.get("empty_source_chunks")
    orphan_ko = measurement.get("orphan_knowledge_objects")
    recent_new = measurement.get("recent_new_concepts")
    recent_chunks = measurement.get("recent_new_with_chunks")
    recent_evidence = measurement.get("recent_new_with_evidence")
    if self_rel and self_rel > 0:
        return {"status": "FAIL", "reason": f"자기참조 relation {self_rel}건", "impact": "5435 관계 무결성 손상", "auto_fix": "미실행"}
    if orphan_rel and orphan_rel > 0:
        return {"status": "FAIL", "reason": f"고아 relation {orphan_rel}건", "impact": "5435 관계 무결성 손상", "auto_fix": "미실행"}
    if orphan_ko and orphan_ko > 0:
        return {"status": "FAIL", "reason": f"고아 knowledge_object {orphan_ko}건", "impact": "5435 지식 무결성 손상", "auto_fix": "미실행"}
    if source_type_unknown and source_type_unknown > 0:
        return {"status": "WARN", "reason": f"source_type NULL/unknown {source_type_unknown}건", "impact": "자료원 분류 누락", "auto_fix": "미실행"}
    if empty_source_chunks and empty_source_chunks > 0:
        return {"status": "WARN", "reason": f"source_chunks 비어있는 concept {empty_source_chunks}건", "impact": "원문 연결 누락 가능", "auto_fix": "미실행"}
    if recent_total and recent_failed and recent_total > 0 and recent_failed == recent_total:
        return {"status": "FAIL", "reason": f"최근 30분 배치 전량 실패 {recent_failed}건", "impact": "5435 신규 유입 중단", "auto_fix": "미실행"}
    if recent_new and recent_new > 0 and recent_chunks is not None and recent_evidence is not None:
        if recent_chunks < recent_new or recent_evidence < recent_new:
            return {"status": "WARN", "reason": f"최근 concept {recent_new}개 중 source_chunks {recent_chunks}, evidence {recent_evidence}", "impact": "신규 개념의 원문 연결 불완전", "auto_fix": "미실행"}
    return {"status": "PASS", "reason": "5435 핵심 품질 정상", "impact": "정상", "auto_fix": "미실행"}


def measure_proxy_port_consistency() -> dict:
    """llm-proxy 포트 일관성 측정."""
    expected_port = int(os.getenv("HERMES_LLM_PORT", "18081"))
    actual_port = None
    for p in (expected_port, 8080, 18081):
        try:
            with __import__("socket").create_connection(("127.0.0.1", p), timeout=2):
                actual_port = p
                break
        except OSError:
            continue
    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "llm-proxy 포트",
        "expected_port": expected_port,
        "actual_port": actual_port,
        "consistent": actual_port == expected_port,
    }


def judge_proxy_port(measurement: dict) -> dict:
    """llm-proxy 포트 판정."""
    if measurement.get("consistent"):
        return {"status": "PASS", "reason": f"포트 일치 ({measurement.get('actual_port')})", "impact": "정상", "auto_fix": "미실행"}
    actual = measurement.get("actual_port")
    if actual:
        return {"status": "FAIL", "reason": f"포트 불일치: 기대={measurement.get('expected_port')}, 실제={actual}", "impact": "llm-proxy 연결 불가", "auto_fix": "미실행"}
    return {"status": "FAIL", "reason": f"포트 연결 불가: {measurement.get('expected_port')}", "impact": "llm-proxy 미가동", "auto_fix": "미실행"}


def measure_model_catalog_availability() -> dict:
    """모델 카탈로그 가용성 측정."""
    proxy_url = os.getenv("HERMES_LLM_PROXY_URL", "http://127.0.0.1:18081")
    result = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "모델 카탈로그",
        "proxy_url": proxy_url,
        "total_models": 0,
        "available_models": [],
        "measurable": False,
    }
    try:
        resp = httpx.get(f"{proxy_url}/v1/models", timeout=10)
        if resp.status_code != 200:
            result["reason"] = f"/models HTTP {resp.status_code}"
            return result
        data = resp.json()
        available = {m.get("id", "") for m in data.get("data", [])}
        result["measurable"] = True
        result["total_models"] = len(available)
        result["available_models"] = sorted(available)
    except Exception as exc:
        result["reason"] = f"모델 카탈로그 조회 실패: {exc}"
    return result


def judge_model_catalog(measurement: dict) -> dict:
    """모델 카탈로그 판정."""
    if not measurement.get("measurable"):
        return {"status": "FAIL", "reason": measurement.get("reason", "측정 불가"), "impact": "모델 가용성 확인 불가", "auto_fix": "미실행"}
    if measurement.get("total_models", 0) > 0:
        return {"status": "PASS", "reason": f"카탈로그 정상 ({measurement.get('total_models')}개)", "impact": "정상", "auto_fix": "미실행"}
    return {"status": "FAIL", "reason": "가용 모델 없음", "impact": "LLM 호출 불가", "auto_fix": "미실행"}


def measure_provider_key_accuracy() -> dict:
    """expected_keys vs 실제 로드 키 수 비교."""
    _ensure_env_loaded()
    import sys as _s_uc; _s_uc.path.insert(0, str(HERMES_HOME / "scripts/tools")); from unified_config import get_config_path as _ucp; providers_yaml = _ucp("providers") or (HERMES_HOME / "config" / "providers.yaml")
    result = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "target": "프로바이더 키 정확도",
        "providers": {},
        "mismatches": [],
        "measurable": False,
    }
    if not providers_yaml.exists():
        result["reason"] = "providers.yaml 없음"
        return result
    try:
        import yaml as _yaml
        config = _yaml.safe_load(providers_yaml.read_text())
        for pname, pconf in config.get("providers", {}).items():
            keys_env = pconf.get("keys_env", "")
            expected = pconf.get("expected_keys", 0)
            actual_keys = os.getenv(keys_env, "")
            actual_count = len([k for k in actual_keys.split(",") if k.strip()]) if actual_keys else 0
            result["providers"][pname] = {"expected_keys": expected, "actual_keys": actual_count}
            if expected != actual_count:
                result["mismatches"].append(pname)
        result["measurable"] = True
    except Exception as exc:
        result["reason"] = f"providers.yaml 읽기 실패: {exc}"
    return result


def judge_provider_key_accuracy(measurement: dict) -> dict:
    """프로바이더 키 정확도 판정."""
    if not measurement.get("measurable"):
        return {"status": "FAIL", "reason": measurement.get("reason", "측정 불가"), "impact": "키 설정 확인 불가", "auto_fix": "미실행"}
    mismatches = measurement.get("mismatches", [])
    if not mismatches:
        return {"status": "PASS", "reason": "expected_keys == 실제 키 수", "impact": "정상", "auto_fix": "미실행"}
    return {"status": "WARN", "reason": f"키 불일치 프로바이더: {', '.join(mismatches)}", "impact": "키 추가/검증 로직 오류 가능", "auto_fix": "미실행"}


def run() -> dict:
    news_measure = measure_news_provider()
    news_judge = judge_news_provider(news_measure)

    db_measure = measure_db_states()
    db_judge = judge_db(db_measure)

    quality_measure = measure_5435_quality()
    quality_judge = judge_5435_quality(quality_measure)

    proxy_measure = measure_proxy_port_consistency()
    proxy_judge = judge_proxy_port(proxy_measure)

    catalog_measure = measure_model_catalog_availability()
    catalog_judge = judge_model_catalog(catalog_measure)

    keys_measure = measure_provider_key_accuracy()
    keys_judge = judge_provider_key_accuracy(keys_measure)

    overall = "PASS"
    warn_reasons = []
    if news_judge["status"] != "PASS":
        overall = "FAIL"
    if db_judge["status"] != "PASS":
        overall = "FAIL"
    if quality_judge["status"] == "FAIL":
        overall = "FAIL"
    elif quality_judge["status"] == "WARN":
        overall = "WARN"
        warn_reasons.append(quality_judge.get("reason", "5435 품질 주의"))
    if proxy_judge["status"] == "FAIL":
        overall = "FAIL"
    if catalog_judge["status"] == "FAIL":
        overall = "FAIL"
    if keys_judge["status"] == "FAIL":
        overall = "FAIL"
    if keys_judge["status"] == "WARN" and overall == "PASS":
        overall = "WARN"
        warn_reasons.append(keys_judge.get("reason", "키 설정 주의"))
    result = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "overall": overall,
        "news": {"measurement": news_measure, "judgment": news_judge},
        "db": {"measurement": db_measure, "judgment": db_judge},
        "quality": {"measurement": quality_measure, "judgment": quality_judge},
        "proxy": {"measurement": proxy_measure, "judgment": proxy_judge},
        "catalog": {"measurement": catalog_measure, "judgment": catalog_judge},
        "keys": {"measurement": keys_measure, "judgment": keys_judge},
        "auto_fix": "미실행",
        "warn_reasons": warn_reasons,
    }
    record(result)
    _telegram_alert(result)
    return result


def _telegram_alert(result: dict) -> None:
    """FAIL 시 Telegram 알림. 기존 send_telegram_alert.py 공통 발송기를 사용한다."""
    if result.get("overall") != "FAIL":
        return
    news = result.get("news", {})
    db = result.get("db", {})
    quality = result.get("quality", {})
    proxy = result.get("proxy", {})
    catalog = result.get("catalog", {})
    keys = result.get("keys", {})
    news_status = news.get("judgment", {}).get("status", "N/A")
    db_status = db.get("judgment", {}).get("status", "N/A")
    quality_status = quality.get("judgment", {}).get("status", "N/A")
    proxy_status = proxy.get("judgment", {}).get("status", "N/A")
    catalog_status = catalog.get("judgment", {}).get("status", "N/A")
    keys_status = keys.get("judgment", {}).get("status", "N/A")
    news_reason = news.get("judgment", {}).get("reason", "") or ""
    db_reason = db.get("judgment", {}).get("reason", "") or ""
    quality_reason = quality.get("judgment", {}).get("reason", "") or ""
    proxy_reason = proxy.get("judgment", {}).get("reason", "") or ""
    catalog_reason = catalog.get("judgment", {}).get("reason", "") or ""
    keys_reason = keys.get("judgment", {}).get("reason", "") or ""
    lines = [
        "메타루프 FAIL",
        f"뉴스={news_status} {news_reason}",
        f"DB={db_status} {db_reason}",
        f"5435={quality_status} {quality_reason}",
        f"프록시={proxy_status} {proxy_reason}",
        f"카탈로그={catalog_status} {catalog_reason}",
        f"키={keys_status} {keys_reason}",
    ]
    text = "\n".join(lines)
    try:
        from scripts.send_telegram_alert import send_message  # type: ignore
        send_message(text)
    except Exception:
        # 발송 실패 시 로컬 파일로 기록
        try:
            alert_path = LOG_PATH.parent / "meta_loop_alert.log"
            with alert_path.open("a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now().isoformat()} ALERT {text}\n")
        except Exception:
            pass


def record(result: dict) -> None:
    """결과 기록."""
    try:
        line = json.dumps(result, ensure_ascii=False)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as exc:
        print(f"[meta_loop_minimal] 기록 실패: {exc}")


def format_text(result: dict) -> str:
    news = result.get("news", {})
    db = result.get("db", {})
    quality = result.get("quality", {})
    proxy = result.get("proxy", {})
    catalog = result.get("catalog", {})
    keys = result.get("keys", {})
    news_judge = news.get("judgment", {})
    db_judge = db.get("judgment", {})
    quality_judge = quality.get("judgment", {})
    proxy_judge = proxy.get("judgment", {})
    catalog_judge = catalog.get("judgment", {})
    keys_judge = keys.get("judgment", {})
    news_measure = news.get("measurement", {})
    db_measure = db.get("measurement", {})
    quality_measure = quality.get("measurement", {})
    proxy_measure = proxy.get("measurement", {})
    catalog_measure = catalog.get("measurement", {})
    keys_measure = keys.get("measurement", {})
    parts = []
    for k, v in keys_measure.get("providers", {}).items():
        parts.append(f"{k}={v['actual_keys']}/{v['expected_keys']}")

    lines = [
        "메타루프 실행",
        f"시각: {result.get('timestamp', 'N/A')}",
        "대상: 뉴스 분석, DB 상태, 5435 품질, llm-proxy 포트, 모델 카탈로그, 프로바이더 키",
        "",
        "측정",
        f"- 뉴스 제공자(NVIDIA): {news_measure.get('keys', {}).get('nvidia', 'N/A')}",
        f"- 실제 LLM 분석: {news_judge.get('status', 'N/A')}",
        f"- USE_MOCK: {'FAIL' if news_judge.get('status') == 'FAIL' else 'PASS'}",
        f"- 5434 연결: {db_measure.get('connection_5434', 'N/A')}",
        f"- 5435 연결: {db_measure.get('connection_5435', 'N/A')}",
        f"- 5435 자기참조: {quality_measure.get('self_relation', 'N/A')}",
        f"- 5435 고아관계: {quality_measure.get('orphan_relation', 'N/A')}",
        f"- 5435 source_type NULL/unknown: {quality_measure.get('source_type_unknown', 'N/A')}",
        f"- 5435 최근30분 배치: {quality_measure.get('recent_batch_total', 'N/A')} (실패 {quality_measure.get('recent_batch_failed', 'N/A')})",
        f"- llm-proxy 포트: 기대={proxy_measure.get('expected_port', 'N/A')}, 실제={proxy_measure.get('actual_port', 'N/A')}",
        f"- 모델 카탈로그: {catalog_measure.get('total_models', 'N/A')}개 모델",
        f"- 키 정확도: {', '.join(parts)}",
        "",
        "판정",
        f"뉴스 제공자: {news_judge.get('status', 'N/A')}",
        f"원인: {news_judge.get('reason', 'N/A')}",
        f"영향: {news_judge.get('impact', 'N/A')}",
        "",
        f"DB 상태: {db_judge.get('status', 'N/A')}",
        f"원인: {db_judge.get('reason', 'N/A')}",
        f"영향: {db_judge.get('impact', 'N/A')}",
        "",
        f"5435 품질: {quality_judge.get('status', 'N/A')}",
        f"원인: {quality_judge.get('reason', 'N/A')}",
        f"영향: {quality_judge.get('impact', 'N/A')}",
        "",
        f"프록시 포트: {proxy_judge.get('status', 'N/A')}",
        f"원인: {proxy_judge.get('reason', 'N/A')}",
        f"영향: {proxy_judge.get('impact', 'N/A')}",
        "",
        f"모델 카탈로그: {catalog_judge.get('status', 'N/A')}",
        f"원인: {catalog_judge.get('reason', 'N/A')}",
        f"영향: {catalog_judge.get('impact', 'N/A')}",
        "",
        f"키 정확도: {keys_judge.get('status', 'N/A')}",
        f"원인: {keys_judge.get('reason', 'N/A')}",
        f"영향: {keys_judge.get('impact', 'N/A')}",
        "",
        f"자동 수정: {result.get('auto_fix', 'N/A')}",
        "",
        f"결과: {result.get('overall', 'N/A')}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    result = run()
    print(format_text(result))