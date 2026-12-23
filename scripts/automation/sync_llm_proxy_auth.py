#!/usr/bin/env python3
"""Sync Nous key to llm-proxy.env using the authoritative runtime resolver.

Agent core resolves Nous credentials via refresh_token flow and holds the
current valid key in memory. This script asks the same resolver for the
current key so llm-proxy.env always gets a working token, regardless of
what stale tokens might still be in auth.json on disk.
"""
import hashlib, json, os, sys, tempfile
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
LLM_PROXY_ENV = HOME / "config" / "llm-proxy.env"


def execution_owner() -> str:
    """Identify the scheduler without recording credentials or request data."""
    invocation = os.environ.get("INVOCATION_ID", "").strip()
    if invocation:
        return f"systemd invocation={invocation}"
    return "non_systemd (cron_or_manual)"


def proxy_nvidia_key_count(payload: object) -> int:
    """Read the proxy's documented health response, not an obsolete metric label."""
    if not isinstance(payload, dict):
        return 0
    nvidia = payload.get("nvidia")
    if not isinstance(nvidia, dict):
        return 0
    try:
        return max(0, int(nvidia.get("keys", 0)))
    except (TypeError, ValueError):
        return 0


def resolve_nous_key() -> str | None:
    """Return current valid Nous key from runtime resolver, or None."""
    try:
        sys.path.insert(0, str(HOME / "hermes-agent"))
        from hermes_cli.auth import resolve_nous_runtime_credentials
        creds = resolve_nous_runtime_credentials(timeout_seconds=15)
        key = creds.get("api_key", "")
        return key if isinstance(key, str) and key.strip() else None
    except Exception as exc:
        print(f"resolver failed: {exc}", file=sys.stderr)
        return None


def extract_tokens_from_auth() -> list[str]:
    """Fallback: extract Nous tokens from all bot auth.json files on disk."""
    AUTH_DIR = HOME / "runtime" / "state"
    TARGETS = [
        AUTH_DIR / "jiwoo_hermes_bot" / "auth.json",
        AUTH_DIR / "jiwoo_investing_bot" / "auth.json",
        AUTH_DIR / "hermes_gpt3_bot" / "auth.json",
        AUTH_DIR / "hermes_gpt4_bot" / "auth.json",
        AUTH_DIR / "hermes_gpt12_bot" / "auth.json",
        AUTH_DIR / "supervisor_bot" / "auth.json",
        AUTH_DIR / "auth.json",
    ]
    tokens = []
    for path in TARGETS:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text())
            nous = data.get("providers", {}).get("nous", {})
            token = nous.get("access_token", "")
            # SECURITY: Only access_token (OAuth bearer) is valid for /v1/chat/completions.
            # agent_key is an OAuth client credential, NOT a bearer token — using it causes 401.
            if isinstance(token, str) and token.strip() and token.startswith("eyJ"):
                tokens.append(token.strip())
        except Exception:
            pass
    return tokens


def main() -> int:
    print(f"RUN_OWNER {execution_owner()}")
    tokens = []

    # Primary: resolver gives us the current valid key
    resolver_key = resolve_nous_key()
    if resolver_key:
        tokens.append(resolver_key)
        print("resolver key acquired")

    # Do not merge tokens from every profile. Those tokens can be expired or
    # revoked and silently reintroduce 401 failures. If the authoritative
    # resolver cannot return a current credential, leave the active file
    # untouched so a temporary refresh outage cannot corrupt working state.
    if not resolver_key:
        print("NO_CURRENT_RESOLVED_NOUS_TOKEN: keeping active configuration untouched", file=sys.stderr)
        return 0

    if not tokens:
        print("NO_NOUS_TOKENS")
        return 0

    # Deduplicate preserving order
    seen = set()
    unique = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            unique.append(t)

    new_value = "HERMES_NOUS_KEYS=" + ",".join(unique)
    new_hash = hashlib.sha256(new_value.encode()).hexdigest()[:16]

    current_hash = ""
    if LLM_PROXY_ENV.exists():
        for line in LLM_PROXY_ENV.read_text().splitlines():
            if line.startswith("HERMES_NOUS_KEYS="):
                current_hash = hashlib.sha256(line.encode()).hexdigest()[:16]
                break

    if current_hash == new_hash:
        print("NO_CHANGE")
        return 0

    new_env = []
    has_nvidia = False
    if LLM_PROXY_ENV.exists():
        for line in LLM_PROXY_ENV.read_text().splitlines():
            if line.startswith("HERMES_NOUS_KEYS="):
                continue
            if line.startswith("HERMES_NVIDIA_KEYS="):
                has_nvidia = True
            new_env.append(line)

    # HERMES_NVIDIA_KEYS 보존 가드: 파일 재작성 시 엔비디아 키 누락을 영구 방지
    if not has_nvidia:
        dot_env = HOME / ".env"
        if dot_env.exists():
            for line in dot_env.read_text().splitlines():
                if line.startswith("HERMES_NVIDIA_KEYS="):
                    new_env.append(line)
                    break

    new_env.append(new_value)
    # Write beside the real target and atomically replace it.  A direct
    # write truncates the active credentials before the filesystem confirms
    # there is enough space, turning a temporary disk-full event into an
    # avoidable authentication outage.  Resolve the compatibility symlink so
    # the symlink itself remains intact.
    target_env = LLM_PROXY_ENV.resolve()
    fd, tmp_name = tempfile.mkstemp(prefix=".llm-proxy-", dir=target_env.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write("\n".join(new_env) + "\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target_env)
    except Exception:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise
    print(f"SYNCED_NOUS_KEYS count={len(unique)} hash={new_hash}")

    # Nous is intentionally excluded from llm_proxy and is called directly
    # by the gateway. Updating HERMES_NOUS_KEYS therefore must not restart the
    # NVIDIA proxy: a restart rejects new requests and can cancel unrelated
    # work while changing no credential used by that process.
    print("PROXY_RESTART_SKIPPED nous_excluded_from_llm_proxy")

    # 검증: existing proxy remains healthy; no disruptive restart required.
    _verify_proxy_sync()

    return 0


def _verify_proxy_sync() -> None:
    """Post-sync 검증: proxy가 새 키로 정상 응답하는지 확인.

    silent failure 방지용. cron 결과를 지그재그로 확인할 수 있음.
    """
    import urllib.request, urllib.error, json as _json, time

    # Nous is deliberately excluded from this proxy. Validate the proxy's own
    # documented health payload; the former Prometheus label query never
    # matched the current metric schema and printed a misleading zero.
    health_payload = None
    for _ in range(6):  # max 30s
        try:
            with urllib.request.urlopen("http://localhost:18081/health", timeout=5) as r:
                if r.status == 200:
                    health_payload = _json.loads(r.read().decode())
                    print("HEALTH_OK")
                    break
        except Exception:
            time.sleep(5)
    else:
        print("HEALTH_FAIL", file=sys.stderr)
        return

    print(f"NVIDIA_KEYS_HEALTHY={proxy_nvidia_key_count(health_payload)}")


if __name__ == "__main__":
    raise SystemExit(main())
