#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""disk_retention_guard.py — .hermes/ 5년 누적 디스크 비대화 방지 가드 (0토큰 · 기본 dry-run).

한 줄 요약: .hermes 4곳(backups/staging · state/restic_repo · _archive/tmp_ttl_48h · cache+tmp)의
회전·보존 상태를 읽기만 해서 점검하고 예상 절감량을 state/disk_retention_report.json 과
사람용 5줄 요약으로 남긴다. 기본은 dry-run — 파일 삭제·이동 0.

대상 4곳
  ① backups/staging      NAS checksums.txt 의 sha256 과 일치하고 NAS 사본 크기도 같은 tar 중
                         24h 지난 것 = "자격(eligible)". 실제 삭제는 --apply --confirm-staging 둘 다 명시 시만.
  ② state/restic_repo     restic forget --keep-daily 7 --keep-weekly 4 --dry-run(+JSON) 및
                          prune --dry-run 으로 지금 회수 가능한 크기 산출. 저장소 변경 0.
  ③ _archive/tmp_ttl_48h  tmp 48h 초과 이동보관함. 90일 초과 항목 목록화만(삭제 안 함).
  ④ cache · tmp           7일 초과 파일 크기·개수 집계만(삭제 안 함).

안전선
  - RETENTION_GUARD_V1=0 → 즉시 중단. 아무것도 읽거나 쓰지 않고 rc=0.
  - 기본 쓰기는 이 리포트(state/disk_retention_report.json)와 sha256 캐시
    (state/disk_retention_sha_cache.json) 둘뿐. 대상 폴더의 파일은 건드리지 않는다.
  - --apply 만으로는 삭제 0. staging 삭제는 --apply --confirm-staging 동시 지정 시에만,
    그때도 ① 이름 *.tar.gz ② 심볼릭링크 아님 ③ 크기·mtime 그대로 ④ 24h 경과
    ⑤ sha256 일치 + NAS 사본 크기 일치 ⑥ nas_backup_3day.lock 미점유 — 를 다시 확인한 뒤에만 unlink.
  - 절대 건드리지 않음: data/study · study_yt · backups/(타 파일) · nas_learnings · profiles.

롤백: RETENTION_GUARD_V1=0 (즉시) → 전 기능 정지. 그 밖에는 아무것도 바꾸지 않는 읽기 전용 도구다.

실행:
  nice -n 19 ionice -c3 python3 scripts/disk_retention_guard.py        # dry-run 실측(기본)
  python3 scripts/disk_retention_guard.py --json                        # 리포트 JSON 을 stdout 으로
  python3 scripts/disk_retention_guard.py --verify-sha                  # 24h 전이라도 sha256 대조·캐시
  python3 scripts/disk_retention_guard.py --selftest                    # 자체 시험(합성 임시트리)
  python3 scripts/disk_retention_guard.py --apply --confirm-staging    # 자격 tar 삭제(명시 승인 시에만)

작성: pickle_4 (슬롯3, 2026-12-30) · 0토큰 · 외부 호출 0
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import stat as _stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCHEMA = "disk_retention_report.v1"
SHA_CACHE_SCHEMA = "disk_retention_sha_cache.v1"
ACTIONS_SCHEMA = "disk_retention_action.v1"
FLAG_NAME = "RETENTION_GUARD_V1"          # =0 → 즉시 중단 (롤백 스위치)
REPORT_REL = "state/disk_retention_report.json"
SHA_CACHE_REL = "state/disk_retention_sha_cache.json"
ACTIONS_REL = "state/disk_retention_actions.jsonl"
DEFAULT_NAS_FULL = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full"
KEEP_DAILY = 7
KEEP_WEEKLY = 4
STAGING_MIN_AGE_H = 24.0
ARCHIVE_CUTOFF_DAYS = 90
CACHE_TMP_CUTOFF_DAYS = 7
SHA_TIMEOUT_S = 600
TOP_N = 12
WHO = "pickle_4"


# ────────────────────────────── 공통 유틸 ──────────────────────────────

def flag_enabled(env=None):
    e = os.environ if env is None else env
    return str(e.get(FLAG_NAME, "1")).strip() != "0"


def now_iso(ts=None):
    if ts is None:
        ts = time.time()
    return _dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def short_time(ts):
    """사람용 짧은 시각: '12-31 09:56' (같은 해) / '2027-03-27' (다른 해)."""
    d = _dt.datetime.fromtimestamp(ts).astimezone()
    now_y = _dt.datetime.now().astimezone().year
    if d.year == now_y:
        return d.strftime("%m-%d %H:%M")
    return d.strftime("%Y-%m-%d")


def human_bytes(n):
    """10진 단위(GB=1e9) — 슬롯4 실측표(MB)와 같은 기준."""
    n = float(n or 0)
    if n < 1000:
        return "%dB" % int(n)
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1000.0
        if abs(n) < 1000 or unit == "TB":
            return "%.2f%s" % (n, unit)
    return "%.2fTB" % n


_UNIT_MULT = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3, "TiB": 1024 ** 4}
_SIZE_TOKEN_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(B|KiB|MiB|GiB|TiB)")


def parse_size_token(s):
    """restic 크기 표기('6.200 GiB' · '0 B') → 바이트(int). 실패 시 None."""
    m = _SIZE_TOKEN_RE.search(s or "")
    if not m:
        return None
    return int(round(float(m.group(1)) * _UNIT_MULT[m.group(2)]))


def human_bin(n):
    """2진 단위(GiB) — restic 표기와 비교하기 좋게."""
    n = float(n or 0)
    if n < 1024:
        return "%dB" % int(n)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        n /= 1024.0
        if abs(n) < 1024 or unit == "TiB":
            return "%.2f%s" % (n, unit)
    return "%.2fTiB" % n


class GuardPaths:
    """기본 경로 묶음. --root / --nas-dir / --report 로 바꿔 합성 트리 시험을 한다."""

    def __init__(self, root, nas_full=None, report=None, sha_cache=None, actions=None,
                 restic_bin=None, restic_repo=None, restic_key=None, lock_file=None):
        self.root = Path(root)
        env = os.environ
        self.nas_full = Path(nas_full) if nas_full else Path(
            env.get("RETENTION_NAS_FULL_DIR") or DEFAULT_NAS_FULL)
        self.report = Path(report) if report else self.root / REPORT_REL
        self.sha_cache = Path(sha_cache) if sha_cache else self.root / SHA_CACHE_REL
        self.actions = Path(actions) if actions else self.root / ACTIONS_REL
        self.restic_bin = str(restic_bin or env.get("RETENTION_RESTIC_BIN")
                              or (Path.home() / ".local" / "bin" / "restic"))
        self.restic_repo = Path(restic_repo) if restic_repo else self.root / "state" / "restic_repo"
        self.restic_key = Path(restic_key) if restic_key else self.root / "state" / ".restic_key"
        self.lock_file = Path(lock_file) if lock_file else self.root / "runtime" / "locks" / "nas_backup_3day.lock"
        self.staging = self.root / "backups" / "staging"
        self.archive = self.root / "_archive" / "tmp_ttl_48h"
        self.cache = self.root / "cache"
        self.tmp = self.root / "tmp"


def atomic_write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass
    return path


def _stat_regular(path):
    """심볼릭링크를 따라가지 않은 lstat. 일반 파일이 아니면 None."""
    try:
        st = os.lstat(path)
    except OSError:
        return None
    if not _stat.S_ISREG(st.st_mode):
        return None
    return st


# ────────────────────────── ① backups/staging ──────────────────────────

def parse_checksums(text):
    """NAS checksums.txt(text) → {tar이름: {sha256, ts}}. 형식: 'TS NAME SHA256'."""
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        ts, name, sha = parts[0], parts[1], parts[2]
        if re.fullmatch(r"[0-9a-fA-F]{64}", sha) and name.endswith(".tar.gz"):
            out[name] = {"sha256": sha.lower(), "ts": ts}
    return out


def read_nas_checksums(nas_full):
    """NAS checksums.txt 읽기 → (records dict, error or None)."""
    p = Path(nas_full) / "checksums.txt"
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError as ex:
        return {}, "checksums_unreadable: %s" % ex
    return parse_checksums(text), None


def sha256_file(path, timeout=SHA_TIMEOUT_S):
    """파일 sha256 → (hex, error). sha256sum 서브프로세스(빠름) 우선, 없으면 hashlib."""
    exe = shutil.which("sha256sum")
    if exe:
        try:
            p = subprocess.run([exe, str(path)], capture_output=True, text=True, timeout=timeout)
            if p.returncode == 0:
                toks = p.stdout.split()
                if toks and re.fullmatch(r"[0-9a-f]{64}", toks[0]):
                    return toks[0], None
            return None, "sha256sum_rc=%s" % p.returncode
        except subprocess.TimeoutExpired:
            return None, "sha_timeout_%ss" % timeout
        except OSError:
            pass  # 아래 hashlib 로 폴백
    h = hashlib.sha256()
    deadline = time.time() + timeout
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
                h.update(chunk)
                if time.time() > deadline:
                    return None, "sha_timeout_%ss" % timeout
    except OSError as ex:
        return None, "sha_error: %s" % ex
    return h.hexdigest(), None


def evaluate_staging(now, paths, verify_sha=False, cache=None, hash_fn=None,
                     min_age_h=STAGING_MIN_AGE_H):
    """staging tar 점검(읽기 전용). status: eligible | pending_age | pending_sha |
    hold_* | unconfirmed | ignored_*.

    cache: {name: {"size","mtime_ns","sha256","verified_at"}} — 크기·mtime 그대로면 재해시 안 함.
    """
    hash_fn = hash_fn or sha256_file
    cache = cache if cache is not None else {}
    staging = paths.staging
    res = {
        "dir": str(staging), "exists": staging.is_dir(),
        "checksums_file": str(Path(paths.nas_full) / "checksums.txt"),
        "checksums_available": False, "checksums_error": None, "checksums_records": 0,
        "min_age_hours": float(min_age_h), "age_basis": "local_file_mtime",
        "entries": [], "eligible": [],
        "counts": {"eligible": 0, "pending_age": 0, "pending_sha": 0, "hold": 0,
                   "unconfirmed": 0, "ignored": 0},
        "eligible_bytes": 0, "pending_age_bytes": 0, "hold_bytes": 0, "unconfirmed_bytes": 0,
        "pending_age_next_eligible_iso": None, "pending_age_next_eligible_ts": None,
        "sha_cache_hits": 0, "sha_computed": 0,
    }
    if not res["exists"]:
        return res

    records, cerr = read_nas_checksums(paths.nas_full)
    res["checksums_available"] = cerr is None
    res["checksums_error"] = cerr
    res["checksums_records"] = len(records)

    try:
        entries = sorted(os.scandir(staging), key=lambda e: e.name)
    except OSError as ex:
        res["checksums_error"] = res["checksums_error"] or ("staging_unreadable: %s" % ex)
        return res

    for de in entries:
        name = de.name
        ent = {"name": name, "status": "ignored_name", "bytes": None, "mtime_iso": None,
               "age_hours": None, "eligible_at_iso": None,
               "checksum_recorded": False, "checksum_ts": None,
               "nas_file_exists": None, "nas_size_match": None,
               "sha_state": None, "sha_match": None, "sha256": None, "detail": None}
        # 이름 규칙: staging 의 tar 만 후보. 다른 이름은 절대 건드리지 않는다.
        if not name.endswith(".tar.gz"):
            res["entries"].append(ent)
            res["counts"]["ignored"] += 1
            continue
        try:
            st = os.lstat(de.path)
        except OSError as ex:
            ent["status"] = "ignored_error"
            ent["detail"] = str(ex)
            res["entries"].append(ent)
            res["counts"]["ignored"] += 1
            continue
        if not _stat.S_ISREG(st.st_mode):
            ent["status"] = "ignored_nonfile"
            ent["detail"] = "symlink_or_special"
            res["entries"].append(ent)
            res["counts"]["ignored"] += 1
            continue

        ent["bytes"] = st.st_size
        ent["mtime_ns"] = st.st_mtime_ns
        age_h = max(0.0, (now - st.st_mtime) / 3600.0)
        ent["age_hours"] = round(age_h, 2)
        ent["mtime_iso"] = now_iso(st.st_mtime)
        elig_ts = st.st_mtime + min_age_h * 3600.0
        ent["eligible_at_iso"] = now_iso(elig_ts)

        rec = records.get(name)
        if rec:
            ent["checksum_recorded"] = True
            ent["checksum_ts"] = rec.get("ts")

        # NAS 사본 존재/크기 대조 (확정 증거의 일부)
        if rec:
            try:
                nst = os.stat(str(Path(paths.nas_full) / name))
                ent["nas_file_exists"] = True
                ent["nas_size_match"] = (nst.st_size == st.st_size)
            except OSError:
                ent["nas_file_exists"] = False
                ent["nas_size_match"] = False

        # sha256: 캐시(크기+mtime 일치) → 계산(24h 경과 or --verify-sha) → 미룸
        sha = None
        if rec:
            c = cache.get(name) if isinstance(cache, dict) else None
            if isinstance(c, dict) and c.get("size") == st.st_size and c.get("mtime_ns") == st.st_mtime_ns \
                    and re.fullmatch(r"[0-9a-f]{64}", str(c.get("sha256") or "")):
                sha = c["sha256"]
                ent["sha_state"] = "cached"
                res["sha_cache_hits"] += 1
            elif age_h >= min_age_h or verify_sha:
                got, err = hash_fn(de.path)
                res["sha_computed"] += 1
                if got:
                    sha = got
                    ent["sha_state"] = "computed"
                    if isinstance(cache, dict):
                        cache[name] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
                                       "sha256": got, "verified_at": now_iso(now)}
                else:
                    ent["sha_state"] = "error"
                    ent["detail"] = err or "sha_error"
            else:
                ent["sha_state"] = "deferred_age"
        if sha:
            ent["sha256"] = sha
            ent["sha_match"] = (sha == rec["sha256"])

        # 판정
        if not rec:
            ent["status"] = "unconfirmed"
            res["unconfirmed_bytes"] += st.st_size
        elif not ent["nas_file_exists"]:
            ent["status"] = "hold_nas_missing"
            res["hold_bytes"] += st.st_size
        elif not ent["nas_size_match"]:
            ent["status"] = "hold_nas_size_mismatch"
            res["hold_bytes"] += st.st_size
        elif ent["sha_match"] is False:
            ent["status"] = "hold_sha_mismatch"
            res["hold_bytes"] += st.st_size
        elif age_h < min_age_h:
            ent["status"] = "pending_age"
            res["pending_age_bytes"] += st.st_size
            if res["pending_age_next_eligible_ts"] is None or elig_ts < res["pending_age_next_eligible_ts"]:
                res["pending_age_next_eligible_ts"] = elig_ts
                res["pending_age_next_eligible_iso"] = now_iso(elig_ts)
        elif ent["sha_match"] is True:
            ent["status"] = "eligible"
            res["eligible_bytes"] += st.st_size
            res["eligible"].append({"name": name, "bytes": st.st_size, "sha256": sha,
                                    "mtime_ns": st.st_mtime_ns, "mtime_iso": ent["mtime_iso"],
                                    "age_hours": ent["age_hours"]})
        else:
            ent["status"] = "pending_sha"
        res["entries"].append(ent)

    for k in ("eligible", "pending_age", "pending_sha", "hold", "unconfirmed", "ignored"):
        res["counts"][k] = sum(1 for e in res["entries"]
                               if e["status"] == k or (k == "hold" and str(e["status"]).startswith("hold_")))
    return res


def backup_lock_held(lock_path):
    """nas_backup_3day.lock 이 다른 프로세스에 잡혀 있는지 (flock 논블로킹 시도)."""
    p = Path(lock_path)
    if not p.exists():
        return False
    try:
        fd = os.open(str(p), os.O_RDWR)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        return False
    finally:
        os.close(fd)


def apply_staging(eligible, paths, now, min_age_h=STAGING_MIN_AGE_H):
    """자격 목록 중 '지금도 조건 그대로'인 tar 만 unlink. 반환: 삭제 기록 list.

    삭제 직전 재확인(TOCTOU): 경로가 staging 바로 아래 · 일반파일 · *.tar.gz ·
    크기·mtime 그대로 · 24h 경과 · sha256 기록 존재.
    """
    staging = Path(paths.staging)
    try:
        staging_real = staging.resolve()
    except OSError:
        return []
    deleted = []
    for e in eligible or []:
        name = e.get("name") or ""
        if "/" in name or name in ("", ".", "..") or not name.endswith(".tar.gz"):
            continue
        p = staging / name
        try:
            if p.resolve().parent != staging_real:
                continue
        except OSError:
            continue
        st = _stat_regular(p)
        if st is None:
            continue
        if e.get("bytes") is not None and st.st_size != e.get("bytes"):
            continue
        if e.get("mtime_ns") is not None and st.st_mtime_ns != e.get("mtime_ns"):
            continue
        if (now - st.st_mtime) / 3600.0 < min_age_h:
            continue
        try:
            p.unlink()
        except OSError as ex:
            deleted.append({"name": name, "bytes": st.st_size, "error": str(ex)})
            continue
        rec = {"schema": ACTIONS_SCHEMA, "ts": now_iso(now), "action": "delete_staging",
               "name": name, "bytes": st.st_size, "sha256": e.get("sha256"),
               "mtime_iso": e.get("mtime_iso"), "age_hours": e.get("age_hours"), "who": WHO}
        deleted.append(rec)
        try:
            paths.actions.parent.mkdir(parents=True, exist_ok=True)
            with open(paths.actions, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return deleted


# ────────────────────────── ② state/restic_repo ──────────────────────────

def _run_cmd(cmd, env=None, timeout=90):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout,
                           errors="replace")
        return {"rc": p.returncode, "out": p.stdout or "", "err": p.stderr or "",
                "ms": int((time.time() - t0) * 1000), "timeout": False}
    except subprocess.TimeoutExpired:
        return {"rc": None, "out": "", "err": "timeout", "ms": int((time.time() - t0) * 1000),
                "timeout": True}
    except OSError as ex:
        return {"rc": None, "out": "", "err": str(ex), "ms": int((time.time() - t0) * 1000),
                "timeout": False}


def parse_forget_json(text):
    """restic forget --dry-run --json 출력(그룹 배열) → keep/remove 요약."""
    out = {"groups": 0, "keep_n": 0, "remove_n": 0, "remove_ids": [], "keep_ids": [],
           "group_list": [], "error": None}
    try:
        data = json.loads(text) if (text or "").strip() else []
    except ValueError as ex:
        out["error"] = "json_parse: %s" % ex
        return out
    if not isinstance(data, list):
        out["error"] = "unexpected_json_type"
        return out
    for g in data:
        if not isinstance(g, dict):
            continue
        k = [str(s.get("short_id")) for s in (g.get("keep") or []) if isinstance(s, dict)]
        r = [str(s.get("short_id")) for s in (g.get("remove") or []) if isinstance(s, dict)]
        out["keep_ids"] += k
        out["remove_ids"] += r
        out["group_list"].append({"host": g.get("host"), "paths_n": len(g.get("paths") or []),
                                  "keep": k, "remove": r})
    out["groups"] = len(out["group_list"])
    out["keep_n"] = len(out["keep_ids"])
    out["remove_n"] = len(out["remove_ids"])
    return out


_PRUNE_LINE_RE = re.compile(
    r"^\s*(to repack|this removes|to delete|total prune|remaining)\s*:\s*(\d+)\s+blobs?\s*/\s*(.+?)\s*$")


def parse_prune_text(text):
    """restic prune --dry-run 텍스트 → 바이트/개수(키: to_repack, this_removes, to_delete, total_prune, remaining)."""
    keymap = {"to repack": "to_repack", "this removes": "this_removes", "to delete": "to_delete",
              "total prune": "total_prune", "remaining": "remaining"}
    out = {v + "_blobs": None for v in keymap.values()}
    out.update({v + "_bytes": None for v in keymap.values()})
    out["snapshots_would_remove"] = None
    out["unused_after_prune_bytes"] = None
    for line in (text or "").splitlines():
        m = _PRUNE_LINE_RE.match(line)
        if m:
            k = keymap[m.group(1)]
            out[k + "_blobs"] = int(m.group(2))
            out[k + "_bytes"] = parse_size_token(m.group(3))
            continue
        m2 = re.search(r"(\d+)\s+snapshots?\s+(?:would be|were)\s+removed", line)
        if m2 and out["snapshots_would_remove"] is None:
            out["snapshots_would_remove"] = int(m2.group(1))
        m3 = re.search(r"unused size after prune:\s*(.+?)\s*\(", line)
        if m3:
            out["unused_after_prune_bytes"] = parse_size_token(m3.group(1))
    return out


def _dir_size(root):
    total = 0
    files = 0
    try:
        for dp, _dns, fns in os.walk(root):
            for fn in fns:
                try:
                    st = os.lstat(os.path.join(dp, fn))
                    if _stat.S_ISREG(st.st_mode):
                        total += st.st_size
                        files += 1
                except OSError:
                    pass
    except OSError:
        pass
    return total, files


def analyse_restic(now, paths, run_fn=None):
    """restic 저장소 점검 — 전부 --dry-run/--no-lock 읽기만. 저장소 변경 0."""
    run_fn = run_fn or _run_cmd
    repo = Path(paths.restic_repo)
    res = {
        "status": "ok", "repo": str(repo), "repo_exists": repo.is_dir(),
        "repo_bytes": None, "repo_files": None,
        "snapshots": None, "latest_snapshot_iso": None,
        "policy": "forget --keep-daily %d --keep-weekly %d" % (KEEP_DAILY, KEEP_WEEKLY),
        "forget_default_group": None, "forget_host_group_prune": None, "prune_only": None,
        "expected_reclaim_bytes": None, "expected_reclaim_with_host_group_bytes": None,
        "errors": [], "elapsed_ms": 0,
    }
    t0 = time.time()
    if not res["repo_exists"]:
        res["status"] = "absent"
        return res
    res["repo_bytes"], res["repo_files"] = _dir_size(repo)
    locks = []
    try:
        locks = [x.name for x in (repo / "locks").iterdir()]
    except OSError:
        pass
    if locks:
        res["status"] = "busy_lock"
        res["lock_files"] = locks[:5]
        return res
    rbin = str(paths.restic_bin)
    if not Path(rbin).exists():
        res["status"] = "bin_missing"
        return res
    if not Path(paths.restic_key).exists():
        res["status"] = "key_missing"
        return res

    env = dict(os.environ)
    env["RESTIC_REPOSITORY"] = str(repo)
    env["RESTIC_PASSWORD_FILE"] = str(paths.restic_key)
    env["PATH"] = str(Path(rbin).parent) + os.pathsep + env.get("PATH", "")

    r_snap = run_fn([rbin, "snapshots", "--no-lock", "--json"], env, 60)
    if r_snap.get("rc") == 0:
        try:
            snaps = json.loads(r_snap.get("out") or "[]")
            res["snapshots"] = len(snaps)
            if snaps:
                times = sorted(str(s.get("time")) for s in snaps if s.get("time"))
                if times:
                    res["latest_snapshot_iso"] = times[-1]
        except ValueError as ex:
            res["errors"].append("snapshots_json: %s" % ex)
    else:
        res["errors"].append("snapshots: rc=%s %s" % (r_snap.get("rc"), (r_snap.get("err") or "")[-160:]))

    # (a) 브리프 그대로: 기본 그룹(host,paths) forget dry-run
    r_fd = run_fn([rbin, "forget", "--keep-daily", str(KEEP_DAILY), "--keep-weekly", str(KEEP_WEEKLY),
                   "--dry-run", "--no-lock", "--json"], env, 60)
    if r_fd.get("rc") == 0:
        fj = parse_forget_json(r_fd.get("out"))
        res["forget_default_group"] = {"keep_n": fj["keep_n"], "remove_n": fj["remove_n"],
                                       "groups": fj["groups"], "remove_ids": fj["remove_ids"],
                                       "note": "restic 기본 group-by(host,paths): 스냅샷마다 paths 구성이 다르면 "
                                               "1개씩 별도 그룹이 돼 아무것도 제거되지 않는다",
                                       "error": fj["error"]}
    else:
        res["errors"].append("forget_default: rc=%s %s" % (r_fd.get("rc"), (r_fd.get("err") or "")[-160:]))

    # (b) 그룹을 host 로 묶고 prune 까지 dry-run → 제거 스냅샷 + 총 회수량
    r_fh = run_fn([rbin, "forget", "--keep-daily", str(KEEP_DAILY), "--keep-weekly", str(KEEP_WEEKLY),
                   "--group-by", "host", "--dry-run", "--prune", "--no-lock"], env, 120)
    if r_fh.get("rc") == 0:
        pj = parse_prune_text(r_fh.get("out"))
        res["forget_host_group_prune"] = pj
    else:
        res["errors"].append("forget_host_prune: rc=%s %s" % (r_fh.get("rc"), (r_fh.get("err") or "")[-160:]))

    # (c) prune 단독 dry-run → 지금 참조 없는 데이터 회수량
    r_p = run_fn([rbin, "prune", "--dry-run", "--no-lock"], env, 120)
    if r_p.get("rc") == 0:
        res["prune_only"] = parse_prune_text(r_p.get("out"))
    else:
        res["errors"].append("prune_dry_run: rc=%s %s" % (r_p.get("rc"), (r_p.get("err") or "")[-160:]))

    po = res.get("prune_only") or {}
    fh = res.get("forget_host_group_prune") or {}
    if po.get("total_prune_bytes") is not None:
        res["expected_reclaim_bytes"] = po["total_prune_bytes"]
    if fh.get("total_prune_bytes") is not None:
        res["expected_reclaim_with_host_group_bytes"] = fh["total_prune_bytes"]
    res["elapsed_ms"] = int((time.time() - t0) * 1000)
    return res


# ───────────────────── ③ _archive/tmp_ttl_48h · ④ cache/tmp ─────────────────────

def scan_old_files(root, cutoff_days, now):
    """root 아래 일반파일을 전수 lstat → 전체/기준일 초과 크기·개수·최고령."""
    root = Path(root)
    out = {"path": str(root), "exists": root.is_dir(), "cutoff_days": cutoff_days,
           "cutoff_iso": now_iso(now - cutoff_days * 86400),
           "total_files": 0, "total_bytes": 0, "old_files": 0, "old_bytes": 0,
           "oldest_mtime_iso": None, "oldest_path": None, "errors": 0}
    if not out["exists"]:
        return out
    cutoff = now - cutoff_days * 86400
    oldest = None
    for dp, _dns, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            try:
                st = os.lstat(p)
            except OSError:
                out["errors"] += 1
                continue
            if not _stat.S_ISREG(st.st_mode):
                continue
            out["total_files"] += 1
            out["total_bytes"] += st.st_size
            if st.st_mtime < cutoff:
                out["old_files"] += 1
                out["old_bytes"] += st.st_size
                if oldest is None or st.st_mtime < oldest[0]:
                    oldest = (st.st_mtime, p)
    if oldest:
        out["oldest_mtime_iso"] = now_iso(oldest[0])
        out["oldest_path"] = oldest[1]
    return out


def scan_archive_ttl(root, cutoff_days, now, top_n=TOP_N):
    """_archive/tmp_ttl_48h: '월폴더/항목' 단위 크기·최신 mtime + 90일 초과 파일 목록화(삭제 0)."""
    root = Path(root)
    res = {"path": str(root), "exists": root.is_dir(), "cutoff_days": cutoff_days,
           "cutoff_iso": now_iso(now - cutoff_days * 86400),
           "total_files": 0, "total_bytes": 0, "entries": 0,
           "old_files": {"count": 0, "bytes": 0, "oldest_mtime_iso": None, "oldest_path": None,
                         "paths": []},
           "old_entries": [], "old_entries_count": 0, "old_entries_bytes": 0,
           "top_entries": [], "next_eligible_entry": None, "errors": 0}
    if not res["exists"]:
        return res
    cutoff = now - cutoff_days * 86400
    oldest = None
    ents = []
    try:
        months = sorted(x.name for x in os.scandir(root) if x.is_dir(follow_symlinks=False))
    except OSError:
        months = []
    for mon in months:
        mp = root / mon
        try:
            children = list(os.scandir(mp))
        except OSError:
            res["errors"] += 1
            continue
        for e in children:
            sz = 0
            n = 0
            dir_mtime = e.stat(follow_symlinks=False).st_mtime
            mtime = dir_mtime
            if e.is_dir(follow_symlinks=False):
                mtime = 0.0  # 디렉터리 자체 mtime(이동 시각)이 아니라 내용물 최신 mtime 을 쓴다
                for dp, _dns, fns in os.walk(e.path):
                    for fn in fns:
                        p = os.path.join(dp, fn)
                        try:
                            st = os.lstat(p)
                        except OSError:
                            res["errors"] += 1
                            continue
                        if not _stat.S_ISREG(st.st_mode):
                            continue
                        sz += st.st_size
                        n += 1
                        if st.st_mtime > mtime:
                            mtime = st.st_mtime
                        res["total_files"] += 1
                        res["total_bytes"] += st.st_size
                        if st.st_mtime < cutoff:
                            res["old_files"]["count"] += 1
                            res["old_files"]["bytes"] += st.st_size
                            if len(res["old_files"]["paths"]) < 50:
                                res["old_files"]["paths"].append(p)
                            if oldest is None or st.st_mtime < oldest[0]:
                                oldest = (st.st_mtime, p)
                if n == 0:
                    mtime = dir_mtime
            else:
                try:
                    st = os.lstat(e.path)
                except OSError:
                    res["errors"] += 1
                    continue
                if not _stat.S_ISREG(st.st_mode):
                    continue
                sz = st.st_size
                n = 1
                mtime = st.st_mtime
                res["total_files"] += 1
                res["total_bytes"] += st.st_size
                if st.st_mtime < cutoff:
                    res["old_files"]["count"] += 1
                    res["old_files"]["bytes"] += st.st_size
                    if oldest is None or st.st_mtime < oldest[0]:
                        oldest = (st.st_mtime, e.path)
            ents.append({"name": e.name, "month": mon, "bytes": sz, "files": n,
                         "max_mtime_iso": now_iso(mtime), "_mtime": mtime,
                         "eligible_at_iso": now_iso(mtime + cutoff_days * 86400)})

    res["entries"] = len(ents)
    for x in ents:
        if x["_mtime"] < cutoff:
            res["old_entries"].append({k: v for k, v in x.items() if not k.startswith("_")})
    res["old_entries_count"] = len(res["old_entries"])
    res["old_entries_bytes"] = sum(x["bytes"] for x in res["old_entries"])
    ents.sort(key=lambda x: (-x["bytes"], x["name"]))
    res["top_entries"] = [{k: v for k, v in x.items() if not k.startswith("_")} for x in ents[:top_n]]
    res["next_eligible_entry"] = (
        {k: v for k, v in ents[0].items() if not k.startswith("_")} if ents else None)
    if oldest:
        res["old_files"]["oldest_mtime_iso"] = now_iso(oldest[0])
        res["old_files"]["oldest_path"] = oldest[1]
    res["old_files"]["paths"] = res["old_files"]["paths"][:20]
    return res


# ────────────────────────────── 리포트 조립 ──────────────────────────────

def summary_lines(rep):
    """사람용 5줄 요약."""
    st = rep["sections"]["staging"]
    rs = rep["sections"]["restic"]
    ar = rep["sections"]["archive_tmp_ttl"]
    ct = rep["sections"]["cache_tmp"]
    sc = st["counts"]
    del_n = rep["deleted"]["count"]
    mode = ("APPLY(삭제 %d)" % del_n) if rep["mode"] == "apply" else "dry-run(삭제 0)"
    ts = rep["generated_at"][:16].replace("T", " ")
    l1 = "[디스크 보관 가드] %s KST · %s · %s=%s" % (
        ts, mode, FLAG_NAME, "1" if rep["flag_enabled"] else "0")

    pend = ""
    if sc["pending_age"]:
        pend = " · 24h대기 %d개 %s(자격 %s)" % (
            sc["pending_age"], human_bytes(st["pending_age_bytes"]),
            short_time(st["pending_age_next_eligible_ts"]) if st.get("pending_age_next_eligible_ts") else "?")
    hold = (" · 보류 %d개 %s" % (sc["hold"], human_bytes(st["hold_bytes"]))) if sc["hold"] else ""
    l2 = "① staging: 자격 %d개 %s%s%s · 미확인 %d개 %s · sha계산 %d/캐시 %d" % (
        sc["eligible"], human_bytes(st["eligible_bytes"]), pend, hold,
        sc["unconfirmed"], human_bytes(st["unconfirmed_bytes"]),
        st.get("sha_computed", 0), st.get("sha_cache_hits", 0))

    if rs.get("status") == "ok":
        fg = rs.get("forget_default_group") or {}
        fh = rs.get("forget_host_group_prune") or {}
        po = rs.get("prune_only") or {}
        l3 = "② restic %s(%s파일): forget 기본그룹 제거 %s개 · host그룹 %s개+prune 회수 %s · prune만 %s" % (
            human_bytes(rs["repo_bytes"]), "{:,}".format(rs.get("repo_files") or 0),
            fg.get("remove_n", "?"), fh.get("snapshots_would_remove", "?"),
            human_bin(fh.get("total_prune_bytes")) if fh.get("total_prune_bytes") is not None else "?",
            human_bin(po.get("total_prune_bytes")) if po.get("total_prune_bytes") is not None else "?")
    else:
        l3 = "② restic: %s (회수량 산출 생략)" % rs.get("status")

    of = ar["old_files"]
    top = ar.get("next_eligible_entry") or {}
    l4 = "③ _archive/tmp_ttl_48h %s/%s파일: 90일초과 %d파일 %s(최고 %s) · 최대항목 %s %s(%s 자격)" % (
        human_bytes(ar["total_bytes"]), "{:,}".format(ar["total_files"]),
        of["count"], human_bytes(of["bytes"]),
        (of.get("oldest_mtime_iso") or "?")[:10],
        str(top.get("name", ""))[:24], human_bytes(top.get("bytes", 0)),
        (top.get("eligible_at_iso") or "?")[:10])
    if ar.get("old_entries_count"):
        l4 += " · 90일초과 항목 %d개 %s" % (ar["old_entries_count"], human_bytes(ar["old_entries_bytes"]))

    c = ct["cache"]
    t = ct["tmp"]
    l5 = "④ cache 7일초과 %s/%s파일 · tmp 7일초과 %s/%s파일 → 지금 회수예상 %s (24h 뒤 +%s)" % (
        human_bytes(c["old_bytes"]), "{:,}".format(c["old_files"]),
        human_bytes(t["old_bytes"]), "{:,}".format(t["old_files"]),
        human_bytes(rep["totals"]["expected_reclaim_now_bytes"]),
        human_bytes(rep["totals"]["pending_staging_bytes"]))
    return [l1, l2, l3, l4, l5]


def collect(now, paths, verify_sha=False, sha_cache=None, with_restic=True,
            hash_fn=None, run_fn=None, min_age_h=STAGING_MIN_AGE_H,
            archive_days=ARCHIVE_CUTOFF_DAYS, cache_days=CACHE_TMP_CUTOFF_DAYS):
    """전체 점검 → (report dict, sha_cache, cache_changed). 파일 삭제·변경 0."""
    cache = dict(sha_cache) if sha_cache else {}
    before = json.dumps(cache, sort_keys=True)
    st = evaluate_staging(now, paths, verify_sha=verify_sha, cache=cache, hash_fn=hash_fn,
                          min_age_h=min_age_h)
    rs = analyse_restic(now, paths, run_fn=run_fn) if with_restic else {
        "status": "skipped", "repo": str(paths.restic_repo), "expected_reclaim_bytes": None,
        "expected_reclaim_with_host_group_bytes": None, "errors": []}
    ar = scan_archive_ttl(paths.archive, archive_days, now)
    ct = {"cache": scan_old_files(paths.cache, cache_days, now),
          "tmp": scan_old_files(paths.tmp, cache_days, now)}

    rs_reclaim = rs.get("expected_reclaim_bytes") or 0
    by = {"staging_eligible": st["eligible_bytes"], "restic_prune": rs_reclaim,
          "archive_90d_files": ar["old_files"]["bytes"], "cache_7d": ct["cache"]["old_bytes"],
          "tmp_7d": ct["tmp"]["old_bytes"]}
    now_total = sum(by.values())
    rep = {
        "schema": SCHEMA,
        "generated_at": now_iso(now),
        "generated_ts": int(now),
        "host": os.uname().nodename if hasattr(os, "uname") else "",
        "mode": "dry-run",
        "flag_enabled": True,
        "flag_name": FLAG_NAME,
        "who": WHO,
        "targets": {"staging": str(paths.staging), "restic_repo": str(paths.restic_repo),
                    "archive_tmp_ttl": str(paths.archive), "cache": str(paths.cache),
                    "tmp": str(paths.tmp), "nas_full": str(paths.nas_full)},
        "deleted": {"count": 0, "bytes": 0, "names": []},
        "apply": {"requested": False, "skipped": None},
        "sections": {"staging": st, "restic": rs, "archive_tmp_ttl": ar, "cache_tmp": ct},
        "totals": {"expected_reclaim_now_bytes": now_total,
                   "pending_staging_bytes": st["pending_age_bytes"],
                   "expected_reclaim_after_24h_bytes": now_total + st["pending_age_bytes"],
                   "by_section": by},
    }
    rep["summary"] = summary_lines(rep)
    changed = json.dumps(cache, sort_keys=True) != before
    return rep, cache, changed


# ────────────────────────────── main ──────────────────────────────

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def main(argv=None):
    ap = argparse.ArgumentParser(description=".hermes 디스크 보존 가드 (기본 dry-run, 삭제 0)")
    ap.add_argument("--apply", action="store_true", help="staging 자격 tar 삭제 실행 (--confirm-staging 필요)")
    ap.add_argument("--confirm-staging", action="store_true", help="--apply 와 함께 명시해야 staging 삭제")
    ap.add_argument("--verify-sha", action="store_true", help="24h 전이라도 staging tar sha256 대조·캐시")
    ap.add_argument("--json", action="store_true", help="리포트 JSON 을 표준출력으로")
    ap.add_argument("--selftest", action="store_true", help="자체 시험(합성 임시 트리)")
    ap.add_argument("--root", default=None, help=".hermes 루트 (기본 ~/.hermes)")
    ap.add_argument("--nas-dir", default=None, help="NAS full 백업 폴더 (checksums.txt 위치)")
    ap.add_argument("--report", default=None, help="리포트 JSON 경로")
    ap.add_argument("--no-restic", action="store_true", help="restic 점검 생략")
    ap.add_argument("--now", type=float, default=None, help="기준 시각 epoch(시험용)")
    args = ap.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if not flag_enabled():
        print("DISABLED: %s=0 → 즉시 중단(읽기·쓰기·삭제 0)" % FLAG_NAME)
        return 0

    # 부하 예의: 스스로 nice 19 (+ ionice idle). 롤백 RETENTION_GUARD_NICE=0
    if os.environ.get("RETENTION_GUARD_NICE", "1") != "0":
        try:
            os.nice(19)
        except OSError:
            pass
        try:
            subprocess.run(["ionice", "-c3", "-p", str(os.getpid())],
                           capture_output=True, timeout=5)
        except Exception:
            pass

    root = Path(args.root) if args.root else Path(
        os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    paths = GuardPaths(root=root, nas_full=args.nas_dir, report=args.report)
    now = args.now if args.now is not None else time.time()

    cache_doc = load_json(paths.sha_cache, {})
    cache = cache_doc.get("entries") if isinstance(cache_doc, dict) and isinstance(cache_doc.get("entries"), dict) else {}

    rep, cache_new, cache_changed = collect(now, paths, verify_sha=args.verify_sha,
                                            sha_cache=cache, with_restic=not args.no_restic)

    # ── apply 경로: --apply --confirm-staging 둘 다일 때만 staging 자격 tar 삭제 ──
    if args.apply:
        rep["mode"] = "apply"
        if not args.confirm_staging:
            rep["apply"] = {"requested": True, "skipped": "confirm_staging_required"}
        elif backup_lock_held(paths.lock_file):
            rep["apply"] = {"requested": True, "skipped": "backup_lock_held"}
        else:
            deleted = apply_staging(rep["sections"]["staging"]["eligible"], paths, now)
            ok = [d for d in deleted if not d.get("error")]
            rep["deleted"] = {"count": len(ok), "bytes": sum(d.get("bytes", 0) for d in ok),
                              "names": [d.get("name") for d in ok],
                              "errors": [d for d in deleted if d.get("error")]}
            rep["apply"] = {"requested": True, "skipped": None}
        rep["summary"] = summary_lines(rep)

    if cache_changed:
        atomic_write_json(paths.sha_cache, {"schema": SHA_CACHE_SCHEMA, "updated_at": now_iso(now),
                                            "entries": cache_new})
    atomic_write_json(paths.report, rep)

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        for line in rep["summary"]:
            print(line)
    return 0


# ────────────────────────────── selftest ──────────────────────────────

def _mk(path, data, mtime):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    os.utime(path, (mtime, mtime))
    return path


def _sha(b):
    if isinstance(b, str):
        b = b.encode("utf-8")
    return hashlib.sha256(b).hexdigest()


def _staging_tree(tmp, now):
    """합성 staging + NAS. (paths, now, 이름들) 반환."""
    root = Path(tmp) / "hermes"
    nas = Path(tmp) / "nas_full"
    (root / "backups" / "staging").mkdir(parents=True, exist_ok=True)
    nas.mkdir(parents=True, exist_ok=True)

    old = now - 25 * 3600
    recent = now - 2 * 3600
    data_ok, data_recent = b"old-archive-data-ok", b"recent-archive-data"
    data_mis, data_other = b"old-archive-data-mis", b"checksum-says-other"
    data_nochk = b"old-no-checksum-record"
    data_nassz = b"nas-size-mismatch-data"

    names = {
        "ok": "hermes_full_20261229_010000.tar.gz",
        "recent": "hermes_full_20261230_170000.tar.gz",
        "mis": "hermes_full_20261228_010000.tar.gz",
        "nochk": "analysis_legacy_20260903_131957.tar.gz",
        "nassz": "hermes_full_20261227_010000.tar.gz",
    }
    stg = root / "backups" / "staging"
    _mk(stg / names["ok"], data_ok, old)
    _mk(stg / names["recent"], data_recent, recent)
    _mk(stg / names["mis"], data_mis, old)
    _mk(stg / names["nochk"], data_nochk, old)
    _mk(stg / names["nassz"], data_nassz, old)
    # NAS 사본(이름 동일). nassz 만 크기를 다르게.
    _mk(nas / names["ok"], data_ok, old)
    _mk(nas / names["recent"], data_recent, recent)
    _mk(nas / names["mis"], data_mis, old)
    _mk(nas / names["nassz"], data_nassz + b"-extra", old)
    # checksums.txt
    lines = [
        "20261229_010000 %s %s" % (names["ok"], _sha(data_ok)),
        "20261230_170000 %s %s" % (names["recent"], _sha(data_recent)),
        "20261228_010000 %s %s" % (names["mis"], _sha(data_other)),      # 일부러 불일치
        "20261227_010000 %s %s" % (names["nassz"], _sha(data_nassz)),    # sha는 맞지만 NAS 크기 다름
    ]
    (nas / "checksums.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    paths = GuardPaths(root=root, nas_full=nas)
    return paths, names, data_ok


def run_selftest():
    """합성 임시 트리만 사용. 실제 .hermes 파일은 만지지 않는다. 통과=0."""
    results = []
    _prev_nice = os.environ.get("RETENTION_GUARD_NICE")
    os.environ["RETENTION_GUARD_NICE"] = "0"   # 시험 중에는 nice 를 건드리지 않는다

    def run(name, fn):
        try:
            fn()
            results.append((name, True, ""))
        except AssertionError as ex:
            results.append((name, False, "assert: %s" % ex))
        except Exception as ex:  # noqa: BLE001
            results.append((name, False, "%s: %s" % (type(ex).__name__, ex)))

    def t_flag_off_immediate_stop():
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "h"
            (root / "backups" / "staging").mkdir(parents=True)
            report = Path(td) / "r.json"
            os.environ[FLAG_NAME] = "0"
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    rc = main(["--root", str(root), "--report", str(report)])
            finally:
                os.environ.pop(FLAG_NAME, None)
            assert rc == 0, rc
            assert "DISABLED" in buf.getvalue(), buf.getvalue()
            assert not report.exists(), "flag=0 인데 리포트를 썼다"

    def t_flag_default_on():
        assert flag_enabled({}) is True
        assert flag_enabled({FLAG_NAME: "0"}) is False
        assert flag_enabled({FLAG_NAME: "1"}) is True

    def t_staging_classify_dryrun_only():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, data_ok = _staging_tree(td, now)
            rep, cache, _ = collect(now, paths, with_restic=False)
            st = rep["sections"]["staging"]
            st_by = {e["name"]: e["status"] for e in st["entries"]}
            assert st_by[n["ok"]] == "eligible", st_by
            assert st_by[n["recent"]] == "pending_age", st_by
            assert st_by[n["mis"]] == "hold_sha_mismatch", st_by
            assert st_by[n["nochk"]] == "unconfirmed", st_by
            assert st_by[n["nassz"]] == "hold_nas_size_mismatch", st_by
            assert st["counts"]["eligible"] == 1
            assert st["eligible_bytes"] == len(data_ok)
            assert st["pending_age_bytes"] == len(b"recent-archive-data")
            assert rep["mode"] == "dry-run" and rep["deleted"]["count"] == 0
            # dry-run 은 아무것도 지우지 않는다
            for name in n.values():
                assert (paths.staging / name).exists(), name
            # 24h 대기 자격 시각 = mtime + 24h
            assert st["pending_age_next_eligible_ts"] is not None
            assert abs(st["pending_age_next_eligible_ts"] - ((now - 2 * 3600) + 24 * 3600)) < 5

    def t_apply_without_confirm_noop():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(paths.root), "--nas-dir", str(paths.nas_full),
                           "--report", str(paths.report), "--no-restic", "--apply"])
            assert rc == 0
            rep = json.loads(Path(paths.report).read_text(encoding="utf-8"))
            assert rep["apply"]["skipped"] == "confirm_staging_required", rep["apply"]
            assert rep["deleted"]["count"] == 0, rep["deleted"]
            assert (paths.staging / n["ok"]).exists(), "--apply 만으로 지워졌다"

    def t_apply_confirm_deletes_only_eligible():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, data_ok = _staging_tree(td, now)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(paths.root), "--nas-dir", str(paths.nas_full),
                           "--report", str(paths.report), "--no-restic", "--apply",
                           "--confirm-staging", "--now", str(now)])
            assert rc == 0
            rep = json.loads(Path(paths.report).read_text(encoding="utf-8"))
            assert rep["deleted"]["count"] == 1, rep["deleted"]
            assert rep["deleted"]["names"] == [n["ok"]], rep["deleted"]
            assert rep["deleted"]["bytes"] == len(data_ok)
            assert not (paths.staging / n["ok"]).exists(), "자격 tar 가 남았다"
            for k in ("recent", "mis", "nochk", "nassz"):
                assert (paths.staging / n[k]).exists(), "지워지면 안 되는 파일이 지워졌다: " + k
            assert paths.actions.exists()
            rows = [json.loads(x) for x in paths.actions.read_text(encoding="utf-8").splitlines() if x.strip()]
            assert len(rows) == 1 and rows[0]["name"] == n["ok"] and rows[0]["action"] == "delete_staging"

    def t_sha_cache_avoids_rehash():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            calls = {"n": 0}

            def counting_hash(p):
                calls["n"] += 1
                return sha256_file(p)

            cache = {}
            rep1, cache1, ch1 = collect(now, paths, sha_cache=cache, hash_fn=counting_hash, with_restic=False)
            first_calls = calls["n"]
            assert first_calls == 3, first_calls  # 24h 경과 & checksum 기록 있는 3개(ok·mis·nassz)만 계산
            assert ch1 is True
            rep2, cache2, ch2 = collect(now, paths, sha_cache=cache1, hash_fn=counting_hash, with_restic=False)
            assert calls["n"] == first_calls, "캐시가 있는데 다시 해시했다"
            assert ch2 is False
            st1 = {e["name"]: e["status"] for e in rep1["sections"]["staging"]["entries"]}
            st2 = {e["name"]: e["status"] for e in rep2["sections"]["staging"]["entries"]}
            assert st1 == st2, (st1, st2)
            assert rep2["sections"]["staging"]["sha_cache_hits"] >= 1

    def t_verify_sha_before_24h_but_still_pending():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            rep, cache, _ = collect(now, paths, verify_sha=True, with_restic=False)
            ent = {e["name"]: e for e in rep["sections"]["staging"]["entries"]}
            assert ent[n["recent"]]["status"] == "pending_age", ent[n["recent"]]
            assert ent[n["recent"]]["sha_match"] is True, ent[n["recent"]]
            assert ent[n["recent"]]["sha_state"] == "computed"
            # 자격은 여전히 24h 경과분만
            assert rep["sections"]["staging"]["counts"]["eligible"] == 1

    def t_symlink_and_dir_ignored():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            outside = Path(td) / "outside_target.tar.gz"
            _mk(outside, b"outside", now - 30 * 3600)
            link = paths.staging / "hermes_full_link.tar.gz"
            os.symlink(outside, link)
            (paths.staging / "subdir.tar.gz").mkdir()
            rep, _, _ = collect(now, paths, with_restic=False)
            ent = {e["name"]: e for e in rep["sections"]["staging"]["entries"]}
            assert ent["hermes_full_link.tar.gz"]["status"] == "ignored_nonfile"
            assert ent["subdir.tar.gz"]["status"] == "ignored_nonfile"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(paths.root), "--nas-dir", str(paths.nas_full),
                           "--report", str(paths.report), "--no-restic", "--apply",
                           "--confirm-staging", "--now", str(now)])
            assert rc == 0
            assert link.exists() and outside.exists(), "심볼릭링크/대상이 지워졌다"
            assert (paths.staging / "subdir.tar.gz").is_dir()

    def t_backup_lock_blocks_apply():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            paths.lock_file.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(paths.lock_file), os.O_RDWR | os.O_CREAT)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                assert backup_lock_held(paths.lock_file) is True
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main(["--root", str(paths.root), "--nas-dir", str(paths.nas_full),
                               "--report", str(paths.report), "--no-restic", "--apply",
                               "--confirm-staging", "--now", str(now)])
                assert rc == 0
                rep = json.loads(Path(paths.report).read_text(encoding="utf-8"))
                assert rep["apply"]["skipped"] == "backup_lock_held", rep["apply"]
                assert (paths.staging / n["ok"]).exists(), "백업 잠금 중에 지워졌다"
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)
            assert backup_lock_held(paths.lock_file) is False

    def t_restic_parse():
        sample = json.dumps([{
            "host": "h", "paths": ["/a"], "keep": [{"short_id": "aaaa1111"}], "remove": None},
            {"host": "h", "paths": ["/a", "/b"], "keep": None,
             "remove": [{"short_id": "bbbb2222"}, {"short_id": "cccc3333"}]}])
        fj = parse_forget_json(sample)
        assert fj["keep_n"] == 1 and fj["remove_n"] == 2 and fj["groups"] == 2, fj
        assert fj["remove_ids"] == ["bbbb2222", "cccc3333"]
        text = ("4 snapshots would be removed, running prune dry run\n"
                "to repack:            77 blobs / 831.737 KiB\n"
                "this removes:         63 blobs / 761.700 KiB\n"
                "to delete:            32 blobs / 6.200 GiB\n"
                "total prune:          95 blobs / 6.201 GiB\n"
                "remaining:         11811 blobs / 159.424 MiB\n"
                "unused size after prune: 2.437 MiB (1.53% of remaining size)\n")
        pj = parse_prune_text(text)
        assert pj["snapshots_would_remove"] == 4, pj
        assert pj["to_delete_bytes"] == int(round(6.2 * 1024 ** 3))
        assert pj["total_prune_bytes"] == int(round(6.201 * 1024 ** 3))
        assert pj["to_repack_bytes"] == int(round(831.737 * 1024))
        assert pj["remaining_bytes"] == int(round(159.424 * 1024 ** 2))
        assert abs(pj["unused_after_prune_bytes"] - int(round(2.437 * 1024 ** 2))) <= 2
        assert parse_size_token("0 B") == 0
        assert parse_size_token("nope") is None
        assert parse_forget_json("not json")["error"]

    def t_restic_analysis_with_fake_runner():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            root = Path(td) / "h"
            repo = root / "state" / "restic_repo"
            (repo / "locks").mkdir(parents=True)
            (repo / "data" / "00").mkdir(parents=True)
            (repo / "data" / "00" / "pack1").write_bytes(b"x" * 100)
            key = root / "state" / ".restic_key"
            key.write_text("pw\n")
            rbin = Path(td) / "restic"
            rbin.write_text("#!/bin/sh\n")

            def fake_run(cmd, env=None, timeout=90):
                if "snapshots" in cmd:
                    return {"rc": 0, "out": json.dumps([{"time": "2026-12-30T03:30:27+09:00"}]), "err": ""}
                if "forget" in cmd and "--group-by" not in cmd:
                    return {"rc": 0, "out": json.dumps([{"host": "h", "paths": ["/a"], "keep": [{"short_id": "a"}], "remove": None}]), "err": ""}
                if "forget" in cmd and "--group-by" in cmd:
                    return {"rc": 0, "out": "4 snapshots would be removed\n to delete: 32 blobs / 6.200 GiB\ntotal prune: 95 blobs / 6.201 GiB\n", "err": ""}
                if "prune" in cmd:
                    return {"rc": 0, "out": "to delete: 0 blobs / 6.200 GiB\ntotal prune: 0 blobs / 6.200 GiB\nremaining: 11906 blobs / 160.358 MiB\n", "err": ""}
                return {"rc": 1, "out": "", "err": "unexpected"}
            paths = GuardPaths(root=root, restic_bin=rbin, restic_repo=repo, restic_key=key)
            rs = analyse_restic(now, paths, run_fn=fake_run)
            assert rs["status"] == "ok", rs
            assert rs["snapshots"] == 1
            assert rs["repo_bytes"] == 100
            assert rs["forget_default_group"]["remove_n"] == 0
            assert rs["forget_host_group_prune"]["snapshots_would_remove"] == 4
            assert rs["expected_reclaim_bytes"] == int(round(6.2 * 1024 ** 3))
            assert rs["expected_reclaim_with_host_group_bytes"] == int(round(6.201 * 1024 ** 3))
            # 잠금 파일이 있으면 건너뛴다
            (repo / "locks" / "lock1").write_text("x")
            assert analyse_restic(now, paths, run_fn=fake_run)["status"] == "busy_lock"

    def t_archive_scan():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            root = Path(td) / "tmp_ttl_48h"
            old_t = now - 100 * 86400
            new_t = now - 3 * 86400
            _mk(root / "2026-12" / "olddir" / "a.bin", b"a" * 1000, old_t)
            _mk(root / "2026-12" / "olddir" / "b.bin", b"b" * 500, old_t)
            _mk(root / "2026-12" / "mixdir" / "oldfile.bin", b"c" * 300, old_t)
            _mk(root / "2026-12" / "mixdir" / "newfile.bin", b"d" * 2000, new_t)
            _mk(root / "2026-12" / "plain.bin", b"e" * 100, new_t)
            ar = scan_archive_ttl(root, 90, now)
            assert ar["total_files"] == 5 and ar["total_bytes"] == 3900, ar
            assert ar["entries"] == 3
            assert ar["old_files"]["count"] == 3 and ar["old_files"]["bytes"] == 1800, ar["old_files"]
            assert ar["old_entries_count"] == 1 and ar["old_entries_bytes"] == 1500, ar["old_entries"]
            assert ar["top_entries"][0]["name"] == "mixdir"
            assert ar["next_eligible_entry"]["name"] == "mixdir"
            assert ar["old_files"]["oldest_path"].endswith(
                ("olddir/a.bin", "olddir/b.bin", "mixdir/oldfile.bin")), ar["old_files"]["oldest_path"]

    def t_cache_tmp_scan():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            cache = Path(td) / "cache"
            tmp = Path(td) / "tmp"
            _mk(cache / "sub" / "old1", b"x" * 1000, now - 10 * 86400)
            _mk(cache / "sub" / "new1", b"y" * 500, now - 1 * 86400)
            os.symlink(cache / "sub" / "old1", cache / "link1")
            _mk(tmp / "recent", b"z" * 700, now - 2 * 86400)
            c = scan_old_files(cache, 7, now)
            t = scan_old_files(tmp, 7, now)
            assert c["total_files"] == 2 and c["total_bytes"] == 1500, c
            assert c["old_files"] == 1 and c["old_bytes"] == 1000, c
            assert t["old_files"] == 0 and t["total_files"] == 1, t
            missing = scan_old_files(Path(td) / "nope", 7, now)
            assert missing["exists"] is False and missing["total_files"] == 0

    def t_report_and_summary():
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, data_ok = _staging_tree(td, now)
            _mk(paths.cache / "c1", b"q" * 4096, now - 9 * 86400)
            _mk(paths.tmp / "t1", b"q" * 10, now - 9 * 86400)
            rep, _cache, _ = collect(now, paths, with_restic=False)
            lines = rep["summary"]
            assert len(lines) == 5, lines
            assert all(isinstance(x, str) and x for x in lines)
            assert "dry-run" in lines[0] and "① staging" in lines[1] and "② restic" in lines[2]
            assert "③ _archive/tmp_ttl_48h" in lines[3] and "④ cache" in lines[4]
            json.dumps(rep, ensure_ascii=False)
            for k in ("schema", "generated_at", "mode", "deleted", "sections", "totals", "summary"):
                assert k in rep, k
            by = rep["totals"]["by_section"]
            assert by["staging_eligible"] == len(data_ok), by
            assert by["cache_7d"] == 4096 and by["tmp_7d"] == 10, by
            assert rep["totals"]["expected_reclaim_now_bytes"] == sum(by.values())
            assert rep["totals"]["pending_staging_bytes"] == len(b"recent-archive-data")
            # --json 출력이 순수 JSON 인지
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--root", str(paths.root), "--nas-dir", str(paths.nas_full),
                           "--report", str(paths.report), "--no-restic", "--json", "--now", str(now)])
            assert rc == 0
            doc = json.loads(buf.getvalue())
            assert doc["schema"] == SCHEMA
            # 리포트 파일이 실제로 쓰였는지
            disk = json.loads(Path(paths.report).read_text(encoding="utf-8"))
            assert disk["schema"] == SCHEMA

    def t_apply_staging_guards():
        # 유효하지 않은 이름/경로는 apply_staging 이 그대로 거른다
        with tempfile.TemporaryDirectory() as td:
            now = time.time()
            paths, n, _ = _staging_tree(td, now)
            bogus = [{"name": "../outside.tar.gz", "bytes": 1, "mtime_ns": 0},
                     {"name": "notatar.txt", "bytes": 1, "mtime_ns": 0},
                     {"name": n["ok"], "bytes": 999999, "mtime_ns": 0}]  # 크기 불일치
            out = apply_staging(bogus, paths, now)
            assert out == [], out
            assert (paths.staging / n["ok"]).exists()

    for nm, fn in (
        ("flag_off_immediate_stop", t_flag_off_immediate_stop),
        ("flag_default_on", t_flag_default_on),
        ("staging_classify_dryrun_only", t_staging_classify_dryrun_only),
        ("apply_without_confirm_noop", t_apply_without_confirm_noop),
        ("apply_confirm_deletes_only_eligible", t_apply_confirm_deletes_only_eligible),
        ("sha_cache_avoids_rehash", t_sha_cache_avoids_rehash),
        ("verify_sha_before_24h_still_pending", t_verify_sha_before_24h_but_still_pending),
        ("symlink_and_dir_ignored", t_symlink_and_dir_ignored),
        ("backup_lock_blocks_apply", t_backup_lock_blocks_apply),
        ("restic_parse", t_restic_parse),
        ("restic_analysis_fake_runner", t_restic_analysis_with_fake_runner),
        ("archive_scan", t_archive_scan),
        ("cache_tmp_scan", t_cache_tmp_scan),
        ("report_and_summary", t_report_and_summary),
        ("apply_staging_guards", t_apply_staging_guards),
    ):
        run(nm, fn)

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    if _prev_nice is None:
        os.environ.pop("RETENTION_GUARD_NICE", None)
    else:
        os.environ["RETENTION_GUARD_NICE"] = _prev_nice
    for nm, ok, err in results:
        print("%s %s%s" % ("PASS" if ok else "FAIL", nm, (" — " + err) if err else ""))
    print("SELFTEST_%s passed=%d/%d" % ("OK" if passed == total else "FAIL", passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
