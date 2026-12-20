#!/usr/bin/env python3
"""주간 자기 단순화 측정기 (261216-93).

세 숫자를 재서 state/metrics.jsonl 에 한 줄씩 쌓고, 지난 측정과 견준다.
  1) 규칙 수   = 검사 묶음(CHECKS) 항목 수
  2) 타이머 수 = 로드된 사용자 타이머 수
  3) 경로 수   = ~/.hermes/scripts 의 .py + .sh 수

옛 이름 kr2_rule_audit_ok.py 는 261214-38 확인용이었고, 껍데기 타이머가
0개면 FAIL 을 냈다(0개가 정상인데도). 새 파일을 만들지 않고 이 파일을
주간 측정기로 재활용한다 — 경로 수를 늘리지 않으려는 것.

사용: python3 ~/.hermes/scripts/kr2_rule_audit_ok.py [--print-only]
종료코드: 0 = 지난 측정보다 안 늘었거나 첫 측정, 1 = 셋 중 하나라도 늘었다.
"""
import os, re, glob, json, subprocess, sys, datetime

HOME = os.path.expanduser("~")
METRICS = os.path.join(HOME, ".hermes", "state", "metrics.jsonl")


def sh(c):
    try:
        return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=120).stdout
    except Exception as e:
        return "ERR:" + str(e)


def count_timers():
    # list-timers 출력에서 .timer 로 끝나는 유닛 이름을 모은다(중복 제거).
    names = set()
    for line in sh("systemctl --user list-timers --all --no-pager --plain").splitlines():
        for tok in line.split():
            if tok.endswith(".timer"):
                names.add(tok)
    return len(names)


def count_paths():
    d = os.path.join(HOME, ".hermes", "scripts")
    return len(glob.glob(os.path.join(d, "*.py"))) + len(glob.glob(os.path.join(d, "*.sh")))


def count_rules():
    hq = os.path.join(HOME, ".hermes", "scripts", "hq_check_all.py")
    if not os.path.exists(hq):
        return 0
    txt = open(hq, encoding="utf-8", errors="replace").read()
    m = re.search(r"^CHECKS = \[(.*?)^\]", txt, re.S | re.M)
    if not m:
        return 0
    return len(re.findall(r"^\s{4}\(['\"][^'\"]+['\"]\s*,", m.group(1), re.M))


def last_entry():
    if not os.path.exists(METRICS):
        return None
    last = None
    with open(METRICS, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                last = json.loads(line)
            except Exception:
                continue
    return last


def main():
    now = datetime.datetime.now().astimezone()
    cur = {
        "ts": now.isoformat(timespec="seconds"),
        "ticket": "261216-93",
        "rules": count_rules(),
        "timers": count_timers(),
        "paths": count_paths(),
    }
    prev = last_entry()
    if prev:
        cur["prev_ts"] = prev.get("ts")
        cur["delta"] = {
            k: cur[k] - prev.get(k, cur[k]) for k in ("rules", "timers", "paths")
        }
    grew = [k for k, v in (cur.get("delta") or {}).items() if v > 0]

    print(f"규칙 수 {cur['rules']} · 타이머 수 {cur['timers']} · 경로 수 {cur['paths']}")
    if prev:
        print(f"지난 측정({prev.get('ts')}) 대비: " +
              ", ".join(f"{k} {v:+d}" for k, v in cur["delta"].items()))
    else:
        print("첫 측정 — 견줄 지난 값이 없어 기준선으로만 남깁니다.")
    print("판정:", "늘어남 " + ",".join(grew) if grew else "순증 없음(OK)")

    if "--print-only" not in sys.argv:
        os.makedirs(os.path.dirname(METRICS), exist_ok=True)
        with open(METRICS, "a", encoding="utf-8") as f:
            f.write(json.dumps(cur, ensure_ascii=False) + "\n")
        print("기록:", METRICS)
    return 1 if grew else 0


if __name__ == "__main__":
    sys.exit(main())
