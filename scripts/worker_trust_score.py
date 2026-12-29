#!/usr/bin/env python3
"""261225-WORKER-TRUST-SCORE — 일꾼별 신뢰 점수(Trust Score 0~100) 0토큰 SQL 집계.
observe_only: 기록만. WORKER_TRUST_GATE_V1 기본 1(261229 승격 · 롤백 WORKER_TRUST_GATE_V1=0 = 기록만).
새 데몬·타이머 없음. 1회 실행 → ~/.hermes/state/worker_trust_score.json + 표 stdout.
"""
import os, re, json, time, sqlite3, collections

QB = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
QUEUE_DB = os.path.expanduser("~/.hermes/state/queue.db")
OUT = os.path.expanduser("~/.hermes/state/worker_trust_score.json")
COMPLETE = os.path.join(QB, "완료")


def scan_queue_db(db_path=QUEUE_DB):
    """queue.db에서 일꾼별 완료·반송·회수·보류/취소 횟수를 0토큰 SQL로 집계한다."""
    stats = collections.defaultdict(lambda: collections.Counter())
    if not os.path.exists(db_path):
        return stats
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        for worker, cnt in con.execute("""
            SELECT claimed_by, COUNT(*)
            FROM tickets
            WHERE folder = '완료' AND claimed_by IS NOT NULL AND claimed_by != ''
            GROUP BY claimed_by
        """):
            stats[worker]["done"] += int(cnt)

        for worker, ret_cnt, hold_cnt, recl_cnt in con.execute("""
            WITH seq_ev AS (
                SELECT ticket_id, seq, detail,
                       LEAD(detail) OVER (PARTITION BY ticket_id ORDER BY seq) AS next_detail
                FROM events
                WHERE kind = 'transition'
                  AND (detail LIKE '진행중 %' OR detail LIKE '대기 %'
                       OR detail LIKE '완료 %' OR detail LIKE '보류 %' OR detail LIKE '취소 %')
            ),
            worker_ev AS (
                SELECT
                    substr(detail, 9, instr(substr(detail, 9), '/') - 1) AS worker,
                    substr(next_detail, 1, instr(next_detail || ' ', ' ') - 1) AS next_st,
                    CASE WHEN next_detail LIKE '진행중 진행중/%/%'
                         THEN substr(next_detail, 9, instr(substr(next_detail, 9), '/') - 1)
                         ELSE '' END AS next_worker
                FROM seq_ev
                WHERE detail LIKE '진행중 진행중/%/%'
                  AND instr(substr(detail, 9), '/') > 1
            )
            SELECT worker,
                   SUM(CASE WHEN next_st = '대기' THEN 1 ELSE 0 END) AS returned_cnt,
                   SUM(CASE WHEN next_st IN ('보류', '취소') THEN 1 ELSE 0 END) AS hold_cancel_cnt,
                   SUM(CASE WHEN next_st = '진행중' AND next_worker != '' AND next_worker != worker THEN 1 ELSE 0 END) AS reclaimed_cnt
            FROM worker_ev
            GROUP BY worker
        """):
            c = stats[worker]
            c["returned"] += int(ret_cnt or 0)
            c["hold_cancel"] += int(hold_cnt or 0)
            c["reclaimed"] += int(recl_cnt or 0)
    finally:
        con.close()
    return stats


def scan_completed(limit=1200, stats=None):
    """완료 폴더 md 머리말이 남아 있으면 추가 페널티(rework/needs_strong/verify_fail)를 보충한다."""
    if stats is None:
        stats = collections.defaultdict(lambda: collections.Counter())
    if not os.path.isdir(COMPLETE):
        return stats
    files = []
    for root, _d, fs in os.walk(COMPLETE):
        for f in fs:
            if f.endswith(".md"):
                files.append(os.path.join(root, f))
    if not files:
        return stats
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    has_db_done = {w for w, c in stats.items() if c["done"] > 0}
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
        if w not in has_db_done:
            c["done"] += 1
        if re.search(r'^rework_from:', head, re.M):
            c["rework"] += 1
        if re.search(r'^needs_strong:\s*1', head, re.M):
            c["needs_strong"] += 1
        if re.search(r'^reclaim_asked_at:\s*"?\d', head, re.M):
            c["reclaim_asked"] += 1
        vr = re.search(r'^verify_result:\s*"?([^"\n]+)', head, re.M)
        if vr and "통과" not in vr.group(1):
            c["verify_fail"] += 1
    return stats


def score(c):
    """0~100. 페널티/완료 비율 5.0 이상이면 0점."""
    done = c["done"]
    pen = (
        3 * c["rework"]
        + 4 * c["needs_strong"]
        + 2 * c["returned"]
        + 1 * c["reclaim_asked"]
        + 2 * c["verify_fail"]
        + 2 * c["hold_cancel"]
        + 1 * c["reclaimed"]
    )
    if done == 0 and pen == 0:
        return None
    raw = 100.0 - (pen / max(done, 1)) * 100.0 / 5.0
    return round(max(0.0, min(100.0, raw)), 1)


def main():
    t0 = time.time()
    stats = scan_queue_db()
    scan_completed(stats=stats)
    rows = []
    for w, c in stats.items():
        sc = score(c)
        if sc is None:
            continue
        rows.append({
            "worker": w,
            "score": sc,
            "done": c["done"],
            "returned": c["returned"],
            "reclaimed": c["reclaimed"],
            "hold_cancel": c["hold_cancel"],
            "rework": c["rework"],
            "needs_strong": c["needs_strong"],
            "reclaim_asked": c["reclaim_asked"],
            "verify_fail": c["verify_fail"],
        })
    rows.sort(key=lambda r: (-r["score"], -r["done"]))
    gate = os.environ.get("WORKER_TRUST_GATE_V1", "1")
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "queue.db(sql)",
        "observe_only": True,
        "gate_env": gate,
        "demotions_applied": 0,
        "workers": rows,
        "elapsed_s": round(time.time() - t0, 2),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(OUT + ".tmp", OUT)
    print(f"[trust] source=queue.db(sql) workers={len(rows)} observe_only=True gate={gate} demotions=0 elapsed={out['elapsed_s']}s")
    for r in rows[:15]:
        print(f"{r['worker']:<16} {r['score']:>5}  done={r['done']:<4} ret={r['returned']:<3} recl={r['reclaimed']:<3} hold={r['hold_cancel']:<2} rework={r['rework']} strong={r['needs_strong']}")
    return out


if __name__ == "__main__":
    main()
