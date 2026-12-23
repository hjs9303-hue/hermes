"""Deterministic, read-only helpers for user-visible runtime status."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Mapping


@dataclass(frozen=True)
class QueueEstimate:
    pending: int
    throughput_per_hour: int

    @property
    def minutes(self) -> int | None:
        if self.pending <= 0:
            return 0
        if self.throughput_per_hour <= 0:
            return None
        return ceil(self.pending * 60 / self.throughput_per_hour)

    @property
    def label(self) -> str:
        minutes = self.minutes
        if minutes is None:
            return "처리량 집계 중"
        if minutes <= 1:
            return "1분 이내"
        if minutes < 60:
            return f"약 {minutes}분"
        return f"약 {minutes // 60}시간 {minutes % 60}분"


def estimate_queue(counts: Mapping[str, int], throughput_per_hour: int) -> QueueEstimate:
    pending = sum(max(0, int(counts.get(key, 0) or 0)) for key in ("PENDING", "RETRY", "PROCESSING"))
    return QueueEstimate(pending=pending, throughput_per_hour=max(0, int(throughput_per_hour or 0)))


def operational_verdict(*, gateway_ok: bool, services_ok: bool, telegram_ok: bool, queue_delayed: bool) -> tuple[str, str]:
    if gateway_ok and services_ok and telegram_ok and not queue_delayed:
        return "PASS", "실제 운영 기준 통과"
    if gateway_ok and any((gateway_ok, services_ok, telegram_ok)):
        return "WARNING", "운영 중이지만 확인이 필요한 항목 있음"
    return "FAIL", "실제 운영 기준 미통과"


def compact_messages(messages: list[dict], *, keep_recent: int = 24) -> list[dict]:
    """Deterministic last-resort transcript bound; semantic compression stays first."""
    if len(messages) <= keep_recent:
        return messages
    system = [item for item in messages if item.get("role") == "system"][:1]
    recent = messages[-max(1, keep_recent):]
    return system + [item for item in recent if item not in system]
