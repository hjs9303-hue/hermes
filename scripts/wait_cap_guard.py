#!/usr/bin/env python3
# 대기 상한 가드 (2026-12-22 C: 잠금 폐지 — 상한은 입구+순서로만)
# 옛 방식: ready>45 초과분을 ready=false+resume_after로 잠가, 대기 90건 중
# 잡을 수 있는 게 6건뿐이 되는 역효과가 났다. 이제 초과분을 잠그지 않는다.
# 상한 45는 입구(queue_gate_helpers QUEUE_FLOW_WAIT_CAP=45 → 새 발행은 제안함)와
# 정렬 순서(4분면 점수, 초과분은 자연히 뒤순위)로만 지킨다.
# 이 가드는 옛 상한 잠금(hold_reason=대기상한_자동)만 풀고 현황을 기록한다.
# QUEUE_BALANCE=0 시 우회. QUEUE_ROOT 환경변수로 루트 교체 가능(검증용).
import os, glob, re, datetime, argparse

argparse.ArgumentParser(description="대기 상한 가드: 잠금 없이 옛 상한잠금 해제+현황 기록").parse_args()
Q = os.environ.get("QUEUE_ROOT") or "/home/fred9303/.hermes/local_queue/백로그_큐"
WAIT = Q + "/대기"
HOLD = Q + "/보류"
CAP = 120 if os.environ.get("FLOW_CAP_RELAX_V1", "1").strip() != "0" else 45  # FLOW_CAP_RELAX_V1=0 롤백: 45
log = os.environ.get("WAIT_CAP_LOG") or os.path.expanduser("~/.hermes/wait_cap_guard.log")

def note(m):
    try:
        with open(log, "a", encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat() + " " + m + "\n")
    except Exception:
        pass

if os.environ.get("QUEUE_BALANCE", "1") == "0":
    note("skip QUEUE_BALANCE=0")
    print(0, "off")
    raise SystemExit(0)

def _fm(t, k):
    m = re.search(rf'^{k}:\s*"?([^"\n]*)', t, re.M)
    return m.group(1).strip() if m else ""

def _set(s, k, v):
    if re.search(rf"^{k}:", s, re.M):
        return re.sub(rf"^{k}:.*$", f'{k}: "{v}"', s, count=1, flags=re.M)
    return re.sub(r"^---\n", f'---\n{k}: "{v}"\n', s, count=1) if s.startswith("---") else s

def _is_ready(f):
    try:
        head = open(f, encoding="utf-8", errors="ignore").read(3000)
    except Exception:
        return True
    return _fm(head, "ready").lower() != "false"

def _unlock_cap(f):
    """옛 상한 잠금 1건 해제. 반환: 'ready'|'cleared'|'skip'"""
    bn = os.path.basename(f)
    if bn == "index.md":
        return "skip"
    s = open(f, encoding="utf-8", errors="ignore").read()
    head = s[:4000]
    if _fm(head, "hold_reason") != "대기상한_자동" or not _fm(head, "id"):
        return "skip"
    cap_at = _fm(head, "cap_held_at")
    resume = _fm(head, "resume_after")
    s = _set(s, "status", "대기")
    s = _set(s, "hold_reason", "")
    if _fm(head, "blocked_reason").startswith("대기상한"):
        s = _set(s, "blocked_reason", "")
    # 상한 가드가 건 resume_after(cap_held+2h/24h)만 지운다. 원래 더 늦은 재개는 유지.
    if resume and cap_at:
        try:
            cap_dt = datetime.datetime.fromisoformat(cap_at)
            res_dt = datetime.datetime.fromisoformat(resume)
            if res_dt <= cap_dt + datetime.timedelta(hours=25):
                s = _set(s, "resume_after", "")
        except Exception:
            pass
    # 결정 대기·사람 답 대기가 따로 있으면 ready는 올리지 않는다(상한 표시만 제거).
    other_block = bool(_fm(head, "decision_owner")) or _fm(head, "wait_human").lower() in ("1", "true", "yes", "y")
    if not other_block:
        s = _set(s, "ready", "true")
    s += f"\n> 대기 상한 가드({datetime.date.today()}): 상한 잠금 폐지 — 잠금 해제, 순서는 4분면 점수로만 정함.\n"
    open(f, "w", encoding="utf-8").write(s)
    if os.path.dirname(f) != WAIT:
        dst = os.path.join(WAIT, bn)
        if not os.path.exists(dst):
            try:
                __import__("queue_transition").move_and_mirror(f, dst)
            except Exception:
                import shutil
                shutil.move(f, dst)
    return "cleared" if other_block else "ready"

files = glob.glob(WAIT + "/*.md")
unlocked = cleared = 0
for f in sorted(files + glob.glob(HOLD + "/*.md")):
    try:
        r = _unlock_cap(f)
    except Exception as e:
        note(f"err {os.path.basename(f)}: {e}")
        continue
    if r == "ready":
        unlocked += 1
    elif r == "cleared":
        cleared += 1

files = glob.glob(WAIT + "/*.md")
ready_files = [f for f in files if _is_ready(f)]
excess = max(0, len(ready_files) - CAP)
note(f"nolock waiting={len(files)} ready={len(ready_files)} excess_order_only={excess} unlocked={unlocked} cap_cleared_blocked={cleared}")
print(0, len(ready_files), unlocked)
