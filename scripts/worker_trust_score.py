#!/usr/bin/env python3
"""261225-WORKER-TRUST-SCORE — 일꾼별 신뢰 점수(Trust Score 0~100) 0토큰 SQL/파일 집계.
observe_only: 기록만. WORKER_TRUST_GATE_V1=0 이면 아무 것도 안 켠다(기본 0 = 기록만).
새 데몬·타이머 없음. 1회 실행 → ~/.hermes/state/worker_trust_score.json + 표 stdout.
"""
import os, re, json, time, sqlite3, collections

QB = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
OUT = os.path.expanduser("~/.hermes/state/worker_trust_score.json")
COMPLETE = os.path.join(QB, "완료")

def scan_completed(limit=1200):
    """완료 티켓 md 머리말에서 일꾼별 카운트를 읽는다(0토큰)."""
    stats = collections.defaultdict(lambda: collections.Counter())
    files = []
    for root, _d, fs in os.walk(COMPLETE):
        for f in fs:
            if f.endswith(".md"):
                files.append(os.path.join(root, f))
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    for p in files[:limit]:
        try:
            s = open(p, encoding="utf-8", errors="ignore").read(4000)
        except OSError:
            continue
        head = s[:2500]
        m = re.search(r'^(?:completed_by|claimed_by):\s*"?([\w\-]+)', head, re.M)
        if not m:
            continue
        w = m.group(1)
        c = stats[w]
        c["done"] += 1
        if re.search(r'^rework_from:', head, re.M):
            c["rework"] += 1
        if re.search(r'^needs_strong:\s*1', head, re.M):
            c["needs_strong"] += 1
        if re.search(r'^return_count:\s*[1-9]', head, re.M):
            c["returned"] += 1
        if re.search(r'^reclaim_asked_at:\s*"?\d', head, re.M):
            c["reclaim_asked"] += 1
        vr = re.search(r'^verify_result:\s*"?([^"\n]+)', head, re.M)
        if vr and "통과" not in vr.group(1):
            c["verify_fail"] += 1
    return stats

def score(c):
    """0~100. 완료 1건=+1, 반송(rework)=+3 페널티, 가짜완료(needs_strong)=+4, 무응답 회수(returned)=+2, 재확인요청=+1."""
    done = c["done"]
    if done == 0:
        return None
    pen = 3*c["rework"] + 4*c["needs_strong"] + 2*c["returned"] + 1*c["reclaim_asked"] + 2*c["verify_fail"]
    raw = 100.0 - (pen / max(done, 1)) * 100.0 / 5.0   # 페널티/완료 비율 5.0 이면 0점
    return round(max(0.0, min(100.0, raw)), 1)

def main():
    t0 = time.time()
    stats = scan_completed()
    rows = []
    for w, c in stats.items():
        sc = score(c)
        if sc is None:
            continue
        rows.append({"worker": w, "score": sc, "done": c["done"], "rework": c["rework"],
                     "needs_strong": c["needs_strong"], "returned": c["returned"],
                     "reclaim_asked": c["reclaim_asked"], "verify_fail": c["verify_fail"]})
    rows.sort(key=lambda r: (-r["score"], -r["done"]))
    gate = os.environ.get("WORKER_TRUST_GATE_V1", "0")
    out = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "observe_only": True, "gate_env": gate,
           "demotions_applied": 0,
           "workers": rows, "elapsed_s": round(time.time()-t0, 2)}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(OUT + ".tmp", OUT)
    print(f"[trust] workers={len(rows)} observe_only=True gate={gate} demotions=0 elapsed={out['elapsed_s']}s")
    for r in rows[:15]:
        print(f"{r['worker']:<14} {r['score']:>5}  done={r['done']:<4} rework={r['rework']} strong={r['needs_strong']} ret={r['returned']} reclaim={r['reclaim_asked']} vfail={r['verify_fail']}")
    return out

if __name__ == "__main__":
    main()
