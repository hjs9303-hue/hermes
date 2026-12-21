#!/usr/bin/env python3
# 대기 상한 가드 (두 상태 전환 2026-12-22 B갈래): 상한 45는 ready=할 일만 센다.
# 초과분은 보류 폴더로 옮기지 않고 대기 안에서 ready=false+blocked_reason(막힘)으로 둔다.
# QUEUE_BALANCE=0 시 우회
import os, glob, re, shutil, datetime, argparse, time, json

argparse.ArgumentParser(description="대기 45건 상한 가드 & 히스테리시스 복귀 (무인자 실행)").parse_args()
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
WAIT = Q + "/대기"
HOLD = Q + "/보류"
CAP = 45
RECOVER_AT = 32
RECOVER_MAX = 3
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
log = os.path.expanduser("~/.hermes/wait_cap_guard.log")

def note(m):
    with open(log, "a", encoding="utf-8") as f:
        f.write(datetime.datetime.now().isoformat() + " " + m + "\n")

if os.environ.get("QUEUE_BALANCE", "1") == "0":
    note("skip QUEUE_BALANCE=0")
    print(0, "off")
    raise SystemExit(0)

def _expected_wait_h():
    p = os.path.expanduser("~/.hermes/state/adaptive_gate.jsonl")
    if not os.path.isfile(p):
        return 0.0
    try:
        lines = [l for l in open(p, encoding="utf-8", errors="ignore").read().splitlines() if l.strip()]
        if lines:
            return float(json.loads(lines[-1]).get("expected_wait_h") or 0.0)
    except Exception:
        pass
    return 0.0

def _is_ready(f):
    try:
        head = open(f, encoding="utf-8", errors="ignore").read(3000)
    except Exception:
        return True
    m = re.search(r'^ready:\s*"?([^"\n]*)', head, re.M)
    return not (m and m.group(1).strip().lower() == "false")

files = glob.glob(WAIT + "/*.md")
ready_files = [f for f in files if _is_ready(f)]
if len(ready_files) <= CAP:
    rec = 0
    ew = _expected_wait_h()
    if len(ready_files) < CAP and ew <= 24.0:
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        cands = []
        # 대기 안 막힘(상한) 먼저, 옛 보류 폴더 잔류분도 함께 복귀시킨다
        for hf in sorted(glob.glob(WAIT + "/*.md") + glob.glob(HOLD + "/*.md"), key=os.path.getmtime):
            try:
                t = open(hf, encoding="utf-8", errors="ignore").read(3000)
            except Exception:
                continue
            if 'hold_reason: "대기상한_자동"' not in t and "hold_reason: 대기상한_자동" not in t:
                continue
            m = re.search(r'^resume_after:\s*"?([^"\n]*)', t, re.M)
            if m and m.group(1).strip() > now_iso:
                continue
            cands.append(hf)
        room = CAP - len(ready_files)
        for hf in cands[:min(RECOVER_MAX, room)]:
            bn = os.path.basename(hf)
            dst = os.path.join(WAIT, bn)
            if os.path.dirname(hf) != WAIT and os.path.exists(dst):
                continue
            s = open(hf, encoding="utf-8", errors="ignore").read()
            s = re.sub(r'^status:.*$', 'status: "대기"', s, count=1, flags=re.M)
            s = re.sub(r'^ready:.*$', 'ready: "true"', s, count=1, flags=re.M)
            s = re.sub(r'^blocked_reason:.*$', 'blocked_reason: ""', s, count=1, flags=re.M)
            s = re.sub(r'^hold_reason:.*$', 'hold_reason: ""', s, count=1, flags=re.M)
            open(hf, "w", encoding="utf-8").write(s)
            if os.path.dirname(hf) != WAIT:
                shutil.move(hf, dst)
            rec += 1
    note(f"ok waiting={len(files)} ready={len(ready_files)} recovered={rec} ew={ew:.1f}")
    print(0, len(ready_files), rec)
    raise SystemExit(0)

def cls(f):
    bn = os.path.basename(f)
    head = open(f, encoding="utf-8", errors="ignore").read()[:2000]
    if re.search(r"decision_owner:\s*\"?(지우님|사용자|pickle)|wait_human:\s*(true|1|yes)", head):
        return 0, "결정"
    if any(x in bn for x in ["총괄", "우산", "10선", "7가지", "5종", "8종", "프로젝트_총괄"]):
        return 1, "우산"
    if any(x in bn for x in ["후속", "영향도", "도움말", "인자"]) or bn.startswith("auto_chain_"):
        return 2, "반복"
    if bn.startswith("auto_"):
        return 3, "자동발행"
    return 4, "일반"

def _protected(f):
    try:
        head = open(f, encoding="utf-8", errors="ignore").read()[:4000]
        if re.search(r'(?m)^claimed_by:\s*"?[^"\s]', head):
            return "배정중"
        if re.search(r'(?m)^prio(?:rity)?:\s*"?0\b', head):
            return "P0보호"
        if time.time() - os.path.getmtime(f) < 600:
            return "방금손댐"
    except Exception:
        pass
    return ""

_pool = [f for f in ready_files if not _protected(f)]
ranked = sorted(_pool, key=lambda f: (cls(f)[0], -os.path.getmtime(f)))
excess = len(ready_files) - CAP
moved = []
ledger = None
for p in glob.glob(SHARE + "/*결정장부*"):
    if os.path.isfile(p):
        ledger = p
        break

for f in ranked[:excess]:
    kind = cls(f)[1]
    bn = os.path.basename(f)
    try:
        s = open(f, encoding="utf-8", errors="ignore").read()
        s = re.sub(r"^status:.*$", 'status: "대기"', s, count=1, flags=re.M)
        def _set(s, k, v):
            if re.search(rf"^{k}:", s, re.M):
                return re.sub(rf"^{k}:.*$", f'{k}: "{v}"', s, count=1, flags=re.M)
            return re.sub(r"^---\n", f'---\n{k}: "{v}"\n', s, count=1) if s.startswith("---") else s
        _m = re.search(r'^cap_hold_count:\s*"?(\d+)', s, re.M)
        _cnt = (int(_m.group(1)) if _m else 0) + 1
        _cool = datetime.datetime.now() + datetime.timedelta(hours=24 if _cnt >= 3 else 2)
        _old_resume = re.search(r'^resume_after:\s*"?([^"\n]*)', s, re.M)
        s = _set(s, "ready", "false")
        s = _set(s, "hold_reason", "대기상한_자동")
        s = _set(s, "blocked_reason", "대기상한_자동: 할 일 상한 45 초과 — 자리 나면 자동 해제")
        s = _set(s, "cap_held_at", datetime.datetime.now().isoformat(timespec="seconds"))
        s = _set(s, "cap_hold_count", str(_cnt))
        if not (_old_resume and _old_resume.group(1).strip() > _cool.date().isoformat()):
            s = _set(s, "resume_after", _cool.isoformat(timespec="seconds"))
        s += f"\n> 대기 상한 가드({datetime.date.today()}): 할 일 {CAP}건 상한 초과로 대기(막힘) 표시({kind}). 폴더 이동 없음.\n"
        open(f, "w", encoding="utf-8").write(s)
        moved.append((kind, bn))
        if kind == "결정" and ledger:
            with open(ledger, "a", encoding="utf-8") as lf:
                lf.write(f"- {datetime.date.today()} 대기상한 이동·결정 대기: {bn}\n")
    except Exception as e:
        note(f"err {bn}: {e}")

note(f"blocked={len(moved)} excess={excess} ready={len(ready_files)} waiting={len(files)}")
print(len(moved), len(ready_files) - len(moved))
