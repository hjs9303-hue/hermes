#!/usr/bin/env python3
"""zero_recovery_ladder.py — 장애 자동 복구 사다리 판정 (AA065).

기존 self_heal.py는 죽은 서비스를 볼 때마다 다시 재시작해 반복 실패를
세지 않는다. 이 도구는 대상별 연속 실패 횟수를 상태 파일에 쌓아
1회 재시작 허용, 2회 격리 표시, 3회 멈춤+보고로 판정한다.
기본은 읽기 전용 판정만 하며 실제 재시작은 하지 않는다.
"""
import argparse, datetime, json, os, pathlib, subprocess, sys

STATE = pathlib.Path.home() / ".hermes" / "state" / "recovery_ladder.json"

def ladder(failures):
    """연속 실패 횟수 -> 사다리 단계. 합성 시험용 순수 함수."""
    if failures <= 0:
        return "정상"
    if failures == 1:
        return "재시작1회"
    if failures == 2:
        return "격리표시"
    return "멈춤보고"

def update(state, checks):
    """checks: {대상: 정상여부} -> 새 상태와 판정 목록."""
    out = []
    for name, ok in checks.items():
        prev = int((state.get(name) or {}).get("failures") or 0)
        failures = 0 if ok else prev + 1
        recovered = bool(ok and prev > 0)
        state[name] = {"failures": failures, "stage": ladder(failures),
                       "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M KST")}
        out.append({"대상": name, "정상": ok, "연속실패": failures,
                    "단계": ladder(failures), "복구됨": recovered})
    return state, out

def real_checks():
    def active(unit):
        r = subprocess.run(["systemctl", "--user", "is-active", unit],
                           capture_output=True, text=True, timeout=30)
        return r.stdout.strip() == "active"
    r = subprocess.run(["systemctl", "--user", "--failed", "--no-pager", "--no-legend"],
                       capture_output=True, text=True, timeout=30)
    failed = [l for l in r.stdout.splitlines() if l.strip()]
    r = subprocess.run(["systemctl", "--user", "list-timers", "--no-pager", "--no-legend"],
                       capture_output=True, text=True, timeout=30)
    timers = len([l for l in r.stdout.splitlines() if l.strip()])
    load1 = os.getloadavg()[0]
    checks = {
        "hermes-gateway": active("hermes-gateway.service"),
        "bridge-watchdog타이머": active("bridge-watchdog.timer"),
        "실패유닛0": len(failed) == 0,
        "타이머85개이상": timers >= 80,
        "부하10미만": load1 < 10,
    }
    return checks, {"실패유닛": len(failed), "타이머": timers, "부하1분": round(load1, 2)}

def self_test():
    state, seq = {}, []
    for ok in (False, False, False, True):
        state, out = update(state, {"svc": ok})
        seq.append(out[0]["단계"] + ("/복구" if out[0]["복구됨"] else ""))
    assert seq == ["재시작1회", "격리표시", "멈춤보고", "정상/복구"], seq
    print("self-test PASS", " -> ".join(seq))
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--record", action="store_true", help="상태 파일에 이번 판정을 쌓는다")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    checks, extra = real_checks()
    state, out = update(state, checks)
    if a.record:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    result = {"기준시각": datetime.datetime.now().strftime("%Y-%m-%d %H:%M KST"),
              **extra, "판정": out,
              "복구기록": [x["대상"] for x in out if x["복구됨"]],
              "격리": [x["대상"] for x in out if x["단계"] in ("격리표시", "멈춤보고")]}
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"장애 복구 사다리 {result['기준시각']} · 타이머 {extra['타이머']}개 · 실패유닛 {extra['실패유닛']}개 · 부하 {extra['부하1분']}")
        for x in out:
            print(f"  {x['대상']}: {'정상' if x['정상'] else '실패'} 연속{x['연속실패']}회 단계={x['단계']}")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_recovery_ladder', 1, True)
    sys.exit(main())
