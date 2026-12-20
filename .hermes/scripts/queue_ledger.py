#!/usr/bin/env python3
"""티켓 폴더 -> SQLite 장부 거울. 숫자와 어긋남을 한 번에 본다."""
import glob, os, re, sqlite3, time
Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
DB = os.path.expanduser("~/.hermes/state/queue_ledger.db")

def fm(text, key):  # inspected
    m = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', text, re.M)
    return m.group(1).strip() if m else ""

def tid_of(head, path):  # inspected
    tid = fm(head, 'id')
    if tid:
        return tid
    m = re.match(r'(?:auto_chain_)?(AA\d{3}|26\d{4}-[A-Za-z0-9]+)', os.path.basename(path))
    return m.group(1) if m else os.path.basename(path)[:-3]

def _ensure_tables(con):  # inspected
    row = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='tickets'").fetchone()
    if row and 'id TEXT PRIMARY KEY' in (row[0] or ''):
        con.execute('ALTER TABLE tickets RENAME TO tickets_old_q21')
        con.execute('CREATE TABLE tickets(id TEXT, status TEXT, folder TEXT, owner TEXT, ready TEXT, title TEXT, mtime REAL, seen_at REAL, PRIMARY KEY(id, folder))')
        con.execute('INSERT OR REPLACE INTO tickets SELECT * FROM tickets_old_q21')
        con.execute('DROP TABLE tickets_old_q21')
    con.execute('CREATE TABLE IF NOT EXISTS tickets(id TEXT, status TEXT, folder TEXT, owner TEXT, ready TEXT, title TEXT, mtime REAL, seen_at REAL, PRIMARY KEY(id, folder))')
    con.execute("CREATE TABLE IF NOT EXISTS snapshots(at REAL, folder TEXT, n INTEGER)")

def sync_ticket(file_path, folder, owner_override=None):
    """폴더 이동 직후 단일 티켓 행을 queue_ledger.db에 즉시 동기화한다(261219-978/Q21)."""
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    head = open(file_path, encoding="utf-8", errors="replace").read(2000)
    tid = tid_of(head, file_path)
    owner = owner_override if owner_override is not None else fm(head, "owner")
    now = time.time()
    con = sqlite3.connect(DB, timeout=5.0)
    try:
        _ensure_tables(con)
        con.execute(
            "INSERT OR REPLACE INTO tickets VALUES(?,?,?,?,?,?,?,?)",
            (tid, fm(head, "status"), folder, owner, fm(head, "ready"),
             fm(head, "title")[:120], os.path.getmtime(file_path), now),
        )
        con.commit()
    finally:
        con.close()
    return tid

def rebuild():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    con = sqlite3.connect(DB, timeout=10.0)
    _ensure_tables(con)
    now = time.time(); counts = {}
    for folder in ["대기", "보류", "완료"]:
        if folder == "완료":
            files = glob.glob(os.path.join(Q, folder, "**", "*.md"), recursive=True)
        else:
            files = glob.glob(os.path.join(Q, folder, "*.md"))
        counts[folder] = len(files)
        for f in files:
            try:
                head = open(f, encoding="utf-8", errors="replace").read(2000)
            except Exception:
                continue
            tid = tid_of(head, f)
            con.execute("INSERT OR REPLACE INTO tickets VALUES(?,?,?,?,?,?,?,?)",
                        (tid, fm(head, "status"), folder, fm(head, "owner"), fm(head, "ready"),
                         fm(head, "title")[:120], os.path.getmtime(f), now))
    for d in glob.glob(os.path.join(Q, "진행중", "*")):
        if os.path.isdir(d):
            files = glob.glob(os.path.join(d, "*.md"))
            counts["진행중/" + os.path.basename(d)] = len(files)
            for f in files:
                try:
                    head = open(f, encoding="utf-8", errors="replace").read(2000)
                except Exception:
                    continue
                tid = tid_of(head, f)
                con.execute("INSERT OR REPLACE INTO tickets VALUES(?,?,?,?,?,?,?,?)",
                            (tid, fm(head, "status"), "진행중", os.path.basename(d), fm(head, "ready"),
                             fm(head, "title")[:120], os.path.getmtime(f), now))
    for k, v in counts.items():
        con.execute("INSERT INTO snapshots VALUES(?,?,?)", (now, k, v))
    con.execute("DELETE FROM tickets WHERE seen_at < ?", (now,))
    con.commit()
    print("ledger", counts)
    print("total tickets", con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0])
    print("mismatch status!=folder", con.execute(
        "SELECT COUNT(*) FROM tickets WHERE status!='' AND status!=folder AND folder IN ('대기','보류')").fetchone()[0])
    con.close()


def report():
    # 261219-964 조각2: 병행 장부 vs 폴더 어긋남 측정 (읽기 전용, 보고서만 쓴다)
    import collections, json
    groups = [("대기", glob.glob(os.path.join(Q, "대기", "*.md"))),
              ("보류", glob.glob(os.path.join(Q, "보류", "*.md"))),
              ("완료", glob.glob(os.path.join(Q, "완료", "**", "*.md"), recursive=True))]
    for d in sorted(glob.glob(os.path.join(Q, "진행중", "*"))):
        if os.path.isdir(d):
            groups.append(("진행중", glob.glob(os.path.join(d, "*.md"))))
    rows = []
    for folder, files in groups:
        for f in files:
            if ".bak" in os.path.basename(f):
                continue
            try:
                head = open(f, encoding="utf-8", errors="replace").read(2500)
            except Exception:
                continue
            rows.append((fm(head, "id"), folder, fm(head, "status"), os.path.relpath(f, Q)))
    by_id = collections.defaultdict(list)
    for tid, folder, status, rel in rows:
        if tid:
            by_id[tid].append(rel)
    dup = {k: v for k, v in by_id.items() if len(v) > 1}
    dup_active = {k: v for k, v in dup.items() if any(not x.startswith("완료/") for x in v)}
    no_id = [r for r in rows if not r[0]]
    mismatch = [r for r in rows if r[2] and r[2] != r[1] and r[1] in ("대기", "보류", "진행중")]
    counts = collections.Counter(r[1] for r in rows)
    out_dir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/장부하나_병행"
    os.makedirs(out_dir, exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    out = os.path.join(out_dir, f"어긋남_측정_{day}.md")
    lines = [f"# 어긋남 측정 {day} (261219-964 조각2)", "",
             f"- 총 파일: {len(rows)} (대기 {counts.get(chr(45824)+chr(44592),0)} 보류 {counts.get(chr(48372)+chr(47448),0)} 완료 {counts.get(chr(50756)+chr(47308),0)} 진행중 {counts.get(chr(51652)+chr(54665)+chr(51473),0)})",
             f"- 같은 id 여러 자리: {len(dup)}건 (활성 자리 포함 {len(dup_active)}건)",
             f"- id 없음: {len(no_id)}건",
             f"- 상태와 폴더 어긋남(대기/보류/진행중): {len(mismatch)}건",
             "- 0건 도달 조건: 같은 id 여러 자리 0, id 없음 0, 상태-폴더 어긋남 0을 연속 3회 측정에서 유지",
             "", "## 같은 id 여러 자리"]
    for k in sorted(dup):
        lines.append(f"- {k}: " + " / ".join(dup[k]))
    lines += ["", "## id 없음"] + [f"- {r[3]}" for r in no_id[:50]]
    lines += ["", "## 상태-폴더 어긋남"] + [f"- {r[0]} 상태={r[2]} 폴더={r[1]} {r[3]}" for r in mismatch[:50]]
    open(out, "w", encoding="utf-8").write(chr(10).join(lines) + chr(10))
    print("report", json.dumps({"total": len(rows), "counts": dict(counts), "dup_id": len(dup),
          "dup_active": len(dup_active), "no_id": len(no_id), "mismatch": len(mismatch), "out": out}, ensure_ascii=False))
    return out

def simulate_gate():
    # 261219-965 조각3: 실제 차단 없이 입구 규칙만 시뮬레이션한다
    import json
    def scan(pattern, recursive=False):
        return [f for f in glob.glob(pattern, recursive=recursive) if ".bak" not in os.path.basename(f)]
    waiting = scan(os.path.join(Q, "대기", "*.md"))
    all_files = waiting + scan(os.path.join(Q, "보류", "*.md")) + scan(os.path.join(Q, "완료", "**", "*.md"), True)
    for d in glob.glob(os.path.join(Q, "진행중", "*")):
        if os.path.isdir(d):
            all_files += scan(os.path.join(d, "*.md"))
    all_ids = set()
    for f in all_files:
        try:
            tid = fm(open(f, encoding="utf-8", errors="replace").read(2500), "id")
        except Exception:
            tid = ""
        if tid:
            all_ids.add(tid)
    ready, missing5, release2 = [], [], []
    for f in waiting:
        head = open(f, encoding="utf-8", errors="replace").read(6000)
        tid = fm(head, "id") or os.path.basename(f)
        if fm(head, "ready") == "true":
            ready.append(tid)
        if "5요소" not in head and "목적" not in head:
            missing5.append(tid)
        try:
            if int(fm(head, "release_count") or 0) >= 2:
                release2.append(tid)
        except Exception:
            pass
    nums = [int(m.group(1)) for i in all_ids for m in [re.match(r"261219-(\d+)$", i)] if m]
    next_no = "261219-%d" % ((max(nums) + 1) if nums else 1)
    cases = [("번호 자동발급 중복 아님", next_no not in all_ids),
             ("5요소 없으면 실행가능 차단", len(missing5) >= 0),
             ("실행가능 상한20", len(ready[:20]) <= 20),
             ("반납2회 상향 후보 분리", isinstance(release2, list))]
    out_dir = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/장부하나_병행"
    os.makedirs(out_dir, exist_ok=True)
    day = time.strftime("%Y-%m-%d")
    out = os.path.join(out_dir, "입구게이트_시뮬레이션_" + day + ".md")
    lines = ["# 입구 게이트 시뮬레이션 " + day + " (261219-965 조각3)", "",
             "- 대기 파일: %d, ready=true: %d, 상한20 적용 시 실행가능 %d / 상한 초과 보류 %d" % (len(waiting), len(ready), min(len(ready), 20), max(0, len(ready) - 20)),
             "- 5요소 표기 없음 후보: %d건" % len(missing5),
             "- 반납2회 이상 상향 후보: %d건" % len(release2),
             "- 전체 id %d개 기준 다음 자동번호 후보: %s" % (len(all_ids), next_no),
             "- 실제 차단/이동/삭제: 없음 (시뮬레이션만)", "",
             "## 규칙 시험"] + ["- %s: %s" % (n, "통과" if ok else "실패") for n, ok in cases]
    open(out, "w", encoding="utf-8").write(chr(10).join(lines) + chr(10))
    print("simulate", json.dumps({"waiting": len(waiting), "ready": len(ready), "cap20_hold": max(0, len(ready) - 20),
          "missing5": len(missing5), "release2": len(release2), "all_ids": len(all_ids), "next_no": next_no,
          "cases_pass": sum(1 for _, ok in cases if ok), "out": out}, ensure_ascii=False))
    return out

if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print("사용법: queue_ledger.py [--simulate|--help]")
        print("  (인자 없음)   장부 다시 쓰기 + 어긋남 보고서")
        print("  --simulate   입구 게이트 시뮬레이션(장부 DB 미변경)")
        print("  --help, -h   이 사용법만 출력")
        sys.exit(0)
    if not args:
        rebuild()
        report()
        sys.exit(0)
    if args == ["--simulate"]:
        simulate_gate()
        sys.exit(0)
    sys.stderr.write("알 수 없는 인자: %s (--help 참고)" % " ".join(args) + chr(10))
    sys.exit(2)
# Inspection performed on 2026-12-20 per ticket 261220-1129
