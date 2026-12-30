#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zero_status_chain.py — 0토큰 올인원 상태·구조 파악 및 복리 폐루프 연쇄 스크립트"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse, datetime, json, os, re, shutil, sqlite3, subprocess, time, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

QROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
import sys as _sys
if str(Path.home() / ".hermes") not in _sys.path:
    _sys.path.insert(0, str(Path.home() / ".hermes"))
from libs.paths import QUEUE_DB as QDB
WS_DIR = Path("/home/fred9303/.hermes/worker_status")
OUT_JSON = Path("/home/fred9303/.hermes/data/zero_status_latest.json")
OUT_MD = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/N100_무토큰_상태구조_스냅샷.md")
EXT_OK = (".py", ".html", ".js", ".json", ".md", ".sh", ".css")


def parse_meta(p: Path) -> dict:
    meta = {}
    try:
        txt = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return meta
    if not txt.startswith("---"):
        return meta
    parts = txt.split("---", 2)
    if len(parts) < 3:
        return meta
    for ln in parts[1].splitlines():
        if ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def heal_worker_status() -> list:
    """폐루프 보강: working인데 진행중 티켓이 0건인 워커만 idle로 자동 복구 (human 제외)"""
    healed = []
    if not WS_DIR.is_dir():
        return healed
    for jf in sorted(WS_DIR.glob("*.json")):
        w = jf.stem
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        # 261230-153 C: 직접 어휘 비교 대신 단일 verdict API(enum 정규화) 경유.
        #   active 등 별칭도 working 으로 잡힌다. API 실패 시 옛 비교로 폴백.
        try:
            import worker_verdict as _wv153
            _is_working = _wv153.status_enum(w)["enum"] == "working"
        except Exception:
            _is_working = d.get("status") == "working"
        if not _is_working:
            continue
        inprog = list((QROOT / "진행중" / w).glob("*.md")) if (QROOT / "진행중" / w).is_dir() else []
        if not inprog:
            d["status"] = "idle"
            d["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
            d["healed_by"] = "zero_status_chain"
            jf.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
            healed.append(w)
    return healed


def collect_snapshot() -> dict:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today = datetime.date.today().isoformat()
    import load_gate as _lg_zsc
    la1, _la5raw, la15 = _lg_zsc.raw_loads()
    la5 = float(_lg_zsc.check(persist=False).get("load1") or _la5raw)

    d_cnt = 0
    try:
        ps = subprocess.run(["ps", "-eo", "stat,comm"], capture_output=True, text=True, timeout=5)
        for ln in ps.stdout.splitlines():
            cols = ln.split()
            if len(cols) >= 2 and "D" in cols[0] and "python" in cols[1]:
                d_cnt += 1
    except Exception:
        pass

    failed_units = []
    active_timers = 0
    try:
        fu = subprocess.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=5)
        failed_units = [ln.split()[0] for ln in fu.stdout.splitlines() if ln.strip()]
        tm = subprocess.run(["systemctl", "--user", "list-timers", "--no-legend", "--plain"], capture_output=True, text=True, timeout=5)
        active_timers = sum(1 for ln in tm.stdout.splitlines() if ln.strip())
    except Exception:
        pass

    http_8082 = 0
    try:
        http_8082 = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=3).getcode()
    except Exception:
        http_8082 = 0

    folders = {}
    for name in ("대기", "진행중", "보류", "완료", "제안함", "취소"):
        d = QROOT / name
        if not d.exists():
            folders[name] = 0
        elif name == "진행중":
            folders[name] = sum(1 for p in d.rglob("*.md") if "_아카이브" not in p.parts)
        else:
            folders[name] = sum(1 for p in d.glob("*.md"))

    db_counts = {}
    if QDB.is_file():
        try:
            con = sqlite3.connect(str(QDB), timeout=3)
            for st, cnt in con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status"):
                db_counts[str(st)] = cnt
            con.close()
        except Exception as e:
            db_counts["error"] = str(e)[:80]

    ready_false = 0
    resume_due = 0
    titles = defaultdict(list)
    file_refs = Counter()

    for p in qdb_query.list_paths(QROOT, "대기"):
        m = parse_meta(p)
        if m.get("ready", "").lower() == "false":
            ready_false += 1
        ra = m.get("resume_after", "")
        if str(ra or "").strip():
            from ticket_bug_scan import resume_due_now
            if resume_due_now(ra, datetime.datetime.now()):
                resume_due += 1
        tkey = re.sub(r"\s+", "", m.get("title", ""))[:18]
        if tkey:
            titles[tkey].append(p.name)
        for k in ("target_file", "target_files", "files"):
            for tok in re.split(r"[\s,;\[\]\"']+", m.get(k, "")):
                if tok.endswith(EXT_OK):
                    file_refs[Path(tok).name] += 1

    lease_missing = 0
    for p in sorted((QROOT / "진행중").rglob("*.md")):
        if "_아카이브" in p.parts:
            continue
        m = parse_meta(p)
        if not m.get("lease_until"):
            lease_missing += 1
        for k in ("target_file", "target_files", "files"):
            for tok in re.split(r"[\s,;\[\]\"']+", m.get(k, "")):
                if tok.endswith(EXT_OK):
                    file_refs[Path(tok).name] += 1

    conflicts = {f: c for f, c in file_refs.items() if c >= 2}
    dup_titles = {k: v for k, v in titles.items() if len(v) >= 2}

    return {
        "ts": now,
        "loadavg": [round(la1, 2), round(la5, 2), round(la15, 2)],
        "d_state_python": d_cnt,
        "http_8082": http_8082,
        "active_timers": active_timers,
        "failed_units": failed_units,
        "folders": folders,
        "sqlite": db_counts,
        "wait_ready_false": ready_false,
        "wait_resume_due": resume_due,
        "inprog_lease_missing": lease_missing,
        "file_conflicts": conflicts,
        "dup_title_groups": len(dup_titles),
    }


def auto_archive_done_and_stale() -> dict:
    moved_done = 0
    moved_stale = 0
    cutoff = time.time() - 48 * 3600
    ym = datetime.date.today().strftime("%Y-%m")

    done_dir = QROOT / "완료"
    if done_dir.is_dir():
        top_md = [p for p in done_dir.glob("*.md") if p.is_file()]
        if len(top_md) > 80:
            arc = done_dir / "_아카이브" / ym
            arc.mkdir(parents=True, exist_ok=True)
            for p in top_md:
                try:
                    if p.stat().st_mtime < cutoff:
                        __import__('queue_transition').move_and_mirror(p, arc / p.name)
                        moved_done += 1
                except Exception:
                    pass

    for folder in ("보류", "대기"):
        fd = QROOT / folder
        if not fd.is_dir():
            continue
        for p in fd.glob(".stale_*"):
            if p.is_file():
                try:
                    arc = fd / "_아카이브"
                    arc.mkdir(parents=True, exist_ok=True)
                    __import__('queue_transition').move_and_mirror(p, arc / p.name)
                    moved_stale += 1
                except Exception:
                    pass
    return {"moved_done_48h": moved_done, "moved_stale": moved_stale}


def write_outputs(snap: dict):
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")

    md = [
        f"# N100 0토큰 올인원 상태·구조 스냅샷 ({snap['ts']})",
        "",
        f"- **시스템**: loadavg `{snap['loadavg']}` · D상태 python `{snap['d_state_python']}` · 8082 HTTP `{snap['http_8082']}` · 활성타이머 `{snap['active_timers']}` · 실패유닛 `{snap['failed_units']}`",
        f"- **폴더 큐**: {snap['folders']}",
        f"- **SQLite**: {snap['sqlite']}",
        f"- **병목 지표**: 대기 `ready=false` {snap['wait_ready_false']}건(만기도래 {snap['wait_resume_due']}건) · 진행중 `lease_until` 누락 {snap['inprog_lease_missing']}건 · 파일충돌 {len(snap['file_conflicts'])}개 · 중복제목 {snap['dup_title_groups']}쌍",
    ]
    if snap.get("ws_healed"):
        md.append(f"- **워커 잠금 복구**: {snap['ws_healed']}")
    if snap.get("archive_chain"):
        md.append(f"- **0토큰 아카이브**: {snap['archive_chain']}")
    if snap.get("chained"):
        md.append(f"- **연쇄 실행**: {snap['chained']}")
    if snap["file_conflicts"]:
        top_c = ", ".join(f"{k}({v})" for k, v in sorted(snap["file_conflicts"].items(), key=lambda x: -x[1])[:8])
        md.append(f"- **주요 충돌 파일**: {top_c}")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")


def run_chain(snap: dict) -> list:
    ran = []
    if snap["loadavg"][0] >= 7.0 or snap["d_state_python"] >= 3:
        return ["SKIP_OVERLOAD"]
    scripts = Path("/home/fred9303/.hermes/scripts")
    # 261227-TOOLS-81-100-TOP6-WIRE #87: 배치 명령이 15초 타임아웃에 걸리면 자식을 SIGABRT 로 깨워
    #   faulthandler 스택 10줄을 받아 state/zero_status_chain_timeout_stack.log 에 남긴다.
    #   롤백: CHAIN_TIMEOUT_STACK_V1=0 → 예전 subprocess.run(timeout=15) 그대로.
    _ts_on = os.environ.get("CHAIN_TIMEOUT_STACK_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    _ts_log = Path("/home/fred9303/.hermes/state/zero_status_chain_timeout_stack.log")
    for name, args in [
        ("gemini_pack_to_tickets.py", []),
        ("auto_queue_self_heal.py", ["--once"]),
        ("zero_routines.py", ["--once"]),
        ("dep_unlock.py", []),
        ("queue_board.py", ["list"]),
        ("zero_compound_pack.py", []),
    ]:
        sp = scripts / name
        if sp.is_file():
            try:
                if _ts_on:
                    import timeout_stack as _timeout_stack
                    _res = _timeout_stack.run_capture(["python3", str(sp)] + args, timeout=15, max_lines=10)
                    if _res.get("timed_out"):
                        _st = _res.get("stack10") or []
                        ran.append(f"{name}:timeout stack10={len(_st)}")
                        try:
                            with _ts_log.open("a", encoding="utf-8") as _lw:
                                _lw.write(f"=== {snap.get('ts')} {name} timeout stack10={len(_st)} ===\n"
                                          + "\n".join(_st) + "\n")
                        except Exception:
                            pass
                    else:
                        ran.append(f"{name}:rc={_res.get('rc')}")
                else:
                    r = subprocess.run(["python3", str(sp)] + args, capture_output=True, text=True, timeout=15)
                    ran.append(f"{name}:rc={r.returncode}")
            except Exception as e:
                ran.append(f"{name}:err={type(e).__name__}")
    return ran


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_status_chain', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("--chain", action="store_true", help="과부하 아닐 때 폐루프 복구·아카이브·설계팩변환·자가치유·0토큰루틴 연쇄 실행")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    healed = heal_worker_status()
    snap = collect_snapshot()
    if healed:
        snap["ws_healed"] = healed
    if args.chain:
        # 261221-STAT1: 피클1 조회용 1장 상태요약도 같은 타이머에서 갱신(새 데몬 없음)
        try:
            _qh = subprocess.run(["python3", str(Path("/home/fred9303/.hermes/scripts/queue_health.py"))],
                                 capture_output=True, text=True, timeout=25)
            snap["queue_health_rc"] = _qh.returncode
        except Exception as _e:
            snap["queue_health_rc"] = type(_e).__name__
        snap["archive_chain"] = auto_archive_done_and_stale()
        snap["chained"] = run_chain(snap)
    write_outputs(snap)
    if args.json:
        print(json.dumps(snap, ensure_ascii=False))
    else:
        print(f"[0토큰 폐루프] {snap['ts']} | load={snap['loadavg'][0]} | healed={healed} | 8082={snap['http_8082']} | 폴더={snap['folders']}")
