#!/usr/bin/env python3
"""timer_override_check — 타이머 override.conf 가 systemd 파싱을 깨뜨리는지 reload 전에 잡는다.

배경(2026-12-20 18:19): ~/.config/systemd/user/*.timer.d/override.conf 여러 개가
값 없는 `OnCalendar=` (초기화 줄)만 남은 채 daemon-reload 되어 systemd 가
`Timer unit lacks value setting. Refusing.` 으로 타이머를 거부했다.
이 검사는 그 상태를 미리 찾아낸다.

사용:
  python3 timer_override_check.py          # 점검만(문제 있으면 rc=1)
  python3 timer_override_check.py --fix    # 문제 파일에서 값 없는 OnCalendar= 줄 제거
  python3 timer_override_check.py --json   # 기계용 한 줄 JSON (hq_check_all 배선용)
환경변수 TIMER_UNIT_DIR 로 검사 폴더를 바꿀 수 있다(시험용).
"""
import glob
import os
import sys

UNIT_DIR = os.environ.get("TIMER_UNIT_DIR") or os.path.expanduser("~/.config/systemd/user")


def scan(fix=False):
    bad = []
    paths = sorted(glob.glob(os.path.join(UNIT_DIR, "*.timer.d", "override.conf")))
    for path in paths:
        try:
            text = open(path, encoding="utf-8").read()
        except OSError as e:
            bad.append((path, "읽기 실패: %s" % e))
            continue
        vals = []
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("OnCalendar="):
                vals.append(s.split("=", 1)[1].strip())
        if not vals:
            continue  # OnCalendar 를 건드리지 않는 override
        if any(vals):
            continue
        bad.append((path, "OnCalendar 초기화 줄만 있고 값이 0개 → systemd refuses"))
        if not fix:
            continue
        kept = [l for l in text.splitlines() if l.strip() != "OnCalendar="]
        if not any(l.strip() for l in kept):
            os.remove(path)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(kept) + "\n")
    return bad, len(paths)


def main(argv):
    import json as _json
    fix = "--fix" in argv
    as_json = "--json" in argv
    bad, total = scan(fix)
    # 261231-786 체크2: override 0개(폴더 없음/빈 폴더)인데 OK rc0 거짓통과 금지.
    # 롤백 TIMER_OVERRIDE_HONEST_V1=0.
    honest = os.getenv("TIMER_OVERRIDE_HONEST_V1", "1") != "0"
    seen = total
    status = "NOT_SEEN" if seen == 0 else ("HITS" if bad else "OK")
    if as_json:
        print(_json.dumps({"ok": (not bad and seen > 0) if honest else not bad,
                           "status": status if honest else ("HITS" if bad else "OK"),
                           "hits": len(bad), "seen": seen,
                           "bad": len(bad), "total": total,
                           "items": [{"path": p, "why": w} for p, w in bad]},
                          ensure_ascii=False))
        if honest and seen == 0:
            return 2
        return 1 if bad else 0
    for p, why in bad:
        print("BAD %s — %s%s" % (p, why, " (고침)" if fix else ""))
    if honest and seen == 0:
        print("NOT_SEEN override 0개 — 검사 대상을 못 봤다")
        return 2
    if not bad:
        print("OK override %d개 모두 OnCalendar 값이 살아 있다" % total)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
