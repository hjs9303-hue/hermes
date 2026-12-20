#!/usr/bin/env python3
"""품질 게이트 — 코드 크기 · JSON 스키마 · 백업 · 회귀 테스트를 한 번에.

왜: 5년 유지의 핵심은 '사람이 기억하는 것'이 아니라 '자동으로 막아 주는 것'이다.
    이 스크립트 하나가 돌면, 나쁜 상태로 넘어가는 것을 기계가 막는다.

쓰는 법:
    python3 quality_gate.py            # 전부 검사 (테스트 포함)
    python3 quality_gate.py --fast     # 테스트 빼고 빠르게
    python3 quality_gate.py --json

종료코드 0 = 통과, 1 = 문제 있음.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS = Path("/home/fred9303/.hermes/scripts")
DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")


def run(cmd, cwd=None, timeout=180):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "시간 초과"
    except Exception as e:
        return 125, str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    checks = []

    # 1. 코드 크기 (래칫)
    rc, out = run([sys.executable, str(SCRIPTS / "code_size_guard.py")], timeout=120)
    tail = [l for l in out.strip().split("\n") if l.strip()][-3:]
    checks.append({"name": "코드 크기", "ok": rc == 0, "detail": " / ".join(tail)})

    # 1b. 모듈 고정 (조립본==라이브, 어긋나면 실패)
    rc, out = run([sys.executable, str(SCRIPTS / "modular_freeze_check.py")], timeout=180)
    tail = [l for l in out.strip().split("\n") if l.strip()][-3:]
    checks.append({"name": "모듈 고정", "ok": rc == 0, "detail": " / ".join(tail)})

    # 2. JSON 스키마 (바뀐 것만 — 전체는 오래 걸린다)
    rc, out = run([sys.executable, str(SCRIPTS / "json_schema_guard.py"), "--check", "--changed"],
                  timeout=120)
    tail = [l for l in out.strip().split("\n") if l.strip()][-2:]
    checks.append({"name": "JSON 스키마", "ok": rc == 0, "detail": " / ".join(tail)})

    # 3. 백업
    rc, out = run([sys.executable, str(SCRIPTS / "backup_map.py"), "--check"], timeout=90)
    tail = [l for l in out.strip().split("\n") if l.strip()][-2:]
    checks.append({"name": "백업", "ok": rc == 0, "detail": " / ".join(tail)})

    # 4. 회귀 테스트
    if not a.fast:
        rc, out = run([sys.executable, "-m", "pytest", "tests/", "-q", "--tb=no"],
                      cwd=str(DASH), timeout=180)
        tail = [l for l in out.strip().split("\n") if l.strip()][-2:]
        checks.append({"name": "회귀 테스트", "ok": rc == 0, "detail": " / ".join(tail)})

    # 5. 서버 살아 있나 (healthz)
    rc, out = run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "5",
                   "http://127.0.0.1:8082/healthz"], timeout=15)
    ok = out.strip() in ("200", "503")
    checks.append({"name": "서버 응답", "ok": ok, "detail": f"healthz {out.strip()}"})

    bad = [c for c in checks if not c["ok"]]

    if a.json:
        print(json.dumps({"at": datetime.now().isoformat(timespec="seconds"),
                          "ok": not bad, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        print(f"품질 게이트 ({datetime.now():%Y-%m-%d %H:%M})\n")
        for c in checks:
            print(f"{'✅' if c['ok'] else '❌'} {c['name']:10} {c['detail']}")
        print()
        if bad:
            print(f"❌ {len(bad)}개 항목이 문제입니다.")
        else:
            print("✅ 모두 통과")

    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
