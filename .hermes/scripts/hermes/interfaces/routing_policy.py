"""Routing Policy 계약 — 라우팅 전략 플러그인 인터페이스.

구현체는 여기에 두지 않는다. 오직 Protocol + 데이터 구조만.
구현: scripts/routing_policy_impl.py (DefaultRoutingPolicy)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Protocol, runtime_checkable


class RoutingStrategy(Enum):
    """라우팅 전략"""
    MODEL_EXPLICIT = "model_explicit"
    WEIGHTED_SCORE = "weighted_score"
    FALLBACK_CHAIN = "fallback_chain"
    COST_AWARE = "cost_aware"
    HEALTH_FIRST = "health_first"


@dataclass
class TaskConfig:
    """작업별 모델 설정"""
    preferred_model: str
    fallback_model: Optional[str] = None


@dataclass
class RoutingConfig:
    """라우팅 설정 (정책 무관 — 모든 정책이 공유)"""
    cost_threshold_per_1k: float = 0.001
    cost_priority_weight: float = 0.2
    enable_health_based_priority: bool = True
    enable_admission_queue: bool = False
    max_queue_size: int = 10
    queue_timeout_sec: float = 5.0
    retry_on_queue_full: str = "fallback"
    strategy: RoutingStrategy = RoutingStrategy.MODEL_EXPLICIT
    fallback_chain: List[str] = field(
        default_factory=lambda: ["nvidia"]
    )
    # Task별 모델 매핑
    tasks: Dict[str, TaskConfig] = field(default_factory=dict)


@dataclass
class RequestContext:
    """요청 컨텍스트 — 의도와 제약 전달"""
    requested_model: Optional[str] = None  # 명시적 모델 지정 시
    task: Optional[str] = None             # "coding", "translation" 등
    priority: str = "normal"               # "high", "normal", "low"
    budget: str = "normal"                 # "low", "normal", "high"
    latency: str = "normal"                # "fast", "normal", "slow"
    trace_id: Optional[str] = None         # 분산 추적용 ID (P2: 2026-07-29)


@runtime_checkable
class RoutingPolicy(Protocol):
    """라우팅 정책 프로토콜 — GlobalScheduler가 플러그인 방식으로 교체 가능.

    select(): 후보 프로바이더 중 최적 선택
    get_fallback_chain(): 폴백 체인 생성
    update_health(): 실시간 헬스 메트릭 반영
    mark_unhealthy() / mark_healthy(): 수동 상태 전환
    """

    def select(
        self,
        context: RequestContext,
        candidates: Dict[str, "ProviderCandidate"],
    ) -> Optional[str]:
        """후보 중 최적 프로바이더 선택"""
        ...

    def get_fallback_chain(
        self,
        from_provider: Optional[str],
        candidates: Dict[str, "ProviderCandidate"],
    ) -> List[str]:
        """폴백 체인 생성 (from_provider 맨 앞)"""
        ...

    def update_health(
        self,
        provider: str,
        error_rate: Optional[float] = None,
        p95_latency_ms: Optional[float] = None,
        consecutive_errors: Optional[int] = None,
        candidates: Optional[Dict[str, "ProviderCandidate"]] = None,
    ) -> None:
        ...

    def mark_unhealthy(self, provider: str, candidates: Dict[str, "ProviderCandidate"]) -> None:
        ...

    def mark_healthy(self, provider: str, candidates: Dict[str, "ProviderCandidate"]) -> None:
        ...

    def get_health_status(self, candidates: Dict[str, "ProviderCandidate"]) -> Dict[str, Dict]:
        ...


@dataclass
class ProviderCandidate:
    """정책 판단용 프로바이더 후보 정보 (설정 + 헬스 스냅샷)"""
    name: str
    priority: int = 50
    cost_per_1k: float = 0.0
    enabled: bool = True
    fallback_enabled: bool = True
    # 모델 리스트 (ProviderSelector에서 가져옴)
    models: List[str] = field(default_factory=list)
    # 헬스 스냅샷 (정책이 갱신)
    healthy: bool = True
    error_rate: float = 0.0
    latency_p95: float = 0.0
    consecutive_errors: int = 0


__all__ = [
    "RoutingStrategy",
    "RoutingConfig",
    "RoutingPolicy",
    "ProviderCandidate",
    "RequestContext",
    "TaskConfig",
]
