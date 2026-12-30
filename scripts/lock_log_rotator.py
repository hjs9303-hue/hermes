#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lock_log_rotator.py — 잠금 로그 안전 회전 + 이력 재생 동등성 검증 (261230 §21 5년 수명).

대상(기본 두 파일):
  · ~/.hermes/state/core_lock_log.jsonl
      core_lock 이 이 이력을 재생(open_records)해 '지금 열린 잠금'을 복원한다.
      → 단순 절단 금지. 회전 시점의 열린 잠금을 스냅샷 unlock 줄로 새 파일 머리에 심고
        최근 N줄만 남긴다. 재생 결과(열린 잠금)는 회전 전과 100% 같아야 한다.
  · ~/.hermes/state/board_lock_events.jsonl
      board.lock 대기·보유 이벤트 로그(재생 상태 없음 · 최근 창 통계용).
      → 최근 N줄만 남기고 나머지는 가역 .gz 아카이브.

원칙:
  * 영구 삭제 0건 — 회전 전 원문 전체를 gzip(.gz)으로 보관하고 압축 해제 바이트 sha256 일치를 확인한다.
  * 기본은 DRY_RUN(파일 무변경). 실제 회전은 --apply + LOCK_LOG_ROT_V1!=0 일 때만.
  * 운영 core_lock_log 는 ①모의 재생 동등성 100% ②현재 열린 잠금 0건 일 때만 회전한다.
  * 동시 append 유실 방지: 읽은 끝(s0) 이후 옛 파일에 더 붙은 줄을 새 파일 끝에 이어 붙인다.
  * 롤백(1초): LOCK_LOG_ROT_V1=0 → --apply 도 무변경(disabled).

사용:
  python3 lock_log_rotator.py                # DRY_RUN(둘 다 계획만)
  python3 lock_log_rotator.py --apply        # 기준(기본 500KB) 넘은 파일만 안전 회전
  python3 lock_log_rotator.py --apply --min-bytes 0        # 강제
  LOCK_LOG_ROT_V1=0 python3 lock_log_rotator.py --apply    # 롤백(무변경)
"""
from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

FLAG_ENV = "LOCK_LOG_ROT_V1"
SNAP_KEYS = ("_rotated_snapshot", "_rotated_at")
DEFAULT_KEEP_CORE = 200
DEFAULT_KEEP_BOARD = 5000
DEFAULT_MIN_BYTES = 500_000


def _flag_on(name=FLAG_ENV):
    return str(os.environ.get(name, "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _home():
    return Path(os.path.expanduser("~"))


def default_state_dir():
    return Path(os.environ.get("LOCK_LOG_STATE_DIR", str(_home() / ".hermes/state")))


def default_archive_dir(state_dir=None):
    env = os.environ.get("LOCK_LOG_ARCHIVE_DIR")
    if env:
        return Path(env)
    return Path(state_dir or default_state_dir()) / "log_archive"


def default_backup_dir():
    return Path(os.environ.get("LOCK_LOG_BACKUP_DIR", str(_home() / ".hermes/backups/s_life4_261230")))


def _sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ───────────────────────── core_lock 이력 재생 (core_lock.open_records 와 같은 규칙) ─────────────────────────
def replay_lines(lines):
    """core_lock.open_records 와 동일한 규칙: unlock→live[f]=ev, relock→pop."""
    live = {}
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        try:
            ev = json.loads(s)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        f = ev.get("file")
        if not f:
            continue
        act = ev.get("action")
        if act == "unlock":
            live[f] = ev
        elif act == "relock":
            live.pop(f, None)
    return live


def replay_bytes(data):
    return replay_lines(data.decode("utf-8", "replace").splitlines())


def canonical_open(records):
    """스냅샷 표식 키만 빼고 비교 — who/why/deadline/contract_keys 등 기능 필드는 전부 비교한다."""
    out = {}
    for f, rec in (records or {}).items():
        if not isinstance(rec, dict):
            out[f] = rec
            continue
        out[f] = {k: v for k, v in rec.items() if k not in SNAP_KEYS}
    return out


def compare_open_states(before_records, after_records):
    a = canonical_open(before_records)
    b = canonical_open(after_records)
    diffs = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            diffs.append({"file": k, "before": a.get(k), "after": b.get(k)})
    return {"equal": not diffs, "before_count": len(a), "after_count": len(b), "diffs": diffs[:10]}


def snapshot_lines(records, at=None):
    """열린 잠금 상태를 새 로그 머리에 심을 unlock 줄들로 만든다(기능 필드 원본 그대로)."""
    out = []
    at = at or _now_iso()
    for f in sorted(records):
        rec = dict(records[f])
        rec["_rotated_snapshot"] = True
        rec["_rotated_at"] = at
        out.append(json.dumps(rec, ensure_ascii=False))
    return out


# ───────────────────────── 계획(시뮬레이션) ─────────────────────────
def plan_core_rotation(data: bytes, keep_lines: int = DEFAULT_KEEP_CORE):
    lines = [ln for ln in data.decode("utf-8", "replace").splitlines() if ln.strip()]
    n = len(lines)
    cut = max(0, n - max(0, int(keep_lines)))
    prefix, tail = lines[:cut], lines[cut:]
    full_state = replay_lines(lines)
    pre_state = replay_lines(prefix)
    new_lines = snapshot_lines(pre_state) + tail
    sim_state = replay_lines(new_lines)
    cmp_res = compare_open_states(full_state, sim_state)
    new_data = ("\n".join(new_lines) + "\n").encode("utf-8") if new_lines else b""
    return {
        "kind": "core_lock_log",
        "lines_before": n,
        "bytes_before": len(data),
        "keep_lines": int(keep_lines),
        "archived_lines": cut,
        "kept_lines": len(tail),
        "snapshot_lines": len(pre_state),
        "open_before": len(full_state),
        "open_after": len(sim_state),
        "equivalence": "PASS" if cmp_res["equal"] else "FAIL",
        "diff": cmp_res["diffs"],
        "bytes_after_est": len(new_data),
        "new_text": "\n".join(new_lines) + ("\n" if new_lines else ""),
        "full_state": full_state,
    }


def _line_ts(ln):
    try:
        d = json.loads(ln)
        if isinstance(d, dict):
            return str(d.get("ts") or "")[:19]
    except Exception:
        pass
    return ""


def plan_board_rotation(data: bytes, keep_lines: int = DEFAULT_KEEP_BOARD, now_epoch=None):
    lines = [ln for ln in data.decode("utf-8", "replace").splitlines() if ln.strip()]
    n = len(lines)
    base = now_epoch if now_epoch is not None else time.time()
    cutoff = (datetime.fromtimestamp(base).astimezone() - timedelta(hours=24)).isoformat()[:19]
    in_window = sum(1 for ln in lines if (_line_ts(ln) == "" or _line_ts(ln) >= cutoff))
    keep_eff = max(int(keep_lines), in_window)  # 최근 24h 이벤트는 절대 아카이브로 넘기지 않는다
    cut = max(0, n - keep_eff)
    prefix, tail = lines[:cut], lines[cut:]
    new_data = ("\n".join(tail) + "\n").encode("utf-8") if tail else b""
    return {
        "kind": "board_lock_events",
        "lines_before": n,
        "bytes_before": len(data),
        "keep_lines": int(keep_lines),
        "keep_lines_effective": keep_eff,
        "in_window_24h": in_window,
        "archived_lines": cut,
        "kept_lines": len(tail),
        "bytes_after_est": len(new_data),
        "new_text": "\n".join(tail) + ("\n" if tail else ""),
    }


# ───────────────────────── board 이벤트 집계(동등성 검증용) ─────────────────────────
def board_aggregate(lines, window_hours=None, now_epoch=None):
    """board_lock_events 소비처(stats_core·timer_hub·boost10x)가 보는 값의 핵심만 모은다."""
    acts = {}
    n = 0
    bad = 0
    wait_sum = hold_sum = 0
    wait_n = hold_n = 0
    wait_max = hold_max = 0
    ts_min = ts_max = None
    cutoff = None
    if window_hours is not None:
        base = now_epoch if now_epoch is not None else time.time()
        cutoff = (datetime.fromtimestamp(base).astimezone() - timedelta(hours=float(window_hours))).isoformat()[:19]
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        try:
            d = json.loads(s)
        except Exception:
            bad += 1
            continue
        if not isinstance(d, dict):
            bad += 1
            continue
        ts = str(d.get("ts") or "")
        if cutoff is not None and ts < cutoff:
            continue
        n += 1
        if ts:
            ts_min = ts if ts_min is None or ts < ts_min else ts_min
            ts_max = ts if ts_max is None or ts > ts_max else ts_max
        act = str(d.get("action") or "")
        acts[act] = acts.get(act, 0) + 1
        wm = d.get("wait_ms")
        if isinstance(wm, (int, float)) and not isinstance(wm, bool) and wm > 0:
            wait_sum += int(wm)
            wait_n += 1
            wait_max = max(wait_max, int(wm))
        hm = d.get("hold_ms")
        if isinstance(hm, (int, float)) and not isinstance(hm, bool) and hm > 0:
            hold_sum += int(hm)
            hold_n += 1
            hold_max = max(hold_max, int(hm))
    return {"lines": n, "bad": bad, "actions": dict(sorted(acts.items())),
            "wait_n": wait_n, "wait_sum": wait_sum, "wait_max": wait_max,
            "hold_n": hold_n, "hold_sum": hold_sum, "hold_max": hold_max,
            "ts_min": ts_min, "ts_max": ts_max}


# ───────────────────────── 회전 실행 ─────────────────────────
def _unique_path(directory: Path, stem: str, suffix: str, ts: str):
    p = directory / ("%s.%s%s" % (stem, ts, suffix))
    i = 1
    while p.exists():
        i += 1
        p = directory / ("%s.%s_%d%s" % (stem, ts, i, suffix))
    return p


def _write_gz(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    with open(tmp, "wb") as fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fh, mtime=0) as gz:
            gz.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _read_gz(path: Path):
    with gzip.open(path, "rb") as fh:
        return fh.read()


def _win_equal(a, b):
    """최근 창 집계 비교용 — 깨진 줄 수(bad)는 창 귀속을 모르므로 빼고 비교한다."""
    return {k: v for k, v in a.items() if k != "bad"} == {k: v for k, v in b.items() if k != "bad"}


def rotate_file(path, kind, keep_lines, archive_dir=None, backup_dir=None, min_bytes=0,
                apply=False, require_zero_open=True, on_after_replace=None, logger=None):
    """한 파일을 안전 회전. apply=False 면 계획만. 결과 dict 반환."""
    path = Path(path)
    log = logger or (lambda *a, **k: None)
    res = {"file": str(path), "kind": kind, "apply": bool(apply), "ok": False,
           "skipped": "", "timestamp": time.strftime("%Y%m%d_%H%M%S")}
    if not path.exists():
        res["skipped"] = "file_missing"
        res["ok"] = True
        return res
    size_now = path.stat().st_size
    res["size_before"] = size_now
    res["sha256_before"] = _sha_file(path)
    if size_now < int(min_bytes):
        res["skipped"] = "below_min_bytes(%d<%d)" % (size_now, int(min_bytes))
        res["ok"] = True
        return res

    if not apply:
        data = path.read_bytes()
        plan = plan_core_rotation(data, keep_lines) if kind == "core_lock_log" else plan_board_rotation(data, keep_lines)
        plan.pop("full_state", None)
        plan.pop("new_text", None)
        res.update(plan)
        res["ok"] = True
        res["dry_run"] = True
        return res

    if not _flag_on():
        res["skipped"] = "disabled_by_env(%s=0)" % FLAG_ENV
        res["ok"] = True
        res["disabled"] = True
        return res

    state_dir = path.parent
    archive_dir = Path(archive_dir) if archive_dir else default_archive_dir(state_dir)
    backup_dir = Path(backup_dir) if backup_dir else default_backup_dir()
    lockf = None
    try:
        lockf = open(state_dir / ".lock_log_rot.lock", "a+")
        fcntl.flock(lockf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except Exception:
        res["skipped"] = "another_rotation_running"
        res["ok"] = True
        if lockf:
            try:
                lockf.close()
            except Exception:
                pass
        return res

    try:
        with open(path, "r+b") as f:
            data = f.read()
            s0 = len(data)
            if kind == "core_lock_log":
                plan = plan_core_rotation(data, keep_lines)
                res["snapshot_lines"] = plan["snapshot_lines"]
                res["open_before"] = plan["open_before"]
                res["archived_lines"] = plan["archived_lines"]
                res["kept_lines"] = plan["kept_lines"]
                res["equivalence_before"] = plan["equivalence"]
                if plan["equivalence"] != "PASS":
                    res["skipped"] = "equivalence_fail_before_apply"
                    return res
                if require_zero_open and plan["open_before"] > 0:
                    res["skipped"] = "open_locks_present(%d)" % plan["open_before"]
                    res["ok"] = True
                    return res
                new_text = plan["new_text"]
                expected_state = plan["full_state"]
            else:
                plan = plan_board_rotation(data, keep_lines)
                res["archived_lines"] = plan["archived_lines"]
                res["kept_lines"] = plan["kept_lines"]
                res["keep_lines_effective"] = plan.get("keep_lines_effective")
                res["in_window_24h"] = plan.get("in_window_24h")
                if plan["archived_lines"] <= 0:
                    res["skipped"] = "nothing_to_archive"
                    res["ok"] = True
                    return res
                new_text = plan["new_text"]
                expected_state = None

            ts = res["timestamp"]
            stem = path.stem
            arch_path = _unique_path(archive_dir, stem, ".jsonl.gz", ts)
            _write_gz(arch_path, data)
            back_check = _read_gz(arch_path)
            if back_check != data or _sha_bytes(back_check) != res["sha256_before"]:
                res["skipped"] = "archive_roundtrip_mismatch"
                return res
            res["archive_path"] = str(arch_path)
            res["archive_bytes"] = arch_path.stat().st_size
            res["archive_sha256"] = _sha_file(arch_path)
            res["archive_roundtrip"] = "PASS"

            # 백업 폴더에도 같은 가역 .gz 보관(절차: ~/.hermes/backups/s_life4_261230/)
            try:
                backup_dir.mkdir(parents=True, exist_ok=True)
                bak_path = _unique_path(backup_dir, "lockrot_" + stem, ".orig.jsonl.gz", ts)
                shutil.copy2(arch_path, bak_path)
                res["backup_gz"] = str(bak_path)
            except Exception as e:  # noqa: BLE001 — 백업 실패면 회전하지 않는다
                res["skipped"] = "backup_copy_failed:%s" % str(e)[:120]
                return res

            manifest = {"at": _now_iso(), "kind": kind, "file": str(path),
                        "sha256_before": res["sha256_before"], "size_before": size_now,
                        "archived_lines": res.get("archived_lines"), "kept_lines": res.get("kept_lines"),
                        "snapshot_lines": res.get("snapshot_lines"), "archive_path": str(arch_path),
                        "backup_gz": res.get("backup_gz"), "keep_lines": int(keep_lines),
                        "flag_env": FLAG_ENV}
            try:
                mp = arch_path.with_name(arch_path.name.replace(".jsonl.gz", ".manifest.json"))
                mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
                res["manifest"] = str(mp)
                (backup_dir / ("lockrot_%s.%s.manifest.json" % (stem, ts))).write_text(
                    json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
            except Exception as e:  # noqa: BLE001
                res["manifest_warn"] = str(e)[:120]

            mode = os.stat(path).st_mode & 0o777
            tmp = path.with_name(path.name + ".rotating.%d" % os.getpid())
            with open(tmp, "w", encoding="utf-8") as tf:
                tf.write(new_text)
                tf.flush()
                os.fsync(tf.fileno())
            os.chmod(tmp, mode)
            os.replace(tmp, path)

            if callable(on_after_replace):
                try:
                    on_after_replace(path, f, s0)
                except Exception as e:  # noqa: BLE001
                    res["hook_warn"] = str(e)[:120]

            # 교체 사이에 옛 파일(열린 FD)에 더 붙은 줄을 새 파일 끝에 잃지 않고 이어 붙인다.
            extra = b""
            try:
                os.lseek(f.fileno(), s0, os.SEEK_SET)
                while True:
                    chunk = os.read(f.fileno(), 1 << 20)
                    if not chunk:
                        break
                    extra += chunk
                if extra:
                    text = extra.decode("utf-8", "replace")
                    if not text.endswith("\n"):
                        text += "\n"
                    with open(path, "a", encoding="utf-8") as nf:
                        nf.write(text)
                    res["carried_over"] = len([x for x in text.splitlines() if x.strip()])
            except Exception as e:  # noqa: BLE001
                res["carry_over_error"] = str(e)[:160]
            if kind == "core_lock_log" and extra:
                expected_state = replay_lines(data.decode("utf-8", "replace").splitlines()
                                              + extra.decode("utf-8", "replace").splitlines())
        f.close()

        after_data = path.read_bytes()
        res["size_after"] = len(after_data)
        res["sha256_after"] = _sha_bytes(after_data)

        # ── 회전 후 동등성 재검증(실패하면 원본 복원) ──
        if kind == "core_lock_log":
            actual_state = replay_bytes(after_data)
            cmp_res = compare_open_states(expected_state, actual_state)
            res["equivalence_after"] = "PASS" if cmp_res["equal"] else "FAIL"
            res["open_after"] = len(actual_state)
            if not cmp_res["equal"]:
                res["diff"] = cmp_res["diffs"]
                full_back = data + extra
                tmp = path.with_name(path.name + ".restore.%d" % os.getpid())
                with open(tmp, "wb") as rf:
                    rf.write(full_back)
                    rf.flush()
                    os.fsync(rf.fileno())
                os.chmod(tmp, mode)
                os.replace(tmp, path)
                res["restored_original"] = True
                res["skipped"] = "equivalence_fail_after_apply_restored"
                return res
        else:
            try:
                arch_full = _read_gz(Path(res["archive_path"]))
                combined_lines = arch_full.decode("utf-8", "replace").splitlines() + extra.decode("utf-8", "replace").splitlines()
                before_plus_extra = (data + extra).decode("utf-8", "replace").splitlines()
                agg_old = board_aggregate(before_plus_extra)
                agg_new = board_aggregate(combined_lines)
                # 최근 창(24h) 통계는 활성 파일만으로도 같아야 한다(소비처는 활성 파일만 읽는다).
                now_ep = time.time()
                old_24 = board_aggregate(before_plus_extra, window_hours=24, now_epoch=now_ep)
                new_24 = board_aggregate(after_data.decode("utf-8", "replace").splitlines(), window_hours=24, now_epoch=now_ep)
                res["equivalence_after"] = "PASS" if (agg_old == agg_new and _win_equal(old_24, new_24)) else "FAIL"
                if res["equivalence_after"] != "PASS":
                    res["agg_diff"] = {"old": agg_old, "new": agg_new, "old24": old_24, "new24": new_24}
            except Exception as e:  # noqa: BLE001
                res["equivalence_after"] = "ERROR:%s" % str(e)[:100]

        res["ok"] = res.get("equivalence_after") == "PASS"
        return res
    finally:
        try:
            fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            lockf.close()
        except Exception:
            pass


def run_rotation(state_dir=None, archive_dir=None, backup_dir=None, keep_core=None, keep_board=None,
                 min_bytes=DEFAULT_MIN_BYTES, apply=False, which=("core", "board"),
                 require_zero_open=True):
    sd = Path(state_dir) if state_dir else default_state_dir()
    ad = Path(archive_dir) if archive_dir else default_archive_dir(sd)
    bd = Path(backup_dir) if backup_dir else default_backup_dir()
    keep_core = int(keep_core if keep_core is not None else os.environ.get("LOCK_LOG_ROT_KEEP_CORE", DEFAULT_KEEP_CORE))
    keep_board = int(keep_board if keep_board is not None else os.environ.get("LOCK_LOG_ROT_KEEP_BOARD", DEFAULT_KEEP_BOARD))
    out = {"at": _now_iso(), "apply": bool(apply), "flag": "%s=%s" % (FLAG_ENV, "1" if _flag_on() else "0"),
           "results": []}
    if "core" in which:
        out["results"].append(rotate_file(
            sd / "core_lock_log.jsonl", "core_lock_log", keep_core,
            archive_dir=ad, backup_dir=bd, min_bytes=min_bytes, apply=apply,
            require_zero_open=require_zero_open))
    if "board" in which:
        out["results"].append(rotate_file(
            sd / "board_lock_events.jsonl", "board_lock_events", keep_board,
            archive_dir=ad, backup_dir=bd, min_bytes=min_bytes, apply=apply,
            require_zero_open=False))
    out["ok"] = all(r.get("ok") for r in out["results"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="잠금 로그 안전 회전(기본 DRY_RUN · core_lock은 이력 재생 스냅샷)")
    ap.add_argument("--apply", action="store_true", help="실제 회전(기본은 계획만)")
    ap.add_argument("--state-dir", default=None)
    ap.add_argument("--archive-dir", default=None)
    ap.add_argument("--backup-dir", default=None)
    ap.add_argument("--keep-core", type=int, default=None)
    ap.add_argument("--keep-board", type=int, default=None)
    ap.add_argument("--min-bytes", type=int, default=DEFAULT_MIN_BYTES)
    ap.add_argument("--only", choices=("core", "board"), default=None)
    ap.add_argument("--allow-open", action="store_true", help="시험 전용: 열린 잠금이 있어도 스냅샷 회전(운영 금지)")
    a = ap.parse_args(argv)
    which = (a.only,) if a.only else ("core", "board")
    res = run_rotation(a.state_dir, a.archive_dir, a.backup_dir, a.keep_core, a.keep_board,
                       a.min_bytes, a.apply, which, require_zero_open=not a.allow_open)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
