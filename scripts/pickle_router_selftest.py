"""Selftest for pickle_net_gain_router.py (Python 3 stdlib only)."""
from __future__ import annotations

import sys

from pickle_net_gain_router import (
    CostEstimate,
    KpiRecord,
    Route,
    RouteRequest,
    can_auto_apply,
    compute_fingerprint,
    route_task,
)


def run_selftest() -> int:
    pos = CostEstimate(direct_cost=100.0, request_cost=5.0, external_cost=10.0, review_cost=5.0)
    neg = CostEstimate(direct_cost=20.0, request_cost=10.0, external_cost=10.0, wait_cost=5.0)

    # 1. Existing recipe routes to zero_token
    d1 = route_task(RouteRequest("t1", "simple", "use saved recipe", pos, has_reusable_recipe=True), env={})
    assert d1.route == Route.ZERO_TOKEN and not d1.blocked, d1

    # 2. Simple task routes to pickle_direct
    d2 = route_task(RouteRequest("t2", "simple", "minor wording tweak", pos), env={})
    assert d2.route == Route.PICKLE_DIRECT and not d2.blocked, d2

    # 3. Negative net-gain refuses delegation and falls back to pickle_direct
    d3 = route_task(RouteRequest("t3", "research", "tiny lookup", neg), env={})
    assert d3.route == Route.PICKLE_DIRECT and d3.net_gain <= 0 and d3.reason == "non_positive_net_gain", d3

    # 4. Bulk research with positive net gain routes to gemini_research (async)
    d4 = route_task(RouteRequest("t4", "research", "compare 5 frameworks", pos), env={})
    assert d4.route == Route.GEMINI_RESEARCH and d4.async_mode and not d4.blocked, d4

    # 5. Complex codepack missing source_sha/allowed_scope is rejected
    bad_cp = RouteRequest("t5", "codepack", "patch parser", pos, acceptance_criteria=["pass tests"])
    d5 = route_task(bad_cp, env={})
    assert d5.blocked and "source_sha" in d5.missing_fields and "allowed_scope" in d5.missing_fields, d5

    # Valid codepack passes
    good_cp = RouteRequest(
        "t5b", "codepack", "patch parser", pos,
        source_sha="abc123def456", acceptance_criteria=["pass tests"], allowed_scope=["parser.py"],
    )
    d5b = route_task(good_cp, env={})
    assert d5b.route == Route.CODEX_CODEPACK and not d5b.blocked, d5b

    # 6. Duplicate order fingerprint is blocked
    fp = compute_fingerprint(d4_req := RouteRequest("t6", "research", "compare 5 frameworks", pos))
    d6 = route_task(d4_req, recent_orders=[fp], env={})
    assert d6.blocked and d6.reason == "duplicate_order_fingerprint", d6

    # 7. High-risk structural change routes to joint_audit
    d7 = route_task(RouteRequest("t7", "structural", "migrate core bus", pos, is_high_risk_structural=True), env={})
    assert d7.route == Route.JOINT_AUDIT and not d7.blocked, d7

    # 8. Unverified external result cannot auto-apply
    ok_false, r_false = can_auto_apply(False)
    ok_true, r_true = can_auto_apply(True)
    assert not ok_false and r_false == "blocked_unverified_external_output"
    assert ok_true and r_true == "verified_ok"

    # 9. ENV=0 / PICKLE_ROUTING_V1=0 instant rollback bypass works
    d9a = route_task(d4_req, env={"ENV": "0"})
    d9b = route_task(d4_req, env={"PICKLE_ROUTING_V1": "0"})
    assert d9a.route == Route.PICKLE_DIRECT and d9a.rollback_active, d9a
    assert d9b.route == Route.PICKLE_DIRECT and d9b.rollback_active, d9b

    # Unmeasured KPI honesty check
    kpi = KpiRecord()
    assert all(v is None for v in kpi.as_dict().values())
    assert all(v == "[미확인]" for v in kpi.as_display_dict().values())

    print("SELFTEST_PASS")
    return 0


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return run_selftest()
    print("usage: pickle_router_selftest.py --selftest")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
