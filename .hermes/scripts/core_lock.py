#!/usr/bin/env python3
"""core_lock.py — 핵심 파일 잠금 해제/재잠금을 한 절차로 (티켓 261215-62)

문제: 잠금(444) 해제는 `chmod 644` 한 줄이라 쉽고, 다시 잠그는 일은 아무도 책임지지
않는다. 그래서 해제한 채로 하루가 지난다.

해법: 해제할 때 반드시 사유와 시간(기본 30분)을 함께 기록하고, 그 시간이 지나면
누군가(5분 점검 묶음)가 자동으로 다시 잠근다. 재잠금은 백업 → 문법검사 → 기준선
해시 갱신 → chmod 444 → 검증까지 한 번에 한다.

사용:
  core_lock.py unlock <파일> --who <이름> --why "<사유>" [--minutes 30] [--force]  # 남이 쥔 파일은 거부
  core_lock.py relock <파일> [--who auto]
  core_lock.py due [--apply]        # 시간 지난 해제를 재잠금(점검 묶음이 부름)
  core_lock.py status [--json]      # 지금 열려 있는 파일과 남은 시간
  core_lock.py is-open <파일>       # 유효한 해제 기록이 있으면 0, 없으면 1

기록: ~/.hermes/state/core_lock_log.jsonl (한 줄 = 한 사건)
기준선: ~/.hermes/protected_core_hashes.json (잠금 대상 목록 겸 해시)
"""
import argparse
import re
import datetime
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
LOG = Path(os.environ.get("CORE_LOCK_LOG", HOME / ".hermes/state/core_lock_log.jsonl"))
QUEUE_ROOT = Path(os.environ.get("CORE_LOCK_QUEUE_ROOT", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"))
BASELINE = HOME / ".hermes/protected_core_hashes.json"
BACKUP_DIR = HOME / ".hermes/backups/core_relock"
DEFAULT_MINUTES = 30
LOCKED_MODE = 0o444
OPEN_MODE = 0o644


def now():
    return datetime.datetime.now().astimezone()


def ts():
    return now().isoformat(timespec="seconds")


def _log(entry):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("at", ts())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _events():
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def baseline():
    if not BASELINE.exists():
        return {}
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _norm(p):
    """기준선은 절대경로 문자열로 들고 있다. 같은 파일인지 절대경로로 맞춘다."""
    try:
        return str(Path(p).resolve())
    except Exception:
        return str(p)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_write_open(path):
    try:
        return bool(os.stat(path).st_mode & 0o222)
    except Exception:
        return False


def open_records():
    """파일별로 지금 살아 있는 해제 기록(가장 최근 unlock, 그 뒤 relock 없음)."""
    live = {}
    for ev in _events():
        f = ev.get("file")
        if not f:
            continue
        if ev.get("action") == "unlock":
            live[f] = ev
        elif ev.get("action") == "relock":
            live.pop(f, None)
    return live


def valid_open(path):
    """사유 기록이 있고 아직 시간 안이면 그 기록을 돌려준다. 아니면 None."""
    rec = open_records().get(_norm(path))
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec["deadline"])
    except Exception:
        return None
    return rec if now() < dl else None



def _same_file(candidate, target):
    """files 표기(맨이름·상대경로·절대경로·~)가 같은 파일인지 본다 (261220-1111)."""
    cand = str(candidate).strip().strip('"').strip("'")
    if not cand:
        return False
    tgt = Path(target)
    if "/" not in cand:
        return cand == tgt.name
    cp = Path(cand).expanduser()
    if cp.is_absolute():
        return _norm(cp) == _norm(tgt)
    # scripts/x.py 같은 상대 표기는 절대경로 끝부분과 맞으면 같은 파일로 본다.
    return str(tgt).endswith("/" + cand.lstrip("./"))

def file_holders(path):
    """진행중 티켓 중 이 파일을 files/target_file로 쥔 목록을 돌려준다."""
    holders = []
    root = QUEUE_ROOT / "진행중"
    if not root.exists():
        return holders
    for f in root.glob("*/*.md"):
        try:
            head = f.open("rb").read(4096).decode("utf-8", "ignore")
        except Exception:
            continue
        meta = {}
        for key in ("id", "title", "files", "target_file", "claimed_by"):
            m = re.search(r"^" + key + r":\s*(.+)$", head, re.M)
            if m:
                meta[key] = m.group(1).strip().strip('"')
        names = []
        for key in ("files", "target_file"):
            names += [x.strip() for x in meta.get(key, "").split(",") if x.strip()]
        if any(_same_file(n, path) for n in names):
            holders.append({"owner": f.parent.name, "id": meta.get("id", ""),
                            "title": meta.get("title", f.name)[:80],
                            "claimed_by": meta.get("claimed_by", "")})
    return holders

def unlock(path, who, why, minutes, force=False):
    p = Path(path)
    if not p.exists():
        return {"ok": False, "error": "파일 없음: %s" % p}
    if not why or not str(why).strip():
        return {"ok": False, "error": "사유(--why)가 비어 있음 — 사유 없는 해제는 기록되지 않습니다"}
    holders = file_holders(p)
    others = [h for h in holders if h["owner"] != (who or "") and h.get("claimed_by") != (who or "")]
    if others and not force:
        return {"ok": False, "error": "FILE_HELD: 다른 일꾼이 이 파일을 쥐고 있어요. 본인 일이면 --who를 맞추고, 정말 열어야 하면 --force를 붙이세요",
                "file": _norm(p), "holders": others}
    rec = {
        "action": "unlock",
        "file": _norm(p),
        "who": who or "unknown",
        "why": str(why).strip(),
        "minutes": int(minutes),
        "deadline": (now() + datetime.timedelta(minutes=int(minutes))).isoformat(timespec="seconds"),
        "holders": holders, "forced": bool(force and others),
    }
    mode_before = oct(os.stat(p).st_mode & 0o777)
    os.chmod(p, OPEN_MODE)
    _log(rec)
    return {"ok": True, "file": rec["file"], "mode_before": mode_before,
            "mode_after": oct(os.stat(p).st_mode & 0o777),
            "deadline": rec["deadline"], "minutes": int(minutes), "holders": holders, "forced": rec["forced"]}


def relock(path, who="auto", why=""):
    p = Path(path)
    if not p.exists():
        return {"ok": False, "error": "파일 없음: %s" % p}
    key = _norm(p)
    steps = []

    # 1) 지금 본을 백업한다. 재잠금 직전 상태를 남겨야 나중에 비교할 수 있다.
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        b = BACKUP_DIR / ("%s.%s.bak" % (p.name, now().strftime("%Y%m%d_%H%M%S")))
        shutil.copy2(p, b)
        steps.append("backup:%s" % b.name)
    except Exception as e:
        steps.append("backup_fail:%s" % str(e)[:60])

    # 2) 파이썬 파일이면 문법검사. 깨진 파일을 444 로 굳히면 아무도 못 고친다.
    if p.suffix == ".py":
        try:
            import tempfile
            # cfile=os.devnull 은 py_compile 이 "non-regular file" 로 거부한다(실측 2026-12-15).
            with tempfile.NamedTemporaryFile(suffix=".pyc", delete=True) as tf:
                py_compile.compile(str(p), doraise=True, cfile=tf.name)
            steps.append("syntax:ok")
        except Exception as e:
            steps.append("syntax:fail:%s" % str(e)[:80])
            return {"ok": False, "error": "문법검사 실패 — 잠그지 않았습니다", "file": key, "steps": steps}

    # 3) 기준선 해시 갱신(대상 파일일 때만). 기준선 자체도 444 라 먼저 열어야 한다.
    base = baseline()
    if key in base:
        new_hash = sha(p)
        if base[key] != new_hash:
            mode = os.stat(BASELINE).st_mode & 0o777
            try:
                os.chmod(BASELINE, OPEN_MODE)
                base[key] = new_hash
                BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                steps.append("hash_updated")
            finally:
                os.chmod(BASELINE, mode)
        else:
            steps.append("hash_same")
    else:
        steps.append("hash_not_tracked")

    # 4) 잠근다.
    os.chmod(p, LOCKED_MODE)
    locked = not is_write_open(p)
    steps.append("chmod:444" if locked else "chmod:FAILED")

    _log({"action": "relock", "file": key, "who": who, "why": why or "자동 재잠금",
          "steps": steps, "sha256": sha(p)})
    return {"ok": locked, "file": key, "steps": steps, "write_open": is_write_open(p)}


def due(apply_changes):
    """해제 시간이 지난 파일을 모아 재잠금한다. --apply 없으면 미리보기만."""
    recs = open_records()
    expired, pending = [], []
    for f, rec in recs.items():
        try:
            dl = datetime.datetime.fromisoformat(rec["deadline"])
        except Exception:
            expired.append((f, rec))
            continue
        (expired if now() >= dl else pending).append((f, rec))

    out = {"ok": True, "applied": bool(apply_changes),
           "expired": [{"file": f, "who": r.get("who"), "why": r.get("why"), "deadline": r.get("deadline")}
                       for f, r in expired],
           "pending": [{"file": f, "minutes_left": round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)}
                       for f, r in pending if r.get("deadline")],
           "results": []}
    if apply_changes:
        for f, r in expired:
            out["results"].append(relock(f, who="auto", why="해제 시간 만료(%s)" % r.get("who")))
    return out


def status():
    recs = open_records()
    rows = []
    for f, r in recs.items():
        left = None
        try:
            left = round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)
        except Exception:
            pass
        rows.append({"file": f, "who": r.get("who"), "why": r.get("why"),
                     "minutes_left": left, "write_open": is_write_open(f),
                     "expired": (left is not None and left <= 0)})
    return {"ok": True, "open_count": len(rows), "open": rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description="핵심 파일 잠금 해제/재잠금 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("unlock", help="잠금 해제 + 사유 기록 + 자동 재잠금 예약")
    u.add_argument("file")
    u.add_argument("--who", default=os.environ.get("USER", "unknown"))
    u.add_argument("--why", required=True)
    u.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    u.add_argument("--force", action="store_true", help="다른 일꾼이 쥔 파일도 강제로 연다(기록에 남음)")

    r = sub.add_parser("relock", help="백업·문법검사·해시갱신·444 잠금")
    r.add_argument("file")
    r.add_argument("--who", default="manual")
    r.add_argument("--why", default="")

    d = sub.add_parser("due", help="시간 지난 해제를 재잠금")
    d.add_argument("--apply", action="store_true")

    s = sub.add_parser("status", help="지금 열려 있는 파일")
    s.add_argument("--json", action="store_true")

    o = sub.add_parser("is-open", help="유효한 해제 기록이 있으면 rc=0")
    o.add_argument("file")

    a = ap.parse_args(argv)

    if a.cmd == "unlock":
        res = unlock(a.file, a.who, a.why, a.minutes, force=a.force)
    elif a.cmd == "relock":
        res = relock(a.file, a.who, a.why)
    elif a.cmd == "due":
        res = due(a.apply)
    elif a.cmd == "status":
        res = status()
    else:
        rec = valid_open(a.file)
        res = {"ok": True, "valid": bool(rec), "record": rec}

    print(json.dumps(res, ensure_ascii=False))
    if a.cmd == "is-open":
        return 0 if res.get("valid") else 1
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
