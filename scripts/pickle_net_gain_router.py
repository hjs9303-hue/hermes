"""Pickle-First Net-Gain AI Router (Python 3 stdlib only, zero dependencies).

ENV=0 or PICKLE_ROUTING_V1=0 triggers instant rollback to pickle_direct.
Local path: [미확인]
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Mapping, Optional, Sequence


class Route(str, Enum):
    ZERO_TOKEN = "zero_token"
    PICKLE_DIRECT = "pickle_direct"
    GEMINI_RESEARCH = "gemini_research"
    CODEX_CODEPACK = "codex_codepack"
    JOINT_AUDIT = "joint_audit"


@dataclass(frozen=True)
class CostEstimate:
    direct_cost: float
    request_cost: float = 0.0
    external_cost: float = 0.0
    wait_cost: float = 0.0
    harvest_cost: float = 0.0
    review_cost: float = 0.0
    fix_cost: float = 0.0
    apply_cost: float = 0.0

    @property
    def delegation_cost(self) -> float:
        return (
            self.request_cost
            + self.external_cost
            + self.wait_cost
            + self.harvest_cost
            + self.review_cost
            + self.fix_cost
            + self.apply_cost
        )

    @property
    def net_gain(self) -> float:
        return self.direct_cost - self.delegation_cost


@dataclass(frozen=True)
class RouteRequest:
    task_id: str
    task_type: str  # "recipe" | "simple" | "research" | "codepack" | "structural"
    summary: str
    costs: CostEstimate
    has_reusable_recipe: bool = False
    is_high_risk_structural: bool = False
    source_sha: Optional[str] = None
    acceptance_criteria: Optional[Sequence[str]] = None
    allowed_scope: Optional[Sequence[str]] = None
    fingerprint: Optional[str] = None


@dataclass(frozen=True)
class RouteDecision:
    route: Route
    blocked: bool
    async_mode: bool
    net_gain: float
    reason: str
    fingerprint: str
    rollback_active: bool = False
    missing_fields: tuple[str, ...] = ()


def is_rollback_active(env: Optional[Mapping[str, str]] = None) -> bool:
    source = os.environ if env is None else env
    return source.get("ENV") == "0" or source.get("PICKLE_ROUTING_V1") == "0"


def compute_fingerprint(req: RouteRequest) -> str:
    if req.fingerprint:
        return req.fingerprint.strip()
    raw = "|".join([
        req.task_type.strip().lower(),
        req.summary.strip().lower(),
        (req.source_sha or "").strip(),
        ",".join(sorted(req.allowed_scope or ())),
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def validate_codepack_order(req: RouteRequest) -> tuple[str, ...]:
    missing: list[str] = []
    if not req.source_sha or not req.source_sha.strip():
        missing.append("source_sha")
    if not req.acceptance_criteria or not any(str(c).strip() for c in req.acceptance_criteria):
        missing.append("acceptance_criteria")
    if not req.allowed_scope or not any(str(s).strip() for s in req.allowed_scope):
        missing.append("allowed_scope")
    return tuple(missing)


def route_task(
    req: RouteRequest,
    recent_orders: Optional[Iterable[str]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> RouteDecision:
    fp = compute_fingerprint(req)
    net_gain = req.costs.net_gain

    if is_rollback_active(env):
        return RouteDecision(
            route=Route.PICKLE_DIRECT,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="rollback_env_disabled",
            fingerprint=fp,
            rollback_active=True,
        )

    if req.has_reusable_recipe or req.task_type == "recipe":
        return RouteDecision(
            route=Route.ZERO_TOKEN,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="reusable_recipe_available",
            fingerprint=fp,
        )

    seen = set(recent_orders or ())
    if fp in seen:
        return RouteDecision(
            route=Route.PICKLE_DIRECT,
            blocked=True,
            async_mode=False,
            net_gain=net_gain,
            reason="duplicate_order_fingerprint",
            fingerprint=fp,
        )

    if req.is_high_risk_structural or req.task_type == "structural":
        return RouteDecision(
            route=Route.JOINT_AUDIT,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="high_risk_structural_change",
            fingerprint=fp,
        )

    if req.task_type == "simple":
        return RouteDecision(
            route=Route.PICKLE_DIRECT,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="simple_direct_task",
            fingerprint=fp,
        )

    if net_gain <= 0:
        return RouteDecision(
            route=Route.PICKLE_DIRECT,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="non_positive_net_gain",
            fingerprint=fp,
        )

    if req.task_type == "research":
        return RouteDecision(
            route=Route.GEMINI_RESEARCH,
            blocked=False,
            async_mode=True,
            net_gain=net_gain,
            reason="bulk_research_positive_net_gain",
            fingerprint=fp,
        )

    if req.task_type == "codepack":
        missing = validate_codepack_order(req)
        if missing:
            return RouteDecision(
                route=Route.CODEX_CODEPACK,
                blocked=True,
                async_mode=False,
                net_gain=net_gain,
                reason="incomplete_codepack_order",
                fingerprint=fp,
                missing_fields=missing,
            )
        return RouteDecision(
            route=Route.CODEX_CODEPACK,
            blocked=False,
            async_mode=False,
            net_gain=net_gain,
            reason="complex_codepack_positive_net_gain",
            fingerprint=fp,
        )

    return RouteDecision(
        route=Route.PICKLE_DIRECT,
        blocked=False,
        async_mode=False,
        net_gain=net_gain,
        reason="default_pickle_direct",
        fingerprint=fp,
    )


def can_auto_apply(verified: bool) -> tuple[bool, str]:
    if verified is True:
        return True, "verified_ok"
    return False, "blocked_unverified_external_output"


@dataclass
class KpiRecord:
    pickle_tokens_per_valid_done: Optional[float] = None
    net_savings: Optional[float] = None
    mealkit_adoption_rate: Optional[float] = None
    advisory_reuse_rate: Optional[float] = None
    avg_wait_sec: Optional[float] = None
    rework_rate: Optional[float] = None
    _extras: dict[str, Optional[float]] = field(default_factory=dict, repr=False)

    def as_dict(self) -> dict[str, Optional[float]]:
        return {
            "pickle_tokens_per_valid_done": self.pickle_tokens_per_valid_done,
            "net_savings": self.net_savings,
            "mealkit_adoption_rate": self.mealkit_adoption_rate,
            "advisory_reuse_rate": self.advisory_reuse_rate,
            "avg_wait_sec": self.avg_wait_sec,
            "rework_rate": self.rework_rate,
        }

    def as_display_dict(self) -> dict[str, object]:
        return {k: ("[미확인]" if v is None else v) for k, v in self.as_dict().items()}
