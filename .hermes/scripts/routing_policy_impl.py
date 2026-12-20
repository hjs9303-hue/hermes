#!/usr/bin/env python3
"""DefaultRoutingPolicy — RoutingPolicy 프로토콜 구현체.

스코어링/헬스/비용/폴백 전략을 담당.
ProviderSelector(매핑)와 GlobalScheduler(조율) 사이에서 정책 판단만 수행.
"""

import logging
from typing import Dict, List, Optional

from hermes.interfaces.routing_policy import (
    ProviderCandidate,
    RoutingConfig,
    RequestContext,
)

log = logging.getLogger("hermes-routing-policy")


class DefaultRoutingPolicy:
    """기본 라우팅 정책 (기존 ProviderSelector 스코어링 + GlobalScheduler 헬스조정 흡수)"""

    def __init__(self, config: Optional[RoutingConfig] = None):
        self.config = config or RoutingConfig()

    def reload_config(self, config: RoutingConfig) -> None:
        self.config = config

    # ─── RoutingPolicy 프로토콜 구현 ───

    def select(
        self,
        context: RequestContext,
        candidates: Dict[str, ProviderCandidate],
    ) -> Optional[str]:
        """우선순위 계약에 따른 모델 결정 → 최적 프로바이더 선택"""
        # 1. requested_model 있으면 그대로 사용
        if context.requested_model:
            model = context.requested_model
            log.debug(f"requested_model 사용: {model}")
        # 2. task 있으면 task.preferred_model
        elif context.task and context.task in self.config.tasks:
            task_cfg = self.config.tasks[context.task]
            model = task_cfg.preferred_model
            log.debug(f"task '{context.task}' -> preferred_model: {model}")
        # 3. 기본 정책 (기존 스코어링)
        else:
            available = {
                name: c for name, c in candidates.items()
                if c.enabled and c.fallback_enabled
            }
            if not available:
                return None
            return self._score_and_select(list(available.values()))

        # 선택된 모델을 제공할 수 있는 Provider 찾기
        return self._select_provider_for_model(model, candidates)

    def _select_provider_for_model(self, model: str, candidates: Dict[str, ProviderCandidate]) -> Optional[str]:
            """특정 모델을 제공할 수 있는 최적 Provider 선택"""
            # 1순위: 모델에 provider prefix가 있는 경우 (예: nvidia/nemotron-...)
            # -> prefix provider가 bare name으로 해당 모델을 가지고 있으면 최우선
            if "/" in model:
                prefix = model.split("/", 1)[0]
                model_bare = model.split("/", 1)[1]
                if prefix in candidates:
                    c = candidates[prefix]
                    if c.enabled and c.fallback_enabled:
                        # bare name으로 매칭 확인
                        for m in c.models:
                            m_bare = m.split("/", 1)[-1] if "/" in m else m
                            if m_bare == model_bare:
                                return prefix
        
            # 2순위: EXACT 매칭 (prefix 포함 완전 일치) - 최우선
            exact_matches = {}
            for name, c in candidates.items():
                if not c.enabled or not c.fallback_enabled:
                    continue
                if model in c.models:
                    exact_matches[name] = c
        
            if exact_matches:
                # Exact match가 여러 개면 native provider 우선 (prefix가 provider 이름인 경우)
                if "/" in model:
                    prefix = model.split("/", 1)[0]
                    if prefix in exact_matches:
                        return prefix
                # Exact match가 여러 개인 경우 스코어링
                if len(exact_matches) > 1:
                    return self._score_and_select(list(exact_matches.values()))
                return next(iter(exact_matches.keys()))
        
            # 2순위: bare name 매칭 (prefix 없는 모델명으로 매칭)
            bare_matches = {}
            model_bare = model.split("/", 1)[-1] if "/" in model else model
            for name, c in candidates.items():
                if not c.enabled or not c.fallback_enabled:
                    continue
                for m in c.models:
                    m_bare = m.split("/", 1)[-1] if "/" in m else m
                    if m_bare == model_bare:
                        bare_matches[name] = c
                        break
        
            if bare_matches:
                # bare match 중 native provider 우선 (prefix가 provider 이름인 경우)
                if "/" in model:
                    prefix = model.split("/", 1)[0]
                    if prefix in bare_matches:
                        return prefix
                if len(bare_matches) > 1:
                    return self._score_and_select(list(bare_matches.values()))
                return next(iter(bare_matches.keys()))
        
            # 3순위: 기본 정책 폴백
            log.warning(f"모델 '{model}'을 제공할 수 있는 Provider 없음, 기본 정책 폴백")
            available = {n: c for n, c in candidates.items() if c.enabled and c.fallback_enabled}
            if not available:
                return None
            return self._score_and_select(list(available.values()))

    def get_fallback_chain(
        self,
        from_provider: Optional[str],
        candidates: Dict[str, ProviderCandidate],
    ) -> List[str]:
        """폴백 체인 생성 — from_provider 맨 앞 + 나머지 priority순 + 헬스 필터"""
        rest = [
            c for c in candidates.values()
            if c.enabled and c.fallback_enabled
            and c.name != from_provider
            and self._health_score(c) > 0.0
        ]
        rest.sort(key=lambda c: -c.priority)

        if from_provider and from_provider in candidates:
            return [from_provider] + [c.name for c in rest]
        return [c.name for c in rest]

    def update_health(
        self,
        provider: str,
        error_rate: Optional[float] = None,
        p95_latency_ms: Optional[float] = None,
        consecutive_errors: Optional[int] = None,
        candidates: Optional[Dict[str, ProviderCandidate]] = None,
    ) -> None:
        """헬스 메트릭 갱신 — candidates dict의 ProviderCandidate를 직접 수정"""
        if candidates is None or provider not in candidates:
            return
        c = candidates[provider]
        if error_rate is not None:
            c.error_rate = error_rate
        if p95_latency_ms is not None:
            c.latency_p95 = p95_latency_ms
        if consecutive_errors is not None:
            c.consecutive_errors = consecutive_errors
        c.healthy = self._health_score(c) > 0.0

    def mark_unhealthy(self, provider: str, candidates: Dict[str, ProviderCandidate]) -> None:
        if provider in candidates:
            candidates[provider].healthy = False
            candidates[provider].consecutive_errors = 999

    def mark_healthy(self, provider: str, candidates: Dict[str, ProviderCandidate]) -> None:
        if provider in candidates:
            c = candidates[provider]
            c.healthy = True
            c.consecutive_errors = 0
            c.error_rate = 0.0
            c.latency_p95 = 0.0

    def get_health_status(self, candidates: Dict[str, ProviderCandidate]) -> Dict[str, Dict]:
        result = {}
        for name, c in candidates.items():
            score = self._health_score(c)
            result[name] = {
                "healthy": c.healthy and score > 0.5,
                "unhealthy": not c.healthy or score <= 0.0,
                "health_score": score,
                "error_rate": c.error_rate,
                "p95_latency_ms": c.latency_p95,
                "consecutive_errors": c.consecutive_errors,
            }
        return result

    # ─── 비용/헬스 조정 (GlobalScheduler._adjust_by_health 흡수) ───

    def adjust_by_health(
        self,
        provider: str,
        fallback_chain: List[str],
        candidates: Dict[str, ProviderCandidate],
    ) -> str:
        """헬스 기반 우선순위 동적 조정"""
        c = candidates.get(provider)
        if not c:
            return provider

        # 연속 에러 3회 이상 -> 폴백으로 강제 이동
        if c.consecutive_errors >= 3:
            log.warning(f"{provider} 연속 에러 {c.consecutive_errors}회 -> 폴백 강제")
            for fb in fallback_chain[1:]:
                fb_c = candidates.get(fb)
                if fb_c and fb_c.healthy and fb_c.consecutive_errors < 3:
                    return fb

        # 에러율/지연 초과 -> 폴백 고려
        if c.error_rate > 0.05 or c.latency_p95 > 5000:
            log.warning(f"{provider} 헬스 저하 -> 폴백 고려")
            for fb in fallback_chain[1:]:
                fb_c = candidates.get(fb)
                if fb_c and fb_c.error_rate <= 0.05 and fb_c.latency_p95 <= 5000:
                    return fb

        return provider

    def exceeds_cost_threshold(self, provider: str, candidates: Dict[str, ProviderCandidate]) -> bool:
        c = candidates.get(provider)
        if not c:
            return False
        return c.cost_per_1k > self.config.cost_threshold_per_1k

    # ─── 내부 스코어링 ───

    def _score_and_select(self, candidates: List[ProviderCandidate]) -> Optional[str]:
        if not candidates:
            return None

        scored = []
        for c in candidates:
            cost_penalty = 0.0
            if c.cost_per_1k > self.config.cost_threshold_per_1k:
                cost_penalty = self.config.cost_priority_weight * (
                    c.cost_per_1k / self.config.cost_threshold_per_1k
                )

            health_penalty = 0.0
            if c.error_rate > 0.05:
                health_penalty += 0.2
            if c.latency_p95 > 5000:
                health_penalty += 0.15
            if c.consecutive_errors > 3:
                health_penalty += 0.3

            health_score = self._health_score(c)
            score = c.priority * health_score - cost_penalty * 100 - health_penalty * 100
            scored.append((c.name, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        best_name, best_score = scored[0]
        log.debug(f"Policy scored: {best_name} (score={best_score:.1f})")
        return best_name

    @staticmethod
    def _health_score(c: ProviderCandidate) -> float:
        """Health score 계산 (SSOT: 통일된 공식 사용)
        
        통합 공식 (NousRouter와 DefaultRoutingPolicy 통일):
        health_score = success_rate * 0.7 + (1 - min(latency/500, 1)) * 0.3
        
        - success_rate = 1 - error_rate (에러율 기반 성공률 추정)
        - latency_factor = 500ms latency_target을 기준으로 정규화
        
        health_weight: success_rate=0.7, latency_factor=0.3
        (config/routing_preference.yaml 참조)
        """
        if not c.healthy:
            return 0.0
        
        # 성공률 기반 (에러율의 역수를 성공률로 변환)
        error_rate = min(c.error_rate, 1.0)  # 0~1 범위 보장
        success_rate = 1.0 - error_rate
        
        # latency 기준 정규화 (500ms를 기준점)
        latency_factor = 1.0 - min(c.latency_p95 / 500.0, 1.0)
        
        # 통합 health_score (가중치: success_rate 0.7, latency_factor 0.3)
        hs = success_rate * 0.7 + latency_factor * 0.3
        
        # 연속 에러 패널티 추가 (구조적 안정성 보장)
        if c.consecutive_errors > 3:
            hs -= 0.1  # 최소 0.1 감소, 0 이하로 하락하지 않음
        
        return max(0.0, hs)


__all__ = ["DefaultRoutingPolicy"]
