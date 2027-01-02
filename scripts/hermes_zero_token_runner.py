#!/usr/bin/env python3
"""헤르메스 무토큰 자동화 통합 실행기.
반복 점검·반납·기록 칸·빈칸 세기·제안함 투입·보류 풀기를 한 경로로 돌린다.
10분마다 실행되며, 30분 주기 작업은 상태 파일로 간격을 지킨다.
"""
import argparse, fcntl, json, os, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
SCRIPTS = HOME / ".hermes" / "scripts"
LOG = HOME / ".hermes" / "logs" / "hermes_zero_token_runner.log"
STATE = HOME / ".hermes" / "zero_token_state.json"
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")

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
# 261229 4기둥 조립판: 앱코어 4기둥 점검(0원)을 1시간마다 자동 갱신한다 — 인자 4번째 칸 지원(없으면 빈 인자).
#   롤백: ZERO_TOKEN_4PILLAR_AUDIT_V1=0 → 이 JOB 이 JOBS 에서 빠진다(기존 8개 그대로).
if os.environ.get("ZERO_TOKEN_4PILLAR_AUDIT_V1", "1").strip() != "0":
    JOBS.append(("앱코어4기둥점검", "zr_modules/app_builder.py", 60, ["--audit-all"]))
# 261229 슬롯2 BOOST10X1 #1·#5: 10배 부스트 기준선 하루 1회 측정(0원) — 롤백: BOOST10X_BASELINE_JOB_V1=0
if os.environ.get("BOOST10X_BASELINE_JOB_V1", "1").strip() != "0":
    JOBS.append(("10배부스트기준선", "boost10x_baseline.py", 1440))
# 261229 슬롯2 BOOST10X1 #5: 성공 조건 자동 추출(0원) → state/success_patterns.json — 롤백: SUCCESS_PATTERN_JOB_V1=0
if os.environ.get("SUCCESS_PATTERN_JOB_V1", "1").strip() != "0":
    JOBS.append(("성공패턴추출", "impact_sim_and_success_patterns.py", 1440,
                 ["patterns", "--top", "5", "--min-support", "3",
                  "--out", str(HOME / ".hermes" / "state" / "success_patterns.json")]))
# 270101-414 GF-W1-P13: 반복 성공 작업 L0 0토큰 자동 승격 후보 산출(0원·delete=0) — 롤백: L0_RECIPE_PROMOTE_JOB_V1=0
if os.environ.get("L0_RECIPE_PROMOTE_JOB_V1", "1").strip() != "0":
    _l0_hist = HOME / ".hermes" / "state" / "l0_promotion_history.json"
    _l0_args = ["--input", str(_l0_hist), "--min-success", "3"] if _l0_hist.exists() else ["--min-success", "3"]
    JOBS.append(("L0자동승격", "neon_gaps/l0_recipe_promoter.py", 60, _l0_args))

# 270102-KR1: 한도 잠금 자동 회복 프로브 연결(0토큰 판정·30분 1건 쿨다운은 worker_verdict 내부).
#   그전에는 CLI 로만 불려 아무도 잠금을 풀지 않아 4시간 상한 잠금이 굳었다. 롤백: LIMIT_PROBE_JOB_V1=0
if os.environ.get("LIMIT_PROBE_JOB_V1", "1").strip() != "0":
    JOBS.append(("한도프로브회복", "worker_verdict.py", 30, ["probe-limit"]))

# 270102 D34 ④-3: 미확인 중요 연락만 제한 재전송(30분 주기 · 같은 메시지 24시간 1회 · tray 최대 3건).
#   기존 team_bus_comms_rt 의 ack_wait·receipt·team:log 를 재사용(새 DB·데몬 0). 롤백: COMM_UNACKED_RESEND_V1=0
if os.environ.get("COMM_UNACKED_RESEND_V1", "1").strip() != "0":
    JOBS.append(("미확인연락재전송", "zr_modules/team_bus_comms_rt.py", 30, ["--resend-unacked"]))

# 270102 D34 ③: 검사(검사) 5종 통합 점검 1시간 주기(읽기전용 · 결과 state/gate_d34_inspect.json · VIOLATION 시 rc 1).
#   기존 zero_guards_top10 의 옵트인 --inspect-gate 만 호출(다른 동작 불변). 롤백: GATE_D34_INSPECT_JOB_V1=0
if os.environ.get("GATE_D34_INSPECT_JOB_V1", "1").strip() != "0":
    JOBS.append(("검사D34점검", "zero_guards_top10.py", 60,
                 ["--inspect-gate", "--report", str(HOME / ".hermes" / "state" / "gate_d34_inspect.json")]))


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

    # 261227 슬롯2: load_gate 단일 AIMD(동시 레인 상한·백오프)를 따른다. 롤백: ZERO_TOKEN_RUNNER_AIMD_V1=0
    def _aimd_adm(persist=False):
        if os.environ.get("ZERO_TOKEN_RUNNER_AIMD_V1", "1") == "0":
            return None
        try:
            sd = str(SCRIPTS)
            if sd not in sys.path:
                sys.path.insert(0, sd)
            import load_gate as _lg
            # 261227 슬롯1: 무토큰 러너는 경량·Express 차선(light)으로 — heavy CPU 스로틀 우회.
            # 롤백: GATE_NO_STALL_V1=0 → resolve_lane 이 heavy 를 돌려줘 기존 동작 그대로.
            return _lg.admission(_lg.check(persist=persist, lane="light"))
        except Exception:
            return None

    if not dry:
        _adm = _aimd_adm(True)
        if _adm is not None and (adm_b := (bool(_adm.get("blocked")) or float(_adm.get("backoff_s") or 0.0) > 0
                                           or int(_adm.get("lane_cap") or 0) <= 0)):
            line = (f"{time.strftime('%F %T')} aimd_backoff skip reason={_adm.get('reason')} "
                    f"backoff={_adm.get('backoff_s')} cap={_adm.get('lane_cap')} free={_adm.get('free_lanes')}")
            print(line)
            with LOG.open("a") as f:
                f.write(line + "\n")
            return 0

    for _job in JOBS:
        name, script, period = _job[0], _job[1], _job[2]
        extra = list(_job[3]) if len(_job) > 3 and _job[3] else []
        path = SCRIPTS / script
        if not path.exists():
            results.append(f"{name}:없음"); continue
        if dry:
            results.append(f"{name}:준비됨"); continue
        if now - state.get(script, 0) < period * 60 - 30:
            results.append(f"{name}:간격대기"); continue
        if not dry:
            _fresh = _aimd_adm(False)
            if _fresh is not None and (bool(_fresh.get("blocked")) or float(_fresh.get("backoff_s") or 0.0) > 0):
                results.append(f"{name}:aimd_backoff({_fresh.get('reason')})"); continue
        try:
            r = subprocess.run([sys.executable, str(path)] + extra, capture_output=True, text=True, timeout=240)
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
