#!/usr/bin/env python3
"""secret_scan_daily.py — gitleaks 기반 NAS 공유 폴더·저장소 비밀 탐지 정기 검사.

261225-P1-CHRONIC-5PACK-FIX (mtime+sha256 증분 캐시):
  - 매번 전체 폴더를 gitleaks 로 다시 훑지 않는다(공유·governance·scripts 전체 스캔이 180초를 넘겼다).
  - 파일 목록 정본은 NAS 는 hot_cache/nas_index.db(하루 1회 갱신), 로컬은 os.scandir 로 빠르게 읽고,
    상태 DB(state/secret_scan_incremental.db)의 (mtime,size,sha256) 와 비교해 바뀐 파일만 모은다.
    mtime 만 바뀌고 sha256 이 같으면 내용 변경이 아니므로 스캔하지 않는다.
  - 바뀐 파일은 임시 스테이징 폴더에 모아 gitleaks 한 번으로 검사(파일당 수 ms).
  - 그대로인 파일만 있으면 gitleaks 를 아예 띄우지 않고 1~3초 안에 끝난다.
  - --full 을 주면 예전처럼 폴더 전체를 gitleaks 로 스캔한다(수동 검증용).

원칙:
- 도구: gitleaks 단일 바이너리만 사용 (trufflehog 미설치).
- 값 비노출: 찾은 비밀값 자체는 로그·JSON·티켓 어디에도 기록하지 않고 경로·건수·규칙명만 남긴다.
- 금지 영역: /mnt/nas_10tb/인우/, 비밀 파일(.env, auth.json, *.key, *.secret), 백업 폴더는 절대 검사하지 않는다.
- 정리 연동: 발견 경로가 있으면 백로그 큐 대기에 정리 티켓 1건으로 넘긴다(열린 정리 티켓이 있으면 갱신해 중복 생성 방지).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

GITLEAKS_BIN = Path("/home/fred9303/.local/bin/gitleaks")
CONFIG_PATH = Path("/home/fred9303/.hermes/config/gitleaks.toml")
STATE_OUT = Path(os.environ.get("SECRET_SCAN_STATE_OUT", "/home/fred9303/.hermes/hq/last_secret_scan.json"))
STATE_DB = Path(os.environ.get("SECRET_SCAN_STATE_DB", "/home/fred9303/.hermes/state/secret_scan_incremental.db"))
NAS_INDEX = "/home/fred9303/hot_cache/nas_index.db"
QUEUE_DIR = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
QUEUE_WAIT = QUEUE_DIR / "대기"
QUEUE_INPROG = QUEUE_DIR / "진행중"

NAS_TARGETS = [
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/04_패치_스크립트",
]
LOCAL_TARGETS = [
    "/home/fred9303/.hermes/local_queue/백로그_큐/대기",
    "/home/fred9303/.hermes/governance",
    "/home/fred9303/.hermes/scripts",
    "/home/fred9303/work_staging/onesearch",
]
SCAN_TARGETS = [
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
    "/home/fred9303/.hermes/local_queue/백로그_큐/대기",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/04_패치_스크립트",
    "/home/fred9303/.hermes/governance",
    "/home/fred9303/.hermes/scripts",
    "/home/fred9303/work_staging/onesearch",
]

FORBIDDEN_PATH_RE = re.compile(
    r"(/mnt/nas_10tb/인우/"
    r"|(^|/)\.hermes/(resources|registry)/secrets/"
    r"|(^|/)\.hermes/governance/env/"
    r"|(^|/)(\.env(\..+)?|[^/]+\.env|auth\.json|[^/]+\.key|[^/]+\.pem|[^/]+\.secret|telegram_tokens\.yaml)$"
    r"|(^|/)(_backups|_티켓백업|_archive|_잡파일보관|backups|백업|아카이브|99_아카이브|99_시스템_운영_백업)/)"
    r"|(^|/)(\.venv|venv|node_modules|__pycache__|\.cache|dist|build|logs)/"
    r"|\.(png|jpg|jpeg|gif|webp|pdf|mp3|mp4|wav|zip|tar|gz|tgz|7z|db|sqlite|sqlite3|woff2?|ttf|ico|bin|exe|so|pyc|jsonl)$",
    re.IGNORECASE,
)

# 2단계 하위폴더 통째로 건너뛸 것(대량 자동분석·백업) — nas_index 질의에서 구간을 점프한다.
NAS_SKIP_SEG = {"나스자료_자동분석", "백로그_큐_nas_backup_20261220"}
LOCAL_SKIP_DIRS = {".git", "__pycache__", "_archive", "archive_unused", "backups", "_backups", "_티켓백업",
                   "_잡파일보관", "아카이브", "99_아카이브", "99_시스템_운영_백업", ".venv", "venv",
                   "node_modules", ".cache", "logs", "dist", "build", "site-packages", "pip-cache"}
MAX_TARGET_BYTES = 5 * 1024 * 1024
MAX_SCAN_FILES = int(os.environ.get("SECRET_SCAN_MAX_FILES", "150"))

SCHEDULE_DESC = "매일 02:45 KST (secret-scan-daily.timer)"


def now_kst() -> dt.datetime:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def gitleaks_version() -> str:
    try:
        r = subprocess.run([str(GITLEAKS_BIN), "version"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _state_conn() -> sqlite3.Connection:
    STATE_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(STATE_DB), timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime REAL, size INTEGER, "
                "sha256 TEXT, scanned_at REAL, findings INTEGER DEFAULT 0)")
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    return con


def _sha256(path: str, limit: int = MAX_TARGET_BYTES) -> str:
    h = hashlib.sha256()
    n = 0
    try:
        with open(path, "rb") as f:
            while True:
                b = f.read(1 << 16)
                if not b:
                    break
                n += len(b)
                if n > limit:
                    return ""
                h.update(b)
    except OSError:
        return ""
    return h.hexdigest()


def _skip_path(p: str, size: int | None = None) -> bool:
    if FORBIDDEN_PATH_RE.search(p):
        return True
    name = os.path.basename(p)
    if ".bak" in name or name.endswith((".orig", ".pyc", ".pyo", ".swp")):
        return True
    if size is not None and size > MAX_TARGET_BYTES:
        return True
    return False


def collect_nas_candidates():
    """nas_index.db 에서 대상 루트의 파일 (path, mtime, size) 를 빠르게 뽑는다."""
    out = []
    if not os.path.isfile(NAS_INDEX):
        return out
    try:
        cn = sqlite3.connect("file:%s?mode=ro" % NAS_INDEX, uri=True, timeout=5)
    except Exception:
        return out
    try:
        for root in NAS_TARGETS:
            base = root + "/"
            end = root + "0"
            pos = base
            while True:
                row = cn.execute("SELECT path,size,mtime FROM files WHERE path>=? AND path<? ORDER BY path LIMIT 1",
                                 (pos, end)).fetchone()
                if not row:
                    break
                p = row[0]
                rel = p[len(base):]
                if "/" in rel:
                    seg = rel.split("/", 1)[0]
                    segp = base + seg + "/"
                    segend = base + seg + "0"
                    if seg in NAS_SKIP_SEG:
                        pos = segend
                        continue
                    for pp, s, m in cn.execute("SELECT path,size,mtime FROM files WHERE path>=? AND path<?",
                                               (segp, segend)):
                        if not _skip_path(pp, s or 0):
                            out.append((pp, float(m or 0), int(s or 0)))
                    pos = segend
                else:
                    if not _skip_path(p, row[1] or 0):
                        out.append((p, float(row[2] or 0), int(row[1] or 0)))
                    pos = p + "\x00"
    finally:
        cn.close()
    return out


def collect_local_candidates():
    out = []
    for t in LOCAL_TARGETS:
        if not os.path.isdir(t):
            continue
        stack = [t]
        while stack:
            d = stack.pop()
            try:
                it = os.scandir(d)
            except OSError:
                continue
            with it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in LOCAL_SKIP_DIRS:
                                stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            p = e.path
                            name = e.name
                            if ".bak" in name or name.endswith((".orig", ".pyc", ".pyo", ".swp")):
                                continue
                            st = e.stat()
                            if st.st_size > MAX_TARGET_BYTES or FORBIDDEN_PATH_RE.search(p):
                                continue
                            out.append((p, float(st.st_mtime), int(st.st_size)))
                    except OSError:
                        continue
    return out


def scan_staging(items: list[tuple[str, str, int]], timeout_sec: int):
    """items: [(path, sha256, size)] → (findings_by_orig_path, errors)
    원래 절대경로 모양 그대로 스테이징 폴더 밑에 복사해야 gitleaks.toml 의 경로 allowlist(예외)가
    그대로 동작한다. (평평하게 파일명만 모으면 허용된 오탐이 다시 걸린다.)"""
    if not items:
        return [], None
    stage = Path(tempfile.mkdtemp(prefix="gitleaks_inc_"))
    staged = []
    try:
        for p, _sha, _sz in items:
            dst = stage / p.lstrip("/")
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                staged.append(p)
            except OSError:
                continue
        cmd = [str(GITLEAKS_BIN), "dir", str(stage), "--config", str(CONFIG_PATH), "--redact=100",
               "--max-target-megabytes", "5", "--max-archive-depth", "0", "--no-banner", "--no-color",
               "--log-level", "error", "--report-format", "json", "--report-path", "-", "--exit-code", "0"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            return [], "timeout"
        if proc.returncode != 0:
            return [], f"exit_{proc.returncode}"
        raw = (proc.stdout or "").strip()
        if not raw or raw == "null":
            return [], None
        try:
            arr = json.loads(raw)
        except json.JSONDecodeError:
            return [], "json_parse_error"
        findings = []
        if isinstance(arr, list):
            for item in arr:
                if not isinstance(item, dict):
                    continue
                fpath = str(item.get("File") or "").strip()
                if not fpath:
                    continue
                if not os.path.isabs(fpath):
                    fpath = os.path.join(str(stage), fpath)
                rel = os.path.relpath(os.path.normpath(fpath), str(stage))
                orig = "/" + rel.replace("\\", "/")
                rule = str(item.get("RuleID") or "unknown").strip()
                if not FORBIDDEN_PATH_RE.search(orig):
                    findings.append({"path": orig, "rule": rule})
        return findings, None
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def scan_folder(folder: str, timeout_sec: int = 180):
    """--full 전용: 폴더 전체를 gitleaks 로 스캔(기존 동작)."""
    if FORBIDDEN_PATH_RE.search(folder):
        return [], "forbidden_target"
    if not os.path.isdir(folder):
        return [], "missing_target"
    cmd = ["nice", "-n", "19", "ionice", "-c", "3", str(GITLEAKS_BIN), "dir", folder, "--config", str(CONFIG_PATH),
           "--redact=100", "--max-target-megabytes", "5", "--max-archive-depth", "0", "--no-banner", "--no-color",
           "--log-level", "error", "--report-format", "json", "--report-path", "-", "--exit-code", "0"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        return [], "timeout"
    except Exception as exc:
        return [], f"exec_error:{type(exc).__name__}"
    if proc.returncode != 0:
        return [], f"exit_{proc.returncode}"
    raw = (proc.stdout or "").strip()
    if not raw or raw == "null":
        return [], None
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return [], "json_parse_error"
    if not isinstance(items, list):
        return [], None
    sanitized = []
    for item in items:
        if not isinstance(item, dict):
            continue
        fpath = str(item.get("File") or "").strip()
        rule_id = str(item.get("RuleID") or "unknown").strip()
        if not fpath:
            continue
        if not os.path.isabs(fpath):
            fpath = os.path.normpath(os.path.join(folder, fpath))
        if FORBIDDEN_PATH_RE.search(fpath):
            continue
        sanitized.append({"path": fpath, "rule": rule_id})
    return sanitized, None


def aggregate_findings(raw_items: list[dict]) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    rules_by_path: dict[str, set[str]] = defaultdict(set)
    for item in raw_items:
        p = item["path"]
        counts[p] += 1
        rules_by_path[p].add(item["rule"])
    return [{"path": p, "count": counts[p], "rules": sorted(rules_by_path[p])}
            for p in sorted(counts.keys(), key=lambda k: (-counts[k], k))]


def _intake_ticket(**kw):
    """270101 QB_UNIFY: 대기/ 직접 쓰기 대신 qb_add 공통 접수 함수(cmd_add_impl)를 탄다."""
    if "/home/fred9303/.hermes/scripts" not in sys.path:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from qb_modules.qb_add import intake_ticket
    return intake_ticket(**kw)


def find_existing_cleanup_ticket() -> Path | None:
    for base in (QUEUE_WAIT, QUEUE_INPROG):
        if not base.is_dir():
            continue
        for p in base.rglob("auto_*.md"):
            if not p.is_file():
                continue
            # 옛 이름(auto_secret_cleanup_*.md)과 270101 공통 접수 이름(auto_<id>-sec01_*.md) 둘 다 찾는다.
            if p.name.startswith("auto_secret_cleanup_") or "-sec01_" in p.name:
                return p
    return None


def handoff_cleanup_ticket(findings: list[dict], scanned_count: int, run_ts: str, dry_run: bool = False):
    if not findings:
        return None, 0
    existing = find_existing_cleanup_ticket()
    date_tag = now_kst().strftime("%y%m%d")
    ticket_id = f"{date_tag}-sec01"
    title = "비밀 탐지 정기 검사 발견 경로 정리"
    lines = [
        f"# {title}", "",
        f"- 마지막 탐지 시각: {run_ts}", f"- 검사한 폴더 수: {scanned_count}개",
        f"- 발견 경로 수: {len(findings)}개 (총 {sum(f['count'] for f in findings)}건)",
        "- 주의: 비밀값 자체는 기록하지 않았다. 경로와 건수만 보고한다.", "",
        "## 발견 경로 목록 (경로 / 건수 / 규칙)",
    ]
    for f in findings:
        lines.append(f"- `{f['path']}` — {f['count']}건 ({', '.join(f['rules'])})")
    lines.extend(["", "## 할 일",
                  "1. 각 경로에서 평문 비밀값이 실제 노출인지 오탐인지 확인한다(값 자체는 로그·티켓에 복사 금지).",
                  "2. 실제 노출이면 평문 값을 제거하고 환경변수·금고 안내로 바꾼다.",
                  "3. 오탐이면 `/home/fred9303/.hermes/config/gitleaks.toml` 허용 목록에 최소 범위로 반영한다.",
                  "4. 키 교체가 필요하면 임의 교체하지 말고 총괄팀 판단으로 올린다.", "",
                  "## 완료 증거",
                  "- 정리 후 `python3 /home/fred9303/.hermes/scripts/secret_scan_daily.py --no-handoff` 재실행 결과 발견 경로 수 감소 확인.",
                  "- 완료 기록 5줄(결과·확인 방법·다시 쓸 것·실패 모양·증거 자리) 작성.", ""])
    body = "\n".join(lines)
    if dry_run:
        return (str(existing) if existing else str(QUEUE_WAIT / f"auto_secret_cleanup_{date_tag}.md")), len(findings)
    if existing and existing.parent == QUEUE_WAIT:
        # 기존 대기 티켓은 머리표(공통 입구가 박은 표식 포함)를 그대로 두고 본문만 갱신한다.
        old = existing.read_text(encoding="utf-8", errors="ignore")
        head = ""
        if old.startswith("---"):
            e = old.find("\n---", 3)
            if e != -1:
                head = old[:e + 4]
        existing.write_text((head + "\n\n" if head else "") + body + "\n", encoding="utf-8")
        return str(existing), len(findings)
    if existing:
        return str(existing), len(findings)
    # 270101 QB_UNIFY: 대기/ 직접 쓰기 → qb_add 공통 접수 함수(중복·없는 파일·상한·DB거울 공통).
    rc, got_tid, path, out = _intake_ticket(
        root=str(QUEUE_DIR), title=title, content=body, source="secret-scan-daily",
        priority=1, id=ticket_id, size="작음", allow_machine_id=True, no_event=True)
    if rc == 0 and path:
        return path, len(findings)
    tail = (out or "").strip().splitlines()[-1][:160] if (out or "").strip() else ""
    print(f"[handoff] 공통 접수 미생성 rc={rc} {got_tid or ''} {tail}", file=sys.stderr)
    return None, 0


def main() -> int:
    parser = argparse.ArgumentParser(description="gitleaks 기반 정기 비밀 탐지 (증분 캐시)")
    parser.add_argument("--no-handoff", action="store_true", help="정리 티켓 생성/갱신 없이 검사만 실행")
    parser.add_argument("--timeout", type=int, default=300, help="폴더당/스테이징 gitleaks 제한 시간(초)")
    parser.add_argument("--full", action="store_true", help="증분 캐시를 무시하고 전체 폴더 스캔(기존 동작)")
    parser.add_argument("--max-files", type=int, default=MAX_SCAN_FILES, help="한 회차에 스캔할 최대 파일 수")
    args = parser.parse_args()

    if not GITLEAKS_BIN.is_file():
        print(json.dumps({"error": "gitleaks_not_found", "bin": str(GITLEAKS_BIN)}, ensure_ascii=False))
        return 2
    if not CONFIG_PATH.is_file():
        print(json.dumps({"error": "config_not_found", "config": str(CONFIG_PATH)}, ensure_ascii=False))
        return 2

    # 261227-LOAD-CAP1: 무거운 비밀검사(secret_scan) 종류별 동시상한 1 — 다른 비밀검사가 돌면 이번 회차 건너뜀
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import lane_cap as _lc_hs
        _hs = _lc_hs.heavy_acquire("secret_scan", who="secret_scan_daily",
                                   wait_sec=float(os.environ.get("SECRET_SCAN_HEAVY_WAIT_SEC", "0") or 0))
        if not _hs.get("ok") and not _hs.get("skipped"):
            print(json.dumps({"skipped": "heavy_kind_cap", "detail": _hs}, ensure_ascii=False)); return 0
        if _hs.get("slot"):
            import atexit as _atexit_hs
            _atexit_hs.register(_lc_hs.heavy_release, "secret_scan", _hs.get("slot"))
    except Exception:
        pass

    started = time.monotonic()
    run_ts = now_kst().isoformat(timespec="seconds")
    scanned_folders = list(SCAN_TARGETS)
    errors: dict[str, str] = {}
    warnings: dict[str, str] = {}
    all_raw: list[dict] = []
    changed_scanned = 0
    pending = 0
    mode = "incremental"

    if args.full:
        mode = "full"
        for folder in SCAN_TARGETS:
            items, err = scan_folder(folder, timeout_sec=args.timeout)
            if err == "missing_target":
                errors[folder] = err
                continue
            if err:
                if err == "timeout":
                    warnings[folder] = err
                else:
                    errors[folder] = err
            else:
                all_raw.extend(items)
    else:
        con = _state_conn()
        known = {r[0]: (r[1], r[2], r[3]) for r in con.execute("SELECT path,mtime,size,sha256 FROM files")}
        cands = collect_nas_candidates() + collect_local_candidates()
        seen = set()
        changed = []
        for p, mt, sz in cands:
            seen.add(p)
            row = known.get(p)
            if row and row[0] == mt and row[1] == sz:
                continue
            changed.append((p, mt, sz, row[2] if row else None))
        # 삭제된 파일은 상태에서도 정리
        gone = [p for p in known if p not in seen]
        if gone:
            con.executemany("DELETE FROM files WHERE path=?", [(p,) for p in gone])
        changed.sort(key=lambda r: r[1])  # 오래된 변경부터(굶주림 방지)
        pending = max(0, len(changed) - args.max_files)
        take = changed[:args.max_files]
        # mtime 이 바뀐 파일만 sha256 을 확인 — 내용이 그대로면 스캔하지 않고 mtime 만 갱신한다.
        to_scan = []
        skipped_same = 0
        sha_rows = []
        for p, mt, sz, oldsha in take:
            sha = _sha256(p)
            if not sha:
                # 삭제·이동된 파일(nas_index 스냅샷 잔여)이나 못 읽는 항목: 현재 (mtime,size)만 상태에 적어
                # 같은 항목이 매 회차 후보 맨 앞을 막는 것을 막는다(다음 nas_index 갱신 때 사라진다).
                sha_rows.append((p, mt, sz, "", 0))
                continue
            if oldsha and oldsha == sha:
                skipped_same += 1
                sha_rows.append((p, mt, sz, sha, 0))
                continue
            to_scan.append((p, mt, sz, sha))
        findings, err = scan_staging([(p, sha, sz) for p, mt, sz, sha in to_scan], timeout_sec=args.timeout)
        if err:
            warnings["staging"] = err
        now_ts = time.time()
        fcount: dict[str, int] = defaultdict(int)
        for it in findings:
            fcount[it["path"]] += 1
        sha_rows.extend((p, mt, sz, sha, fcount.get(p, 0)) for p, mt, sz, sha in to_scan)
        con.executemany(
            "INSERT OR REPLACE INTO files(path,mtime,size,sha256,scanned_at,findings) VALUES (?,?,?,?,?,?)",
            [(p, mt, sz, sha, now_ts, fc) for p, mt, sz, sha, fc in sha_rows])
        con.commit()
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('last_run_at',?)", (run_ts,))
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES ('last_pending',?)", (str(pending),))
        con.commit()
        con.close()
        all_raw.extend(findings)
        changed_scanned = len(to_scan)
        if skipped_same:
            warnings["same_content_touched"] = str(skipped_same)

    findings_agg = aggregate_findings(all_raw)
    ticket_path, handed_off = handoff_cleanup_ticket(findings_agg, scanned_count=len(scanned_folders),
                                                       run_ts=run_ts, dry_run=args.no_handoff)
    elapsed = round(time.monotonic() - started, 2)
    summary = {
        "tool": f"gitleaks {gitleaks_version()}", "schedule": SCHEDULE_DESC, "last_run_at": run_ts,
        "duration_sec": elapsed, "mode": mode,
        "scanned_folders_count": len(scanned_folders), "scanned_folders": scanned_folders,
        "changed_scanned": changed_scanned, "pending_backlog": pending,
        "found_paths_count": len(findings_agg),
        "total_findings": sum(f["count"] for f in findings_agg),
        "handed_off_count": handed_off if not args.no_handoff else 0,
        "cleanup_ticket": ticket_path if not args.no_handoff else None,
        "errors": errors, "warnings": warnings, "findings": findings_agg,
    }
    STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
    STATE_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("last_run_at", "duration_sec", "mode", "scanned_folders_count",
                                              "changed_scanned", "pending_backlog", "found_paths_count",
                                              "total_findings", "handed_off_count", "cleanup_ticket",
                                              "errors", "warnings")}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    try:
        from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
        _ensure_nas_mounted("/mnt/nas_10tb")
    except Exception:
        pass
    raise SystemExit(main())
