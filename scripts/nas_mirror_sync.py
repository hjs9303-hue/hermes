#!/usr/bin/env python3
"""AP058 — N100 SSD 핫캐시 ← 시놀로지 NAS 비동기 미러 (읽기 전용 데이터).

공부앱(8082 /study-app)이 읽는 학습 자료 JSON·MD·TXT·CSV를 NAS(SMB)에서
N100 SSD(~/.hermes/hot_cache 미러)로 미리 복사해 두고, 웹서버는 SSD 사본을 먼저 읽는다.
NAS가 느려지거나 끊겨도 앱 응답은 SSD 속도(수 ms)로 유지되고, 원본이 바뀐 것은
다음 타이머 실행(2분)에서 조용히 따라온다. 쓰기는 하지 않는다(단방향).

- 원본: /mnt/nas_10tb/hermes/01_부산교통공사_운전직
- 사본: /home/fred9303/hot_cache/nas_mirror/study
- 상태: /home/fred9303/hot_cache/nas_mirror/state.json (ok·경과·파일수·용량·검증 결과)
- 실행: systemd --user nas-mirror.timer (2분)

rsync 옵션 요약
  -a            : 시각·권한 보존
  --delay-updates --delete-delay : 바뀐 파일은 임시 이름으로 받은 뒤 한 번에 교체
                  (서버가 반쯤 쓰인 JSON을 읽는 일을 막는다)
  --max-size=8m : 큰 PDF·영상은 대상 아님(원본에서 스트리밍)
  필터          : *.json *.md *.txt *.csv 만, *.bak* 제외, 학습기록_백업(쓰기 폴더) 제외
"""
import fcntl
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path("/home/fred9303")
SRC = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
MIRROR_BASE = HOME / "hot_cache" / "nas_mirror"
DST = MIRROR_BASE / "study"
STATE = MIRROR_BASE / "state.json"
LOCK = HOME / ".hermes" / "hot_cache" / "nas_mirror.lock"
LOG = HOME / ".hermes" / "logs" / "nas_mirror.log"
RSYNC = "/usr/bin/rsync"


# === 261228 10대 개선 코드팩 #5 (NAS P0): retry_nas — rc=-9(강제 종료, 결과 불명)는 쓰기 무작정 재시도 금지 ===
#   기존: rsync 타임아웃(TimeoutExpired)이면 예외가 그대로 올라와 상태·로그 없이 끝났다.
#   변경: 타임아웃=rc -9 로 보고 계약(retry_nas)으로 판단 → 증명된 조건에서만 1회 재시도, 아니면 HOLD 기록.
#   롤백: NAS_RETRY_CONTRACT_V1=0 → 예전처럼 TimeoutExpired 예외 그대로(재시도 판단 없음). 신규 데몬/타이머 0.
def _nas_retry_contract_on():
    return os.environ.get("NAS_RETRY_CONTRACT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# === 261228 NAS_RESCAN_PROPAGATE(슬롯4) — 블라인드 삭제 일시 중지 가드 ===
#   원본 코드팩 ③: "새 NAS 구조가 최종 확인되기 전까지 미러·동기화의 무조건 삭제(--delete 등) 일시 중지".
#   NAS(SRC) 쪽 폴더가 옮겨졌거나 비어 있을 때 --delete-delay 가 로컬 hot_cache 사본을 곧바로 지우지 않도록
#   기본값을 '삭제 보류(PAUSE)'로 둔다. 새 구조 확정 후 NAS_MIRROR_DELETE_PAUSE_V1=0 → 1초 롤백(삭제 재개).
#   새 데몬/타이머/DB 0 · 삭제 0.
def _mirror_delete_paused() -> bool:
    return os.environ.get("NAS_MIRROR_DELETE_PAUSE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# === 261228 구조개선-38 — 미러 무결성·삭제 차단 가드 ===
#   - 실행 전에 미러(DST)를 읽기 전용으로 훑어 깨진 심볼릭·경로 이탈(symlink escape)·비정상 경로(.., 개행)를 센다.
#   - 이상이 1건이라도 있으면 NAS_MIRROR_DELETE_PAUSE_V1=0 이어도 이번 실행은 삭제(--delete-delay)를 강제 보류한다.
#   - 롤백(1초): NAS_MIRROR_INTEGRITY_V1=0 → 점검 생략(기존처럼 삭제 플래그만 따름). 새 데몬·타이머·삭제 0.
def _mirror_integrity_on() -> bool:
    return os.environ.get("NAS_MIRROR_INTEGRITY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _path_shape_ok(p) -> bool:
    """경로 모양 검사(순수): 절대경로·빈 값 아님·NUL/개행 없음·.. 세그먼트 없음."""
    s = str(p)
    if not s or not os.path.isabs(s):
        return False
    if "\x00" in s or "\n" in s or "\r" in s:
        return False
    return not any(part == ".." for part in s.replace("\\", "/").split("/"))


def _contained(real_path, base_real) -> bool:
    """realpath 가 base_real 안인지(같거나 하위)."""
    rp = os.path.realpath(real_path)
    b = os.path.realpath(base_real)
    return rp == b or rp.startswith(b + os.sep)


def scan_mirror_integrity(dst=None, base=None):
    """DST 미러 읽기 전용 무결성 점검(쓰기·삭제 0).

    반환: {enabled, safe, total, broken_symlinks, escaping_symlinks, unsafe_paths, samples}
    - NAS_MIRROR_INTEGRITY_V1=0 이면 enabled=False·safe=True 로 검사만 생략(롤백).
    - DST 자체가 base 밖이거나 경로 모양이 망가지면 unsafe_paths 로 기록하고 safe=False.
    """
    out = {"enabled": True, "safe": True, "total": 0, "broken_symlinks": 0,
           "escaping_symlinks": 0, "unsafe_paths": 0, "samples": []}
    if not _mirror_integrity_on():
        out["enabled"] = False
        return out
    dst = Path(dst) if dst is not None else DST
    base = Path(base) if base is not None else MIRROR_BASE
    if not _path_shape_ok(dst) or not _path_shape_ok(base):
        out["safe"] = False
        out["unsafe_paths"] += 1
        out["samples"].append("bad_root_shape")
        return out
    if dst.exists() and (dst.is_symlink() or not _contained(dst, base)):
        out["safe"] = False
        out["unsafe_paths"] += 1
        out["samples"].append("dest_outside_base")
        return out
    if not dst.is_dir():
        return out
    base_real = os.path.realpath(base)
    for root, dirs, files in os.walk(dst, followlinks=False):
        for name in dirs + files:
            p = os.path.join(root, name)
            out["total"] += 1
            rel = os.path.relpath(p, dst)
            bad = ("\n" in rel or "\r" in rel
                   or any(part == ".." for part in rel.replace("\\", "/").split("/")))
            if not bad and not _contained(p, base_real):
                bad = True
            if bad:
                out["unsafe_paths"] += 1
                if len(out["samples"]) < 5:
                    out["samples"].append("unsafe_path:" + rel[:80])
            if os.path.islink(p):
                if not os.path.exists(p):
                    out["broken_symlinks"] += 1
                    if len(out["samples"]) < 5:
                        out["samples"].append("broken_symlink:" + rel[:80])
                elif not _contained(p, base_real):
                    out["escaping_symlinks"] += 1
                    if len(out["samples"]) < 5:
                        out["samples"].append("escaping_symlink:" + rel[:80])
    out["safe"] = (out["broken_symlinks"] == 0 and out["escaping_symlinks"] == 0
                   and out["unsafe_paths"] == 0)
    return out


def delete_gate(delete_paused=None, integrity=None):
    """삭제 허용 여부와 사유(순수): 플래그 보류 우선, 무결성 실패면 강제 보류."""
    if delete_paused is None:
        delete_paused = _mirror_delete_paused()
    if delete_paused:
        return {"allow_delete": False, "paused": True, "reason": "flag_pause"}
    if isinstance(integrity, dict) and integrity.get("enabled", True) and not integrity.get("safe", True):
        return {"allow_delete": False, "paused": True, "reason": "integrity_failed"}
    return {"allow_delete": True, "paused": False, "reason": "ok"}


def build_rsync_cmd(delete_paused=None, src=None, dst=None) -> list:
    """rsync 명령 조립(순수 함수) — 삭제 보류 중이면 --delete-delay 를 넣지 않는다."""
    if delete_paused is None:
        delete_paused = _mirror_delete_paused()
    cmd = [RSYNC, "-a", "--max-size=8m", "--delay-updates"]
    if not delete_paused:
        cmd.append("--delete-delay")
    cmd += ["--timeout=180", "--stats"] + FILTERS + [str(src if src is not None else SRC) + "/",
                                                    str(dst if dst is not None else DST) + "/"]
    return cmd


def retry_nas(x):
    """오프라인 정책(순수 함수). 호출자가 정본에서 증명한 사실만 True 로 넣는다."""
    if not isinstance(x, dict) or type(x.get('rc')) is not int:
        return 'HOLD_UNVERIFIED'
    if x['rc'] == 0:
        return 'NO_RETRY_SUCCESS'
    if x['rc'] != -9:
        return 'NO_RETRY_OTHER'
    if x.get('operation') != 'READ_ONLY' and not (
            x.get('operation') == 'IDEMPOTENT_WRITE' and x.get('idempotency_proven') is True
            and x.get('exact_immutable_key') is True and x.get('reconciled_no_conflicting_effect') is True):
        return 'HOLD_AMBIGUOUS_WRITE'
    if not all(x.get(k) is True for k in ('prior_process_ended', 'same_mount_identity', 'health_fresh')):
        return 'HOLD_UNVERIFIED'
    b = x.get('remaining_ms')
    if (x.get('pressure') != 'NORMAL' or type(x.get('attempt')) is not int or x['attempt'] != 1
            or type(b) not in (int, float) or not math.isfinite(b) or b < 1000):
        return 'DEFER'
    return 'RETRY_ONCE'


def _mount_identity():
    try:
        st = os.stat(SRC)
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


def _nas_pressure():
    """부하 압력(NORMAL/HIGH) — 부하 읽기 정본은 load_gate.raw_loads() 다.
    직접 loadavg 를 읽으면 L9 코어 우회(compound_bypass_audit.direct_loadavg_bypass ·
    policy_gate FW-004)로 잡히므로 여기서는 항상 정본을 경유한다.
    롤백(1초): NAS_MIRROR_LOADGATE_V1=0 → 부하 압력 판정을 쓰지 않고 NORMAL(압력 게이트 없음).
      (직접 읽기를 되살리는 방식의 롤백은 위 두 게이트가 금지하므로, 그것이 필요하면
       백업 원본 `~/.hermes/backups/pickle_3/261228_verdict_mirror_fix/orig/nas_mirror_sync.py.orig` 로 되돌린다.)
    """
    if os.environ.get("NAS_MIRROR_LOADGATE_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return "NORMAL"
    try:
        _p = str(Path(__file__).resolve().parent)
        if _p not in sys.path:
            sys.path.insert(0, _p)
        import load_gate as _lg
        return "NORMAL" if float(_lg.raw_loads()[0]) <= 8.0 else "HIGH"
    except Exception:
        return "UNKNOWN"


def _nas_failure_decision(rc, started, mount_before, budget_s=600):
    """rsync 실패 뒤 재시도 판단. 원본이 변할 수 있어 멱등·불변키는 증명하지 않는다(False) → 쓰기 HOLD."""
    facts = {
        "rc": rc,
        "operation": "IDEMPOTENT_WRITE",
        "idempotency_proven": False,
        "exact_immutable_key": False,
        "reconciled_no_conflicting_effect": False,
        "prior_process_ended": True,
        "same_mount_identity": bool(mount_before) and _mount_identity() == mount_before,
        "health_fresh": nas_reachable(),
        "pressure": _nas_pressure(),
        "attempt": 1,
        "remaining_ms": int(budget_s * 1000 - (time.time() - started) * 1000),
    }
    return retry_nas(facts)

FILTERS = [
    "--exclude=학습기록_백업/",
    "--exclude=_build_study_json/",
    "--exclude=*.bak*",
    "--exclude=*_bak_*",
    "--include=*/",
    "--include=*.json",
    "--include=*.md",
    "--include=*.txt",
    "--include=*.csv",
    "--exclude=*",
]


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = "%s %s" % (datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"), msg)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def sha256(path, limit_mb=16):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_state(d):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def nas_reachable():
    """마운트가 살아 있고 목록이 읽히는지 (2초 안에)."""
    if not SRC.is_dir():
        return False
    try:
        with os.scandir(SRC) as it:
            next(it, None)
        return True
    except OSError:
        return False


def mirror_files():
    out = []
    for root, dirs, files in os.walk(DST):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in files:
            p = Path(root) / fn
            try:
                out.append((p, p.stat().st_size))
            except OSError:
                pass
    return out


def main():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock_f = open(LOCK, "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("SKIP: 이전 실행이 아직 돌고 있음")
        return 0

    # 261215-53: 부하 10 이상이면 NAS 스캔 신규 시작 연기 (이미 돌고 있는 것은 위 flock으로 보호)
    if os.environ.get("HERMES_IGNORE_LOAD") != "1":
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from server_lock_guard import should_defer_heavy_job
            defer, l1 = should_defer_heavy_job("nas_mirror_sync")
            if defer:
                print(f"DEFER nas_mirror_sync: load1={l1} >= 10.0 (신규 시작 연기)")
                return 0
        except Exception:
            pass

    # 261227-LOAD-CAP1: 무거운 동기화(sync) 종류별 동시상한 2
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import lane_cap as _lc_hs
        _hs = _lc_hs.heavy_acquire("sync", who="nas_mirror_sync",
                                   wait_sec=float(os.environ.get("NAS_MIRROR_HEAVY_WAIT_SEC", "0") or 0))
        if not _hs.get("ok") and not _hs.get("skipped"):
            print(f"DEFER nas_mirror_sync: {_hs.get('reason')} (무거운 동기화 동시상한)"); return 0
        if _hs.get("slot"):
            import atexit as _atexit_hs
            _atexit_hs.register(_lc_hs.heavy_release, "sync", _hs.get("slot"))
    except Exception:
        pass

    MIRROR_BASE.mkdir(parents=True, exist_ok=True)
    DST.mkdir(parents=True, exist_ok=True)
    started = time.time()
    prev = {}
    try:
        prev = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass

    _integrity = scan_mirror_integrity()
    _dgate = delete_gate(_mirror_delete_paused(), _integrity)
    _delete_paused = bool(_dgate["paused"])

    state = {
        "ts": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "source": str(SRC),
        "dest": str(DST),
    }

    if not nas_reachable():
        # NAS가 없어도 앱은 SSD 사본으로 계속 돈다. 사본은 지우지 않는다.
        files = mirror_files()
        state.update({
            "ok": False,
            "error": "nas_unreachable",
            "stale": True,
            "files": len(files),
            "bytes": sum(s for _, s in files),
            "last_ok_ts": prev.get("last_ok_ts") or prev.get("ts"),
            "duration_s": round(time.time() - started, 2),
            "delete_paused": _delete_paused,
            "delete_guard": _dgate,
            "integrity": _integrity,
        })
        write_state(state)
        log("NAS 접속 불가 — SSD 사본 유지 (%d개 파일)" % len(files))
        print("STALE: nas_unreachable, SSD 사본 %d개 유지" % len(files))
        return 0

    cmd = build_rsync_cmd(delete_paused=_delete_paused)
    t0 = time.time()
    _mount_before = _mount_identity()
    _rc_obs, _out_txt, _err_txt = None, "", ""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        _rc_obs, _out_txt, _err_txt = proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired:
        if not _nas_retry_contract_on():
            raise
        # rc=-9: 시간 초과 강제 종료 — 이전 작업 결과 불명. 계약이 허용할 때만 1회 재시도한다.
        _rc_obs, _out_txt, _err_txt = -9, "", "rsync timeout 600s (killed) — result unknown"
    elapsed = round(time.time() - t0, 2)

    _retry_decision = None
    if _nas_retry_contract_on() and _rc_obs != 0:
        _retry_decision = _nas_failure_decision(_rc_obs, t0, _mount_before)
        if _retry_decision == "RETRY_ONCE":
            _t1 = time.time()
            _p2 = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            _rc_obs, _out_txt, _err_txt = _p2.returncode, _p2.stdout or "", _p2.stderr or ""
            elapsed = round(time.time() - _t1, 2)

    files = mirror_files()
    total_bytes = sum(s for _, s in files)

    # 검증: 사본에서 가장 큰 파일 3개의 sha256을 원본과 대조한다.
    verified, mismatch = [], 0
    for p, size in sorted(files, key=lambda x: -x[1])[:3]:
        rel = p.relative_to(DST)
        src_p = SRC / rel
        try:
            a, b = sha256(p), sha256(src_p)
            same = a == b
            mismatch += 0 if same else 1
            verified.append({"file": str(rel), "size": size, "match": same})
        except OSError as e:
            verified.append({"file": str(rel), "size": size, "match": None, "error": str(e)[:120]})

    ok = _rc_obs == 0 and mismatch == 0
    state.update({
        "ok": ok,
        "stale": False,
        "rsync_rc": _rc_obs,
        "files": len(files),
        "bytes": total_bytes,
        "rsync_s": elapsed,
        "duration_s": round(time.time() - started, 2),
        "verified": verified,
        "last_ok_ts": state["ts"] if ok else (prev.get("last_ok_ts") or None),
    })
    if _retry_decision is not None:
        state["retry_decision"] = _retry_decision
    state["delete_paused"] = _delete_paused
    state["delete_guard"] = _dgate
    state["integrity"] = _integrity
    if not ok:
        state["error"] = (_err_txt or _out_txt or "rsync_failed").strip()[-400:]
    write_state(state)

    msg = "OK" if ok else "FAIL"
    log("%s files=%d bytes=%d rsync=%ss delete_paused=%s guard=%s %s" % (msg, len(files), total_bytes, elapsed,
                                                                        _delete_paused, _dgate["reason"],
                                                                        "" if ok else state.get("error", "")[:200]))
    print("%s files=%d bytes=%d rsync=%ss verified=%s" %
          (msg, len(files), total_bytes, elapsed,
           "".join("O" if v.get("match") else "X" for v in verified)))
    return 0 if ok else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
