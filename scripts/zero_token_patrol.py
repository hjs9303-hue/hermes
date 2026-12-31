#!/usr/bin/env python3
"""
zero_token_patrol.py — 분야별 0토큰 순찰 -> 제안함 자동 적재 (하루 최대 3건, 중복 자동 스킵)
신규 DB/데몬 0개. 롤백: ZERO_TOKEN_PATROL_V1=0
사용법:
  python3 ~/.hermes/scripts/zero_token_patrol.py --dry-run   # 조회·출력만 (파일 쓰기 0)
  python3 ~/.hermes/scripts/zero_token_patrol.py --write     # 신규 이상을 제안함/ 에 최대 3건 적재
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import py_compile
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home() / ".hermes"
SCRIPTS = HOME / "scripts"
DASH = HOME / "services" / "runtime" / "dashboard"
QUEUE = HOME / "local_queue" / "백로그_큐"
PROPOSALS = QUEUE / "제안함"
STATE_FILE = HOME / "state" / "zero_token_patrol_state.json"
MAX_PER_DAY = 3


def enabled() -> bool:
    return os.getenv("ZERO_TOKEN_PATROL_V1", "1").strip() != "0"


def sh(cmd: str, timeout: int = 10) -> str:
    try:
        return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.STDOUT, timeout=timeout).strip()
    except Exception:
        return ""


def check_open_cbs() -> list[dict]:
    hits = []
    for fp in sorted(glob.glob(str(HOME / "state" / "hub_cb" / "*.json"))):
        try:
            d = json.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        state = str(d.get("state", "")).lower()
        fails = int(d.get("fails", 0) or 0)
        if state == "open" or fails >= 3:
            name = Path(fp).stem
            hits.append({
                "kind": "open_cb",
                "key": f"open_cb:{name}",
                "title": f"회로차단기 {name} OPEN({fails}실패) 원인 점검",
                "detail": f"`state/hub_cb/{name}.json` state={state}, fails={fails}",
            })
    return hits


def check_html_200() -> list[dict]:
    hits = []
    for fp in sorted(glob.glob(str(DASH / "*.html"))):
        bn = os.path.basename(fp)
        code = sh(f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 3 http://127.0.0.1:8082/{bn}", timeout=6)
        if code and code not in ("200", "301", "302"):
            hits.append({
                "kind": "html_bad",
                "key": f"html_bad:{bn}:{code}",
                "title": f"웹앱 {bn} 응답 이상(HTTP {code})",
                "detail": f"`http://127.0.0.1:8082/{bn}` → HTTP {code}",
            })
    return hits


def check_py_syntax() -> list[dict]:
    hits = []
    for fp in sorted(glob.glob(str(SCRIPTS / "*.py"))):
        if not os.path.isfile(fp) or os.path.islink(fp):
            continue
        bn = os.path.basename(fp)
        try:
            py_compile.compile(fp, doraise=True)
        except Exception as e:
            hits.append({
                "kind": "py_syntax",
                "key": f"py_syntax:{bn}",
                "title": f"스크립트 {bn} 파이썬 문법 오류",
                "detail": str(e)[:200],
            })
    return hits


def check_stale_claim_locks() -> list[dict]:
    hits = []
    lock_dir = QUEUE / ".claim_locks"
    if not lock_dir.exists():
        return hits
    now = time.time()
    stale = []
    for fp in sorted(lock_dir.glob("*.lock")):
        try:
            age_h = (now - fp.stat().st_mtime) / 3600
        except Exception:
            continue
        if age_h < 24:
            continue
        tid = fp.stem
        done = any(glob.glob(str(QUEUE / sub / "**" / f"*{tid}*.md"), recursive=True) for sub in ("완료", "취소"))
        active = any(glob.glob(str(QUEUE / sub / "**" / f"*{tid}*.md"), recursive=True) for sub in ("진행중",))
        if done and not active:
            stale.append(fp.name)
    if stale:
        hits.append({
            "kind": "stale_claim_lock",
            "key": "stale_claim_lock:" + ",".join(stale[:5]),
            "title": f"완료된 옛 티켓 선점 락 {len(stale)}건 잔존",
            "detail": ", ".join(stale[:10]),
        })
    return hits


def check_broken_symlinks() -> list[dict]:
    hits = []
    broken = []
    for ext in ("*.py", "*.sh"):
        for fp in sorted(glob.glob(str(SCRIPTS / ext))):
            if os.path.islink(fp) and not os.path.exists(fp):
                broken.append(os.path.basename(fp))
    if broken:
        hits.append({
            "kind": "broken_symlink",
            "key": "broken_symlink:" + ",".join(broken[:5]),
            "title": f"scripts/ 끊어진 심링크 {len(broken)}건",
            "detail": ", ".join(broken[:10]),
        })
    return hits


def check_zero_byte_dbs() -> list[dict]:
    hits = []
    zeros = []
    for root_p in (HOME / "state", DASH):
        for pat in ("**/*.db", "**/*.sqlite*"):
            for fp in glob.glob(str(root_p / pat), recursive=True):
                try:
                    if os.path.isfile(fp) and os.path.getsize(fp) == 0:
                        zeros.append(fp.replace(str(HOME) + "/", ""))
                except Exception:
                    continue
    zeros = sorted(set(zeros))
    if zeros:
        hits.append({
            "kind": "zero_byte_db",
            "key": f"zero_byte_db:{len(zeros)}",
            "title": f"0바이트 빈 DB {len(zeros)}건 잔존",
            "detail": ", ".join(zeros[:10]),
        })
    return hits



def check_backup_health() -> list[dict]:
    """5yr structural #2: catch silent backup failure (staging > 20G or recent rsync ERROR)."""
    hits = []
    staging = HOME / "backups" / "staging"
    if staging.exists():
        total_b = sum(f.stat().st_size for f in staging.rglob("*") if f.is_file())
        gb = total_b / (1024 ** 3)
        if gb >= 20.0:
            hits.append({
                "kind": "backup_staging",
                "key": f"backup_staging:{int(gb)}G",
                "title": f"백업 staging 용량 과다({gb:.1f}GB ≥ 20GB)",
                "detail": f"`backups/staging` 합계 {gb:.1f}GB — 전송 실패/미회수 확인 필요",
            })
    log_3d = HOME / "logs" / "nas_backup_3day_local.log"
    if log_3d.exists():
        try:
            tail = "\n".join(log_3d.read_text(encoding="utf-8", errors="ignore").splitlines()[-25:])
            if "ERROR: NAS 전송 실패" in tail or "rsync 실패" in tail:
                import re as _re
                m = _re.search(r"rc=(\d+)", tail)
                rc = m.group(1) if m else "?"
                hits.append({
                    "kind": "backup_transfer_fail",
                    "key": f"backup_transfer_fail:rc={rc}",
                    "title": f"3일 풀백업 NAS 전송 실패(rc={rc})",
                    "detail": "`logs/nas_backup_3day_local.log` 최근 로그에 전송 실패 기록",
                })
        except Exception:
            pass
    return hits


def check_sleeping_flags_30d() -> list[dict]:
    """5yr structural #5: flag *_V\d+ switches defaulting to '0' in files untouched 30d+."""
    import re as _re
    now = time.time()
    old_flags = []
    for fp in sorted(glob.glob(str(SCRIPTS / "*.py"))):
        bn = os.path.basename(fp)
        if bn.startswith("test_") or not os.path.isfile(fp):
            continue
        try:
            age_d = (now - os.path.getmtime(fp)) / 86400
            if age_d < 30:
                continue
            txt = open(fp, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        for m in _re.finditer(r'os\.(?:getenv|environ\.get)\(\s*["\']([A-Z][A-Z0-9_]{5,}_V\d+)["\']\s*,\s*["\']0["\']', txt):
            old_flags.append(f"{bn}:{m.group(1)}({int(age_d)}d)")
    if old_flags:
        return [{
            "kind": "sleeping_flags_30d",
            "key": f"sleeping_flags_30d:{len(old_flags)}",
            "title": f"30일+ 잠든 =0 기능 스위치 {len(old_flags)}건 은퇴 점검",
            "detail": ", ".join(old_flags[:10]),
        }]
    return []


GCAL_SHIFT_SNAPSHOT = HOME / "state" / "gcal_shift_events.json"


def check_shift_cal_dia_drift() -> list[dict]:
    """261231-352: 교번 정본(shift_dia.db) vs 구글캘린더 스냅샷 DIA 오차 0토큰 감사.
    스냅샷이 없으면 건너뛴다(외부 호출 0). 롤백 NEON_OPS5_SHIFT_AUDIT_V1=0."""
    if os.getenv("NEON_OPS5_SHIFT_AUDIT_V1", "1").strip() == "0":
        return []
    snap = GCAL_SHIFT_SNAPSHOT
    db = DASH / "shift_dia.db"
    aud = SCRIPTS / "neon_ops5" / "shift_cal_dia_auditor.py"
    if not (snap.is_file() and db.is_file() and aud.is_file()):
        return []
    try:
        raw = subprocess.check_output(
            [sys.executable, str(aud), "--shift-db", str(db), "--calendar-json", str(snap),
             "--start-date", dt.date.today().isoformat(), "--days", "60"],
            text=True, stderr=subprocess.STDOUT, timeout=30,
        )
        rep = json.loads(raw.strip().splitlines()[-1])
    except Exception:
        return []
    if not rep.get("ok"):
        return []
    mm = int(rep.get("mismatch_count", 0) or 0)
    if mm <= 0:
        return []
    diffs = rep.get("diffs") or []
    first = str(diffs[0].get("date", "?")) if diffs else "?"
    return [{
        "kind": "shift_cal_dia_drift",
        "key": f"shift_cal_dia_drift:{first}",
        "title": f"교번 캘린더 DIA 오차 {mm}건 (첫 {first})",
        "detail": f"shift_dia.db 정본 vs 캘린더 스냅샷 60일 감사: checked={rep.get('checked_dates')} match={rep.get('match_count')} mismatch={mm}",
    }]


def collect_findings() -> list[dict]:
    findings = []
    for fn in (
        check_open_cbs,
        check_html_200,
        check_py_syntax,
        check_stale_claim_locks,
        check_broken_symlinks,
        check_zero_byte_dbs,
        check_backup_health,
        check_sleeping_flags_30d,
        check_shift_cal_dia_drift,
    ):
        findings.extend(fn())
    return findings


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.load(open(STATE_FILE, encoding="utf-8"))
        except Exception:
            pass
    return {"seen": {}, "daily": {}}


def save_state(st: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def already_in_proposals(key: str) -> bool:
    h = hashlib.sha1(key.encode()).hexdigest()[:8]
    for fp in glob.glob(str(PROPOSALS / "*.md")):
        try:
            if h in os.path.basename(fp) or key in open(fp, encoding="utf-8", errors="ignore").read(600):
                return True
        except Exception:
            continue
    return False


def write_proposal(item: dict, today: str) -> str:
    PROPOSALS.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(item["key"].encode()).hexdigest()[:8]
    fname = f"{today}_0token_patrol_{item['kind']}_{h}.md"
    fp = PROPOSALS / fname
    body = (
        f"# [0토큰 순찰] {item['title']}\n\n"
        f"- 발견: {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        f"- 분류: `{item['kind']}`\n"
        f"- 중복키: `{item['key']}` (`{h}`)\n\n"
        f"## 실측 내용\n\n{item['detail']}\n\n"
        f"## 권장 조치\n\n원인 확인 후 지우님 승인 시 1파일·1목적 티켓 1장으로 발행(자동 발행 금지).\n"
    )
    with open(fp, "w", encoding="utf-8") as f:
        f.write(body)
    return fname



MAP5_GAPS = HOME / "state" / "map5_gaps_current.md"
PATROL_START = "<!-- ZERO_TOKEN_PATROL_START -->"
PATROL_END = "<!-- ZERO_TOKEN_PATROL_END -->"


def update_map5_gaps(findings: list[dict]) -> bool:
    if os.getenv("ZERO_TOKEN_PATROL_MAP5_V1", "1").strip() == "0":
        return False
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    if findings:
        lines = [f"- `{f['kind']}`: {f['title']}" for f in findings[:10]]
        body_lines = "\n".join(lines)
    else:
        body_lines = "- 이상 0건 (정상)"
    section = (
        f"{PATROL_START}\n"
        f"## 0토큰 자동 순찰 최신 상태 ({now_str})\n"
        f"{body_lines}\n"
        f"{PATROL_END}\n"
    )
    MAP5_GAPS.parent.mkdir(parents=True, exist_ok=True)
    cur = MAP5_GAPS.read_text(encoding="utf-8") if MAP5_GAPS.exists() else ""
    if PATROL_START in cur and PATROL_END in cur:
        import re as _re
        new_txt = _re.sub(
            _re.escape(PATROL_START) + r".*?" + _re.escape(PATROL_END) + r"\n?",
            section,
            cur,
            count=1,
            flags=_re.S,
        )
    else:
        sep = "\n\n" if cur and not cur.endswith("\n\n") else ("\n" if cur and not cur.endswith("\n") else "")
        new_txt = cur + sep + section
    tmp = MAP5_GAPS.with_suffix(".md.tmp")
    tmp.write_text(new_txt, encoding="utf-8")
    os.replace(tmp, MAP5_GAPS)
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    if not enabled():
        print(json.dumps({"ok": True, "skipped": "ZERO_TOKEN_PATROL_V1=0"}, ensure_ascii=False))
        return 0

    today = dt.date.today().isoformat()
    st = load_state()
    findings = collect_findings()
    already_today = int(st.get("daily", {}).get(today, 0))
    created = []
    skipped_dup = 0
    skipped_cap = 0

    for item in findings:
        key = item["key"]
        if key in st.get("seen", {}) and st["seen"][key] == today:
            skipped_dup += 1
            continue
        if already_in_proposals(key):
            skipped_dup += 1
            continue
        if already_today + len(created) >= MAX_PER_DAY:
            skipped_cap += 1
            continue
        if args.write and not args.dry_run:
            fname = write_proposal(item, today)
            st.setdefault("seen", {})[key] = today
            created.append({"title": item["title"], "file": fname})
        else:
            created.append({"title": item["title"], "file": f"(dry-run:{item['kind']})"})

    map5_updated = False
    if args.write and not args.dry_run:
        st.setdefault("daily", {})[today] = already_today + len(created)
        save_state(st)
        map5_updated = update_map5_gaps(findings)

    print(json.dumps({
        "ok": True,
        "mode": "write" if (args.write and not args.dry_run) else "dry-run",
        "findings_total": len(findings),
        "would_create_or_created": len(created),
        "skipped_dup": skipped_dup,
        "skipped_cap": skipped_cap,
        "map5_updated": map5_updated,
        "items": created,
        "all_findings": [{"kind": f["kind"], "title": f["title"]} for f in findings],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
