#!/usr/bin/env python3
"""env_scope_audit.py — .env 키 이름 기반 4대 용도(LLM/알림/수집/관리) 비비밀 매니페스트 생성기.

비밀 값은 절대 읽거나 저장·출력하지 않고, 키 이름과 소유 서비스만 분류한다.
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

HOME = Path.home()
DEFAULT_ENV = HOME / ".hermes" / ".env"
DEFAULT_OUT = HOME / ".hermes" / "state" / "env_scope_manifest.json"

SCOPE_RULES = [
    ("LLM", (
        "OPENAI", "GEMINI", "GOOGLE_API", "ANTHROPIC", "CLAUDE", "OPENROUTER",
        "GLM", "ZAI", "DEEPSEEK", "GROQ", "MISTRAL", "KIMI", "QWEN", "DASHSCOPE",
        "BAILIAN", "OLLAMA", "LLM", "MODEL", "EMBED", "AI_", "COHERE", "TOGETHER",
    )),
    ("알림", (
        "TELEGRAM", "BOT_TOKEN", "CHAT_ID", "NOTIFY", "NTFY", "DISCORD",
        "SLACK", "ALERT", "PUSH", "SMTP", "EMAIL", "MAIL",
    )),
    ("수집", (
        "NEWS", "RSS", "SCRAPE", "CRAWL", "YOUTUBE", "YT_", "NAVER", "DART",
        "FRED", "KIS", "KIWOOM", "ALPHA", "FINNHUB", "POLYGON", "YAHOO",
        "STOCK", "MARKET", "INVEST", "SERP", "TAVILY", "EXA", "FIRECRAWL",
        "GITHUB", "TWITTER", "X_API",
    )),
]

SERVICE_HINTS = {
    "PICKLE_BRIDGE_TOKEN": ["pickle-bridge.service", "hermes-dashboard-web.service"],
    "LLM": ["hermes-gateway", "pickle-bridge.service", "dailybrief-worker"],
    "알림": ["telegram-bots", "n100-notify", "hermes-gateway"],
    "수집": ["news-collector", "news-consumer", "signal-generator"],
    "관리": ["hermes-dashboard-web.service", "pickle-bridge.service"],
}


def classify_key(key_name: str) -> str:
    upper = key_name.upper()
    for scope, prefixes in SCOPE_RULES:
        for pref in prefixes:
            if pref in upper:
                return scope
    return "관리"


def parse_env_key_names(env_path: Path) -> list[str]:
    """키 이름만 추출한다. '=' 뒤의 값은 읽거나 저장하지 않는다."""
    keys: list[str] = []
    seen: set[str] = set()
    with env_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key_name = line.split("=", 1)[0].strip()
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key_name):
                continue
            if key_name not in seen:
                seen.add(key_name)
                keys.append(key_name)
    return keys


def find_direct_env_readers(scan_paths: list[Path]) -> list[str]:
    """허용된 단일 입구(hermes_secrets.py, canonical_loader.py) 외 .env 직접 열기 탐지."""
    allowed = {"hermes_secrets.py", "canonical_loader.py", "env_scope_audit.py", "hq_secret_rotate_prep.py"}
    hits: list[str] = []
    pattern = re.compile(r"""(?:open|Path|read_text)\s*\([^)]*\.hermes[/\\]+[^)]*\.env""")
    for p in scan_paths:
        if not p.exists() or p.name in allowed or ".bak" in p.name:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if pattern.search(text):
            hits.append(str(p))
    return sorted(hits)


def build_manifest(env_path: Path, scan_code: bool = True) -> dict:
    keys = parse_env_key_names(env_path)
    counts = {"LLM": 0, "알림": 0, "수집": 0, "관리": 0}
    entries = []
    for k in keys:
        scope = classify_key(k)
        counts[scope] += 1
        owners = SERVICE_HINTS.get(k, SERVICE_HINTS.get(scope, []))
        entries.append({
            "key": k,
            "scope": scope,
            "owners": owners,
        })

    direct_readers: list[str] = []
    if scan_code:
        targets = [
            HOME / "pickle_bridge.py",
            HOME / ".hermes" / "services" / "runtime" / "dashboard" / "server.py",
            *sorted((HOME / ".hermes" / "scripts").glob("*.py")),
        ]
        direct_readers = find_direct_env_readers(targets)

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source_exists": env_path.exists(),
        "total_keys": len(keys),
        "scope_counts": counts,
        "direct_env_readers": direct_readers,
        "keys": entries,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Non-secret .env key scope manifest builder")
    ap.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--no-scan-code", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.env_file.exists():
        print(json.dumps({"error": "env_file_not_found", "path": str(args.env_file)}, ensure_ascii=False))
        return 2

    manifest = build_manifest(args.env_file, scan_code=not args.no_scan_code)
    summary = {
        "total_keys": manifest["total_keys"],
        "scope_counts": manifest["scope_counts"],
        "direct_env_readers_count": len(manifest["direct_env_readers"]),
        "direct_env_readers": manifest["direct_env_readers"],
    }
    if not args.dry_run:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, args.out)
        summary["written"] = str(args.out)

    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
