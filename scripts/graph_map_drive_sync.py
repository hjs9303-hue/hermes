#!/usr/bin/env python3
"""그래프_맵.md NAS→Drive 조건부 증분 동기화 — 0토큰 (261229 피클2, 피클1 인계 C · 261228-405 후속)

무엇을 하나
  r26_knowledge_mesh 가 NAS 공유/조사지도/그래프_맵.md 를 새로 쓴 뒤, drive_box_0token_sync.sh
  (5분 크론) 끝에서 이 스크립트가 불린다. 바뀐 것이 있고 지금이 저부하일 때만 그 파일 1개를
  Drive gemini_box:02_지식_그물망_조사지도/그래프_맵.md 로 copyto (NAS→Drive) 한다.

가드 (위에서부터, 하나라도 걸리면 한 줄 로그 찍고 바로 종료)
  0) GRAPH_MAP_DRIVE_SYNC_V1=0            → 롤백(아무 것도 안 함, rc 0, 출력 0)
  1) NAS 원본 mtime_ns·size == last_good  → SKIP_UNCHANGED (보통 0.1초 안, state 쓰기 없음)
  2) load1 >= 6.5 또는 PSI cpu avg60 >= 50% → SKIP_HIGH_LOAD (state.stale=true, 다음 5분 회차가 다시 봄)
  3) 내용 sha256 == last_good.sha256      → SKIP_SAME_SHA (mtime 만 바뀐 것, 재업로드 없음)
  4) rclone copyto → Drive sha256 대조
       같으면 OK   : last_good 갱신 · stale=false
       다르거나 실패: FAIL — Drive 의 last-good 사본은 건드리지 않고 state 에 stale=true·사유 기록

state: ~/.hermes/state/graph_map_drive_sync.json
  {"last_good": {mtime_ns,size,sha256,synced_at}, "stale": bool, "pending_reason": str|null,
   "pending_since": iso|null, "last_result": str, "last_error": str|null, "last_attempt_at": iso}

롤백: drive_box_0token_sync.sh 안 한 줄 env  GRAPH_MAP_DRIVE_SYNC_V1=0  (1초 롤백)
      다른 env: GRAPH_MAP_SYNC_LOAD1_MAX(기본 6.5) · GRAPH_MAP_SYNC_PSI60_MAX(기본 50.0)
                GRAPH_MAP_SYNC_STATE · GRAPH_MAP_SYNC_LOCK · GRAPH_MAP_SYNC_SRC · GRAPH_MAP_SYNC_DST
                GRAPH_MAP_SYNC_RCLONE · GRAPH_MAP_SYNC_PSI_FILE (시험용 주입)
                GRAPH_MAP_SYNC_STAMP (0.1초 사전 필터 도장, 기본 ~/.hermes/state/graph_map_drive_sync.ok)
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

KST = datetime.timezone(datetime.timedelta(hours=9))
ROLLBACK_ENV = "GRAPH_MAP_DRIVE_SYNC_V1"
SRC = Path(os.environ.get(
    "GRAPH_MAP_SYNC_SRC",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/그래프_맵.md"))
DRIVE_DST = os.environ.get(
    "GRAPH_MAP_SYNC_DST",
    "gemini_box:02_지식_그물망_조사지도/그래프_맵.md")
STATE = Path(os.environ.get(
    "GRAPH_MAP_SYNC_STATE",
    str(Path.home() / ".hermes/state/graph_map_drive_sync.json")))
LOCK = Path(os.environ.get("GRAPH_MAP_SYNC_LOCK", str(STATE) + ".lock"))
STAMP = Path(os.environ.get(
    "GRAPH_MAP_SYNC_STAMP", str(Path.home() / ".hermes/state/graph_map_drive_sync.ok")))
RCLONE = os.environ.get("GRAPH_MAP_SYNC_RCLONE", str(Path.home() / ".local/bin/rclone"))
PSI_CPU_FILE = Path(os.environ.get("GRAPH_MAP_SYNC_PSI_FILE", "/proc/pressure/cpu"))
LOAD1_MAX = float(os.environ.get("GRAPH_MAP_SYNC_LOAD1_MAX", "6.5"))
PSI60_MAX = float(os.environ.get("GRAPH_MAP_SYNC_PSI60_MAX", "50.0"))
RCLONE_TIMEOUT_S = int(os.environ.get("GRAPH_MAP_SYNC_RCLONE_TIMEOUT", "75"))


def _now_iso():
    return datetime.datetime.now(KST).isoformat(timespec="seconds")


def _ms(t0):
    return int((time.monotonic() - t0) * 1000)


def _log(result, **kw):
    """크론 로그(drive_box_0token_sync.log)에 그대로 붙는 한 줄."""
    extra = " ".join("%s=%s" % (k, v) for k, v in kw.items() if v not in (None, ""))
    print("%s graph_map_drive_sync %s%s" % (_now_iso(), result, (" " + extra) if extra else ""),
          flush=True)


def _load_state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_state(d):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path("%s.tmp.%d" % (STATE, os.getpid()))
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, STATE)
    except OSError:
        pass


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_load1():
    """load1 측정 정본은 공용 load_gate 경유(261229 L9 래칫: loadavg 직접 읽기 제거)."""
    try:
        import load_gate as _lg
        return float(_lg.raw_loads()[0])
    except Exception:
        return None


def _read_psi60():
    """cpu PSI 'some avg60' % — 못 읽으면 None."""
    try:
        for line in PSI_CPU_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("some "):
                for tok in line.split()[1:]:
                    if tok.startswith("avg60="):
                        return float(tok.split("=", 1)[1])
    except Exception:
        pass
    return None


def _stamp_line(s):
    """GNU `stat -c '%s %y' SRC` 출력과 같은 문자열 (프로세스 기동 없이 os.stat 로 계산)."""
    sec, ns = divmod(int(s.st_mtime_ns), 10 ** 9)
    lt = time.localtime(sec)
    off = lt.tm_gmtoff or 0
    sign = "+" if off >= 0 else "-"
    hh, mm = divmod(abs(off) // 60, 60)
    return "%d %04d-%02d-%02d %02d:%02d:%02d.%09d %s%02d%02d" % (
        s.st_size, lt.tm_year, lt.tm_mon, lt.tm_mday,
        lt.tm_hour, lt.tm_min, lt.tm_sec, ns, sign, hh, mm)


def _sync_stamp(s):
    """drive_box 훅의 0.1초 사전 필터용 도장 — `stat -c '%s %y' SRC` 출력 그대로.
    bash: [ "$(stat -c '%s %y' "$SRC")" != "$(cat "$STAMP")" ] 일 때만 python 을 띄운다."""
    try:
        t = _stamp_line(s)
        if STAMP.exists() and STAMP.read_text(encoding="utf-8").strip() == t:
            return
        STAMP.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path("%s.tmp.%d" % (STAMP, os.getpid()))
        tmp.write_text(t + "\n", encoding="utf-8")
        os.replace(tmp, STAMP)
    except Exception:
        pass


def _run_rclone(args, timeout):
    cmd = ["nice", "-n", "15", RCLONE] + list(args)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "timeout %ss" % timeout
    except OSError as e:
        return 127, "", "%s: %s" % (type(e).__name__, e)


def _mark_pending(st, result, reason=None):
    """동기화 대기/실패 표시 — last_good 는 건드리지 않는다 (stale 표시)."""
    st["stale"] = True
    st["pending_reason"] = reason or result
    if not st.get("pending_since"):
        st["pending_since"] = _now_iso()
    st["last_result"] = result
    st["last_attempt_at"] = _now_iso()


def main(argv=None):
    ap = argparse.ArgumentParser(description="그래프_맵.md NAS→Drive 조건부 증분 동기화(0토큰)")
    ap.add_argument("--dry-run", action="store_true", help="판정만 하고 rclone 은 안 돌린다")
    ap.add_argument("--adopt-current", action="store_true",
                    help="Drive 사본이 NAS 와 sha256 같으면 지금 상태를 last_good 로 심는다(초기 씨앗)")
    a = ap.parse_args(argv)
    t0 = time.monotonic()

    if os.environ.get(ROLLBACK_ENV, "1").strip() == "0":
        return 0  # 롤백: 아무 것도 안 하고 조용히 끝

    STATE.parent.mkdir(parents=True, exist_ok=True)
    lk = open(str(LOCK), "a+")
    try:
        try:
            fcntl.flock(lk.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            _log("SKIP_LOCKED", ms=_ms(t0))
            return 0
        return _run(a, t0)
    finally:
        try:
            fcntl.flock(lk.fileno(), fcntl.LOCK_UN)
            lk.close()
        except Exception:
            pass


def _run(a, t0):
    st = _load_state()
    last = st.get("last_good") if isinstance(st.get("last_good"), dict) else None

    # 1) NAS 원본 stat (없으면 Drive last-good 유지, stale 표시)
    try:
        s = os.stat(SRC)
    except OSError as e:
        _mark_pending(st, "SKIP_MISSING_SRC", "SKIP_MISSING_SRC")
        _save_state(st)
        _log("SKIP_MISSING_SRC", err=type(e).__name__, ms=_ms(t0))
        return 0
    cur = {"mtime_ns": int(s.st_mtime_ns), "size": int(s.st_size)}

    if a.adopt_current:
        try:
            src_sha = _sha256(SRC)
        except OSError as e:
            _log("ADOPT_FAIL", why="src_read_%s" % type(e).__name__, ms=_ms(t0))
            return 1
        rc, out, err = _run_rclone(["hashsum", "SHA256", DRIVE_DST], 60)
        drive_sha = out.split()[0].strip().lower() if rc == 0 and out else ""
        if drive_sha != src_sha:
            _log("ADOPT_FAIL", why="drive_sha_mismatch", drive=drive_sha[:12], src=src_sha[:12],
                 rc=rc, ms=_ms(t0))
            return 1
        st["last_good"] = dict(cur, sha256=src_sha, synced_at=_now_iso(), adopted=True)
        st.update(stale=False, pending_reason=None, pending_since=None,
                  last_result="ADOPTED", last_error=None, last_attempt_at=_now_iso())
        _save_state(st)
        _sync_stamp(s)
        _log("ADOPTED", size=cur["size"], mtime_ns=cur["mtime_ns"], sha=src_sha[:12], ms=_ms(t0))
        return 0

    # 2) 변경 없음 → 즉시 종료 (가장 흔한 길: 0.1초 안)
    if last and last.get("mtime_ns") == cur["mtime_ns"] and last.get("size") == cur["size"]:
        _sync_stamp(s)  # 도장이 없거나 낡았으면 맞춰 둔다(다음 회차부터 python 안 띄움)
        _log("SKIP_UNCHANGED", mtime_ns=cur["mtime_ns"], size=cur["size"], ms=_ms(t0))
        return 0

    # 3) 부하 가드 — 높으면 이번 5분 회차는 넘기고 다음 회차가 다시 본다
    load1 = _read_load1()
    psi60 = _read_psi60()
    why = None
    if load1 is None:
        why = "load_unreadable"  # 못 읽으면 통과 쪽이 아니라 차단 쪽(fail-closed)
    elif load1 >= LOAD1_MAX:
        why = "load1=%.2f>=%s" % (load1, LOAD1_MAX)
    elif psi60 is not None and psi60 >= PSI60_MAX:
        why = "psi60=%.1f>=%s" % (psi60, PSI60_MAX)
    if why:
        _mark_pending(st, "SKIP_HIGH_LOAD", "SKIP_HIGH_LOAD %s" % why)
        _save_state(st)
        _log("SKIP_HIGH_LOAD", why=why, size=cur["size"], mtime_ns=cur["mtime_ns"], ms=_ms(t0))
        return 0

    # 4) 내용 비교 — mtime 만 바뀌고 내용이 같으면 올리지 않는다
    try:
        src_sha = _sha256(SRC)
    except OSError as e:
        _mark_pending(st, "FAIL", "FAIL src_read %s" % type(e).__name__)
        _save_state(st)
        _log("FAIL", why="src_read_%s" % type(e).__name__, ms=_ms(t0))
        return 0
    if last and last.get("sha256") == src_sha:
        st["last_good"] = dict(last, mtime_ns=cur["mtime_ns"], size=cur["size"])
        st.update(stale=False, pending_reason=None, pending_since=None,
                  last_result="SKIP_SAME_SHA", last_error=None, last_attempt_at=_now_iso())
        _save_state(st)
        _sync_stamp(s)
        _log("SKIP_SAME_SHA", sha=src_sha[:12], size=cur["size"], ms=_ms(t0))
        return 0

    if a.dry_run:
        _log("DRYRUN_WOULD_UPLOAD", size=cur["size"], mtime_ns=cur["mtime_ns"],
             sha=src_sha[:12], ms=_ms(t0))
        return 0

    if not os.path.isfile(RCLONE):
        _mark_pending(st, "FAIL", "FAIL rclone_missing")
        _save_state(st)
        _log("FAIL", why="rclone_missing", ms=_ms(t0))
        return 0

    # 5) NAS→Drive 1파일 copyto 후 Drive sha256 대조
    rc, out, err = _run_rclone(["copyto", str(SRC), DRIVE_DST, "--no-traverse", "--timeout", "60s"],
                               RCLONE_TIMEOUT_S)
    if rc != 0:
        reason = "copyto rc=%s %s" % (rc, (err or out)[-160:].replace("\n", " "))
        _mark_pending(st, "FAIL", reason[:240])
        _save_state(st)
        _log("FAIL", why=reason[:160], ms=_ms(t0))
        return 0
    rc2, out2, err2 = _run_rclone(["hashsum", "SHA256", DRIVE_DST], 60)
    drive_sha = out2.split()[0].strip().lower() if rc2 == 0 and out2 else ""
    if drive_sha != src_sha:
        reason = "verify_mismatch rc=%s drive=%s src=%s" % (rc2, drive_sha[:12], src_sha[:12])
        _mark_pending(st, "FAIL", reason)
        _save_state(st)
        _log("FAIL", why=reason, ms=_ms(t0))
        return 0
    rc3, out3, _ = _run_rclone(["lsl", DRIVE_DST], 30)
    st["last_good"] = {"mtime_ns": cur["mtime_ns"], "size": cur["size"], "sha256": src_sha,
                       "synced_at": _now_iso(), "drive_lsl": out3[:120] if rc3 == 0 else ""}
    st.update(stale=False, pending_reason=None, pending_since=None,
              last_result="OK", last_error=None, last_attempt_at=_now_iso())
    _save_state(st)
    _sync_stamp(s)
    _log("OK", size=cur["size"], mtime_ns=cur["mtime_ns"], sha=src_sha[:12], ms=_ms(t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
