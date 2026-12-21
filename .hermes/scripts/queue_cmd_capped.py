#!/usr/bin/env python3
"""큐 명령 재시도 상한 래퍼 (261217-141 개선, 2026-12-20 muse_3).

사용법: queue_cmd_capped.py <queue_board 인자...>
- 보드 잠금(BoardBusy/락 획득 실패)이면 최대 3회, 5초/15초 간격으로만 재시도한다.
- 그래도 막히면 ~/.hermes/state/queue_pending.jsonl에 1줄 남기고 exit 3으로 끝낸다(무한 반복 금지).
- 재시도 전에 티켓 파일이 이미 목표 폴더에 있으면 성공으로 보고 끝낸다(사후 확인).
"""
import datetime, json, pathlib, subprocess, sys, time

H = pathlib.Path.home()
QB = H / ".hermes/scripts/queue_board.py"
PENDING = H / ".hermes/state/queue_pending.jsonl"
QUEUE = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
MAX_TRIES = 3
BACKOFF = [5, 15]

def already_done(args):
    """반납/완료/보류 명령이면 티켓이 이미 그 폴더에 있는지 확인."""
    target = {"release": "대기", "done": "완료", "block": "보류"}.get(args[0] if args else "")
    tid = ""
    for i, a in enumerate(args):
        if a == "--id" and i + 1 < len(args):
            tid = args[i + 1]
        elif isinstance(a, str) and a.startswith("--id="):  # 261220-1434
            tid = a.split("=", 1)[1]
    if not target or not tid:
        return False
    folder = QUEUE / target
    try:
        import re as _re
        _pat = _re.compile(r"(?:^|_)" + _re.escape(tid) + r"(?:_|\.md$)")
        return any(_pat.search(p.name) for p in folder.glob("*.md"))
    except Exception:
        return False

def main():
    args = sys.argv[1:]
    if not args:
        print("사용법: queue_cmd_capped.py <queue_board 인자...>"); return 2
    for attempt in range(1, MAX_TRIES + 1):
        if attempt > 1 and already_done(args):
            print(f"이미 반영됨(사후 확인) 시도 {attempt - 1}회차에 성공한 것으로 종료")
            return 0
        try:
            p = subprocess.run(["python3", str(QB)] + args, capture_output=True, text=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as e:
            # 261220-1368: 시간초과·실행 불가는 traceback이 아니라 pending 기록 + rc3
            if already_done(args):
                print("이미 반영됨(사후 확인)"); return 0
            PENDING.parent.mkdir(parents=True, exist_ok=True)
            with PENDING.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                                    "args": args, "tries": attempt,
                                    "note": "큐 명령 시간초과·실행 불가(%s), 다음 회차에 사후 확인 후 1회만 재시도" % type(e).__name__},
                                   ensure_ascii=False) + "\n")
            print(f"큐 명령 시간초과·실행 불가({type(e).__name__}), pending 기록 후 중단")
            return 3
        out = (p.stdout or "") + (p.stderr or "")
        print(out.strip()[-2000:])
        busy = "BoardBusy" in out or "락 획득 실패" in out or "BOARD_BUSY" in out
        if not busy:
            return p.returncode
        if attempt < MAX_TRIES:
            time.sleep(BACKOFF[attempt - 1])
    if already_done(args):
        print("이미 반영됨(사후 확인)"); return 0
    PENDING.parent.mkdir(parents=True, exist_ok=True)
    with PENDING.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.datetime.now().isoformat(timespec="seconds"),
                            "args": args, "tries": MAX_TRIES,
                            "note": "보드 잠금으로 중단, 다음 회차에 사후 확인 후 1회만 재시도"},
                           ensure_ascii=False) + "\n")
    print(f"재시도 상한 {MAX_TRIES}회 도달, pending 기록 후 중단")
    return 3

if __name__ == "__main__":
    raise SystemExit(main())
