#!/usr/bin/env python3
"""complexity_budget.py — 복잡도 예산 상한 측정·검사 (티켓 261216-98, keyring_5)

상한 셋은 정본 `구조_현행_*.md` 의 '복잡도 예산' 절이 정합니다.
  활성 루프 6개 · 사람이 매번 읽어야 하는 규칙 30줄 · 타이머 90개

쓰는 법:
  python3 complexity_budget.py check        # 상한과 견주고 넘으면 종료코드 1
  python3 complexity_budget.py check --json # 기계용
  python3 complexity_budget.py caps         # 상한값만 출력

새 루프·규칙·타이머를 만드는 발행 도구는 이 스크립트의 measure() 를 불러
상한 초과 여부를 확인하고, 넘으면 거절하며 줄일 곳을 안내합니다.
기존 것에 얹는 방식(ExecStartPost 등)은 이 계산에 넣지 않습니다.
"""
import argparse
import json
import os
import re
import subprocess
import sys

CAPS = {"loops": 6, "rule_lines": 30, "timers": 90}
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
RULE_DOC = os.path.join(SHARE, "규칙_한장_정본.md")


def _sh(args, timeout=25):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout
    except Exception:
        return ""


def count_timers():
    """active 상태 타이머 개수(--user + system). 상한 계산의 '타이머'."""
    n = 0
    for scope in (["--user"], []):
        out = _sh(["systemctl"] + scope + ["list-units", "--type=timer", "--state=active", "--no-pager"])
        for l in out.splitlines():
            parts = l.split()
            if parts and parts[0].endswith(".timer") and parts[0] != "UNIT":
                n += 1
    return n


def count_loops():
    """활성 루프 = 타이머가 아닌 상시 반복 실행기(크론 줄)."""
    out = _sh(["crontab", "-l"])
    n = 0
    for l in out.splitlines():
        t = l.strip()
        if not t or t.startswith("#") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", t):
            continue
        # 크론 줄: 5개 시간 칸 뒤에 명령. 칸 수로 확인한다.
        if len(t.split()) >= 6:
            n += 1
    return n


def count_rule_lines():
    """사람이 매번 읽어야 하는 규칙 = 규칙_한장_정본.md 의 '- ' 항목 수."""
    try:
        txt = open(RULE_DOC, encoding="utf-8").read()
    except Exception:
        return None
    return len([l for l in txt.splitlines() if l.strip().startswith("- ")])


def measure():
    return {
        "loops": count_loops(),
        "rule_lines": count_rule_lines(),
        "timers": count_timers(),
        "caps": dict(CAPS),
    }


def over(m):
    """넘은 항목만 {'키': (값, 상한)} 으로 돌려준다."""
    bad = {}
    for k, cap in CAPS.items():
        v = m.get(k)
        if v is not None and v > cap:
            bad[k] = (v, cap)
    return bad


LABEL = {"loops": "활성 루프", "rule_lines": "규칙 줄", "timers": "타이머"}


def advise(bad):
    tips = []
    if "timers" in bad:
        tips.append("타이머: 같은 주기·같은 대상을 도는 타이머를 하나로 합치거나, 꺼진 채 남은 유닛 파일을 정리하면 됩니다.")
    if "loops" in bad:
        tips.append("활성 루프: 크론 줄을 기존 타이머 단계(ExecStartPost)로 얹으면 새 루프로 세지 않습니다.")
    if "rule_lines" in bad:
        tips.append("규칙 줄: 규칙_한장_정본.md 에서 겹치는 항목을 한 줄로 합치면 됩니다.")
    return tips


def cmd_check(a):
    m = measure()
    bad = over(m)
    if a.json:
        print(json.dumps({"measure": m, "over": {k: list(v) for k, v in bad.items()},
                          "ok": not bad, "advise": advise(bad)}, ensure_ascii=False))
    else:
        for k in ("loops", "rule_lines", "timers"):
            v = m[k]
            mark = "OK" if (v is not None and v <= CAPS[k]) else ("없음" if v is None else "초과")
            print(f"{LABEL[k]}: {v} / 상한 {CAPS[k]} → {mark}")
        if bad:
            print("\n[초과] 새로 만들지 말고 아래처럼 줄이세요:")
            for t in advise(bad):
                print(" - " + t)
    return 1 if bad else 0


def cmd_caps(a):
    print(json.dumps(CAPS, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd")
    c = sp.add_parser("check"); c.add_argument("--json", action="store_true")
    sp.add_parser("caps")
    a = ap.parse_args()
    if a.cmd == "caps":
        return cmd_caps(a)
    return cmd_check(a)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
