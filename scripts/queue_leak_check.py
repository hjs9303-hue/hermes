#!/usr/bin/env python3
"""queue_leak_check — 원장·파일잠금·ready 누수 검수 (읽기 전용, 무토큰).

2026-12-21 갈래B: 고친 항목이 재발하면 hq_check_all 5분 묶음에서 바로 보이게 한다.
판정 기준은 폴더 정본. queue.db 는 미러라 폴더와 다르면 누수다. (queue_ledger.db 는 2026-12-22 은퇴)
출력: JSON 한 줄. ok=false 여도 rc=0 (점검 묶음이 죽지 않게), --strict 면 rc=1.
"""
import datetime, json, pathlib, re, sqlite3, sys, time
from collections import Counter, defaultdict

SCRIPTS = pathlib.Path.home() / ".hermes/scripts"
sys.path.insert(0, str(SCRIPTS))
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
if not ROOT.exists():
    ROOT = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")


def main():
    strict = "--strict" in sys.argv[1:]
    import queue_board as qb
    import queue_db as qdb

    def files(folder):
        return [p for _f, _s, _h, p in qdb.iter_tickets(ROOT) if _f == folder]

    data = {}
    for folder in ("대기", "진행중", "보류", "제안함"):
        data[folder] = [(p,) + qb.parse(p) for p in files(folder)]
    folder_by = {f: len(v) for f, v in data.items()}

    # 1) 원장 3중 대조
    db_by, ledger_by, ghost_doing, mismatch = {}, {}, -1, -1
    try:
        chk = qdb.check(ROOT)
        mismatch = chk["mismatch_count"]
        db_by = {k: chk["db_by"].get(k, 0) for k in folder_by}
        ghost_doing = sum(1 for x in chk["extra_in_db"]
                          if x.startswith("진행중/"))
        # extra 목록은 상한이 있어 전체 유령은 DB에서 직접 센다
        con = sqlite3.connect(
            f"file:{pathlib.Path.home()}/.hermes/state/queue.db?mode=ro", uri=True, timeout=15)
        db_doing = {r[0] for r in con.execute(
            "SELECT filename FROM tickets WHERE folder='진행중'")}
        folder_doing = {f"진행중/{p.parent.name}/{p.name}"
                        for p, _m, _b in data["진행중"]}
        ghost_doing = len(db_doing - folder_doing)
        # 최근 1시간 이벤트 중복률
        since = time.time() - 3600
        ev = con.execute("SELECT ts,kind,ticket_id,detail FROM events "
                         "WHERE ts>=? ORDER BY seq", (since,)).fetchall()
        con.close()
        last, dup = {}, 0
        for ts, kind, tid, detail in ev:
            k = (kind, tid, detail)
            if k in last and ts - last[k] <= 2:
                dup += 1
            else:
                last[k] = ts
        event_dup_1h = {"events": len(ev), "dup_within_2s": dup}
    except Exception as exc:
        event_dup_1h = {"error": str(exc)[:120]}
    # 2026-12-22 A담당: 옛 장부(queue_ledger.db) 은퇴. ledger 칸은
    # 하위 호환용으로 queue.db 숫자를 그대로 싣는다(2벌 대조 아님).
    ledger_by = dict(db_by)

    # 2) 파일 잠금: 진행중 동시 점유 + files 메타 누락
    filemap = defaultdict(list)
    missing_files = {}
    for folder in ("대기", "진행중"):
        missing_files[folder] = sum(
            1 for _p, m, b in data[folder] if not qb._ticket_files(m, b))
    for p, m, b in data["진행중"]:
        if qb._active_lock_exempt(m, p, p.parent.name):
            continue
        for x in qb._ticket_files(m, b):
            filemap[pathlib.Path(x).name].append(m.get("id") or p.name)
    clashes = {k: sorted(set(v)) for k, v in filemap.items()
               if len(set(v)) > 1}

    # 3) ready 정합 + 보류 해제 잔류
    index = defaultdict(set)
    for folder in ("대기", "진행중", "보류", "제안함", "완료", "취소"):
        for p in files(folder):
            tid = qb.parse(p)[0].get("id", "")
            if tid:
                index[tid.upper()].add(folder)
    tid_re = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?")
    now = datetime.datetime.now()

    def deps_done(m):
        deps = [d for d in tid_re.findall(
            " ".join(str(m.get(k) or "") for k in
                     ("depends_on", "waiting_for", "blocked_reason",
                      "hold_reason")))
            if d.upper() != str(m.get("id") or "").upper()]
        return bool(deps), all(index.get(d.upper(), set()) & {"완료", "취소"}
                                for d in deps)

    def resume_passed(m):
        raw = str(m.get("resume_after") or "").strip()
        if not raw:
            return True
        from ticket_bug_scan import parse_resume, resume_due_now
        return parse_resume(raw) is not None and resume_due_now(raw, now)

    ready_true_blocked = ready_false_unlockable = 0
    for p, m, b in data["대기"]:
        ready = str(m.get("ready") or "").lower()
        has, done = deps_done(m)
        blockers = [k for k in ("blocked_reason", "hold_reason", "gate_reason",
                                "blocked_by", "decision_owner")
                    if str(m.get(k) or "").strip()]
        if ready == "true" and (blockers or not resume_passed(m)
                                or (has and not done)):
            ready_true_blocked += 1
        if ready == "false" and resume_passed(m) and has and done \
                and not str(m.get("decision_owner") or "").strip():
            ready_false_unlockable += 1
    hold_overdue = hold_dep_done = 0
    for p, m, b in data["보류"]:
        has, done = deps_done(m)
        if resume_passed(m) and str(m.get("resume_after") or "").strip():
            hold_overdue += 1
        if has and done and resume_passed(m):
            hold_dep_done += 1

    # 4) 270 담당 강제
    t270 = {}
    for p, m, b in data["진행중"] + data["대기"] + data["보류"]:
        if m.get("id") == "261219-270":
            t270 = {"folder": p.parent.name, "owner": m.get("owner"),
                    "fallback_owner": m.get("fallback_owner"),
                    "claimed_by": m.get("claimed_by")}
    designated_ok = (not t270 or t270.get("owner") == "muse_4_2"
                     or t270.get("claimed_by") == "muse_4_2")

    # 5) 코어 파일 공정 대기열 (2026-12-21 270 착수: 동시점유·새치기 재발 감시)
    core_queue_violations, ticket270_queue = [], {}
    try:
        import core_file_queue as _cfq
        _pf = _cfq.scan(ROOT)
        core_queue_violations = _cfq.violations(_pf)
        _chk = _cfq.check_ticket(_pf, "261219-270")
        ticket270_queue = _chk[0] if _chk else {}
    except Exception as exc:
        core_queue_violations = [{"kind": "core_file_queue 오류",
                                  "error": str(exc)[:120]}]

    # 6) 261219-270 전이 단일 관문 회귀: queue_board.py 직접 이동은 관문 내부와
    # 선점 원자 rename(뒤 write_fm 거울)만 허용. 새 직접 rename이 생기면 여기서 잡힌다.
    transition_bypass = []
    try:
        for _i, _ln in enumerate(
                (SCRIPTS / "queue_board.py").read_text(
                    encoding="utf-8", errors="ignore").splitlines(), 1):
            _s = _ln.strip()
            if _s.startswith("#"):
                continue
            if ("shutil.move" in _s or "os.rename(p" in _s
                    or "p.rename(" in _s) and not (
                    "shutil.move(str(src)" in _s
                    or "원본이 이미 이동됐으면" in _s):
                transition_bypass.append(f"{_i}:{_s[:80]}")
    except Exception as exc:
        transition_bypass = [f"scan error: {exc}"]

    # 7) 261219-270 후속A: 워커 우회 이동 전수 — queue_board 밖에서 티켓 파일을
    # 직접 mv/rename 하는 알려진 부채 목록(전부 거울 미경유 실측 2026-12-22).
    # 목록 밖 새 파일이 같은 패턴으로 나타나면 transition_bypass 로 잡아 ok=false.
    # 부채 자체는 queue_db.py guard(2분 cron)가 감지+자동 대조로 연결한다.
    _known_bypass = set("""auto_queue_self_heal.py queue_ttl_archive.py
    hold_triage.py inbox_watcher.py impossible_list_retry.py hold_release_30.py
    queue_auto_verify.py gemini_box_sync.sh queue_gate_helpers.py
    gemini_worker_2.py expire_stale_tickets.py gemini_worker_auto2.py
    queue_auto_triage.py ticket_wake.py wait_cap_guard.py approval_flow.py
    auto_assign.py factory_supervisor.py lane_typo_check.py
    proposal_dedup_closer.py hold_due_reclaimer.py zombie_claim_reclaimer.py
    queue_integrity.py meta_loop_queue_sweep.py hermes_prework_guard.py
    muse2_shared_key_final.py hold_untangle.py dep_unlock.py
    zero_compound_pack.py backlog_worker_modules/queue_ops.py
    backlog_worker_modules/gate_ops.py backlog_worker_modules_k5/queue_ops.py
    backlog_worker_modules_k5/gate_ops.py""".split())
    _exempt = {"weekly_bak_log_clean.py", "yt_ocr_diagram_gate.py",
               "queue_mirror_watch.py"}  # 로그/이미지 이동, 감시자 selftest 우회 재현
    worker_bypass_known, worker_bypass_new = [], []
    try:
        _move = re.compile(r"(shutil\.move\(|os\.rename\(|\.rename\()")
        _ctx = re.compile(r"(백로그|local_queue|대기|진행중|보류|제안함|ROOT|queue|티켓|ticket)")
        _paths = (list(SCRIPTS.glob("*.py")) + list(SCRIPTS.glob("*.sh"))
                  + list(SCRIPTS.glob("backlog_worker_modules*/*.py")))
        for _p in _paths:
            _rel = str(_p.relative_to(SCRIPTS))
            if _rel in ("queue_board.py", "queue_db.py",
                        "queue_leak_check.py") or ".bak" in _rel:
                continue
            _lines = _p.read_text(encoding="utf-8",
                                  errors="ignore").splitlines()
            for _i, _ln in enumerate(_lines):
                _s = _ln.strip()
                if _s.startswith("#") or not _move.search(_s):
                    continue
                if "tmp" in _s or ".bak" in _s:
                    continue
                if _ctx.search("\n".join(_lines[max(0, _i - 3):_i + 3])):
                    if _rel in _known_bypass:
                        if _rel not in worker_bypass_known:
                            worker_bypass_known.append(_rel)
                    elif _rel not in _exempt:
                        worker_bypass_new.append(f"{_rel}:{_i + 1}")
                    break
    except Exception as exc:
        worker_bypass_new = [f"scan error: {exc}"]
    transition_bypass = transition_bypass + worker_bypass_new
    # guard 이력 요약: 연속 0 이 폴더 보기 전환 판정 근거
    bypass_guard = {}
    try:
        _hist = pathlib.Path.home() / ".hermes/state/queue_bypass_history.jsonl"
        _last = json.loads(_hist.read_text(encoding="utf-8").splitlines()[-1])
        bypass_guard = {k: _last.get(k) for k in
                        ("ts", "before", "settled_before", "transient",
                         "after", "bypass_pairs",
                         "zero_streak", "folder_view_ready")}
    except Exception:
        bypass_guard = {"error": "guard 이력 없음 — cron 확인"}
    ledger_mismatch = sum(abs(folder_by[k] - ledger_by.get(k, 0))
                          for k in folder_by) if ledger_by else -1
    ok = (mismatch == 0 and ledger_mismatch == 0 and ghost_doing == 0
          and not clashes and ready_true_blocked == 0
          and ready_false_unlockable == 0 and designated_ok
          and not transition_bypass
          and event_dup_1h.get("dup_within_2s", 0) == 0)
    out = {"ok": ok, "folder": folder_by, "queue_db": db_by,
           "ledger": ledger_by, "db_mismatch": mismatch,
           "ledger_mismatch": ledger_mismatch, "ghost_doing": ghost_doing,
           "event_dup_1h": event_dup_1h,
           "file_clash_doing": clashes,
           "files_meta_missing": missing_files,
           "ready_true_blocked": ready_true_blocked,
           "ready_false_unlockable": ready_false_unlockable,
           "hold_resume_overdue": hold_overdue,
           "hold_dep_done_residue": hold_dep_done,
           "ticket270": t270, "ticket270_designated_ok": designated_ok,
           "core_queue_violations": core_queue_violations,
           "ticket270_queue": ticket270_queue,
           "transition_bypass": transition_bypass,
           "worker_bypass_known": sorted(worker_bypass_known),
           "worker_bypass_debt_files": len(_known_bypass),
           "bypass_guard": bypass_guard}
    print(json.dumps(out, ensure_ascii=False))
    return 1 if (strict and not ok) else 0


if __name__ == "__main__":
    sys.exit(main())
