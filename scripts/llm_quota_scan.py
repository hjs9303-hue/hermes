#!/usr/bin/env python3
"""0-token LLM quota & leak scanner (registered in state/scan_registry.json as #13).
Synced directly with state/llm_router.json single source of truth."""
import collections, json, pathlib, sys

H = pathlib.Path.home() / ".hermes"

def main() -> int:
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
    sdir = H / "scripts"
    for p in sorted(sdir.rglob("*.py")):
        sp_str = str(p)
        if any(skip in sp_str for skip in ("/_archive", "/archive/", "/bak_", "llm_quota_scan.py")):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "chat/completions" in txt and "x-hermes-agent" not in txt:
            missing_tag.append(str(p.relative_to(H)))
        if "api.mistral.ai" in txt:
            mistral_refs.append(str(p.relative_to(H)))

    # 2) Last 200 llm-usage.jsonl entries
    up = H / "logs/llm-usage.jsonl"
    empty_cnt = 0
    news_cnt = 0
    total = 0
    by_provider = collections.Counter()
    if up.exists():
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
    out = {
        "scanner": "llm-quota-scan",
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
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())

# SSOT_TOOLS_REG_V1: read canonical tools inventory from tools_registry.json
def _load_tools_registry():
    import json as _j, pathlib as _p
    return _j.loads((_p.Path.home() / ".hermes" / "state" / "tools_registry.json").read_text(encoding="utf-8"))
