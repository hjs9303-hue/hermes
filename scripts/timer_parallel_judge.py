#!/usr/bin/env python3
"""병행 로그 판정 (261217-141 개선, 2026-12-20 muse_3).

판정을 나눈다:
- DUPLICATE_STOP: 번들 타이머와 옛 타이머가 동시에 active = 중복 실행 위험, 반드시 멈춤 (exit 2)
- UNHEALTHY_STOP: 옛 유닛이 실제로 실패 중 (exit 2)
- STALE_LOG_WARN: 비교 로그만 낡음, 유닛은 건강 = 전환을 영원히 막지 않음 (exit 0, 경고만)
- STALE_CRITERIA: 없는 유닛을 검사하던 낡은 기준 (이주 확인되면 경고만)
- OK
"""
import datetime, json, pathlib, subprocess, sys

H = pathlib.Path.home()
BUNDLES = {
    "verify": {"log": H/".hermes/logs/hermes_verify_bundle_compare.jsonl",
               "bundle_timer": "hermes-verify-bundle",
               "legacy": ["hermes-pipeline-audit"],
               "migrated": {"collector-freshness-check": "reconcile_post_async.py"}},
    "news": {"log": H/".hermes/logs/hermes_news_bundle_compare.jsonl",
             "bundle_timer": "hermes-news-bundle",
             "legacy": ["bridge-raw-news", "hermes-news-consumer", "hermes-news-repair",
                        "hermes-news-e2e-smoke", "hermes-news-intelligence"],
             "migrated": {}},
}

def sh(*a):
    try:
        p = subprocess.run(a, capture_output=True, text=True, timeout=15)
        return (p.stdout or "").strip()
    except Exception:
        return "err"

def last_ts(path):
    try:
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        return json.loads(lines[-1]).get("ts", ""), len(lines)
    except Exception:
        return "", 0

def judge(name, cfg, stale_hours=2.0):
    verdicts = []
    bundle_active = sh("systemctl", "--user", "is-active", cfg["bundle_timer"] + ".timer") == "active"
    legacy_active = [u for u in cfg["legacy"]
                     if sh("systemctl", "--user", "is-active", u + ".timer") == "active"]
    if bundle_active and legacy_active:
        verdicts.append(("DUPLICATE_STOP", f"번들과 옛 타이머 동시 active: {legacy_active}"))
    for u in cfg["legacy"]:
        en = sh("systemctl", "--user", "is-enabled", u + ".timer")
        if en == "not-found":
            verdicts.append(("STALE_CRITERIA", f"{u} 타이머 없음"))
            continue
        res = sh("systemctl", "--user", "show", u + ".service", "-p", "Result", "--value")
        if res not in ("success", "exec-condition", ""):
            verdicts.append(("UNHEALTHY_STOP", f"{u} Result={res}"))
    for u, via in cfg["migrated"].items():
        if sh("systemctl", "--user", "is-enabled", u + ".timer") == "not-found":
            verdicts.append(("STALE_CRITERIA", f"{u}는 {via}로 이주됨, 검사 기준에서 제외"))
    ts, n = last_ts(cfg["log"])
    age_h = None
    try:
        age_h = (datetime.datetime.now() - datetime.datetime.fromisoformat(ts)).total_seconds() / 3600
    except Exception:
        pass
    if age_h is None or age_h > stale_hours:
        verdicts.append(("STALE_LOG_WARN", f"비교 로그 마지막 {ts or '없음'} ({n}줄), 유닛 건강하면 전환 차단 사유 아님"))
    if not verdicts:
        verdicts.append(("OK", f"로그 {ts} {n}줄"))
    return {"bundle": name, "bundle_active": bundle_active, "legacy_active": legacy_active,
            "log_last": ts, "log_lines": n, "verdicts": verdicts}

def main():
    out = [judge(k, v) for k, v in BUNDLES.items()]
    stop = any(v[0].endswith("_STOP") for b in out for v in b["verdicts"])
    print(json.dumps({"stop": stop, "bundles": out}, ensure_ascii=False, indent=1))
    return 2 if stop else 0

if __name__ == "__main__":
    raise SystemExit(main())
