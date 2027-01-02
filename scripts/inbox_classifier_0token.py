#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""inbox_classifier_0token.py — 15분 0토큰 받은함 청소·분류기 (무삭제 · 신규 DB 0 · AI 호출 0)

하는 일
  NAS 제미나이_함·코덱스_함의 패치(.patch)·신규 스크립트(.py)와
  로컬 CODEPACK_NEEDED_NOW*.json 후보를 already_live / test_or_ref / needs_apply / drift 로 분류하고,
  ticket_dedup_merge.find_clusters(읽기 전용)의 중복 티켓 후보를 실어
  ~/.hermes/metrics/INBOX_STATUS_BOARD.json 보드를 원자적으로(tmp→fsync→os.replace) 갱신한다.

재사용한 기존 부품 (새로 짜지 않음)
  · zr_modules.core_kit.atomic_write_text   : tmp→fsync→os.replace 원자 저장
  · ~/.hermes/state/n100_asset_registry.json : auto_inventory_scan.py 산출 — 파일명→라이브 경로/태그
  · ticket_dedup_merge.find_clusters()       : 중복 티켓 후보(읽기 전용, queue.db mode=ro)
  · ~/.hermes/state/patch_intake_seen.json   : 드라이브 수거 인테이크 원장(참고 표시)
  · cron_rc_wrap.py                          : 크론 rc 래퍼(크론 1줄에서 사용)

분류 기준
  already_live : ① CODEPACK_NEEDED_NOW*.json 의 already_live=true 표시
                 ② 패치 역검증 `patch -R --dry-run --batch --fuzz=0` 통과(이미 라이브 문면)
                 ③ 받은함 .py 와 라이브 같은 이름 파일 sha256 완전 일치
  drift        : 대상 파일이 라이브에 존재하나 역검증 실패(문면 불일치) · sha256 불일치 ·
                 CODEPACK live_sha 가 base_sha 와 다름(라이브가 기준에서 변함)
  needs_apply  : 미반영 신규 후보 — 라이브 대상 없음 · 역검증에서 'Unreversed patch detected'
                 (정방향 적용 가능 = 아직 미적용) · CODEPACK READY + base_sha 일치
  (별도) duplicate_ticket_candidates : 대기/진행중 티켓 제목 유사 클러스터 — 표시만, 자동 마감·삭제 금지

안전장치
  · 삭제(rm/unlink) 0 · queue.db 쓰기 0 · systemctl restart 0 · 신규 DB 0 · LLM 호출 0
  · 패치 역검증은 `--dry-run` 만 사용. 상대경로 패치는 /dev/shm 아래 임시 복사본에서만 검증
    (라이브 파일 무변경). 절대경로 패치는 `-d /` + `--dry-run` 읽기만.
  · 롤백(1초): INBOX_CLASSIFIER_V1=0 → "SKIP (disabled)" 출력 후 exit 0
  · 시험·기준 필터(270101 INBOX_TEST_FILTER_V1, 기본 ON): 라이브 대상이 없는 받은함 .py 중
    파일명이 시험·기준 패턴(negative_tests 포함 · test_ 시작 · _live_base 포함 · check.py ·
    숫자-verify-*.py)이면 needs_apply 대신 test_or_ref 로 분리(무삭제·분류만). 롤백: INBOX_TEST_FILTER_V1=0
  · 캐시(증분): ~/.hermes/metrics/inbox_classifier_cache.json — (mtime_ns,size) 서명 + 라이브 대상 서명
  · 크론: */15 * * * * flock -n /tmp/inbox_classifier_0token.lock nice -n 19 ... cron_rc_wrap.py ...
    크론 백업: ~/.hermes/backups/pickle_3/270101_crontab_before_inbox_clf.txt

사용법
  python3 inbox_classifier_0token.py             # 본 실행(보드·캐시 갱신 + 로그 1줄)
  python3 inbox_classifier_0token.py --json      # 본 실행 + 요약 JSON stdout
  python3 inbox_classifier_0token.py --dry-run   # 쓰기 0: 계산만 하고 요약 JSON 출력
  INBOX_CLASSIFIER_V1=0 python3 inbox_classifier_0token.py   # SKIP (disabled), rc=0
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ── 경로 (정본) ────────────────────────────────────────────────────────────
HOME = os.path.expanduser("~")
HERMES = Path(HOME) / ".hermes"
METRICS_DIR = HERMES / "metrics"
BOARD_PATH = METRICS_DIR / "INBOX_STATUS_BOARD.json"
CACHE_PATH = METRICS_DIR / "inbox_classifier_cache.json"
LOG_PATH = HERMES / "logs" / "inbox_classifier_0token.log"
STATE_DIR = HERMES / "state"
REGISTRY_PATH = STATE_DIR / "n100_asset_registry.json"
INTAKE_SEEN_PATH = STATE_DIR / "patch_intake_seen.json"
DRIVE_LOG = HERMES / "logs" / "drive_box_0token_sync.log"
INBOX_DIRS = [
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함",  # 270102 unified dual-read (rollback: remove line)
]
# CODEPACK_NEEDED_NOW / IMMUNE: 브리프 경로(metrics)와 실제 경로(state) 둘 다 확인
CODEPACK_SOURCES = [
    ("NOW", [METRICS_DIR / "CODEPACK_NEEDED_NOW.json", STATE_DIR / "CODEPACK_NEEDED_NOW.json"]),
    ("IMMUNE", [METRICS_DIR / "CODEPACK_NEEDED_IMMUNE.json",
                STATE_DIR / "CODEPACK_NEEDED_IMMUNE.json",
                STATE_DIR / "CODEPACK_NEEDED_NOW_IMMUNE.json"]),
]
SANDBOX_ROOT = Path("/dev/shm/hermes_inbox_clf")
ENV_FLAG = "INBOX_CLASSIFIER_V1"
RECENT_SEC = 7 * 86400
LOG_WARN_BYTES = int(os.environ.get("INBOX_CLF_LOG_WARN_BYTES", str(4 * 1024 * 1024)))  # 4 MiB
PATCH_MAX_TARGET_BYTES = 4 * 1024 * 1024
PATCH_MAX_TOTAL_BYTES = 32 * 1024 * 1024
RELEVANT_EXTS = (".patch", ".zip", ".md", ".py")

# 공용 원자적 쓰기 헬퍼 재사용 (없으면 동일 규약 폴백: tmp→fsync→os.replace)
try:
    _sd = str(HERMES / "scripts")
    if _sd not in sys.path:
        sys.path.insert(0, _sd)
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text
except Exception:  # pragma: no cover
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding=encoding) as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return str(path)


def _enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def _sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _log_append(lines):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            for ln in lines:
                fh.write(ln.rstrip("\n") + "\n")
    except OSError:
        pass


# ── 캐시 (증분: mtime_ns + size 서명) ───────────────────────────────────────
class _Cache:
    def __init__(self, path: Path):
        self.path = path
        raw = _read_json(path, default={}) or {}
        self.entries = raw.get("entries") if isinstance(raw.get("entries"), dict) else {}
        self.alert_state = raw.get("alert_state") if isinstance(raw.get("alert_state"), dict) else {}
        self.new_entries = {}
        self.hit = 0
        self.miss = 0

    def lookup(self, key, sig):
        e = self.entries.get(key)
        if isinstance(e, dict) and e.get("sig") == sig and isinstance(e.get("r"), dict):
            return e["r"]
        return None

    def store(self, key, sig, result):
        self.new_entries[key] = {"sig": sig, "r": result}

    def mark_hit(self, key, sig, result):
        self.new_entries[key] = {"sig": sig, "r": result}
        self.hit += 1

    def mark_miss(self):
        self.miss += 1


# ── 라이브 경로 해석 (auto_inventory_scan 레지스트리 활용) ─────────────────
def _resolve_target(raw, reg_by_name):
    """패치/파일 이름 → 라이브 실제 파일 경로(없으면 None). 읽기 전용(isfile)만."""
    if not raw or raw == "/dev/null":
        return None
    r = raw.strip().replace("\\", "/")
    if r.startswith("./"):
        r = r[2:]
    base = os.path.basename(r)
    cands = []
    if r.startswith("/"):
        cands.append(r)
    else:
        if r.startswith(".hermes/"):
            cands.append(os.path.join(HOME, r))
        cands.append(str(HERMES / r))
        cands.append(os.path.join(HOME, r))
        cands.append(str(HERMES / "scripts" / r))
        cands.append(str(HERMES / "scripts" / base))
        for e in reg_by_name.get(base, []):
            if e.get("kind") == "script_py":
                cands.append(str(HERMES / "scripts" / base))
            elif e.get("kind") == "state_json":
                cands.append(str(HERMES / "state" / base))
        if base.endswith("_LIVE_BASE.py"):
            stem = base[: -len("_LIVE_BASE.py")] + ".py"
            cands.append(str(HERMES / "scripts" / stem))
            for e in reg_by_name.get(stem, []):
                if e.get("kind") == "script_py":
                    cands.append(str(HERMES / "scripts" / stem))
    seen = set()
    for c in cands:
        c = os.path.normpath(c)
        if c in seen:
            continue
        seen.add(c)
        try:
            if os.path.isfile(c):
                return c
        except OSError:
            continue
    return None


def _parse_patch_targets(text: str):
    out = []
    for m in re.finditer(r"^(?:---|\+\+\+)\s+([^\t\n]+)", text, re.M):
        h = m.group(1).strip().split("\t")[0].strip()
        if not h or h == "/dev/null":
            continue
        if h.startswith("a/") or h.startswith("b/"):
            h = h[2:]
        if h not in out:
            out.append(h)
    return out


def _judge_patch_dryrun(rc: int, out: str):
    """patch -R --dry-run 출력 해석 → (status, basis, detail).

    - 역방향(-R)이 깨끗이 통과(rc=0, Unreversed 없음, FAILED/ignored 없음) → already_live
    - 'Unreversed patch detected! Ignoring -R.' 는 패치가 역방향으로 안 맞아서 패치가 정방향으로 전환한 것.
      그 정방향 dry-run 이 깨끗이 통과(rc=0)면 '아직 미적용' → needs_apply.
      정방향도 FAILED(또는 rc!=0)면 문면이 기준에서 벗어난 것 → drift.
    """
    o = out or ""
    flat = " ".join(o.split())
    unrev = ("Unreversed patch detected" in o) or ("Ignoring -R" in o)
    bad = any(k in o for k in ("FAILED", "hunks ignored", "hunk ignored",
                               "can't find file", "Skipping patch", "CANNOT"))
    msgs = [m.strip() for m in re.findall(
        r"[^\n]*(?:FAILED|hunks? ignored|Unreversed patch detected)[^\n]*", o)]
    detail = " | ".join(msgs[:3])[:240] if msgs else flat[-200:]
    if rc == 0 and not unrev and not bad:
        return "already_live", "reverse_patch_dry_run_ok", detail or "checking ok"
    if unrev and rc == 0 and not bad:
        return "needs_apply", "reverse_check_unreversed_forward_applicable", detail or flat[-200:]
    if unrev:
        return "drift", "reverse_unreversed_and_forward_failed", detail
    return "drift", "reverse_patch_mismatch", detail


def _run_patch_reverse_dryrun(patch_path: str, workdir: str):
    """`patch -R --dry-run --batch --fuzz=0 -p1` — 오직 dry-run만. 반환 (rc, out)."""
    cmd = ["patch", "-R", "--dry-run", "--batch", "--fuzz=0", "-p1", "-d", workdir, "-i", patch_path]
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=15, env=env)
        return res.returncode, (res.stdout or "") + (res.stderr or "")
    except Exception as e:  # pragma: no cover
        return 99, "ERR %s: %s" % (type(e).__name__, e)


def _classify_patch(box, name, path, mtime_ns, size, sig, cache, reg_by_name, intake_seen):
    key = "patch:%s:%s" % (box, name)
    cached = cache.lookup(key, sig)
    if isinstance(cached, dict):
        # 캐시 적중 전제: 패치 파일 불변 + 라이브 대상 경로·서명 불변
        ok = True
        for t, real in cached.get("resolved_pairs") or []:
            now_real = _resolve_target(t, reg_by_name)
            if now_real != real:
                ok = False
                break
            if real:
                try:
                    st = os.stat(real)
                except OSError:
                    ok = False
                    break
                if [st.st_mtime_ns, st.st_size] != (cached.get("live_sigs") or {}).get(real):
                    ok = False
                    break
        if ok:
            r = dict(cached)
            r["cache"] = "hit"
            r["intake_seen"] = name in intake_seen
            cache.mark_hit(key, sig, cached)
            return r
    cache.mark_miss()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as e:
        r = {"kind": "patch", "box": box, "name": name, "path": path, "mtime": _iso(mtime_ns / 1e9),
             "size": size, "status": "needs_apply", "basis": "unreadable_patch:%s" % type(e).__name__,
             "targets_total": 0, "targets_resolved": 0, "targets": [], "detail": "",
             "resolved_pairs": [], "live_sigs": {}, "reverse_rc": None,
             "intake_seen": name in intake_seen, "cache": "miss"}
        cache.store(key, sig, {k: v for k, v in r.items() if k not in ("cache", "intake_seen")})
        return r

    targets = _parse_patch_targets(text)
    resolved = [(t, _resolve_target(t, reg_by_name)) for t in targets]
    n_res = sum(1 for _, real in resolved if real)
    live_sigs = {}
    for _, real in resolved:
        if real:
            try:
                st = os.stat(real)
                live_sigs[real] = [st.st_mtime_ns, st.st_size]
            except OSError:
                pass
    r = {"kind": "patch", "box": box, "name": name, "path": path, "mtime": _iso(mtime_ns / 1e9),
         "size": size, "targets_total": len(targets), "targets_resolved": n_res,
         "targets": targets[:12], "resolved_pairs": [[t, real] for t, real in resolved],
         "live_sigs": live_sigs, "reverse_rc": None, "detail": ""}

    if not targets:
        r.update(status="needs_apply", basis="unparsed_or_empty_patch")
    elif n_res == 0:
        r.update(status="needs_apply", basis="no_live_target")
    else:
        abs_targets = [t for t, real in resolved if real and t.startswith("/")]
        if abs_targets and len(abs_targets) == n_res:
            # 절대경로 패치: 라이브 절대경로 그대로 dry-run (읽기 전용)
            rc, out = _run_patch_reverse_dryrun(path, "/")
            st_, basis, detail = _judge_patch_dryrun(rc, out)
            r.update(status=st_, basis=basis, detail=detail, reverse_rc=rc)
        elif abs_targets:
            r.update(status="drift", basis="mixed_abs_rel_paths_unverified",
                     detail="resolved %d/%d (abs %d)" % (n_res, len(targets), len(abs_targets)))
        else:
            # 상대경로 패치: /dev/shm 임시 복사본 sandbox 에서만 역검증 (라이브 무변경 · 무삭제)
            h = hashlib.sha1(("%s|%s|%s" % (box, name, sig)).encode("utf-8")).hexdigest()[:16]
            sb = SANDBOX_ROOT / h
            copied = 0
            total_bytes = 0
            skip_heavy = False
            try:
                for t, real in resolved:
                    if not real:
                        continue
                    sz = os.path.getsize(real)
                    if sz > PATCH_MAX_TARGET_BYTES or total_bytes + sz > PATCH_MAX_TOTAL_BYTES:
                        skip_heavy = True
                        continue
                    dst = sb / t
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    with open(real, "rb") as src_fh, open(dst, "wb") as dst_fh:
                        while True:
                            b = src_fh.read(65536)
                            if not b:
                                break
                            dst_fh.write(b)
                    copied += 1
                    total_bytes += sz
            except OSError as e:
                r.update(status="drift", basis="sandbox_copy_failed:%s" % type(e).__name__)
                cache.store(key, sig, {k: v for k, v in r.items() if k not in ("cache", "intake_seen")})
                r["intake_seen"] = name in intake_seen
                r["cache"] = "miss"
                return r
            if copied == 0:
                r.update(status="needs_apply", basis="no_live_target_copyable")
            else:
                rc, out = _run_patch_reverse_dryrun(path, str(sb))
                st_, basis, detail = _judge_patch_dryrun(rc, out)
                if st_ == "drift" and n_res < len(targets):
                    basis = "partial_targets_mismatch(%d/%d)" % (n_res, len(targets))
                if skip_heavy:
                    detail = (detail + " | heavy_target_skipped").strip()
                r.update(status=st_, basis=basis, detail=detail, reverse_rc=rc)

    stored = {k: v for k, v in r.items() if k not in ("cache", "intake_seen")}
    cache.store(key, sig, stored)
    r["intake_seen"] = name in intake_seen
    r["cache"] = "miss"
    return r


# ── 270101 INBOX_TEST_FILTER_V1: 받은함 .py 중 시험·기준 파일을 needs_apply 에서 분리 ──
TEST_FILTER_ENV = "INBOX_TEST_FILTER_V1"
TEST_FILTER_OFF = ("0", "false", "off", "no")
_TEST_OR_REF_EXACT = ("check.py",)


def _test_filter_enabled() -> bool:
    return os.environ.get(TEST_FILTER_ENV, "1").strip().lower() not in TEST_FILTER_OFF


def _test_or_ref_reason(name):
    """파일명이 시험·기준 패턴이면 사유(문자열), 아니면 None. 라이브 대상이 없을 때만 쓴다."""
    ln = str(name or "").strip().lower()
    if not ln.endswith(".py"):
        return None
    if "negative_tests" in ln:
        return "negative_tests"
    if ln.startswith("test_"):
        return "test_prefix"
    if "_live_base" in ln:
        return "live_base_ref"
    if ln in _TEST_OR_REF_EXACT:
        return "check_py"
    if re.match(r"^\d+-verify-", ln):
        return "numbered_verify"
    return None


def _classify_inbox_py(box, name, path, mtime_ns, size, cache, reg_by_name, intake_seen):
    """받은함 .py — 라이브 같은 이름 파일과 sha256 비교."""
    live = _resolve_target(name, reg_by_name)
    live_sig = [0, 0]
    if live:
        try:
            st = os.stat(live)
            live_sig = [st.st_mtime_ns, st.st_size]
        except OSError:
            pass
    sig = [mtime_ns, size, live or "", live_sig[0], live_sig[1],
           "tf1" if _test_filter_enabled() else "tf0"]
    key = "py:%s:%s" % (box, name)
    cached = cache.lookup(key, sig)
    if isinstance(cached, dict):
        r = dict(cached)
        r["cache"] = "hit"
        r["intake_seen"] = name in intake_seen
        cache.mark_hit(key, sig, cached)
        return r
    cache.mark_miss()
    try:
        inbox_sha = _sha256_file(path)
    except OSError as e:
        r = {"kind": "inbox_py", "box": box, "name": name, "path": path, "mtime": _iso(mtime_ns / 1e9),
             "size": size, "status": "needs_apply", "basis": "unreadable_py:%s" % type(e).__name__,
             "live_path": live, "inbox_sha8": None, "live_sha8": None,
             "intake_seen": name in intake_seen, "cache": "miss"}
        cache.store(key, sig, {k: v for k, v in r.items() if k not in ("cache", "intake_seen")})
        return r
    r = {"kind": "inbox_py", "box": box, "name": name, "path": path, "mtime": _iso(mtime_ns / 1e9),
         "size": size, "live_path": live, "inbox_sha8": inbox_sha[:8], "live_sha8": None}
    if not live:
        _tr = _test_or_ref_reason(name) if _test_filter_enabled() else None
        if _tr:
            r.update(status="test_or_ref", basis="test_or_ref_name:%s" % _tr)
        else:
            r.update(status="needs_apply", basis="no_live_file_with_same_name")
    else:
        try:
            live_sha = _sha256_file(live)
        except OSError:
            live_sha = ""
        r["live_sha8"] = live_sha[:8] if live_sha else None
        if live_sha and live_sha == inbox_sha:
            r.update(status="already_live", basis="sha256_match_live_file")
        elif live_sha:
            r.update(status="drift", basis="sha256_differs_live_file")
        else:
            r.update(status="needs_apply", basis="live_file_unreadable")
    stored = {k: v for k, v in r.items() if k not in ("cache", "intake_seen")}
    cache.store(key, sig, stored)
    r["intake_seen"] = name in intake_seen
    r["cache"] = "miss"
    return r


def _classify_codepack(src_tag, json_path: Path, cache):
    """CODEPACK_NEEDED_NOW*.json top3 → already_live / needs_apply / drift."""
    items = []
    try:
        st_j = os.stat(json_path)
    except OSError:
        return items, {"source": src_tag, "path": str(json_path), "present": False}
    data = _read_json(json_path, default=None)
    if not isinstance(data, dict):
        return items, {"source": src_tag, "path": str(json_path), "present": True, "error": "invalid_json"}
    top = data.get("top3") if isinstance(data.get("top3"), list) else []
    meta = {"source": src_tag, "path": str(json_path), "present": True,
            "updated_at": data.get("updated_at"), "rollback_env": data.get("rollback_env"),
            "items": len(top)}
    for it in top:
        if not isinstance(it, dict):
            continue
        tid = str(it.get("id") or "")
        patch = it.get("patch") if isinstance(it.get("patch"), dict) else {}
        target = str(patch.get("target_path") or "")
        base_sha = str(patch.get("base_sha") or "")
        live_sha_rep = str(it.get("live_sha") or "")
        flag_live = bool(it.get("already_live"))
        t_exists = bool(target) and os.path.isfile(target)
        t_sig = [0, 0]
        if t_exists:
            try:
                st = os.stat(target)
                t_sig = [st.st_mtime_ns, st.st_size]
            except OSError:
                t_exists = False
        sig = [st_j.st_mtime_ns, st_j.st_size, 1 if t_exists else 0, t_sig[0], t_sig[1], flag_live]
        key = "codepack:%s:%s:%s" % (src_tag, os.path.basename(str(json_path)), tid)
        cached = cache.lookup(key, sig)
        if isinstance(cached, dict):
            r = dict(cached)
            r["cache"] = "hit"
            cache.mark_hit(key, sig, cached)
            items.append(r)
            continue
        cache.mark_miss()
        live_sha_now = _sha256_file(target) if t_exists else ""
        r = {"kind": "codepack_needed", "box": src_tag, "name": "%s:%s" % (src_tag, tid),
             "path": str(json_path), "id": tid, "title": str(it.get("title") or ""),
             "status_field": str(it.get("status") or ""), "claimed_by": str(it.get("claimed_by") or ""),
             "target_path": target, "target_exists": t_exists,
             "reported_already_live": flag_live,
             "base_sha8": base_sha[:8] if base_sha else None,
             "live_sha8_reported": live_sha_rep[:8] if live_sha_rep else None,
             "live_sha8_now": live_sha_now[:8] if live_sha_now else None,
             "sha_matches_reported": (live_sha_now == live_sha_rep) if (t_exists and live_sha_rep) else None}
        if flag_live:
            r.update(status="already_live", basis="codepack_already_live_flag")
        elif t_exists and base_sha and live_sha_now == base_sha:
            r.update(status="needs_apply", basis="ready_and_base_sha_matches_live")
        elif t_exists and base_sha and live_sha_now != base_sha:
            r.update(status="drift", basis="live_sha_differs_from_base_sha")
        elif not t_exists:
            r.update(status="needs_apply", basis="target_missing_on_live")
        else:
            r.update(status="needs_apply", basis="no_base_sha_reference")
        stored = {k: v for k, v in r.items() if k != "cache"}
        cache.store(key, sig, stored)
        r["cache"] = "miss"
        items.append(r)
    return items, meta


def _duplicate_ticket_candidates():
    """ticket_dedup_merge.find_clusters(읽기 전용 · queue.db mode=ro) 재사용 — 표시만."""
    out = []
    err = None
    try:
        import ticket_dedup_merge as tdm  # noqa: E402  (기존 부품 재사용)
        for folder in ("대기", "진행중"):
            d = Path(tdm.Q_ROOT) / folder
            if not d.is_dir():
                continue
            clusters = tdm.find_clusters(d) or []
            for grp in clusters:
                if len(grp) < 2:
                    continue
                rep = grp[0]
                out.append({
                    "folder": folder,
                    "representative": {"id": rep.get("id"), "title": rep.get("title"),
                                       "prio": rep.get("prio"),
                                       "file": os.path.basename(str(rep.get("path") or ""))},
                    "duplicates": [{"id": x.get("id"), "title": x.get("title"), "prio": x.get("prio"),
                                    "file": os.path.basename(str(x.get("path") or ""))} for x in grp[1:]],
                    "count": len(grp) - 1,
                    "display_only": True,
                })
    except Exception as e:  # 부분 실패해도 보드는 쓴다
        err = "%s: %s" % (type(e).__name__, e)
    return out, err


def _scan_inbox_dirs(now_ts, intake_seen):
    """상위 파일 나열(읽기 전용 stat). 반환: (files, dir_meta, scan_summary)."""
    files = []
    dir_meta = []
    recent_by_ext = {}
    recent_total = 0
    total_all = 0
    unseen_recent = []
    for d in INBOX_DIRS:
        box = os.path.basename(d)
        meta = {"box": box, "path": d, "present": False, "files": 0, "recent7d": 0}
        try:
            names = sorted(os.listdir(d))
        except OSError as e:
            meta["error"] = type(e).__name__
            dir_meta.append(meta)
            continue
        meta["present"] = True
        for n in names:
            if n.startswith("."):
                continue
            p = os.path.join(d, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if not os.path.isfile(p):
                continue
            ext = os.path.splitext(n)[1].lower()
            rec = {"box": box, "name": n, "path": p, "ext": ext,
                   "mtime_ns": st.st_mtime_ns, "size": st.st_size,
                   "recent7d": (now_ts - st.st_mtime) <= RECENT_SEC}
            files.append(rec)
            meta["files"] += 1
            total_all += 1
            if rec["recent7d"]:
                meta["recent7d"] += 1
                recent_total += 1
                recent_by_ext[ext or "(none)"] = recent_by_ext.get(ext or "(none)", 0) + 1
                if ext in RELEVANT_EXTS and n not in intake_seen and len(unseen_recent) < 25:
                    unseen_recent.append(n)
        dir_meta.append(meta)
    summary = {"files_total": total_all, "recent7d_total": recent_total,
               "recent7d_by_ext": dict(sorted(recent_by_ext.items(), key=lambda kv: -kv[1])),
               "not_in_intake_seen_recent7d_sample": unseen_recent}
    return files, dir_meta, summary


def _log_alert_state(now_ts, cache, dry_run):
    """drive_box_0token_sync.log 크기 경고(≥4MB). 삭제·잘라내기 금지. 반복 억제."""
    alerts = []
    new_lines = []
    try:
        st = os.stat(DRIVE_LOG)
        size = st.st_size
    except OSError:
        return alerts, new_lines, cache.alert_state
    over = size >= LOG_WARN_BYTES
    prev = cache.alert_state if isinstance(cache.alert_state, dict) else {}
    prev_over = bool(prev.get("log_over"))
    last_logged = int(prev.get("last_logged_size") or 0)
    if over:
        alerts.append({
            "kind": "log_size",
            "path": str(DRIVE_LOG),
            "size_bytes": size,
            "threshold_bytes": LOG_WARN_BYTES,
            "message": "drive_box_0token_sync.log %d bytes ≥ 4MB(%d) — 삭제·잘라내기 금지, 사람이 보관/회전 판단" % (size, LOG_WARN_BYTES),
            "action": "record_only_no_delete",
        })
        # 동일 경고 반복 억제: 처음 넘거나, 마지막 기록보다 1.5배 이상 커졌을 때만 로그 1줄
        if (not prev_over) or (last_logged and size >= int(last_logged * 1.5)) or not last_logged:
            new_lines.append("%s WARN log_size bytes=%d threshold=%d (>=4MB) — 기록만(삭제·잘라내기 0)" % (_iso(now_ts), size, LOG_WARN_BYTES))
            last_logged = size
    else:
        if prev_over:
            new_lines.append("%s INFO log_size bytes=%d threshold=%d — 경고 해소(기록만)" % (_iso(now_ts), size, LOG_WARN_BYTES))
    state = {"log_over": over, "last_logged_size": last_logged, "last_size": size}
    return alerts, new_lines, state


# === COMMON_INBOX_AUDIT_V1 (270103) 공동수거함 단일 입구 관찰 전용 감사 ===
# 롤백: COMMON_INBOX_AUDIT_V1=0 · ENV=0. 차단·이동·삭제 0, 보드에 숫자만 남긴다.
COMMON_INBOX_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"
_COMMON_HEADER_LABELS = ["주제 ID", "작성 시각", "관찰한 사실과 근거", "가설 또는 개선 의견",
                         "기존 연구와의 관계", "예상 실이득과 부작용", "검증 여부", "다음에 필요한 행동"]

def _common_inbox_audit():
    import re as _re
    if os.environ.get("ENV", "1") == "0" or os.environ.get("COMMON_INBOX_AUDIT_V1", "1") == "0":
        return {"enabled": False, "observe_only": True}
    box = Path(os.environ.get("COMMON_INBOX_DIR", COMMON_INBOX_DIR))
    since = float(os.environ.get("COMMON_INBOX_SINCE_EPOCH", "1798815600"))
    name_re = _re.compile(r"^(클로드|제미나이|코덱스|듀엣|Dots|통합|키링|뮤즈)_(OPINION|CRITIQUE|PROPOSAL|RESEARCH|ASK|ORDER|REPLY|REPORT)_.+_[0-9]{6}\.md$")
    total = name_ok = header_ok = 0
    bad_name, bad_header = [], []
    try:
        names = sorted(os.listdir(box))
    except OSError as e:
        return {"enabled": True, "observe_only": True, "present": False, "error": type(e).__name__}
    for name in names:
        if not name.endswith(".md"):
            continue
        fp = box / name
        try:
            if fp.stat().st_mtime < since:
                continue
        except OSError:
            continue
        total += 1
        if name_re.match(name):
            name_ok += 1
        elif len(bad_name) < 10:
            bad_name.append(name)
        try:
            head = fp.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            head = ""
        missing = [lb for lb in _COMMON_HEADER_LABELS if lb not in head]
        if not missing:
            header_ok += 1
        elif len(bad_header) < 10:
            bad_header.append({"file": name, "missing": missing})
    return {"enabled": True, "observe_only": True, "present": True, "dir": str(box),
            "since_epoch": since, "md_total": total, "name_ok": name_ok,
            "name_bad": total - name_ok, "header_ok": header_ok,
            "header_bad": total - header_ok, "bad_name_sample": bad_name,
            "bad_header_sample": bad_header,
            "rollback": "COMMON_INBOX_AUDIT_V1=0"}


def main(argv=None):
    t0 = time.monotonic()
    argv = list(sys.argv[1:] if argv is None else argv)
    want_json = "--json" in argv
    dry_run = "--dry-run" in argv
    dump_board = "--dump-board" in argv

    if not _enabled():
        print("SKIP (disabled)")
        return 0

    now_ts = time.time()
    cache = _Cache(CACHE_PATH)

    # 1) 기존 부품 산출물 재사용 — auto_inventory_scan 레지스트리
    reg = _read_json(REGISTRY_PATH, default=None)
    reg_by_name = {}
    registry_meta = {"path": str(REGISTRY_PATH), "present": isinstance(reg, dict)}
    if isinstance(reg, dict):
        for e in reg.get("entries") or []:
            if isinstance(e, dict) and e.get("name"):
                reg_by_name.setdefault(e["name"], []).append(e)
        try:
            rage = time.time() - os.stat(REGISTRY_PATH).st_mtime
        except OSError:
            rage = None
        registry_meta.update({
            "generated_at": reg.get("generated_at"),
            "age_h": round(rage / 3600.0, 1) if rage is not None else None,
            "total_indexed_files": (reg.get("summary") or {}).get("total_indexed_files"),
            "tags": (reg.get("summary") or {}).get("tags"),
            "used_for": "파일명→라이브 경로 해석 · 태그 참고(읽기 전용)",
        })

    intake_seen_doc = _read_json(INTAKE_SEEN_PATH, default=None)
    intake_seen = set()
    if isinstance(intake_seen_doc, dict) and isinstance(intake_seen_doc.get("seen"), list):
        intake_seen = set(str(x) for x in intake_seen_doc["seen"])

    # 2) 받은함 스캔 (읽기 전용)
    files, dir_meta, scan_summary = _scan_inbox_dirs(now_ts, intake_seen)
    items = []
    for rec in files:
        ext = rec["ext"]
        sig = [rec["mtime_ns"], rec["size"]]
        if ext == ".patch":
            items.append(_classify_patch(rec["box"], rec["name"], rec["path"],
                                         rec["mtime_ns"], rec["size"], sig,
                                         cache, reg_by_name, intake_seen))
        elif ext == ".py" and rec["recent7d"]:
            items.append(_classify_inbox_py(rec["box"], rec["name"], rec["path"],
                                            rec["mtime_ns"], rec["size"], cache,
                                            reg_by_name, intake_seen))

    # 3) CODEPACK_NEEDED_NOW / IMMUNE (로컬 metrics→state 경로 확인)
    codepack_meta = []
    seen_cp = set()
    for src_tag, cands in CODEPACK_SOURCES:
        chosen = None
        for c in cands:
            if os.path.isfile(c):
                chosen = c
                break
        if chosen is None:
            codepack_meta.append({"source": src_tag, "present": False,
                                  "checked": [str(c) for c in cands]})
            continue
        rp = os.path.realpath(str(chosen))
        if rp in seen_cp:
            codepack_meta.append({"source": src_tag, "present": True, "path": str(chosen),
                                  "skipped": "duplicate_path"})
            continue
        seen_cp.add(rp)
        cp_items, cp_meta = _classify_codepack(src_tag, Path(chosen), cache)
        items.extend(cp_items)
        codepack_meta.append(cp_meta)

    # 4) 중복 티켓 후보 (ticket_dedup_merge 재사용 · 표시만)
    dup_candidates, dup_err = _duplicate_ticket_candidates()

    # 5) 로그 크기 경고 (삭제·잘라내기 0, 반복 억제)
    log_alerts, alert_lines, alert_state = _log_alert_state(now_ts, cache, dry_run)

    # 6) 집계
    by_status = {"already_live": 0, "test_or_ref": 0, "needs_apply": 0, "drift": 0}
    by_kind = {}
    for it in items:
        st = it.get("status") if it.get("status") in by_status else "needs_apply"
        by_status[st] += 1
        k = it.get("kind") or "other"
        kd = by_kind.setdefault(k, {"total": 0, "already_live": 0, "test_or_ref": 0, "needs_apply": 0, "drift": 0})
        kd["total"] += 1
        kd[st] += 1

    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    board = {
        "schema": "INBOX_STATUS_BOARD_V1",
        "title": "15분 0토큰 받은함 청소·분류 보드 (무삭제·무토큰)",
        "generated_at": _now_iso(),
        "elapsed_ms": elapsed_ms,
        "delete_policy": "delete=0 (rm/삭제/queue.db쓰기/systemctl restart 0 · 신규 DB 0 · AI 호출 0)",
        "rollback": "INBOX_CLASSIFIER_V1=0 → SKIP (disabled), exit 0",
        "sources": {
            "inbox_dirs": dir_meta,
            "codepack_files": codepack_meta,
            "drive_sync_log": ({"path": str(DRIVE_LOG), "size_bytes": log_alerts[0]["size_bytes"],
                                "threshold_bytes": LOG_WARN_BYTES} if log_alerts else
                               {"path": str(DRIVE_LOG), "size_bytes": (os.path.getsize(DRIVE_LOG)
                                if os.path.isfile(DRIVE_LOG) else None), "threshold_bytes": LOG_WARN_BYTES}),
            "asset_registry": registry_meta,
            "intake_seen": {"path": str(INTAKE_SEEN_PATH), "seen": len(intake_seen)},
            "dup_engine": "ticket_dedup_merge.find_clusters() (읽기 전용, queue.db mode=ro)",
        },
        "summary": {
            "items_total": len(items),
            "already_live": by_status["already_live"],
            "test_or_ref": by_status["test_or_ref"],
            "needs_apply": by_status["needs_apply"],
            "drift": by_status["drift"],
            "by_kind": by_kind,
            "duplicate_ticket_candidates": len(dup_candidates),
            "duplicate_ticket_candidates_error": dup_err,
            "log_alerts": len(log_alerts),
            "inbox_files": scan_summary,
            "cache": {"hit": cache.hit, "miss": cache.miss, "entries": len(cache.new_entries)},
        },
        "items": items,
        "duplicate_ticket_candidates": dup_candidates,
        "log_alerts": log_alerts,
        "common_inbox_audit": _common_inbox_audit(),
    }

    ts = _now_iso()
    summary_line = ("%s %s el=%sms items=%d al=%d tr=%d na=%d dr=%d dup=%d alerts=%d hit=%d miss=%d files=%d recent7d=%d" % (
        ts, "DRYRUN" if dry_run else "OK", elapsed_ms, len(items),
        by_status["already_live"], by_status["test_or_ref"], by_status["needs_apply"], by_status["drift"],
        len(dup_candidates), len(log_alerts), cache.hit, cache.miss,
        scan_summary["files_total"], scan_summary["recent7d_total"]))

    wrote = {"board": False, "cache": False}
    if not dry_run:
        try:
            METRICS_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        board_txt = json.dumps(board, ensure_ascii=False, indent=1)
        _atomic_write_text(BOARD_PATH, board_txt + "\n")
        wrote["board"] = True
        cache_out = {
            "schema": "INBOX_CLASSIFIER_CACHE_V1",
            "updated_at": ts,
            "entries": cache.new_entries,
            "alert_state": alert_state,
        }
        _atomic_write_text(CACHE_PATH, json.dumps(cache_out, ensure_ascii=False, separators=(",", ":")))
        wrote["cache"] = True
        _log_append(alert_lines + [summary_line])

    if want_json or dry_run:
        print(json.dumps({
            "status": "DRYRUN" if dry_run else "OK",
            "elapsed_ms": elapsed_ms,
            "board_path": str(BOARD_PATH),
            "board_bytes": os.path.getsize(BOARD_PATH) if os.path.isfile(BOARD_PATH) else None,
            "cache_path": str(CACHE_PATH),
            "wrote": wrote,
            "summary": board["summary"],
        }, ensure_ascii=False))
        if dump_board:
            print(json.dumps(board, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
