#!/usr/bin/env python3
"""Strict distinction between test evidence and live operational evidence."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


REQUIRED_OPERATIONAL_FIELDS = (
    "kind",
    "observed_at",
    "service_active",
    "worker_count",
    "telegram_api_ok",
    "real_response_ok",
)


def evaluate(verification: Any, *, max_age_seconds: int = 900) -> dict[str, Any]:
    """Return an operational verdict; test/document results never qualify."""
    if not isinstance(verification, dict):
        return {"ok": False, "status": "NOT_OPERATIONALLY_VERIFIED", "reasons": [
            "검증 결과가 운영 증거 객체가 아님"
        ]}

    missing = [key for key in REQUIRED_OPERATIONAL_FIELDS if key not in verification]
    reasons: list[str] = []
    if missing:
        reasons.append(f"운영 증거 필드 누락: {', '.join(missing)}")
    if verification.get("kind") != "operational":
        reasons.append("문서/테스트 결과는 운영 검증으로 승격할 수 없음")
    if verification.get("service_active") is not True:
        reasons.append("실행 중인 서비스 증거 없음")
    if verification.get("worker_count") != 7:
        reasons.append("7개 워커 유지 증거 없음")
    if verification.get("telegram_api_ok") is not True:
        reasons.append("Telegram API 연결 증거 없음")
    if verification.get("real_response_ok") is not True:
        reasons.append("실제 응답 증거 없음")

    observed_at = verification.get("observed_at")
    if observed_at:
        try:
            stamp = datetime.fromisoformat(str(observed_at).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - stamp).total_seconds()
            if age > max_age_seconds:
                reasons.append(f"운영 증거가 오래됨: {int(age)}초")
            if age < -60:
                reasons.append("운영 증거 시각이 현재보다 미래임")
        except ValueError:
            reasons.append("observed_at 형식 오류")

    return {
        "schema": "hermes.operational-verdict.v1",
        "ok": not reasons,
        "status": "OPERATIONAL_PASS" if not reasons else "NOT_OPERATIONALLY_VERIFIED",
        "missing": missing,
        "reasons": reasons,
    }


if __name__ == "__main__":
    print("이 모듈은 운영 증거 객체를 호출부에서 evaluate()로 검증합니다.")
