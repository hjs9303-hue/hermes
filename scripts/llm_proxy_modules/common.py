#!/usr/bin/env python3
"""
Hermes Nvidia 작업 프록시 — 5년 유지 최소 구현
- 단일 파일, 의존성 명시
- Nvidia 작업 영역 전용: 뉴스/OCR/반복 크론/대량 처리
- 6개 핵심 봇의 Nous 직접 호출 경로와 분리됨
- 실제 키 인증 health check
- /metrics: error_count, key_status, fallback_count
"""

import os, sys, json, time, logging, hashlib, re, threading, uuid, signal
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime
import asyncio
from pathlib import Path
from typing import Optional, Dict, List

# 외부 의존성 (필수)
import yaml
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response
import uvicorn
import httpx
from prometheus_client import Counter, Gauge, Histogram, generate_latest, REGISTRY
from libs.core.event_ledger import record_event

# 정본 경로 (hermes_canonical_paths 모듈에서 가져옴)
from hermes_canonical_paths import (
    HERMES_HOME,
    LLM_PROXY_ENV,
    PROVIDERS_YAML,
    CHANGE_LOG,
    CONFIG_PATH,
    ENV_PATH,
    AUTH_JSON,
)
import llm_proxy_health_store as health_store
from llm_model_outcomes import record_model_outcome

# The direct Nous workers and this proxy must publish to one circuit-breaker
# ledger. Keep the proxy executable standalone by adding the local agent root.
_AGENT_ROOT = HERMES_HOME / "hermes-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))
from hermes_cli.model_health_registry import clear as shared_health_clear
from hermes_cli.model_health_registry import quarantine as shared_health_quarantine

REQUEST_TIMEOUT = 180
# The request budget is shared across candidates. One network attempt per
# candidate lets a failed primary hand the remaining budget to a distinct,
# healthy fallback instead of spending it on the same outage twice.
MAX_RETRIES = 1
BASE_DELAY = 2.0

# ── 키 단위 서킷 브레이커 (2026-12-11) ────────────────────────────────────────
# NVIDIA 키 10개를 라운드로빈으로 쓰는 구조에서, 특정 키가 503/504/429/타임아웃을
# 내면 그 키만 즉시 격리하고 나머지 정상 키로 같은 모델을 바로 다시 시도한다.
# 모델을 격리하는 것은 남은 키가 하나도 없을 때만 한다 (기존에는 키 하나의 503이
# 모델 전체를 180초 격리시켜 멀쩡한 키까지 함께 막혔다).
KEY_COOLDOWN_SECONDS = float(os.getenv("HERMES_KEY_COOLDOWN_SECONDS", "60"))
KEY_MAX_FAILOVER = int(os.getenv("HERMES_KEY_MAX_FAILOVER", "10"))
# 반열림(half-open) 프로브: 모든 키가 열려 있을 때 이 시간이 지나면 가장 빨리
# 풀리는 키 하나로만 조심스럽게 다시 확인한다.
KEY_HALF_OPEN_SECONDS = float(os.getenv("HERMES_KEY_HALF_OPEN_SECONDS", "15"))

# Central concurrency control — threading Semaphore (no asyncio conflict)
# NOTE: MAX_CONCURRENT should match or exceed the number of API keys for full utilization
MAX_CONCURRENT = 10  # Updated to allow parallel use of all 10 NVIDIA API keys
LANE_ALIASES = {"urgent": "interactive", "bulk": "background"}


def canonical_lane(lane: str) -> str:
    """Keep the public workload names compatible while admitting two lanes."""
    return LANE_ALIASES.get(lane, lane)


class RequestAdmission:
    """Bounded, cancellable admission; keep capacity for interactive fallback."""

    def __init__(self, limit=10, reserved=2, max_waiting=100, wait_seconds=30,
                 background_token_budget=60000, interactive_token_budget=160000,
                 urgent_token_budget=240000, lane_token_budgets=None):
        self.limit = limit
        self.reserved = min(reserved, max(0, limit - 1))
        self.max_waiting = max_waiting
        self.wait_seconds = wait_seconds
        self.background_token_budget = background_token_budget
        self.interactive_token_budget = interactive_token_budget
        self.lane_token_budgets = {
            "interactive": interactive_token_budget,
            "background": background_token_budget,
        }
        # Accept the old four-lane configuration during migration, but fold it
        # into the two actual resource pools.  The canonical two-lane values
        # always win so stale urgent/bulk entries cannot create hidden pools.
        for name, value in (lane_token_budgets or {}).items():
            canonical = canonical_lane(str(name))
            if canonical in self.lane_token_budgets and str(name) not in {"urgent", "bulk"}:
                self.lane_token_budgets[canonical] = int(value)
        self.active = 0
        self.background = 0
        self.tokens_in_flight = {"background": 0, "interactive": 0}
        self.waiters = []
        self.condition = asyncio.Condition()

    @asynccontextmanager
    async def slot(self, interactive=False, estimated_tokens=0, lane=None):
        lane = canonical_lane(lane or ("interactive" if interactive else "background"))
        if lane not in self.lane_token_budgets:
            lane = "interactive" if interactive else "background"
        interactive = lane == "interactive"
        budget = self.lane_token_budgets[lane]
        accounting_lane = "interactive" if interactive else "background"
        if estimated_tokens > budget:
            raise HTTPException(413, f"{lane} request exceeds token budget", headers={"X-Hermes-Token-Budget": str(budget)})
        ticket = object()
        acquired = False
        async with self.condition:
            if len(self.waiters) >= self.max_waiting:
                raise HTTPException(503, "proxy queue full", headers={"Retry-After": "5"})
            self.waiters.append((ticket, lane))
            def ready():
                eligible = [t for t, queued_lane in self.waiters if queued_lane == lane]
                return (eligible and eligible[0] is ticket and self.active < self.limit
                        and (interactive or self.background < self.limit - self.reserved)
                        and self.tokens_in_flight[accounting_lane] + estimated_tokens <= budget)
            try:
                await asyncio.wait_for(self.condition.wait_for(ready), self.wait_seconds)
                self.active += 1
                self.background += int(not interactive)
                self.tokens_in_flight[accounting_lane] += estimated_tokens
                acquired = True
            except TimeoutError:
                raise HTTPException(503, "proxy queue timeout", headers={"Retry-After": "5"})
            finally:
                self.waiters = [(t, u) for t, u in self.waiters if t is not ticket]
                self.condition.notify_all()
        try:
            yield
        finally:
            if acquired:
                async with self.condition:
                    self.active -= 1
                    self.background -= int(not interactive)
                    self.tokens_in_flight[accounting_lane] = max(0, self.tokens_in_flight[accounting_lane] - estimated_tokens)
                    self.condition.notify_all()


ADMISSION = RequestAdmission()
PROXY_POLICY = {}
MAX_PER_KEY = int(PROXY_POLICY.get("max_concurrent_per_key", 4)) if isinstance(PROXY_POLICY, dict) else 4
SHUTTING_DOWN = False
_PREVIOUS_SIGNAL_HANDLERS = {}


def _handle_shutdown_signal(signum, frame):
    """Mark shutdown before Uvicorn begins cancelling request tasks."""
    global SHUTTING_DOWN
    SHUTTING_DOWN = True
    log.warning("shutdown signal received; new requests will be rejected")
    previous = _PREVIOUS_SIGNAL_HANDLERS.get(signum)
    if callable(previous) and previous is not _handle_shutdown_signal:
        previous(signum, frame)



# Metrics
REQUESTS_TOTAL = Counter(
    "hermes_proxy_requests_total",
    "Total requests by provider and status",
    ["provider", "status"],
)
REQUEST_LATENCY = Histogram(
    "hermes_proxy_request_latency_seconds",
    "Request latency in seconds",
    ["provider"],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0],
)
KEY_STATUS = Gauge(
    "hermes_proxy_key_status",
    "Key health: 1=healthy, 0=disabled",
    ["provider", "key_prefix"],
)
FALLBACK_COUNT = Counter(
    "hermes_proxy_fallback_total",
    "Fallback events by from_provider -> to_provider",
    ["from_provider", "to_provider"],
)
# KEY별 사용량 추적 (운영 관측성: 10-key pool 실제 분산 확인용)
REQUESTS_BY_KEY = Counter(
    "hermes_proxy_requests_by_key_total",
    "Requests served by each API key (success/fail/429)",
    ["provider", "key_prefix", "status"],
)
PROVIDER_HEALTH = Gauge(
    "hermes_proxy_provider_health",
    "Provider health: 1=healthy, 0=disabled",
    ["provider"],
)
MODEL_QUARANTINE = Gauge(
    "hermes_proxy_model_quarantine",
    "Model quarantine: 1=quarantined, 0=available",
    ["provider", "model"],
)

# 로깅
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("llm_proxy")

def log_change(event: str, detail: str):
    try:
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, "detail": detail}
        with open(CHANGE_LOG, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        log.warning("change_log write failed: %s", e)



providers_state: Dict = {}
routing_config: Dict = {}
