#!/usr/bin/env python3
"""뉴스 타이머 묶음 통합 실행기 (티켓 261214-39).

역할:
  --role ingest : 수집 1 (bridge-raw-news + hermes-news-consumer)
  --role ops    : 복구·점검 1 (hermes-news-repair 10분 + hermes-news-e2e-smoke 6시간 + hermes-news-intelligence 06:30)

모드:
  --compare (기본): 3일 병행 기간 동안 기존 5개 타이머와 나란히 상태·최근 결과·종료코드를 비교 기록한다(중복 실행·중복 알림 없음).
  --apply         : 3일 병행 검증 완료 후 옛 타이머를 끄고 본 실행기로 전환할 때 사용.
"""
import argparse
import datetime
import json
import pathlib
import subprocess
import sys

LOG_PATH = pathlib.Path("/home/fred9303/.hermes/logs/hermes_news_bundle_compare.jsonl")
STATE_PATH = pathlib.Path("/home/fred9303/.hermes/state/hermes_news_bundle_state.json")

ROLES = {
    "ingest": ["bridge-raw-news", "hermes-news-consumer"],
    "ops": ["hermes-news-repair", "hermes-news-e2e-smoke", "hermes-news-intelligence"],
}


def sh(*args, timeout=15):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip()
    except Exception as e:
        return 99, f"err:{e}"


def inspect_unit(base):
    rc1, en = sh("systemctl", "--user", "is-enabled", f"{base}.timer")
    rc2, ac = sh("systemctl", "--user", "is-active", f"{base}.timer")
    rc3, props = sh(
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


def unit_anomalies(snapshot):
    # 261220-1726D: 종료코드가 0이 아닌데 Result만 success인 경우도 이상으로 본다
    # 261220-1857B: 점검 목록·항목 모양이 깨져도 traceback 없이 이상으로 센다
    if not isinstance(snapshot, (list, tuple)):
        return ["<snapshot>"]
    out = []
    for u in snapshot:
        if not isinstance(u, dict) or not u.get("unit"):
            out.append("<broken>")
            continue
        en = str(u.get("timer_enabled") or "").strip()
        ac = str(u.get("timer_active") or "").strip()
        # 261222 news-1: NY-P3 intentionally disabled+inactive = retired, not anomaly
        # 261225-P1-TIMER-CRON-UNIFY: 통합으로 유닛 파일을 backup 으로 옮긴 타이머는 not-found(또는 빈값) + inactive = retired.
        if en in ("disabled", "not-found", "") and ac == "inactive" and u.get("svc_result") in ("success", "exec-condition", ""):
            continue
        if (ac != "active"
                or u.get("svc_result") not in ("success", "exec-condition", "")
                or str(u.get("svc_exit_code") or "").strip() not in ("", "0")):
            out.append(u["unit"])
    return out


def compare_gap_seconds(last, now_dt=None):
    """마지막 비교 뒤 지난 초. 깨진·미래 시각은 비교를 진행하게 큰 값을 준다 (261220-1726D)."""
    try:
        gap = ((now_dt or datetime.datetime.now()) - datetime.datetime.fromisoformat(last)).total_seconds()
    except Exception:
        return 99999
    return gap if gap >= 0 else 99999


def load_state():
    # 261220-1406: 파일 없음만 첫 시작으로 보고, 깨진 상태는 빈 값으로 덮지 않는다
    try:
        st = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as exc:
        raise RuntimeError(f"상태파일 깨짐, 덮지 않고 멈춤: {STATE_PATH}: {exc}") from exc
    if not isinstance(st, dict):
        raise RuntimeError(f"상태파일이 객체가 아님, 덮지 않고 멈춤: {STATE_PATH}")
    return st


def save_state(st):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def run_apply(role, now=None):
    # 261220-1825B: 실패한 smoke·intelligence는 했다고 기록하지 않아 다음 회차에 재시도한다
    now = now or datetime.datetime.now()
    st = load_state()
    ran = []
    if role == "ingest":
        for svc in ("bridge-raw-news.service", "hermes-news-consumer.service"):
            rc, out = sh("systemctl", "--user", "start", svc, timeout=300)
            ran.append({"unit": svc, "rc": rc})
    else:
        # 10분마다 repair
        rc, _ = sh("systemctl", "--user", "start", "hermes-news-repair.service", timeout=600)
        ran.append({"unit": "hermes-news-repair.service", "rc": rc})
        # 6시간마다 smoke (03, 09, 15, 21시)
        slot_6h = f"{now.strftime('%Y-%m-%d')}-{now.hour // 6}"
        if now.hour in (3, 9, 15, 21) and st.get("last_smoke_slot") != slot_6h:
            rc, _ = sh("systemctl", "--user", "start", "hermes-news-e2e-smoke.service", timeout=420)
            ran.append({"unit": "hermes-news-e2e-smoke.service", "rc": rc})
            if rc == 0:
                st["last_smoke_slot"] = slot_6h
        # 매일 06:30 이후 1회 intelligence
        today = now.strftime("%Y-%m-%d")
        if (now.hour > 6 or (now.hour == 6 and now.minute >= 30)) and st.get("last_intel_day") != today:
            rc, _ = sh("systemctl", "--user", "start", "hermes-news-intelligence.service", timeout=960)
            ran.append({"unit": "hermes-news-intelligence.service", "rc": rc})
            if rc == 0:
                st["last_intel_day"] = today
        save_state(st)
    return ran


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("ingest", "ops"), required=True)
    mode_group = ap.add_mutually_exclusive_group()
    mode_group.add_argument("--apply", action="store_true", help="실제 실행(3일 병행 완료 후 전환용)")
    mode_group.add_argument("--compare", action="store_true", help="3일 병행 비교 기록만 수행(기본값)")
    args = ap.parse_args()

    now = datetime.datetime.now().isoformat(timespec="seconds")
    mode = "apply" if args.apply else "compare"
    snapshot = [inspect_unit(u) for u in ROLES[args.role]]
    record = {"ts": now, "role": args.role, "mode": mode, "legacy": snapshot}
    rc = 0
    if args.apply:
        try:
            ran = run_apply(args.role)
        except RuntimeError as exc:  # 261220-1857B 상태파일 깨짐은 traceback이 아니라 실패로
            print(json.dumps({"status": "FAIL", "role": args.role, "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1
        record["ran"] = ran
        if any(x["rc"] != 0 for x in ran):
            rc = 1
    else:
        # 병행 비교 모드: 기존 유닛 중 비정상 실패(exit != 0이고 exec-condition 아닌 경우)가 있으면 기록
        bad = unit_anomalies(snapshot)
        record["anomalies"] = bad
        if bad:
            rc = 1

    if mode == "compare":
        try:
            st = load_state()
        except RuntimeError as exc:  # 261220-1857B
            print(json.dumps({"status": "FAIL", "role": args.role, "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
            return 1
        key = f"last_compare_{args.role}"
        last = st.get(key, "")
        gap = compare_gap_seconds(last)
        if gap < 1500:
            print(json.dumps({"skipped": "throttle", "role": args.role, "gap_sec": int(gap),
                              "anomalies": record.get("anomalies", [])}, ensure_ascii=False))
            return rc
        st[key] = now; save_state(st)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps(record, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
