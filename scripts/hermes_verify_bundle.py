#!/usr/bin/env python3
"""검증 타이머 묶음 통합 실행기 (티켓 261214-39).

대상:
  - collector-freshness-check (타이머 없음, reconcile 직접 호출로 이주됨)
  - hermes-pipeline-audit (6시간 주기, 활성)
  - hermes-queue-auto-verify (실제로는 enabled/active, 5분 주기 — 건드리지 않음)

모드:
  --compare (기본): 3일 병행 기간 동안 기존 2개 타이머와 나란히 상태·최근 결과를 비교 기록(중복 알림 없음).
  --apply         : 3일 병행 검증 완료 후 옛 타이머를 끄고 본 실행기로 전환할 때 사용.
"""
import argparse
import datetime
import json
import pathlib
import subprocess

LOG_PATH = pathlib.Path("/home/fred9303/.hermes/logs/hermes_verify_bundle_compare.jsonl")
STATE_PATH = pathlib.Path("/home/fred9303/.hermes/state/hermes_verify_bundle_state.json")
LEGACY_ACTIVE = []
# hermes-pipeline-audit 타이머는 141 1단계에서 꺼지고 hermes-verify-bundle
# 타이머(--apply, 30분)가 6시간 슬롯으로 서비스를 직접 돌린다. 낡은 기준이라 제외(261220-243).
# collector-freshness-check 타이머는 사라졌지만 검사는 reconcile_post_async.py가
# collector_freshness_check.py를 직접 불러 계속 돈다(2026-12-20 확인). 낡은 기준이라 제외.
MIGRATED = {"collector-freshness-check": "reconcile_post_async.py -> collector_freshness_check.py"}
LEGACY_DISABLED = ["hermes-pipeline-audit", "hermes-queue-auto-verify"]


def sh(*args, timeout=15):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip()
    except Exception as e:
        return 99, f"err:{e}"


def inspect_unit(base):
    _, en = sh("systemctl", "--user", "is-enabled", f"{base}.timer")
    _, ac = sh("systemctl", "--user", "is-active", f"{base}.timer")
    _, props = sh(
        "systemctl", "--user", "show", f"{base}.service",
        "-p", "Result", "-p", "ExecMainStatus", "-p", "ExecMainExitTimestamp",
    )
    kv = {}
    for line in props.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return {
        "unit": base,
        "timer_enabled": en,
        "timer_active": ac,
        "svc_result": kv.get("Result", ""),
        "svc_exit_code": kv.get("ExecMainStatus", ""),
        "svc_last_exit": kv.get("ExecMainExitTimestamp", ""),
    }


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="실제 실행(3일 병행 완료 후 전환용)")
    ap.add_argument("--compare", action="store_true", help="3일 병행 비교 기록만 수행(기본값)")
    args = ap.parse_args()

    now = datetime.datetime.now()
    mode = "apply" if args.apply else "compare"
    snapshot = [inspect_unit(u) for u in LEGACY_ACTIVE + LEGACY_DISABLED]
    record = {"ts": now.isoformat(timespec="seconds"), "mode": mode, "legacy": snapshot}
    rc = 0

    if args.apply:
        st = load_state()
        ran = []
        # 신선도 검사는 reconcile 경로가 맡는다. 여기서 또 돌리면 중복이라 돌리지 않는다.
        ran.append({"unit": "collector-freshness-check", "rc": 0, "via": MIGRATED["collector-freshness-check"]})
        slot_6h = f"{now.strftime('%Y-%m-%d')}-{now.hour // 6}"
        if st.get("last_audit_slot") != slot_6h:
            r2, _ = sh("systemctl", "--user", "start", "hermes-pipeline-audit.service", timeout=180)
            ran.append({"unit": "hermes-pipeline-audit.service", "rc": r2})
            st["last_audit_slot"] = slot_6h
            save_state(st)
        record["ran"] = ran
        if any(x["rc"] != 0 for x in ran):
            rc = 1
    else:
        bad = [
            u["unit"] for u in snapshot
            if u["unit"] in LEGACY_ACTIVE and (u["timer_active"] != "active" or u["svc_result"] not in ("success", "exec-condition", ""))
        ]
        record["anomalies"] = bad

    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps(record, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
