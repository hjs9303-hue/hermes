"""정본 토폴로지 12개 프로필의 BookFeature 연결 계약을 검사한다."""
from __future__ import annotations

from pathlib import Path

from .contract import BOOK_PROFILES, CONTRACT_PATH

ROOT = CONTRACT_PATH.parents[2]


def _legacy_evidence(path: Path) -> list[str]:
    if not path.exists():
        return ["missing_file"]
    text = path.read_text(encoding="utf-8")
    markers = (
        "book_legacy_disabled",
        "legacy-book:v1:",
        "book_report_service import",
    )
    return [marker for marker in markers if marker in text]


def audit() -> dict:
    direct = {
        "hermes_codex_bot": ROOT / "profiles/hermes_codex_bot/bot.py",
        "hermes_antigravity_bot": ROOT / "profiles/hermes_antigravity_bot/bot.py",
        "hermes_antigravity2_bot": ROOT / "profiles/hermes_antigravity2_bot/bot.py",
        "hermes_antigravity3_bot": ROOT / "profiles/hermes_antigravity3_bot/bot.py",
        "hermes_antigravity4_bot": ROOT / "profiles/hermes_antigravity4_bot/bot.py",
        "jiwoo_investing_bot": ROOT / "profiles/jiwoo_investing_bot/bot.py",
    }
    direct_ok = {}
    for name, path in direct.items():
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        direct_ok[name] = (
            (
                "_book_feature = register_book_feature" in text
                or "_chart_delivery, _book_feature = await register_common_features" in text
            )
            and "dispatch_message(_book_feature" in text
        )
    gateway = ROOT / "hermes-agent/gateway/run.py"
    gateway_text = gateway.read_text(encoding="utf-8") if gateway.exists() else ""
    gateway_adapter = ROOT / "hermes-agent/gateway/book_feature_adapter.py"
    gateway_adapter_text = gateway_adapter.read_text(encoding="utf-8") if gateway_adapter.exists() else ""
    gateway_ok = (
        "handle_gateway_book" in gateway_text
        and "gateway_router" in gateway_adapter_text
        and "BookCommandRouter(" not in gateway_text
    )
    feature = ROOT / "scripts/knowledge_base/book/feature.py"
    feature_text = feature.read_text(encoding="utf-8") if feature.exists() else ""
    state_scope_ok = (
        "session.scope_key" in feature_text
        and "session.scope_key" in gateway_adapter_text
        and "session.get(str(message.chat.id))" not in feature_text
    )
    connected = set(direct) | {
        "dispatch_bot", "jiwoo_hermes_bot", "hermes_gpt3_bot",
        "hermes_gpt4_bot", "hermes_gpt12_bot", "supervisor_bot",
        "web_library",
    }
    return {
        "required_profiles": list(BOOK_PROFILES),
        "connected_profiles": sorted(connected),
        "direct_adapters": direct_ok,
        "gateway_adapter": gateway_ok,
        "state_scope": state_scope_ok,
        "legacy_evidence": {
            name: _legacy_evidence(path) for name, path in direct.items()
        },
        "passed": connected == set(BOOK_PROFILES) and all(direct_ok.values()) and gateway_ok and state_scope_ok,
    }


def strict_audit() -> dict:
    """Detect the conditions that the historical compatibility audit missed.

    ``audit()`` remains backward-compatible for existing smoke tests. This
    strict view is the migration gate: it must not report completion while
    legacy handlers/direct service calls or the gateway's parallel Book branch
    remain. It is intentionally static and non-destructive.
    """
    result = audit()
    reasons: list[str] = []
    if any(result["legacy_evidence"].values()):
        reasons.append("direct legacy Book handler/service evidence remains")
    gateway = ROOT / "hermes-agent/gateway/run.py"
    gateway_text = gateway.read_text(encoding="utf-8") if gateway.exists() else ""
    gateway_adapter = ROOT / "hermes-agent/gateway/book_feature_adapter.py"
    gateway_adapter_text = gateway_adapter.read_text(encoding="utf-8") if gateway_adapter.exists() else ""
    if "from scripts.knowledge_base.book.command_router import" in gateway_text:
        reasons.append("gateway still owns a parallel BookCommandRouter branch")
    if "from scripts.knowledge_base.book_report_service import library" in gateway_text:
        reasons.append("gateway directly imports Book library service")
    if "from scripts.knowledge_base.book_report_service import" in gateway_adapter_text:
        reasons.append("gateway Book adapter directly imports Book report service")
    if "_book_router =" in gateway_text or "_book_command" in gateway_text:
        reasons.append("gateway run.py still owns Book workflow logic")
    if not result["state_scope"]:
        reasons.append("Book state is not profile-scoped in every transport")
    result["strict_reasons"] = reasons
    result["strict_passed"] = not reasons and result["passed"]
    return result


if __name__ == "__main__":
    import json
    import sys
    result = strict_audit() if "--strict" in sys.argv else audit()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    gate = result.get("strict_passed", result["passed"])
    raise SystemExit(0 if gate else 1)
