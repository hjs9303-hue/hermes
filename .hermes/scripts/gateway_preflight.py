#!/usr/bin/env python3
"""Fail-fast checks for the shared Hermes gateway runtime.

This runs before hermes-gateway starts.  It intentionally checks source shape
as well as syntax because one malformed shared module can stop every worker.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
AGENT_ROOT = ROOT / "hermes-agent"
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from scripts.gateway_topology import MULTIPLEX_PROFILES
from scripts.architecture_contract_verify import collect as collect_architecture_contract
from hermes_cli.llm_route_plan import audit_route_graph


GATEWAY = ROOT / "hermes-agent" / "gateway"
CHECK_FILES = (GATEWAY / "slash_commands.py", GATEWAY / "run.py")
GATEWAY_PROFILES = MULTIPLEX_PROFILES


def fail(message: str) -> int:
    print(f"[gateway_preflight] FAIL: {message}", file=sys.stderr)
    return 1


def validate_profile_context_policies() -> str | None:
    """Apply one context-reliability contract to every gateway profile."""
    for profile in GATEWAY_PROFILES:
        config_path = ROOT / "profiles" / profile / "config.yaml"
        if not config_path.is_file():
            return f"missing profile config: {profile}"
        try:
            config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            model = config.get("model") or {}
            compression = config.get("compression") or {}
            max_tokens = int(model.get("max_tokens"))
            threshold = float(compression.get("threshold"))
            hygiene_threshold = float(compression.get("hygiene_threshold"))
            prune_tokens = int(compression.get("proactive_prune_tokens"))
            context_timeout = float(compression.get("context_timeout_seconds"))
            context_ceiling = float(compression.get("context_total_ceiling_seconds"))
            hygiene_timeout = float(compression.get("hygiene_timeout_seconds"))
            hygiene_ceiling = float(compression.get("hygiene_total_ceiling_seconds"))
            attempts = int(compression.get("max_attempts"))
        except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
            return f"invalid context policy for {profile}: {exc}"
        if not 1024 <= max_tokens <= 8192:
            return f"{profile}: model.max_tokens out of safe range: {max_tokens}"
        if not 0.50 <= hygiene_threshold <= threshold <= 0.75:
            return f"{profile}: invalid compression threshold order"
        if not 2048 <= prune_tokens <= 12000:
            return f"{profile}: proactive_prune_tokens out of safe range"
        if not 5 <= context_timeout <= context_ceiling <= 90:
            return f"{profile}: invalid context compression timeout range"
        if not 5 <= hygiene_timeout <= hygiene_ceiling <= 90:
            return f"{profile}: invalid hygiene compression timeout range"
        if not 1 <= attempts <= 2:
            return f"{profile}: compression.max_attempts out of safe range"
    return None


def validate_llm_route_contract() -> str | None:
    """Reject a gateway start when direct chat and proxy lanes are crossed."""
    try:
        profiles = {
            profile: yaml.safe_load((ROOT / "profiles" / profile / "config.yaml").read_text(encoding="utf-8")) or {}
            for profile in GATEWAY_PROFILES
        }
        catalog = yaml.safe_load((ROOT / "config" / "providers.yaml").read_text(encoding="utf-8")) or {}
        preference = yaml.safe_load((ROOT / "config" / "routing_preference.yaml").read_text(encoding="utf-8")) or {}
        issues = audit_route_graph(profiles, catalog.get("providers") or {}, catalog.get("routing") or {}, preference)
    except (OSError, yaml.YAMLError, TypeError) as exc:
        return f"LLM route contract unreadable: {exc}"
    errors = [f"{issue.location}: {issue.message}" for issue in issues if issue.severity == "error"]
    return "; ".join(errors) if errors else None


def main() -> int:
    architecture = collect_architecture_contract()
    if not architecture["ok"]:
        details = "; ".join(architecture["errors"][:5])
        return fail(f"architecture contract drift: {details}")
    policy_error = validate_profile_context_policies()
    if policy_error:
        return fail(policy_error)
    route_error = validate_llm_route_contract()
    if route_error:
        return fail(route_error)

    trees: dict[Path, ast.Module] = {}
    for path in CHECK_FILES:
        if not path.is_file():
            return fail(f"missing file: {path}")
        try:
            source = path.read_text(encoding="utf-8")
            trees[path] = ast.parse(source, filename=str(path))
        except (OSError, SyntaxError) as exc:
            return fail(f"syntax error in {path}: {exc}")

        # A quote escaped at the beginning of a source line is a generated
        # patch artifact (e.g. `\\"text"` instead of `"text"`). Escaped
        # quotes inside a valid Python string are allowed.
        artifact = re.compile(r"^\\s*\\\\\"", re.MULTILINE)
        if artifact.search(source):
            line = next(
                (n for n, value in enumerate(source.splitlines(), 1) if artifact.search(value)),
                0,
            )
            return fail(f"escaped quote artifact in {path}:{line}")

    for path, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            methods: dict[str, int] = {}
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _decos = []
                    for _d in child.decorator_list:
                        if isinstance(_d, ast.Attribute):
                            _decos.append(_d.attr)
                        elif isinstance(_d, ast.Name):
                            _decos.append(_d.id)
                    if any(_x in ("setter", "getter", "deleter") for _x in _decos):
                        continue  # property accessors may share the property name
                    methods[child.name] = methods.get(child.name, 0) + 1
            duplicates = sorted(name for name, count in methods.items() if count > 1)
            if duplicates:
                return fail(f"duplicate methods in {path}:{node.name}: {', '.join(duplicates)}")

    print("[gateway_preflight] PASS: gateway source, profile context policies, and LLM route contract are safe to start")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
