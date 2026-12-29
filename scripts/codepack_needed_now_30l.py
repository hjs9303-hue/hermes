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
CAS_ENV = "NEEDED_NOW_CAS_V1"  # 261229 구조개선-46: 원자적 CAS(세대/etag)·영수증 규격 · 0 이면 종전 동작
UNKNOWN = "[미확인]"
# 261229 C3 #20/F 흡수: 수요표 P1/P2/P3 충돌 + 입구 권위 분리(읽기 전용 검토 · 롤백 DEMAND_SCOPE_REVIEW_V1=0)
REVIEW_ENV = "DEMAND_SCOPE_REVIEW_V1"
DEMAND_PRODUCER = "demand"
IMMUNE_PRODUCER = "immune"
IMMUNE_JSON = "CODEPACK_NEEDED_NOW_IMMUNE.json"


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




def _cas_enabled() -> bool:
    """NEEDED_NOW_CAS_V1 (기본 1): 0 이면 종전 claim 사유·영수증 없이 동작(1초 롤백)."""
    return str(os.environ.get(CAS_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _item_etag(item: Dict[str, Any]) -> str:
    """항목의 현재 세대 지문(claim_epoch·owner·base_sha) — CAS 기대값 비교용."""
    patch = item.get("patch") if isinstance(item.get("patch"), dict) else {}
    raw = "|".join([str(item.get("id") or ""), str(int(item.get("claim_epoch") or 0)),
                    str(item.get("claimed_by") or ""), str(patch.get("base_sha") or "")])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _make_receipt(item: Dict[str, Any]) -> Dict[str, Any]:
    """단계 간 전달 영수증 규격: need_id + base_sha + claim_epoch (+etag, claimed_by)."""
    patch = item.get("patch") if isinstance(item.get("patch"), dict) else {}
    return {"need_id": str(item.get("id") or ""), "base_sha": str(patch.get("base_sha") or UNKNOWN),
            "claim_epoch": int(item.get("claim_epoch") or 0), "etag": _item_etag(item),
            "claimed_by": str(item.get("claimed_by") or "")}


def verify_receipt(item: Dict[str, Any], receipt: Dict[str, Any]) -> Dict[str, Any]:
    """영수증이 현재 수요표 항목과 같은 세대인지 검증(need_id·base_sha·claim_epoch·etag)."""
    if not isinstance(receipt, dict):
        return {"ok": False, "reason": "CONFLICT:RECEIPT_NOT_OBJECT"}
    if str(receipt.get("need_id") or "") != str(item.get("id") or ""):
        return {"ok": False, "reason": "CONFLICT:NEED_ID_MISMATCH"}
    cur = _make_receipt(item)
    for k in ("base_sha", "claim_epoch"):
        if str(receipt.get(k)) != str(cur.get(k)):
            return {"ok": False, "reason": "CONFLICT:STALE_%s" % k.upper(),
                    "expected": cur.get(k), "got": receipt.get(k)}
    if receipt.get("etag") and str(receipt.get("etag")) != cur["etag"]:
        return {"ok": False, "reason": "CONFLICT:ETAG_MISMATCH", "expected": cur["etag"], "got": receipt.get("etag")}
    return {"ok": True, "need_id": cur["need_id"], "claim_epoch": cur["claim_epoch"], "etag": cur["etag"]}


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




# 261228 mealkit4 — 묶음F 합성 계약 관찰 훅(REVIEW_ONLY · 261229 기본 ON · 롤백 F_CONTRACT_HOOK_V1=0)
def _f_contract_observe(item: Dict[str, Any], args: Any) -> Dict[str, Any]:
    """현재 demand 항목을 묶음F 합성 계약으로 판정해 제안만 남긴다(상태 변경 0 · 예외 시 ERROR 한 줄)."""
    if os.environ.get("F_CONTRACT_HOOK_V1", "1") != "1":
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
        cas_on = _cas_enabled()
        expect_epoch = getattr(args, "expect_epoch", None)
        if cas_on and expect_epoch is not None:
            cur_epoch = int(item.get("claim_epoch") or 0)
            if cur_epoch != int(expect_epoch):
                return {"ok": False, "reason": "CONFLICT:EPOCH_MISMATCH", "id": args.id,
                        "expected_epoch": int(expect_epoch), "claim_epoch": cur_epoch, "etag": _item_etag(item)}
        if owner and owner != args.agent and not args.force and not expired:
            reason = f"ALREADY_CLAIMED_BY:{owner}"
            if cas_on:
                reason = f"CONFLICT:{reason}"
            return {"ok": False, "reason": reason, "id": args.id, "claimed_by": owner,
                    "claim_epoch": int(item.get("claim_epoch") or 0), "etag": _item_etag(item)}
        prev_owner = owner
        item["claimed_by"] = args.agent
        item["status"] = "CLAIMED"
        res: Dict[str, Any] = {"ok": True, "id": args.id, "claimed_by": args.agent,
                               "slot_identity": f"{DEMAND_PRODUCER}:{args.id}"}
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
        if cas_on:
            res["etag"] = _item_etag(item)
            res["receipt"] = _make_receipt(item)
        res["f_contract"] = _f_contract_observe(item, args)   # 261228 mealkit4 — 261229 기본 ON · 롤백 F_CONTRACT_HOOK_V1=0
        return res


    res = _mutate(target, _op)
    _ro = getattr(args, "receipt_out", "")
    if res.get("ok") and _ro:
        try:
            rp = Path(_ro)
            rp.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(rp, json.dumps(res.get("receipt") or {}, ensure_ascii=False, indent=2) + "\n")
            res["receipt_path"] = str(rp)
        except Exception as _exc:  # 영수증 파일 쓰기 실패는 claim 자체를 되돌리지 않는다
            res["receipt_write_error"] = str(_exc)[:120]
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") or res.get("skipped") else 2


def cmd_verify_receipt(args: argparse.Namespace) -> int:
    """단계 간 영수증(need_id+base_sha+claim_epoch)이 지금 수요표 항목과 같은 세대인지 검증."""
    target = Path(args.file)
    raw = getattr(args, "receipt_json", "") or ""
    if not raw and getattr(args, "receipt", ""):
        raw = Path(args.receipt).read_text(encoding="utf-8")
    try:
        receipt = json.loads(raw or "{}")
    except Exception:
        print(json.dumps({"ok": False, "reason": "CONFLICT:RECEIPT_UNREADABLE"}, ensure_ascii=False))
        return 2
    if not target.exists():
        print(json.dumps({"ok": False, "reason": "CONFLICT:DEMAND_FILE_MISSING"}, ensure_ascii=False))
        return 2
    with target.open("r", encoding="utf-8") as rf:
        data = _load_locked(rf)
    item = _find_item(data, str(receipt.get("need_id") or getattr(args, "id", "") or ""))
    if item is None:
        print(json.dumps({"ok": False, "reason": "CONFLICT:ITEM_NOT_FOUND"}, ensure_ascii=False))
        return 2
    res = verify_receipt(item, receipt)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("ok") else 2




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




# ─────────────── 261229 C3 #20/F 흡수: 수요표 P1/P2/P3 충돌 + 입구 권위 분리 (읽기 전용 검토) ───────────────
# 왜: CODEPACK_NEEDED_NOW.json(producer=demand)과 CODEPACK_NEEDED_NOW_IMMUNE.json(producer=immune)은
#     둘 다 P1/P2/P3 슬롯 id를 쓴다 — id만으로 합치면 6행이 3행으로 충돌한다. 표시 신원은 producer:slot,
#     작업 권위는 owner 승인 binding(canonical_target_ref·intent_key·scope_sha·dod_sha·contract_sha·
#     verified_live_sha)이 있어야 하는 별도 식별자다(READY 는 적용 권한 아님).
# 부품: zr_modules/demand_scope_review.py(C3 #20/F 원문 그대로) · 쓰기 0 · 경로/명령/비밀값 출력 0
# 롤백(1초): DEMAND_SCOPE_REVIEW_V1=0 → 검토 비활성(HOLD ENV_DISABLED) · 미설정 시 기본 ON(읽기 전용)


def _review_enabled() -> bool:
    return str(os.environ.get(REVIEW_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _load_scope_review_module():
    try:
        import importlib.util
        cand = Path(__file__).resolve().parent / "zr_modules" / "demand_scope_review.py"
        if not cand.is_file():
            return None
        spec = importlib.util.spec_from_file_location("demand_scope_review", str(cand))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _scope_review_source(path: Any, producer: str) -> Dict[str, Any] | None:
    """수요표 파일 1장 → owner 인증 소스(demand_scope_review 입력). 원문 bytes 그대로, sha=sha256(raw)."""
    try:
        p = Path(str(path))
        if not p.is_file():
            return None
        raw = p.read_bytes()
    except OSError:
        return None
    revision = ""
    try:
        body = json.loads(raw.decode("utf-8", "strict"))
        if isinstance(body, dict):
            revision = str(body.get("updated_at") or "").strip()
    except (ValueError, UnicodeError, RecursionError):
        pass
    return {
        "producer": producer,
        "source_id": (p.name or producer)[:256],
        "revision": revision,
        "source_sha": hashlib.sha256(raw).hexdigest(),
        "authoritative": True,
        "raw": raw,
    }


def review_scope(demand_file: Any = None, immune_file: Any = None,
                 bindings: Any = None, prior: Any = None, enabled: bool | None = None) -> Dict[str, Any]:
    """두 수요표(producer=demand/immune)의 P1/P2/P3 충돌·입구 권위 분리 읽기 전용 검토.

    - 표시: producer:slot 신원으로 demand:P1..P3 + immune:P1..P3 = 최대 6행 보존(같은 id라도 충돌 아님).
    - 권위: owner 승인 binding 이 없으면 state=WAIT(SCOPE_AUTHORITY_MISSING) → review work 0.
      binding 의 canonical scope(같은 대상·같은 범위·같은 현재 SHA)는 2행 표시 · 1 review work,
      같은 scope 에 현재 SHA 가 충돌하면 HOLD(CANONICAL_SCOPE_CURRENT_SHA_CONFLICT).
    - 반환은 raw stdout/argv/경로/비밀값을 싣지 않는다. 쓰기 0. immune_file=False → 면역 표 제외.
      enabled=False / DEMAND_SCOPE_REVIEW_V1=0 → ENV_DISABLED.
    """
    if enabled is None:
        enabled = _review_enabled()
    mod = _load_scope_review_module()
    if mod is None:
        return {"status": "HOLD", "reason": "MODULE_MISSING", "review_only": True, "auto_intake": False,
                "execution_authorized": False, "queue_writes": 0, "new_issues": 0, "go_count": 0, "deploy_count": 0}
    dpath = Path(str(demand_file)) if demand_file else (Path(__file__).resolve().parent.parent / "state" / DEFAULT_JSON)
    if immune_file is False:
        ipath = None
    elif immune_file:
        ipath = Path(str(immune_file))
    else:
        ipath = dpath.with_name(IMMUNE_JSON)
    sources: List[Dict[str, Any]] = []
    ds = _scope_review_source(dpath, DEMAND_PRODUCER)
    if ds is not None:
        sources.append(ds)
    if ipath is not None:
        isrc = _scope_review_source(ipath, IMMUNE_PRODUCER)
        if isrc is not None:
            sources.append(isrc)
    if not sources:
        return {"status": "HOLD", "reason": "SOURCE_UNAVAILABLE", "review_only": True, "auto_intake": False,
                "execution_authorized": False, "queue_writes": 0, "new_issues": 0, "go_count": 0, "deploy_count": 0}
    b = bindings if isinstance(bindings, (list, tuple)) else []
    p = prior if isinstance(prior, (list, tuple)) else []
    return mod.review_demands(sources, b, p, enabled=bool(enabled))


def _review_json_list(raw_path: str) -> List[Any]:
    """owner 가 넘긴 binding/prior JSON 배열 파일 읽기. 없으면 [] · 깨진 값은 [None] 로 넘겨 모듈이 HOLD 판정."""
    s = str(raw_path or "").strip()
    if not s:
        return []
    try:
        arr = json.loads(Path(os.path.expanduser(s)).read_text(encoding="utf-8"))
        return arr if isinstance(arr, list) else [None]
    except Exception:
        return [None]


def cmd_review(args: argparse.Namespace) -> int:
    res = review_scope(
        demand_file=args.file,
        immune_file=getattr(args, "immune_file", "") or None,
        bindings=_review_json_list(getattr(args, "bindings", "")),
        prior=_review_json_list(getattr(args, "prior", "")),
        enabled=False if getattr(args, "no_enable", False) else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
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




def run_cas_selftest() -> int:
    """두 주체 동시 claim → 1명만 성공·다른 1명 CONFLICT + 영수증 규격 전달/세대 검증."""
    import subprocess
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "cas.json"
        sample = Path(td) / "sample_cas.py"
        sample.write_text("Z = 3\n", encoding="utf-8")
        assert cmd_init(argparse.Namespace(file=str(p))) == 0
        assert cmd_upsert(argparse.Namespace(
            file=str(p), id="P1", title="CAS동시집기", status="READY", already_live=False,
            live_sha="", target_path=str(sample), base_sha="", rollback_env=f"{ENV_FLAG}=0",
            verify_cmd="python3 -m py_compile sample_cas.py")) == 0
        me = str(Path(__file__).resolve())
        procs = []
        for agent in ("codex1", "gemini"):
            procs.append((agent, subprocess.Popen(
                [sys.executable, me, "--file", str(p), "claim", "--id", "P1", "--agent", agent],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)))
        results: List[Dict[str, Any]] = []
        for agent, pr in procs:
            out, err = pr.communicate(timeout=60)
            line = (out or "").strip().splitlines()[-1] if (out or "").strip() else "{}"
            results.append({"agent": agent, "rc": pr.returncode, "out": json.loads(line), "err": err[-200:]})
        oks = [r for r in results if r["rc"] == 0]
        bad = [r for r in results if r["rc"] != 0]
        assert len(oks) == 1 and len(bad) == 1, results
        assert "CONFLICT" in bad[0]["out"]["reason"], bad
        rec = oks[0]["out"]["receipt"]
        assert {"need_id", "base_sha", "claim_epoch"} <= set(rec), rec
        assert rec["need_id"] == "P1" and rec["claim_epoch"] == 1, rec
        rp = Path(td) / "receipt.json"
        rp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        assert cmd_verify_receipt(argparse.Namespace(file=str(p), id="", receipt=str(rp), receipt_json="")) == 0
        stale = dict(rec)
        stale["claim_epoch"] = 99
        assert cmd_verify_receipt(argparse.Namespace(file=str(p), id="", receipt="", receipt_json=json.dumps(stale))) == 2
        # CAS=0 롤백: 사유가 종전 문자열로 돌아간다
        old_cas = os.environ.get(CAS_ENV)
        os.environ[CAS_ENV] = "0"
        try:
            assert cmd_claim(argparse.Namespace(file=str(p), id="P1", agent="codex2", force=False)) == 2
        finally:
            if old_cas is None:
                os.environ.pop(CAS_ENV, None)
            else:
                os.environ[CAS_ENV] = old_cas
        print("CAS_SELFTEST_PASS concurrent_ok=1 conflict=1 receipt_ok=1 stale_reject=1 rollback=1")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Compact <=30-line CODEPACK_NEEDED_NOW.json manager")
    ap.add_argument("--file", default=DEFAULT_JSON, help="Target JSON path")
    ap.add_argument("--selftest", action="store_true", help="Run built-in self test")
    ap.add_argument("--selftest-cas", action="store_true", help="Run concurrent claim CAS + receipt selftest")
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
    cl.add_argument("--expect-epoch", type=int, default=None, help="CAS: 이 claim_epoch 일 때만 선점(다르면 CONFLICT)")
    cl.add_argument("--receipt-out", default="", help="선점 성공 시 영수증(need_id+base_sha+claim_epoch) JSON 저장 경로")


    ml = sub.add_parser("mark-live", help="Mark an item ALREADY_LIVE / DONE")
    ml.add_argument("--id", required=True)
    ml.add_argument("--live-sha", default="")

    vr = sub.add_parser("verify-receipt", help="단계 간 영수증(need_id+base_sha+claim_epoch) 세대 검증")
    vr.add_argument("--id", default="")
    vr.add_argument("--receipt", default="", help="영수증 JSON 파일 경로")
    vr.add_argument("--receipt-json", default="", help="영수증 JSON 문자열")

    rv = sub.add_parser("review", help="261229 C3 #20/F: 수요표 P1/P2/P3 충돌·입구 권위 분리 읽기 전용 검토")
    rv.add_argument("--file", default=argparse.SUPPRESS, help="수요표 JSON (producer=demand)")
    rv.add_argument("--immune-file", default="", help="면역 수요표 JSON (producer=immune, 기본: 같은 폴더 CODEPACK_NEEDED_NOW_IMMUNE.json)")
    rv.add_argument("--bindings", default="", help="owner 승인 binding JSON 배열 파일(선택)")
    rv.add_argument("--prior", default="", help="이전 스냅샷 identity JSON 배열 파일(선택)")
    rv.add_argument("--no-enable", action="store_true", help="DEMAND_SCOPE_REVIEW_V1=0 과 동일(ENV_DISABLED 확인)")
    return ap




def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.selftest:
        rc = run_selftest()
        if rc == 0 and _cas_enabled():
            return run_cas_selftest()
        return rc
    if args.selftest_cas:
        return run_cas_selftest()
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "upsert":
        return cmd_upsert(args)
    if args.cmd == "claim":
        return cmd_claim(args)
    if args.cmd == "mark-live":
        return cmd_mark_live(args)
    if args.cmd == "review":
        return cmd_review(args)
    if args.cmd == "verify-receipt":
        return cmd_verify_receipt(args)
    parser.print_help()
    return 1




if __name__ == "__main__":
    sys.exit(main())
