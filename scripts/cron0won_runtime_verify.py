#!/usr/bin/env python3
"""0원 크론 래퍼: runtime-verify-daily (원 잡 089c11c2f727, 매일 04:00).

목적
- 이 잡은 no_agent 필드가 없어 에이전트 경로로 가고, 프롬프트가 비어 있어 LLM 이 스크립트
  실패 문구만 옮겨 적고 있었다. no_agent 로 돌려 하루 1회 LLM 호출을 0원으로 만든다.
- 원 스크립트 run_runtime_verify.py 를 HERMES_HOME 을 고정해 그대로 실행한다.

동작
- [verify] PASS 또는 WARNING(...) (exit 0) → 로그만 남기고 stdout 비움(조용히 성공).
- [verify] FAIL(n) (exit 1) → [verify] 줄과 '-' 오류 항목만 골라 stdout 으로 내고 exit 1.
- 스크립트가 이상하게 끝나면 stderr/stdout 꼬리를 내고 exit 1.

롤백: jobs.json.bak_noagent4_261226 복원(또는 `hermes -p default cron edit 089c11c2f727 --agent`)
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
LOG = HERMES / "logs" / "cron0won_runtime_verify.log"
RUNNER = SCRIPTS / "run_runtime_verify.py"


def _log(text: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {text}\n")
        tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-300:]
        LOG.write_text("\n".join(tail) + "\n", encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    env = {**os.environ, "HERMES_HOME": str(HERMES)}
    env["PYTHONPATH"] = os.pathsep.join(
        [p for p in [str(HERMES), str(SCRIPTS), str(HERMES / "libs"), env.get("PYTHONPATH", "")] if p]
    )
    try:
        proc = subprocess.run(
            [sys.executable, str(RUNNER)],
            capture_output=True,
            text=True,
            timeout=220,
            cwd=str(HERMES),
            env=env,
        )
    except subprocess.TimeoutExpired:
        _log("TIMEOUT 220s")
        print("runtime-verify 실패: 220초 시간 초과")
        return 1
    except Exception as exc:  # noqa: BLE001
        _log(f"ERROR {exc}")
        print(f"runtime-verify 실패: 실행 오류 {exc}")
        return 1

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    lines = out.splitlines()
    head = next((l for l in lines if l.startswith("[verify]")), "")
    errors = [l for l in lines if l.lstrip().startswith("- ")]

    if proc.returncode == 0:
        status = head or "rc=0"
        _log(f"OK {status} warns={sum(1 for l in lines if l.lstrip().startswith('- '))}")
        return 0

    if head.startswith("[verify] FAIL"):
        body = [head] + errors[:15]
        if len(errors) > 15:
            body.append(f"  ... 외 {len(errors) - 15}건")
        _log("FAIL " + " | ".join(body))
        print("\n".join(body))
        return 1

    tail = (out or err).splitlines()[-8:]
    _log(f"RC={proc.returncode} " + " | ".join(tail))
    print(f"runtime-verify 실패: rc={proc.returncode}")
    for line in tail:
        print(line)
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"runtime-verify 실패: 예기치 않은 오류 {exc}")
        sys.exit(1)
