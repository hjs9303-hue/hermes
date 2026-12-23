#!/usr/bin/env python3
"""잘못 집은 티켓을 총괄팀 답을 기다리지 않고 대기로 돌리는 길.

사용법:
  python3 ~/.hermes/scripts/ticket_return.py --id 261213-000 --who queing_2 --summary "잘못 집음"
자기 진행중 폴더에 있는 티켓만 돌릴 수 있다(남의 일은 못 돌림).
실제 이동·기록·알림은 queue_board.py release가 맡는다.
"""
import argparse, subprocess, sys
from pathlib import Path
ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
BOARD = Path.home() / ".hermes/scripts/queue_board.py"
def main():
    p = argparse.ArgumentParser(description="잘못 집은 티켓 대기로 돌리기")
    p.add_argument("--id", required=True); p.add_argument("--who", required=True)
    p.add_argument("--summary", default="잘못 집어 대기로 돌림")
    p.add_argument("--code", default="WRONG_PICK", choices=["INFO_LACK","SCOPE_MISMATCH","VERIFY_FAIL","DEPENDENCY_WAIT","FILE_LOCK","NO_PROGRESS","DATE_GATE","DECISION_WAIT","DUPLICATE","WRONG_PICK","REPEAT_RETURN","OTHER"], help="반납 원인 코드(ORG08)")
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    mine = list((a.root / "진행중" / a.who).glob(f"*{a.id}*.md")) if (a.root / "진행중" / a.who).exists() else []
    if not mine:
        print(f"[error] {a.id} 티켓이 진행중/{a.who}/ 에 없어요. 자기 일만 돌릴 수 있어요.")
        return 2
    cmd = [sys.executable, str(BOARD), "--root", str(a.root), "release",
           "--id", a.id, "--who", a.who, "--summary", f"[{a.code}] {a.summary}"]
    return subprocess.run(cmd, timeout=60).returncode
if __name__ == "__main__":
    sys.exit(main())
