#!/usr/bin/env python3
"""하루 한 번 계약 검사 (티켓 261216-79).

격리된 임시 보드에서 **발행(add) → 선점(claim) → 완료(done)** 한 바퀴를 돌려
작업판이 살아 있는지 스스로 증명한다. 실제 보드(백로그_큐)와 상태 파일은
절대 건드리지 않는다(임시 root + 임시 QUEUE_STATE_PATH 둘 다 분리).

판정
  * 정상: 세 단계가 모두 통과하고 시험 티켓이 완료/ 로 옮겨지면 조용히 끝난다(rc=0).
  * 막힘: 한 단계라도 실패하면 --notify 일 때 지우님께 한 줄 알린다(rc=1).
  * 가짜 통과 금지: 검사 명령이 없는 시험 티켓이 완료로 닫히면 실패로 본다.
    (완료 게이트가 실제로 막는지도 매번 같이 확인한다.)

사용: python3 contract_check.py [--notify] [--dry-notify] [-v]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

QB = Path("/home/fred9303/.hermes/scripts/queue_board.py")
NOTIFY = Path("/home/fred9303/.local/bin/n100-notify")
WHO = "contract_check"


def qb(root, state, *args, timeout=90):
    env = dict(os.environ)
    env["QUEUE_STATE_PATH"] = str(state)
    # 보드 락도 따로 쓴다. 이걸 안 나누면 이 검사가 `queue_board.py done` 의
    # verify_cmd 로 불릴 때 같은 락을 두 번 잡으려다 BOARD_BUSY 로 스스로 막힌다
    # (2026-12-16 실사고). 락 파일만 임시로 나누면 실제 보드는 여전히 안 건드린다.
    env["QUEUE_BOARD_LOCK"] = str(state) + ".board.lock"
    env["QUEUE_BOARD_LOCK_TIMEOUT"] = "5"
    return subprocess.run(
        [sys.executable, str(QB), "--root", str(root), "--no-event", *args],
        capture_output=True, text=True, timeout=timeout, env=env)


def send_alert(title, msg, dry):
    """지우님 폰 한 줄 알림. dry 면 보내지 않고 보낼 내용만 찍는다."""
    if dry:
        print("[dry-notify] 제목=%s / 내용=%s" % (title, msg))
        return "dry"
    if not NOTIFY.exists():
        print("[notify] n100-notify 없음 — 알림 못 보냄", file=sys.stderr)
        return "missing"
    try:
        r = subprocess.run([str(NOTIFY), title, msg], capture_output=True,
                           text=True, timeout=15)
        return (r.stdout or r.stderr or "").strip()[:200]
    except Exception as e:  # noqa: BLE001
        return "error:%s" % e


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notify", action="store_true", help="막혔을 때 지우님께 알린다")
    ap.add_argument("--dry-notify", action="store_true", help="알림을 보내지 않고 내용만 확인")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    stamp = time.strftime("%m%d_%H%M%S")
    tmp = Path(tempfile.mkdtemp(prefix="contract_"))
    root = tmp / "board"
    state = tmp / "state.json"
    (root / "대기").mkdir(parents=True)
    (root / "진행중").mkdir(parents=True)
    tid = "CT-" + stamp
    steps, fail = [], None

    def rec(name, ok, detail=""):
        steps.append("%s %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if detail else ""))
        if a.verbose:
            print(steps[-1])

    try:
        # 1) 발행
        r = qb(root, state, "add", "--allow-machine-id", "--id", tid, "--title", "계약검사 시험 티켓",
               "--size", "작음", "--source", "계약검사",
               "--verify-cmd", "/bin/true", "--recipe", "custom", "--content", "자동 계약 검사용 시험 티켓")
        ok = "대기 티켓 생성" in (r.stdout or "")
        rec("발행", ok, (r.stdout or r.stderr).strip().splitlines()[-1][:120] if not ok else "")
        if not ok:
            fail = "발행 단계에서 막힘"

        # 2) 선점
        if not fail:
            r = qb(root, state, "claim", "--id", tid, "--who", WHO)
            ok = ("CLAIMED:" + tid) in (r.stdout or "")
            rec("선점", ok, "" if ok else (r.stdout or r.stderr).strip()[-200:])
            if not ok:
                fail = "선점 단계에서 막힘"

        # 3) 완료 (증거 파일은 방금 만든 것이라 mtime 검사도 통과해야 한다)
        if not fail:
            proof = tmp / "증거.md"
            proof.write_text("# 계약 검사 증거\n%s 발행→선점→완료 왕복 확인. 증거 최소 크기 규칙(100바이트)을 넘기도록 검사 단계와 결과를 함께 기록한다.\n" % tid, encoding="utf-8")
            r = qb(root, state, "done", "--id", tid, "--who", WHO,
                   "--summary", "계약검사 왕복 확인 — %s" % proof,
                   "--files", str(proof))
            done_files = list((root / "완료").rglob("auto_%s_*" % tid)) if (root / "완료").exists() else []
            ok = bool(done_files) and "검증 실패" not in (r.stdout or "")
            rec("완료", ok, "" if ok else (r.stdout or r.stderr).strip()[-200:])
            if not ok:
                fail = "완료 단계에서 막힘"

        # 4) 가짜 통과 차단 — 검사 명령 없는 티켓은 완료로 못 가야 한다
        if not fail:
            bad = "CB-" + stamp
            qb(root, state, "add", "--allow-machine-id", "--id", bad, "--title", "게이트 확인용 시험 티켓",
               "--size", "작음", "--source", "계약검사", "--verify-cmd", "/bin/true",
               "--recipe", "custom", "--content", "검사 명령 없음")
            qb(root, state, "claim", "--id", bad, "--who", WHO)
            for bf in root.rglob("auto_%s_*" % bad):
                bt = bf.read_text(encoding="utf-8")
                bf.write_text("\n".join(x for x in bt.splitlines() if not x.startswith("verify_cmd:")) + "\n", encoding="utf-8")
            r = qb(root, state, "done", "--id", bad, "--who", WHO,
                   "--summary", "게이트 확인", "--no-evidence", "계약 검사 시험")
            leaked = (root / "완료").rglob("auto_%s_*" % bad) if (root / "완료").exists() else []
            blocked = not list(leaked)
            rec("가짜 통과 차단", blocked,
                "" if blocked else "검사 명령 없는 티켓이 완료로 통과함(게이트 구멍)")
            if not blocked:
                fail = "완료 게이트가 검사 없는 티켓을 통과시킴"

    except Exception as e:  # noqa: BLE001
        fail = fail or ("검사 중 예외: %s" % e)
        rec("예외", False, str(e)[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    ok_all = fail is None
    print("계약 검사 %s · %s" % ("OK" if ok_all else "막힘", " / ".join(steps)))

    if not ok_all:
        msg = "작업판 계약 검사 막힘: %s" % (fail or "알 수 없음")
        res = send_alert("작업판 계약 검사", msg, a.dry_notify)
        print("[notify] %s" % res)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
