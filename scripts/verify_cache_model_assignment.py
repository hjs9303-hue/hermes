#!/usr/bin/env python3
"""261217-127: 캐시 모델 배정 계약 검사.

providers.yaml `routing.cache_policy` 가 선언한 규칙을 실제 라우팅과 대조한다.
- cache_first 작업의 1순위 모델은 cache_models 안에 있어야 한다(반복·고정 지시 큰 작업).
- non_cache_first 작업의 1순위 모델은 cache_models 밖이어야 한다(짧은 단발·대화형).
위반이 있으면 종료코드 1로 프록시 시작을 막는다(--strict 기본).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
import sys as _s_uc; _s_uc.path.insert(0, str(ROOT / "scripts/tools")); from unified_config import get_config_path as _ucp; CATALOG = _ucp("providers") or (ROOT / "config" / "providers.yaml")


def main() -> int:
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8")) or {}
    routing = catalog.get("routing") or {}
    tasks = routing.get("tasks") or {}
    policy = routing.get("cache_policy") or {}
    providers = catalog.get("providers") or {}

    declared = set(policy.get("cache_models") or [])
    registered = set()
    windows = {}
    for pcfg in providers.values():
        for model_id in (pcfg or {}).get("models") or []:
            registered.add(model_id)
            windows[model_id] = ((pcfg or {}).get("context_windows") or {}).get(model_id)

    issues = []
    rows = []
    for model_id in sorted(declared):
        if model_id not in registered:
            issues.append(f"cache_models: {model_id} is not registered in any provider")
        elif not windows.get(model_id):
            issues.append(f"cache_models: {model_id} has no context_windows entry")
    for group, must_be_cached in (("cache_first", True), ("non_cache_first", False)):
        for task in policy.get(group) or []:
            task_cfg = tasks.get(task)
            if not isinstance(task_cfg, dict):
                issues.append(f"{group}: task {task} has no routing entry")
                continue
            models = task_cfg.get("models") or []
            if not models:
                issues.append(f"{group}: task {task} has no model shortlist")
                continue
            first = models[0]
            rows.append({"group": group, "task": task, "first": first,
                         "cached": first in declared})
            if must_be_cached and first not in declared:
                issues.append(f"cache_first: task {task} first model {first} is not a cache model")
            if not must_be_cached and first in declared:
                issues.append(f"non_cache_first: task {task} first model {first} is a cache model")
    print(json.dumps({"mode": "cache-policy", "issues": issues, "tasks": rows}, ensure_ascii=False))
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
