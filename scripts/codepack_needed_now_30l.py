#!/usr/bin/env python3
"""codepack_needed_now_30l.py - Compact <=30-line CODEPACK_NEEDED_NOW.json manager.


Standard library only. Atomic staging write + fcntl.flock + NEEDED_NOW_V1=0 rollback.
Prevents Codex vs Gemini duplicate builds via claimed_by reservations.
"""
from __future__ import annotations


import argparse
import datetime as _dt
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List


DEFAULT_JSON = "CODEPACK_NEEDED_NOW.json"
MAX_LINES = 30
ENV_FLAG = "NEEDED_NOW_V1"
LEASE_ENV = "NEEDED_NOW_LEASE_V1"
LEASE_TTL_ENV = "NEEDED_NOW_LEASE_TTL_S"
DEFAULT_LEASE_TTL_S = 3600
SHA_SYNC_ENV = "NEEDED_SHA_SYNC_V1"
UNKNOWN = "[미확인]"


MANDATORY_PATCH_FIELDS = (
    "target_path",
    "base_sha",
    "rollback_env",
    "verify_cmd",
)




_KST = _dt.timezone(_dt.timedelta(hours=9))


def _now_kst() -> str:
    return _dt.datetime.now(_KST).strftime("%Y-%m-%d %H:%M:%S KST")


def _lease_enabled() -> bool:
    """NEEDED_NOW_LEASE_V1 (기본 1): 0 이면 종전 스키마·종전 claim 동작(1초 롤백)."""
    return str(os.environ.get(LEASE_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _lease_ttl_s() -> int:
    try:
        return max(0, int(float(os.environ.get(LEASE_TTL_ENV, str(DEFAULT_LEASE_TTL_S)))))
    except (TypeError, ValueError):
        return DEFAULT_LEASE_TTL_S


def _lease_now() -> _dt.datetime:
    return _dt.datetime.now(_KST)


def _lease_until_iso(now: _dt.datetime | None = None) -> str:
    dt = (now or _lease_now()) + _dt.timedelta(seconds=_lease_ttl_s())
    return dt.astimezone(_KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def _parse_lease_until(raw: Any) -> _dt.datetime | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    try:
        num = float(s)
        if 0 < num < 10 ** 11:
            return _dt.datetime.fromtimestamp(num, tz=_KST)
    except ValueError:
        pass
    if s.endswith("KST"):
        try:
            return _dt.datetime.strptime(s, "%Y-%m-%d %H:%M:%S KST").replace(tzinfo=_KST)
        except ValueError:
            pass
    try:
        dt = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_KST)
        return dt
    except ValueError:
        return None


def _lease_expired(raw: Any, now: _dt.datetime | None = None) -> bool:
    """lease_until 이 해석되고 지금보다 지났으면 True. 빈값·해석불가 = 만료 아님(안전 측)."""
    dt = _parse_lease_until(raw)
    if dt is None:
        return False
    return dt <= (now or _lease_now())


def lease_expired(item_or_until: Any, now: _dt.datetime | None = None) -> bool:
    raw = item_or_until.get("lease_until") if isinstance(item_or_until, dict) else item_or_until
    return _lease_expired(raw, now=now)


def claim_active(item: Dict[str, Any] | None, now: _dt.datetime | None = None) -> bool:
    """claimed_by 예약이 지금도 유효한가. 만료된 lease_until 이면 False(재집기 가능)."""
    if not isinstance(item, dict):
        return False
    owner = str(item.get("claimed_by") or "").strip()
    if not owner:
        return False
    if not _enabled() or not _lease_enabled():
        return True
    return not _lease_expired(item.get("lease_until"), now=now)




def _enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip() != "0"




def _file_sha256(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return UNKNOWN
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha_sync_enabled() -> bool:
    """NEEDED_SHA_SYNC_V1 (기본 1): 0 이면 옛 동작(patch.base_sha 스냅샷 그대로 · 자동 동기화 없음)."""
    return str(os.environ.get(SHA_SYNC_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _sync_base_sha(data: Dict[str, Any]) -> List[str]:
    """수요표 지문 맞춤(261228 NEEDED_SHA_SYNC_V1 · =0 1초 롤백).

    patch.base_sha 가 실제 대상 파일의 현재 sha 와 다르면(옛 지문·빈값) 실파일 최신 지문으로 맞춘다.
    어긋난 옛 값은 item.stale_base_sha=True · item.prev_base_sha=<옛 sha> · item.base_sha_synced_at 로 경고 표기.
    live_sha 도 어긋나 있으면 현재 sha 로 맞춘다. 이미 완료(already_live)·대상 없음·읽기 실패 항목은 건드리지 않는다.
    반환: 로그 경고 줄 목록.
    """
    warns: List[str] = []
    if not _sha_sync_enabled():
        return warns
    for item in data.get("top3") or []:
        if not isinstance(item, dict) or bool(item.get("already_live")):
            continue
        patch = item.get("patch") if isinstance(item.get("patch"), dict) else None
        if not patch:
            continue
        tp = str(patch.get("target_path") or "").strip()
        if not tp or tp == UNKNOWN:
            continue
        try:
            target = Path(tp)
            if not target.is_file():
                continue
        except OSError:
            continue
        actual = _file_sha256(target)
        if not actual or actual == UNKNOWN:
            continue
        if str(item.get("live_sha") or "") != actual:
            item["live_sha"] = actual
        base = str(patch.get("base_sha") or "")
        if base in ("", UNKNOWN):
            patch["base_sha"] = actual
            continue
        if base == actual:
            continue
        item["stale_base_sha"] = True
        item["prev_base_sha"] = base
        item["base_sha_synced_at"] = _now_kst()
        patch["base_sha"] = actual
        warns.append("NEEDED_SHA_SYNC: %s %s stale base_sha %s -> %s (실파일 지문으로 자동 맞춤 · rollback %s=0)"
                     % (item.get("id"), target.name, base[:8], actual[:8], SHA_SYNC_ENV))
    return warns




def _default_item(item_id: str, title: str = UNKNOWN, target_path: str = UNKNOWN) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "id": item_id,
        "title": title,
        "status": "READY",
        "already_live": False,
        "claimed_by": "",
    }
    if _lease_enabled():
        item["claim_epoch"] = 0
        item["lease_until"] = ""
    item["live_sha"] = UNKNOWN
    item["patch"] = {
        "target_path": target_path,
        "base_sha": UNKNOWN,
        "rollback_env": f"{ENV_FLAG}=0",
        "verify_cmd": f"python3 -m py_compile {target_path}" if target_path != UNKNOWN else UNKNOWN,
    }
    return item




def _normalize_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    top3_raw = list(data.get("top3") or [])[:3]
    top3: List[Dict[str, Any]] = []
    for idx, entry in enumerate(top3_raw, start=1):
        if not isinstance(entry, dict):
            continue
        item_id = str(entry.get("id") or f"P{idx}")
        patch_raw = entry.get("patch") if isinstance(entry.get("patch"), dict) else {}
        patch = {k: str(patch_raw.get(k) or UNKNOWN) for k in MANDATORY_PATCH_FIELDS}
        item: Dict[str, Any] = {
            "id": item_id,
            "title": str(entry.get("title") or UNKNOWN),
            "status": str(entry.get("status") or "READY"),
            "already_live": bool(entry.get("already_live", False)),
            "claimed_by": str(entry.get("claimed_by") or ""),
        }
        if _lease_enabled():
            try:
                epoch = int(entry.get("claim_epoch") or 0)
            except (TypeError, ValueError):
                epoch = 0
            item["claim_epoch"] = epoch
            item["lease_until"] = str(entry.get("lease_until") or "")
        item["live_sha"] = str(entry.get("live_sha") or UNKNOWN)
        item["patch"] = patch
        if entry.get("stale_base_sha") is True:
            item["stale_base_sha"] = True
        if str(entry.get("prev_base_sha") or ""):
            item["prev_base_sha"] = str(entry.get("prev_base_sha"))
        if str(entry.get("base_sha_synced_at") or ""):
            item["base_sha_synced_at"] = str(entry.get("base_sha_synced_at"))
        top3.append(item)
    return {
        "schema": "CODEPACK_NEEDED_NOW_V1",
        "updated_at": str(data.get("updated_at") or _now_kst()),
        "rollback_env": f"{ENV_FLAG}=0",
        "max_lines": MAX_LINES,
        "top3": top3,
    }




def _render_compact_le30(payload: Dict[str, Any]) -> str:
    """Render valid JSON guaranteed to be <= 30 lines."""
    lines = ["{"]
    meta_keys = ("schema", "updated_at", "rollback_env", "max_lines")
    for k in meta_keys:
        lines.append(f'  "{k}": {json.dumps(payload[k], ensure_ascii=False)},')
    lines.append('  "top3": [')
    top3 = payload.get("top3", [])
    for idx, item in enumerate(top3):
        comma = "," if idx < len(top3) - 1 else ""
        compact = json.dumps(item, ensure_ascii=False, separators=(",", ": "))
        lines.append(f"    {compact}{comma}")
    lines.append("  ]")
    lines.append("}")
    text = "\n".join(lines) + "\n"
    line_count = len(text.splitlines())
    if line_count > MAX_LINES:
        raise ValueError(f"Rendered JSON exceeds {MAX_LINES} lines (got {line_count})")
    json.loads(text)
    return text




def _load_locked(fh: Any) -> Dict[str, Any]:
    fh.seek(0)
    raw = fh.read().strip()
    if not raw:
        return _normalize_payload({"top3": []})
    return _normalize_payload(json.loads(raw))




def _atomic_write(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        try:
            os.fchmod(fd, 0o644)  # 261228 슬롯3 ②: mkstemp 기본 0600 → 0644 명시 유지
        except (AttributeError, OSError):
            os.chmod(tmp_name, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as tmp_fh:
            tmp_fh.write(text)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise




def _mutate(target: Path, fn: Any) -> Dict[str, Any]:
    if not _enabled():
        print(f"SKIP: {ENV_FLAG}=0 (rollback mode active, no write performed)")
        return {"skipped": True, "env": f"{ENV_FLAG}=0"}
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_suffix(target.suffix + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if target.exists():
                with target.open("r", encoding="utf-8") as rf:
                    data = _load_locked(rf)
            else:
                data = _normalize_payload({"top3": []})
            result = fn(data)
            data["updated_at"] = _now_kst()
            _sync_warns = _sync_base_sha(data)
            for _w in _sync_warns:
                print(_w)
            if isinstance(result, dict) and _sync_warns:
                result["base_sha_synced"] = len(_sync_warns)
            rendered = _render_compact_le30(data)
            _atomic_write(target, rendered)
            return result
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)




def _find_item(data: Dict[str, Any], item_id: str) -> Dict[str, Any] | None:
    for item in data["top3"]:
        if item["id"] == item_id:
            return item
    return None




# 261228 mealkit4 — 묶음F 합성 계약 관찰 훅(REVIEW_ONLY · 기본 OFF: F_CONTRACT_HOOK_V1=1 · 롤백 F_CONTRACT_HOOK_V1=0)
def _f_contract_observe(item: Dict[str, Any], args: Any) -> Dict[str, Any]:
    """현재 demand 항목을 묶음F 합성 계약으로 판정해 제안만 남긴다(상태 변경 0 · 예외 시 ERROR 한 줄)."""
    if os.environ.get("F_CONTRACT_HOOK_V1", "0") != "1":
        return {}
    try:
        import importlib.util, time as _t
        fp = Path.home() / ".hermes/scripts/codepack_modules/review6_261228/demand_prework_f_v1/f_contract.py"
        spec = importlib.util.spec_from_file_location("_f_contract_review6", fp)
        fc = importlib.util.module_from_spec(spec); spec.loader.exec_module(fc)
        patch = item.get("patch") or {}
        tp = str(patch.get("target_path") or "")
        rel = tp.split("/.hermes/", 1)[-1] if "/.hermes/" in tp else tp
        sha = str(patch.get("base_sha") or "")
        if not (rel.startswith("scripts/") and fc.valid_sha(sha)):
            return {"enabled": True, "status": "UNKNOWN", "reason": "adapter_path_or_sha_unavailable"}
        now = int(_t.time())
        scope = fc.Scope(intent_key=str(item.get("id") or "unknown")[:100], targets=(rel,), behavior_key="demand_now")
        base = fc.Baseline(scope_key=scope.key, sources=((rel, sha),), observed_at=now,
                           revision=str(int(item.get("claim_epoch") or 0)), authoritative=True)
        d = fc.Demand(scope=scope, priority=1 if item.get("status") in ("READY", "CLAIMED") else 2,
                      baseline=base, active_equivalent=False)
        dec = fc.decide_demand(d, now)
        return {"enabled": True, "status": dec.status, "reason": dec.reason, "scope_key": dec.scope_key}
    except Exception as exc:
        return {"enabled": True, "status": "ERROR", "error": type(exc).__name__}


def cmd_upsert(args: argparse.Namespace) -> int:
    target = Path(args.file)
    live_sha = _file_sha256(Path(args.target_path)) if args.target_path != UNKNOWN else UNKNOWN
    base_sha = args.base_sha if args.base_sha else live_sha


    def _op(data: Dict[str, Any]) -> Dict[str, Any]:
        item = _find_item(data, args.id)
        if item is None:
            if len(data["top3"]) >= 3:
                raise SystemExit("ERROR: top3 already has 3 items; remove/replace one explicitly")
            item = _default_item(args.id, args.title, args.target_path)
            data["top3"].append(item)
        prev_owner = str(item.get("claimed_by") or "").strip()
        prev_status = str(item.get("status") or "").strip().upper()
        item["title"] = args.title
        # 261228 슬롯3 ③: claimed_by 유지 중인 CLAIMED 항목은 upsert 가 status 를 덮어쓰지 않는다.
        if prev_owner and prev_status == "CLAIMED" and not bool(args.already_live):
            item["status"] = "CLAIMED"
        else:
            item["status"] = args.status
        item["already_live"] = bool(args.already_live)
        item["live_sha"] = args.live_sha or live_sha
        item["patch"] = {
            "target_path": args.target_path,
            "base_sha": base_sha,
            "rollback_env": args.rollback_env,
            "verify_cmd": args.verify_cmd,
        }
        for _stale_key in ("stale_base_sha", "prev_base_sha", "base_sha_synced_at"):  # 261228 mealkit4: 슬롯 교체 시 옛 stale 표식 제거
            item.pop(_stale_key, None)
        return {"ok": True, "id": item["id"]}


    res = _mutate(target, _op)
    print(json.dumps(res, ensure_ascii=False))
    return 0




def cmd_claim(args: argparse.Namespace) -> int:
    target = Path(args.file)


    def _op(data: Dict[str, Any]) -> Dict[str, Any]:
        item = _find_item(data, args.id)
        if item is None:
            raise SystemExit(f"ERROR: item not found: {args.id}")
        if item["already_live"]:
            return {"ok": False, "reason": "ALREADY_LIVE", "id": args.id}
        owner = item["claimed_by"]
        lease_on = _lease_enabled()
        expired = bool(lease_on and owner and owner != args.agent and _lease_expired(item.get("lease_until")))
        if owner and owner != args.agent and not args.force and not expired:
            return {"ok": False, "reason": f"ALREADY_CLAIMED_BY:{owner}", "id": args.id}
        prev_owner = owner
        item["claimed_by"] = args.agent
        item["status"] = "CLAIMED"
        res: Dict[str, Any] = {"ok": True, "id": args.id, "claimed_by": args.agent}
        if lease_on:
            try:
                prev_epoch = int(item.get("claim_epoch") or 0)
            except (TypeError, ValueError):
                prev_epoch = 0
            if prev_owner != args.agent:
                item["claim_epoch"] = prev_epoch + 1
            else:
                item["claim_epoch"] = prev_epoch
            item["lease_until"] = _lease_until_iso()
            res["claim_epoch"] = item["claim_epoch"]
            res["lease_until"] = item["lease_until"]
            if expired:
                res["reclaimed_from"] = prev_owner
        res["f_contract"] = _f_contract_observe(item, args)   # 261228 mealkit4 — F_CONTRACT_HOOK_V1=0 기본 OFF
        return res


    res = _mutate(target, _op)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") or res.get("skipped") else 2




def cmd_mark_live(args: argparse.Namespace) -> int:
    target = Path(args.file)


    def _op(data: Dict[str, Any]) -> Dict[str, Any]:
        item = _find_item(data, args.id)
        if item is None:
            raise SystemExit(f"ERROR: item not found: {args.id}")
        item["already_live"] = True
        item["status"] = "DONE"
        if "lease_until" in item:
            item["lease_until"] = ""
        if args.live_sha:
            item["live_sha"] = args.live_sha
        return {"ok": True, "id": args.id, "already_live": True, "live_sha": item["live_sha"]}


    res = _mutate(target, _op)
    print(json.dumps(res, ensure_ascii=False))
    return 0




def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.file)


    def _op(data: Dict[str, Any]) -> Dict[str, Any]:
        if not data["top3"]:
            data["top3"] = [
                _default_item("P1", "대기중_최우선과제1", UNKNOWN),
                _default_item("P2", "대기중_최우선과제2", UNKNOWN),
                _default_item("P3", "대기중_최우선과제3", UNKNOWN),
            ]
        return {"ok": True, "count": len(data["top3"])}


    res = _mutate(target, _op)
    print(json.dumps(res, ensure_ascii=False))
    return 0




def run_selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="needed_now_test_") as td:
        p = Path(td) / DEFAULT_JSON
        sample_target = Path(td) / "sample_mod.py"
        sample_target.write_text("X = 1\n", encoding="utf-8")
        expected_sha = _file_sha256(sample_target)


        # 1) init
        ns_init = argparse.Namespace(file=str(p))
        assert cmd_init(ns_init) == 0
        raw = p.read_text(encoding="utf-8")
        assert len(raw.splitlines()) <= MAX_LINES, len(raw.splitlines())
        obj = json.loads(raw)
        assert len(obj["top3"]) == 3
        for item in obj["top3"]:
            assert set(MANDATORY_PATCH_FIELDS).issubset(item["patch"].keys())


        # 2) upsert P1 with live sha
        ns_up = argparse.Namespace(
            file=str(p),
            id="P1",
            title="코드팩자동수요표",
            status="READY",
            already_live=False,
            live_sha="",
            target_path=str(sample_target),
            base_sha="",
            rollback_env=f"{ENV_FLAG}=0",
            verify_cmd="python3 -m py_compile sample_mod.py",
        )
        assert cmd_upsert(ns_up) == 0
        obj = json.loads(p.read_text(encoding="utf-8"))
        assert obj["top3"][0]["live_sha"] == expected_sha


        # 2-b) 261228 슬롯3 ②: mkstemp 산물도 0644 로 유지
        assert (p.stat().st_mode & 0o777) == 0o644, oct(p.stat().st_mode & 0o777)

        # 2-c) 261228 mealkit4: 슬롯을 upsert 로 갈아끼우면 옛 stale 표식은 지운다
        obj = json.loads(p.read_text(encoding="utf-8"))
        obj["top3"][0]["stale_base_sha"] = True
        obj["top3"][0]["prev_base_sha"] = "0" * 64
        p.write_text(_render_compact_le30(_normalize_payload(obj)), encoding="utf-8")
        assert cmd_upsert(ns_up) == 0
        obj = json.loads(p.read_text(encoding="utf-8"))
        assert "stale_base_sha" not in obj["top3"][0] and "prev_base_sha" not in obj["top3"][0]

        # 3) claim by codex1, reject duplicate by gemini
        assert cmd_claim(argparse.Namespace(file=str(p), id="P1", agent="codex1", force=False)) == 0
        obj = json.loads(p.read_text(encoding="utf-8"))
        assert obj["top3"][0]["status"] == "CLAIMED"
        assert obj["top3"][0]["claim_epoch"] == 1
        assert obj["top3"][0]["lease_until"]
        assert cmd_claim(argparse.Namespace(file=str(p), id="P1", agent="gemini", force=False)) == 2
        # 3-b) 만료 후 재집기(epoch 증가) · claimed_by 유지 중 upsert status 보존
        obj["top3"][0]["lease_until"] = "2000-01-01T00:00:00+09:00"
        p.write_text(_render_compact_le30(_normalize_payload(obj)), encoding="utf-8")
        assert cmd_claim(argparse.Namespace(file=str(p), id="P1", agent="gemini", force=False)) == 0
        obj = json.loads(p.read_text(encoding="utf-8"))
        assert obj["top3"][0]["claimed_by"] == "gemini" and obj["top3"][0]["claim_epoch"] == 2
        ns_up2 = argparse.Namespace(**vars(ns_up))
        ns_up2.status = "READY"
        assert cmd_upsert(ns_up2) == 0
        obj = json.loads(p.read_text(encoding="utf-8"))
        assert obj["top3"][0]["status"] == "CLAIMED" and obj["top3"][0]["claimed_by"] == "gemini"
        assert obj["top3"][0]["claim_epoch"] == 2


        # 4) mark_live -> claim rejected as ALREADY_LIVE
        assert cmd_mark_live(argparse.Namespace(file=str(p), id="P1", live_sha=expected_sha)) == 0
        assert cmd_claim(argparse.Namespace(file=str(p), id="P1", agent="codex2", force=True)) == 2


        # 5) rollback ENV=0 skips writes
        old_env = os.environ.get(ENV_FLAG)
        before = p.read_text(encoding="utf-8")
        os.environ[ENV_FLAG] = "0"
        try:
            assert cmd_upsert(
                argparse.Namespace(
                    file=str(p),
                    id="P2",
                    title="롤백테스트",
                    status="READY",
                    already_live=False,
                    live_sha=UNKNOWN,
                    target_path=UNKNOWN,
                    base_sha=UNKNOWN,
                    rollback_env=f"{ENV_FLAG}=0",
                    verify_cmd=UNKNOWN,
                )
            ) == 0
            assert p.read_text(encoding="utf-8") == before
        finally:
            if old_env is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = old_env


        # 6) NEEDED_NOW_LEASE_V1=0 롤백: 만료 lease 여도 타인 claim 차단 · lease 필드 미기록
        p2 = Path(td) / "rollback.json"
        sample2 = Path(td) / "sample2.py"
        sample2.write_text("Y = 2\n", encoding="utf-8")
        assert cmd_init(argparse.Namespace(file=str(p2))) == 0
        ns_u2 = argparse.Namespace(
            file=str(p2), id="P1", title="롤백lease", status="READY", already_live=False, live_sha="",
            target_path=str(sample2), base_sha="", rollback_env=f"{ENV_FLAG}=0",
            verify_cmd="python3 -m py_compile sample2.py",
        )
        assert cmd_upsert(ns_u2) == 0
        assert cmd_claim(argparse.Namespace(file=str(p2), id="P1", agent="codex1", force=False)) == 0
        old_lease = os.environ.get(LEASE_ENV)
        os.environ[LEASE_ENV] = "0"
        try:
            o2 = json.loads(p2.read_text(encoding="utf-8"))
            o2["top3"][0]["lease_until"] = "2000-01-01T00:00:00+09:00"
            p2.write_text(json.dumps(o2, ensure_ascii=False), encoding="utf-8")
            assert cmd_claim(argparse.Namespace(file=str(p2), id="P1", agent="gemini", force=False)) == 2
            o2w = json.loads(p2.read_text(encoding="utf-8"))["top3"][0]
            assert o2w["claimed_by"] == "codex1"
            assert "lease_until" not in o2w and "claim_epoch" not in o2w
        finally:
            if old_lease is None:
                os.environ.pop(LEASE_ENV, None)
            else:
                os.environ[LEASE_ENV] = old_lease


        assert len(p.read_text(encoding="utf-8").splitlines()) <= MAX_LINES
        print(f"SELFTEST_PASS lines={len(p.read_text(encoding='utf-8').splitlines())} sha={expected_sha[:12]} rc=0")
    return 0




def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Compact <=30-line CODEPACK_NEEDED_NOW.json manager")
    ap.add_argument("--file", default=DEFAULT_JSON, help="Target JSON path")
    ap.add_argument("--selftest", action="store_true", help="Run built-in self test")
    sub = ap.add_subparsers(dest="cmd")


    sub.add_parser("init", help="Initialize default 3-slot CODEPACK_NEEDED_NOW.json")


    up = sub.add_parser("upsert", help="Create or update one slot in top3")
    up.add_argument("--id", required=True)
    up.add_argument("--title", required=True)
    up.add_argument("--status", default="READY")
    up.add_argument("--already-live", action="store_true")
    up.add_argument("--live-sha", default="")
    up.add_argument("--target-path", default=UNKNOWN)
    up.add_argument("--base-sha", default="")
    up.add_argument("--rollback-env", default=f"{ENV_FLAG}=0")
    up.add_argument("--verify-cmd", default=UNKNOWN)


    cl = sub.add_parser("claim", help="Reserve an item via claimed_by to prevent duplicates")
    cl.add_argument("--id", required=True)
    cl.add_argument("--agent", required=True)
    cl.add_argument("--force", action="store_true")


    ml = sub.add_parser("mark-live", help="Mark an item ALREADY_LIVE / DONE")
    ml.add_argument("--id", required=True)
    ml.add_argument("--live-sha", default="")
    return ap




def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "upsert":
        return cmd_upsert(args)
    if args.cmd == "claim":
        return cmd_claim(args)
    if args.cmd == "mark-live":
        return cmd_mark_live(args)
    parser.print_help()
    return 1




if __name__ == "__main__":
    sys.exit(main())
