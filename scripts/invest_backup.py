#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""투자앱 기록 백업/복원 (261217-IB08) — localStorage 스냅샷 + 서버 기록.

저장 위치
  - NAS(기본): /mnt/nas_10tb/hermes/99_시스템_운영_백업/invest/
  - 로컬 미러: ~/.hermes/data/invest_backup/   (NAS 가 잠깐 안 붙어도 마지막 사본 유지)

payload 형식(앱이 만들어 보낸다)
  {"app": "invest", "version": 1, "savedAt": "...",
   "keys": {"hermes_infinite_inputs": "...", ...},   # localStorage 스냅샷
   "data": {"invest_journal.json": {...}, ...}}       # 서버 기록 사본(선택)

CLI
  python3 invest_backup.py save --file payload.json [--who default]
  python3 invest_backup.py list [--who default]
  python3 invest_backup.py verify [--who default] [--id <backup_id>]
  python3 invest_backup.py restore --id <backup_id> [--out out.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
_HERMES_HOME = os.environ.get("HERMES_HOME") or (
    os.path.expanduser("~/.hermes") if os.path.isdir(os.path.expanduser("~/.hermes/services"))
    else "/home/fred9303/.hermes"
)
NAS_DIR = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/invest"
LOCAL_DIR = os.path.join(_HERMES_HOME, "data", "invest_backup")
KEEP = 30
MAX_BYTES = 8 * 1024 * 1024
WHO_RE = re.compile(r"^[a-z0-9_-]{1,24}$")

# 백업에 넣는 localStorage 키 — 투자 탭이 쓰는 값만
KEY_ALLOW = ("mw_invest_v1", "hermes_infinite_inputs", "hermes_vr_inputs",
             "hermes_pf_custom_rows", "hermes_fav_channels", "investChecklist")
DATA_ALLOW = ("invest_journal.json", "invest_daily_guide.json", "invest_backtest.json")
DATA_DIR = os.path.join(_HERMES_HOME, "services", "runtime", "dashboard", "data")


class BackupError(Exception):
    pass


def _now():
    return datetime.now(KST)


def safe_id(who: str) -> str:
    raw = (who or "default").strip()
    low = raw.lower()
    if WHO_RE.match(low):
        return low
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    keep = "".join(ch for ch in low if ch.isascii() and (ch.isalnum() or ch in "-_"))[:10]
    return ("%s_%s" % (keep, h)).strip("_") if keep else "u_%s" % h


def _dirs(who: str):
    who = safe_id(who)
    return os.path.join(NAS_DIR, who), os.path.join(LOCAL_DIR, who)


def _ensure_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        return os.path.isdir(path) and os.access(path, os.W_OK)
    except OSError:
        return False


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".invbak_", dir=d)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def clean_keys(keys) -> dict:
    """localStorage 스냅샷에서 투자 관련 키만 남긴다."""
    out = {}
    if not isinstance(keys, dict):
        raise BackupError("keys 는 객체여야 해요")
    for k, v in keys.items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        if not any(k == a or k.startswith(a) for a in KEY_ALLOW):
            continue
        if len(v) > 4 * 1024 * 1024:
            raise BackupError("항목 하나가 너무 커요: %s" % k)
        out[k] = v
    return out


def clean_data(data) -> dict:
    """서버 기록(매매일지 등) 사본 — 허용한 파일만."""
    out = {}
    if not isinstance(data, dict):
        return out
    for name, body in data.items():
        if name not in DATA_ALLOW:
            continue
        if not isinstance(body, (dict, list)):
            continue
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        if len(raw) > 2 * 1024 * 1024:
            raise BackupError("기록이 너무 커요: %s" % name)
        out[name] = body
    return out


def server_data() -> dict:
    """대시보드 data 폴더의 투자 기록 파일을 읽어 온다(없으면 빈 값)."""
    out = {}
    for name in DATA_ALLOW:
        p = os.path.join(DATA_DIR, name)
        try:
            with open(p, encoding="utf-8") as f:
                out[name] = json.load(f)
        except (OSError, ValueError):
            continue
    return out


def _counts(keys: dict, data: dict) -> dict:
    c = {"keys": len(keys)}
    for k, v in keys.items():
        try:
            j = json.loads(v)
            c[k] = len(j) if isinstance(j, (list, dict)) else 1
        except Exception:
            c[k] = 1
    c["data_files"] = len(data)
    for name, body in data.items():
        if name == "invest_journal.json" and isinstance(body, dict):
            c["journal_items"] = len(body.get("items") or [])
    return c


def _content_sha(keys: dict, data: dict) -> str:
    raw = json.dumps({"keys": keys, "data": data}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def save(payload, who: str = "default", if_changed: bool = False) -> dict:
    """백업 저장 → 즉시 재읽기 검증."""
    if not isinstance(payload, dict):
        raise BackupError("payload 는 객체여야 해요")
    if payload.get("app") not in (None, "invest"):
        raise BackupError("투자 백업이 아니에요")
    keys = clean_keys(payload.get("keys") or {})
    data = clean_data(payload.get("data") or {})
    if not data and "data" not in payload:
        data = server_data()
    if not keys and not data:
        raise BackupError("백업할 투자 데이터가 없어요")
    c_sha = _content_sha(keys, data)
    nas_dir, local_dir = _dirs(who)
    if if_changed:
        for d in (nas_dir, local_dir):
            lp = os.path.join(d, "latest.json")
            if os.path.isfile(lp):
                try:
                    prev = json.load(open(lp, encoding="utf-8"))
                    prev_sha = prev.get("contentSha") or _content_sha(prev.get("keys") or {}, prev.get("data") or {})
                    if prev_sha == c_sha:
                        return {"ok": True, "skipped": True, "reason": "변경 없음", "backupId": prev.get("backupId", ""), "contentSha": c_sha}
                except Exception:
                    pass
                break
    now = _now()
    bid = now.strftime("%Y%m%d_%H%M%S_%f")[:-3]
    body = {
        "app": "invest", "version": 1, "backupId": bid,
        "savedAt": payload.get("savedAt") or now.isoformat(),
        "writtenAt": now.isoformat(),
        "contentSha": c_sha,
        "counts": _counts(keys, data),
        "keys": keys, "data": data,
    }
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise BackupError("백업 파일이 너무 커요 (%d bytes)" % len(raw))
    sha = hashlib.sha256(raw).hexdigest()

    written, errors = [], []
    for label, d in (("nas", nas_dir), ("local", local_dir)):
        if not _ensure_dir(d):
            errors.append("%s: 쓰기 불가" % label)
            continue
        target = os.path.join(d, "invest_%s_%s.json" % (safe_id(who), bid))
        try:
            _atomic_write(target, raw)
            written.append(target)
        except Exception as exc:
            errors.append("%s: %s" % (label, str(exc)[:80]))
    if not written:
        raise BackupError("백업 파일을 쓰지 못했어요 (%s)" % "; ".join(errors))

    v = verify_file(written[0], expect_sha=sha, expect_keys=len(keys))
    if not v["ok"]:
        raise BackupError("백업 검증 실패: %s" % v.get("error"))

    for d in (nas_dir, local_dir):
        if not os.path.isdir(d):
            continue
        try:
            _atomic_write(os.path.join(d, "latest.json"), raw)
        except Exception:
            pass
        _prune(d, who)

    return {"ok": True, "backupId": bid, "bytes": len(raw), "sha256": sha,
            "counts": body["counts"], "files": written, "verified": True,
            "warnings": errors}


def verify_file(path: str, expect_sha: str = "", expect_keys: int = 0) -> dict:
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as exc:
        return {"ok": False, "error": "읽기 실패: %s" % exc}
    sha = hashlib.sha256(raw).hexdigest()
    if expect_sha and sha != expect_sha:
        return {"ok": False, "error": "해시 불일치", "sha256": sha}
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": "JSON 파싱 실패: %s" % str(exc)[:80]}
    keys = body.get("keys")
    if body.get("app") != "invest" or not isinstance(keys, dict):
        return {"ok": False, "error": "백업 형식이 아님"}
    if expect_keys and len(keys) != expect_keys:
        return {"ok": False, "error": "키 수 불일치 %d != %d" % (len(keys), expect_keys)}
    return {"ok": True, "sha256": sha, "bytes": len(raw), "keys": len(keys),
            "counts": body.get("counts") or {}, "backupId": body.get("backupId", "")}


def _list_files(d: str, who: str):
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    pre = "invest_%s_" % safe_id(who)
    for n in names:
        if not (n.startswith(pre) and n.endswith(".json")):
            continue
        p = os.path.join(d, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        out.append({"file": n, "path": p, "bytes": st.st_size, "mtime": st.st_mtime})
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


def _prune(d: str, who: str, keep: int = KEEP) -> int:
    removed = 0
    for item in _list_files(d, who)[keep:]:
        try:
            os.unlink(item["path"])
            removed += 1
        except OSError:
            pass
    return removed


def list_backups(who: str = "default", limit: int = 20) -> dict:
    nas_dir, local_dir = _dirs(who)
    sid = safe_id(who)
    items, seen = [], set()
    for src, d in (("nas", nas_dir), ("local", local_dir)):
        for it in _list_files(d, who):
            if it["file"] in seen:
                continue
            seen.add(it["file"])
            items.append({
                "backupId": it["file"][len("invest_%s_" % sid):-len(".json")],
                "bytes": it["bytes"],
                "at": datetime.fromtimestamp(it["mtime"], KST).isoformat(),
                "where": src, "path": it["path"],
            })
    items.sort(key=lambda x: x["at"], reverse=True)
    latest = ""
    for d in (nas_dir, local_dir):
        lp = os.path.join(d, "latest.json")
        if os.path.isfile(lp):
            try:
                latest = json.load(open(lp, encoding="utf-8")).get("backupId", "")
            except Exception:
                latest = ""
            break
    return {"ok": True, "who": sid, "nas": os.path.isdir(nas_dir), "latest": latest,
            "count": len(items), "items": items[:max(1, limit)]}


def resolve(who: str, backup_id: str = "") -> str:
    nas_dir, local_dir = _dirs(who)
    if not backup_id or backup_id == "latest":
        for d in (nas_dir, local_dir):
            p = os.path.join(d, "latest.json")
            if os.path.isfile(p):
                return p
        raise BackupError("복원할 백업이 없어요")
    if not re.match(r"^[0-9]{8}_[0-9]{6}_[0-9]{3}$", backup_id):
        raise BackupError("백업 id 형식이 이상해요")
    name = "invest_%s_%s.json" % (safe_id(who), backup_id)
    for d in (nas_dir, local_dir):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    raise BackupError("그 백업을 찾지 못했어요: %s" % backup_id)


def restore(who: str = "default", backup_id: str = "") -> dict:
    path = resolve(who, backup_id)
    v = verify_file(path)
    if not v["ok"]:
        raise BackupError("백업 파일이 깨졌어요: %s" % v.get("error"))
    body = json.load(open(path, encoding="utf-8"))
    return {"ok": True, "backupId": body.get("backupId", ""), "savedAt": body.get("savedAt", ""),
            "counts": body.get("counts") or {},
            "keys": body.get("keys") or {}, "data": body.get("data") or {},
            "source": path}


def verify_all(who: str = "default") -> dict:
    nas_dir, local_dir = _dirs(who)
    results = []
    for it in _list_files(nas_dir, who) + _list_files(local_dir, who):
        if it["file"] == "latest.json":
            continue
        v = verify_file(it["path"])
        results.append({"file": it["file"], "ok": v["ok"], "error": v.get("error", "")})
    bad = [r for r in results if not r["ok"]]
    return {"ok": bool(results) and not bad, "checked": len(results), "bad": len(bad), "items": results[:50], "error": ("검사할 백업이 0건이에요" if not results else "")}


def _main(argv=None):
    ap = argparse.ArgumentParser(description="투자앱 기록 백업/복원")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_save = sub.add_parser("save"); p_save.add_argument("--file", default=""); p_save.add_argument("--who", default="default"); p_save.add_argument("--if-changed", action="store_true")
    p_auto = sub.add_parser("auto"); p_auto.add_argument("--who", default="server")
    p_list = sub.add_parser("list"); p_list.add_argument("--who", default="default"); p_list.add_argument("--limit", type=int, default=20)
    p_ver = sub.add_parser("verify"); p_ver.add_argument("--who", default="default"); p_ver.add_argument("--id", default="")
    p_res = sub.add_parser("restore"); p_res.add_argument("--who", default="default"); p_res.add_argument("--id", default=""); p_res.add_argument("--out", default="")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "save":
            payload = json.load(open(args.file, encoding="utf-8")) if args.file else {}
            res = save(payload, args.who, if_changed=args.if_changed)
        elif args.cmd == "auto":
            res = save({}, args.who, if_changed=True)
        elif args.cmd == "list":
            res = list_backups(args.who, args.limit)
        elif args.cmd == "verify":
            res = verify_all(args.who) if not args.id else verify_file(resolve(args.who, args.id))
        else:
            res = restore(args.who, args.id)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump({"app": "invest", "version": 1, "keys": res["keys"], "data": res["data"]}, f, ensure_ascii=False)
    except BackupError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:200]}, ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False)[:200000])
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(_main())
