#!/usr/bin/env python3
"""0-token LLM quota & leak scanner (registered in state/scan_registry.json as #13).
Synced directly with state/llm_router.json single source of truth."""
import argparse, collections, json, os, pathlib, sys, time, urllib.request

_HOME_HERMES = pathlib.Path.home() / ".hermes"
H = _HOME_HERMES if (_HOME_HERMES / "state/llm_router.json").exists() else pathlib.Path("/home/fred9303/.hermes")

N8N_WEBHOOK_URL = os.environ.get("LLM_QUOTA_N8N_URL", "http://127.0.0.1:18132/webhook/hermes-alert")
ACTUAL_BASE_URL = os.environ.get("ACTUAL_BASE_URL", "http://127.0.0.1:18112/")
PAPERLESS_BASE_URL = os.environ.get("PAPERLESS_BASE_URL", "http://127.0.0.1:8000/")
PAPERLESS_CONSUME_DIR = pathlib.Path(os.environ.get("PAPERLESS_CONSUME_DIR", "/opt/stacks/paperless/consume"))
LLM_PROXY_HEALTH_URL = os.environ.get("LLM_PROXY_HEALTH_URL", "http://127.0.0.1:18081/health")


def _http_status(url: str, timeout: float = 1.5) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return int(getattr(resp, "status", 200))
    except Exception as exc:
        return int(getattr(exc, "code", 0) or 0)


def _probe_zero_token_hooks() -> dict:
    """0-token local connectivity check for :18081 proxy, n8n, actual, and paperless."""
    return {
        "llm_proxy_18081": _http_status(LLM_PROXY_HEALTH_URL),
        "n8n_18132": _http_status("http://127.0.0.1:18132/"),
        "actual_18112": _http_status(ACTUAL_BASE_URL),
        "paperless_8000": _http_status(PAPERLESS_BASE_URL),
        "paperless_consume_writable": os.access(PAPERLESS_CONSUME_DIR, os.W_OK),
    }


def _push_n8n_hook(out: dict, timeout: float = 2.0) -> dict:
    """Send 0-token summary alert to local n8n webhook (fail-open)."""
    payload = {
        "source": "llm_quota_scan",
        "event": "quota_scan_alert",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "router_synced": out.get("router_synced"),
        "missing_agent_tag_count": out.get("missing_agent_tag_count"),
        "mistral_402_refs": out.get("mistral_402_refs"),
        "hooks": out.get("hooks"),
    }
    try:
        req = urllib.request.Request(
            N8N_WEBHOOK_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": True, "status": int(getattr(resp, "status", 200))}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:80]}"}


def _export_paperless_hook(out: dict) -> dict:
    """Write 0-token plain-text scan snapshot to Paperless consume folder."""
    if not PAPERLESS_CONSUME_DIR.is_dir() or not os.access(PAPERLESS_CONSUME_DIR, os.W_OK):
        return {"ok": False, "error": "consume_dir_not_writable"}
    fname = f"llm_quota_scan_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    target = PAPERLESS_CONSUME_DIR / fname
    lines = [
        f"LLM Quota Scan Snapshot ({time.strftime('%Y-%m-%d %H:%M:%S')})",
        f"router_synced: {out.get('router_synced')}",
        f"free_key_slot_count: {out.get('free_key_slot_count')}",
        f"missing_agent_tag_count: {out.get('missing_agent_tag_count')}",
        f"mistral_402_refs: {out.get('mistral_402_refs')}",
        f"hooks: {json.dumps(out.get('hooks'), ensure_ascii=False)}",
    ]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"ok": True, "path": str(target)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="0-token LLM quota & leak scanner")
    ap.add_argument("--notify-n8n", action="store_true", help="Send 0-token webhook alert to n8n")
    ap.add_argument("--paperless-export", action="store_true", help="Write 0-token snapshot to Paperless consume")
    args = ap.parse_args(argv)
    # 0) Load state/llm_router.json SSOT
    rp = H / "state/llm_router.json"
    router_ok = False
    disabled = []
    enabled_missing_env = []
    env_names = set()
    env_p = H / ".env"
    if env_p.exists():
        for ln in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if s and not s.startswith("#") and "=" in s:
                env_names.add(s.split("=", 1)[0].strip())
    if rp.exists():
        try:
            rcfg = json.loads(rp.read_text(encoding="utf-8"))
            router_ok = True
            for pname, pinfo in (rcfg.get("providers") or {}).items():
                if not isinstance(pinfo, dict):
                    continue
                if not pinfo.get("enabled", False):
                    disabled.append(pname)
                else:
                    ek = pinfo.get("env_key")
                    ep = pinfo.get("env_key_prefix")
                    if ek and ek not in env_names:
                        enabled_missing_env.append(pname)
                    elif ep and not any(n.startswith(ep) for n in env_names):
                        enabled_missing_env.append(pname)
        except Exception:
            router_ok = False

    # 1) Scripts calling chat/completions without x-hermes-agent header
    missing_tag = []
    mistral_refs = []
    seen_scripts = 0
    sdir = H / "scripts"
    for p in sorted(sdir.rglob("*.py")) if sdir.is_dir() else []:
        sp_str = str(p)
        if any(skip in sp_str for skip in ("/_archive", "/archive/", "/bak_", "llm_quota_scan.py")):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        seen_scripts += 1
        if "chat/completions" in txt and "x-hermes-agent" not in txt:
            missing_tag.append(str(p.relative_to(H)))
        if ("api." + "mistral.ai") in txt:
            mistral_refs.append(str(p.relative_to(H)))

    # 2) Last 200 llm-usage.jsonl entries
    up = H / "logs/llm-usage.jsonl"
    empty_cnt = 0
    news_cnt = 0
    total = 0
    by_provider = collections.Counter()
    if up.exists():
        # 261227 LLM_QUOTA_TAIL_V1: 최신 200줄만 보는데 2.8MB 전체를 읽지 않는다 — 끝부분만 읽기(tail). 롤백=0 → 예전 전체 읽기.
        if os.environ.get("LLM_QUOTA_TAIL_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            try:
                _chunk = 512 * 1024
                with open(up, "rb") as _fh:
                    _fh.seek(0, os.SEEK_END)
                    _size = _fh.tell()
                    while True:
                        _n = min(_size, _chunk)
                        _fh.seek(_size - _n)
                        _raw = _fh.read(_n)
                        _ls = _raw.splitlines()
                        if _n >= _size or len(_ls) > 200 or _n >= 16 * 1024 * 1024:
                            break
                        _chunk *= 4
                lines = [x.decode("utf-8", "ignore") for x in _ls[-200:]]
            except OSError:
                lines = []
        else:
            lines = up.read_text(encoding="utf-8", errors="ignore").splitlines()[-200:]
        for ln in lines:
            try:
                d = json.loads(ln)
            except Exception:
                continue
            total += 1
            ag = str(d.get("agent") or "")
            if not ag or ag.upper() == "EMPTY":
                empty_cnt += 1
            if "news_consumer" in ag:
                news_cnt += 1
            m = str(d.get("model") or d.get("provider") or "unknown").lower()
            if "groq" in m:
                by_provider["groq"] += 1
            elif "fireworks" in m or "deepseek-v4" in m:
                by_provider["fireworks"] += 1
            elif "nvidia" in m or "nemotron" in m:
                by_provider["nvidia"] += 1
            elif "glm" in m or "openrouter" in m:
                by_provider["openrouter_or_glm"] += 1
            else:
                by_provider["other"] += 1

    free_keys = [k for k in env_names if k.startswith(("GROQ_API_KEY", "FIREWORKS_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY"))]
    hooks = _probe_zero_token_hooks()
    # 261231-786 체크2: 태그누락/미스트랄참조/활성provider env누락/라우터미동기
    # 있어도 ok없음+rc0 거짓통과 금지. 롤백 LLM_QUOTA_HONEST_V1=0.
    hits = (len(enabled_missing_env) + len(missing_tag) + len(mistral_refs)
            + int(not router_ok))
    seen = seen_scripts  # 스크립트를 하나도 못 보면 라우터가 있어도 NOT_SEEN
    honest = os.getenv("LLM_QUOTA_HONEST_V1", "1") != "0"
    out = {
        "scanner": "llm-quota-scan",
        "ok": (hits == 0 and seen > 0) if honest else True,
        "status": ("NOT_SEEN" if seen == 0 else ("HITS" if hits else "OK")) if honest else "OK",
        "hits": hits,
        "seen": seen,
        "router_synced": router_ok,
        "router_disabled": disabled,
        "router_enabled_missing_env": enabled_missing_env,
        "free_key_slot_count": len(free_keys),
        "missing_agent_tag_count": len(missing_tag),
        "missing_agent_tag_sample": missing_tag[:6],
        "mistral_402_refs": mistral_refs,
        "last200_total": total,
        "last200_empty_agent_pct": round(empty_cnt * 100 / total, 1) if total else 0.0,
        "last200_news_consumer_pct": round(news_cnt * 100 / total, 1) if total else 0.0,
        "last200_providers": dict(by_provider),
        "hooks": hooks,
    }
    has_alert = bool(enabled_missing_env or missing_tag or mistral_refs)
    if args.notify_n8n or (os.environ.get("LLM_QUOTA_N8N_HOOK", "0") == "1" and has_alert):
        out["n8n_notify"] = _push_n8n_hook(out)
    if args.paperless_export:
        out["paperless_export"] = _export_paperless_hook(out)
    print(json.dumps(out, ensure_ascii=False))
    if not honest:
        return 0
    return 2 if seen == 0 else (1 if hits else 0)

if __name__ == "__main__":
    sys.exit(main())

# SSOT_TOOLS_REG_V1: read canonical tools inventory from tools_registry.json
def _load_tools_registry():
    import json as _j, pathlib as _p
    return _j.loads((_p.Path.home() / ".hermes" / "state" / "tools_registry.json").read_text(encoding="utf-8"))
