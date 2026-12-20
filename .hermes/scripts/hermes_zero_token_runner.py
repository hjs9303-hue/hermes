#!/usr/bin/env python3
"""헤르메스 무토큰 자동화 통합 실행기.
반복 점검·반납·기록 칸·빈칸 세기·제안함 투입·보류 풀기를 한 경로로 돌린다.
10분마다 실행되며, 30분 주기 작업은 상태 파일로 간격을 지킨다.
"""
import argparse, fcntl, json, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
SCRIPTS = HOME / ".hermes" / "scripts"
LOG = HOME / ".hermes" / "logs" / "hermes_zero_token_runner.log"
STATE = HOME / ".hermes" / "zero_token_state.json"
QUEUE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")

JOBS = [  # (이름, 스크립트, 주기분)
    ("헤르메스선작업반납", "hermes_prework_guard.py", 10),
    ("기록칸빈칸", "lesson_guard.py", 10),
    ("자동배정", "auto_assign.py", 10),
    ("제안함투입", "proposal_judge_loop.py", 30),
    ("보류풀기", "hold_release_30.py", 30),
    ("휴먼마무리", "human_closeout_guard.py", 10),
    ("시간별마감", "hourly_closeout_bus.py", 60),
    ("모듈자동조립검수", "modular_zero_auto.py", 10),
]

def counts():
    out = {}
    for name in ("대기", "보류", "제안함"):
        d = QUEUE / name
        out[name] = len(list(d.glob("*.md"))) if d.exists() else -1
    prog = QUEUE / "진행중"
    out["진행중"] = len(list(prog.glob("*/*.md"))) if prog.exists() else -1
    hermes = 0
    if prog.exists():
        for d in prog.iterdir():
            if d.is_dir() and d.name.startswith("hermes"):
                hermes += len(list(d.glob("*.md")))
    out["헤르메스보유"] = hermes
    return out

def main():
    ap = argparse.ArgumentParser(description="무토큰 자동화 통합 실행기 (무인자=cron 본작업, --dry-run=준비 확인만)")
    ap.add_argument("--dry-run", action="store_true", help="본작업 없이 준비 상태만 출력")
    dry = ap.parse_args().dry_run
    LOG.parent.mkdir(parents=True, exist_ok=True)
    lock = open(HOME / ".hermes" / "zero_token.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("이미 실행 중이라 건너뜀"); return 0
    state = {}
    if STATE.exists():
        try: state = json.loads(STATE.read_text())
        except Exception: state = {}
    now = time.time()
    before = counts()
    results = []
    for name, script, period in JOBS:
        path = SCRIPTS / script
        if not path.exists():
            results.append(f"{name}:없음"); continue
        if dry:
            results.append(f"{name}:준비됨"); continue
        if now - state.get(script, 0) < period * 60 - 30:
            results.append(f"{name}:간격대기"); continue
        try:
            r = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=240)
            state[script] = now
            tail = (r.stdout or r.stderr or "").strip().splitlines()
            results.append(f"{name}:{'성공' if r.returncode==0 else '실패'+str(r.returncode)}" + (f"({tail[-1][:80]})" if tail else ""))
        except Exception as e:
            results.append(f"{name}:오류({type(e).__name__})")
    after = counts()
    if not dry:
        STATE.write_text(json.dumps(state, ensure_ascii=False))
    line = f"{time.strftime('%F %T')} 전{before} 후{after} " + " ".join(results)
    print(line)
    with LOG.open("a") as f: f.write(line + "\n")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
