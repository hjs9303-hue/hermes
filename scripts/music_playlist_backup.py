#!/usr/bin/env python3
"""MuseWave 개인 음악 데이터(재생목록·좋아요·내 목록·재생기록·취향) NAS 백업/복원.

261212-89: 지인과 같이 쓰는 환경에서도 지우 님 개인 데이터를 NAS JSON 한 파일로
원클릭 백업하고, 다른 기기에서 되살린다. 백업 직후 다시 읽어 무결성을 검증한다.

저장 위치
  - NAS(기본): /mnt/nas_10tb/hermes/99_시스템_운영_백업/musewave/
  - 로컬 미러: ~/.hermes/data/musewave_backup/   (NAS가 잠깐 안 붙어도 마지막 사본 유지)

CLI
  python3 music_playlist_backup.py save --file payload.json [--who default]
  python3 music_playlist_backup.py list [--limit 20]
  python3 music_playlist_backup.py verify [--id <backup_id>]
  python3 music_playlist_backup.py restore --id <backup_id> [--out out.json]

payload 형식(앱이 만들어 보낸다)
  {"app": "musewave", "version": 1, "savedAt": "...", "keys": {"mw_playlist_v1": "[...]", ...}}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
NAS_DIR = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/musewave"
LOCAL_DIR = os.path.expanduser("~/.hermes/data/musewave_backup")
KEEP = 30  # 사용자당 최근 30개 보관
MAX_BYTES = 8 * 1024 * 1024  # 8MB (localStorage 백업이라 이 이상이면 비정상)
WHO_RE = re.compile(r"^[a-z0-9_-]{1,24}$")

# 백업에서 빼는 키: 차트 캐시·관리자 플래그처럼 개인 데이터가 아닌 것
SKIP_PREFIX = ("mw_chart_", "mw_prefetch_", "mw_rankprev_", "mw_cover_kick", "mw_admin_v1")


class BackupError(Exception):
    pass


def _now():
    return datetime.now(KST)


def safe_id(who: str) -> str:
    """폴더·파일 이름으로 쓸 안전한 id 로 바꾼다.

    261213-108: 화면이 프로필 이름(예: "지우")을 그대로 보내는데, 예전 규칙은
    영문만 받아 매번 백업이 실패했다(브라우저 콘솔 400). 이제 한글 이름도
    받아 안전한 id 로 바꾼다: 영문·숫자·- _ 는 그대로 두고 나머지는
    'u' + 짧은 해시로 접는다. 같은 이름은 늘 같은 id 가 된다.
    """
    raw = (who or "default").strip()
    low = raw.lower()
    if WHO_RE.match(low):
        return low
    import hashlib
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    # 읽을 수 있는 앞부분(영숫자만) + 해시
    keep = "".join(ch for ch in low if ch.isascii() and (ch.isalnum() or ch in "-_"))[:10]
    return ("%s_%s" % (keep, h)).strip("_") if keep else "u_%s" % h


def _safe_who(who: str) -> str:
    return safe_id(who)


def _legacy_names(who: str):
    """옛 파일명(musewave_<원래 이름>_<id>.json) 후보 이름.

    261220-1138: 261220-md1343 은 파일명을 safe_id 로 쓰면서 옛 한글 파일명도 계속
    찾게 했는데, 그 옛 이름 후보에 경로 구분자나 상위참조('../evil')가 들어 있으면
    폴더 밖을 가리키는 이름을 만든다. 그래서 옛 이름 후보는 경로가 될 수 없는
    이름일 때만 돌려준다. 새 파일명은 늘 safe_id 하나만 쓴다.
    """
    if not who or who in (".", "..") or "/" in who or "\\" in who:
        return []
    return [who]


def _dirs(who: str):
    who = _safe_who(who)
    return (os.path.join(NAS_DIR, who), os.path.join(LOCAL_DIR, who))


def _ensure_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        return os.path.isdir(path) and os.access(path, os.W_OK)
    except OSError:
        return False


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".mwbak_", dir=d)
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
    """앱이 보낸 localStorage 스냅샷에서 백업 대상만 남긴다."""
    if not isinstance(keys, dict):
        raise BackupError("keys 는 객체여야 해요")
    out = {}
    for k, v in keys.items():
        if not isinstance(k, str) or not k.startswith("mw_"):
            continue
        if any(k.startswith(p) for p in SKIP_PREFIX):
            continue
        if not isinstance(v, str):
            continue
        if len(v) > 4 * 1024 * 1024:
            raise BackupError("항목 하나가 너무 커요: %s" % k)
        out[k] = v
    if not out:
        raise BackupError("백업할 내 데이터가 없어요")
    return out


def _counts(keys: dict) -> dict:
    def n(key):
        try:
            v = json.loads(keys.get(key) or "[]")
            return len(v) if isinstance(v, (list, dict)) else 0
        except Exception:
            return 0
    return {
        "keys": len(keys),
        "playlist": n("mw_playlist_v1"),
        "liked": n("mw_liked_v1"),
        "mylists": n("mw_mylists_v1"),
    }


def save(payload, who: str = "default") -> dict:
    """백업 저장 → 즉시 재읽기 검증. 성공하면 메타데이터를 돌려준다."""
    if not isinstance(payload, dict):
        raise BackupError("payload 는 객체여야 해요")
    if payload.get("app") not in (None, "musewave"):
        raise BackupError("뮤즈웨이브 백업이 아니에요")
    keys = clean_keys(payload.get("keys"))
    now = _now()
    bid = now.strftime("%Y%m%d_%H%M%S_%f")[:-3]
    body = {
        "app": "musewave",
        "version": 1,
        "backupId": bid,
        "savedAt": payload.get("savedAt") or now.isoformat(),
        "writtenAt": now.isoformat(),
        "counts": _counts(keys),
        "keys": keys,
    }
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise BackupError("백업 파일이 너무 커요 (%d bytes)" % len(raw))
    sha = hashlib.sha256(raw).hexdigest()

    nas_dir, local_dir = _dirs(who)
    written = []
    errors = []
    for label, d in (("nas", nas_dir), ("local", local_dir)):
        if not _ensure_dir(d):
            errors.append("%s: 쓰기 불가" % label)
            continue
        target = os.path.join(d, "musewave_%s_%s.json" % (safe_id(who), bid))  # 261220-md1343
        try:
            _atomic_write(target, raw)
            written.append(target)
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s" % (label, str(exc)[:80]))

    if not written:
        raise BackupError("백업 파일을 쓰지 못했어요 (%s)" % "; ".join(errors))

    # --- 검증: 방금 쓴 파일을 다시 읽어 해시·키 수를 대조 ---
    verify = verify_file(written[0], expect_sha=sha, expect_keys=len(keys))
    if not verify["ok"]:
        raise BackupError("백업 검증 실패: %s" % verify.get("error"))

    # latest.json 은 가장 최근 사본을 가리키는 포인터 (복원 기본값)
    # 261220-1800A: 포인터 쓰기 실패를 숨기지 않는다 (복원이 옛 백업을 가리킴)
    _latest_ok = 0
    for label, d in (("nas", nas_dir), ("local", local_dir)):
        if not os.path.isdir(d):
            continue
        try:
            _atomic_write(os.path.join(d, "latest.json"), raw)
            _latest_ok += 1
        except Exception as exc:  # noqa: BLE001
            errors.append("%s latest 포인터 쓰기 실패: %s" % (label, str(exc)[:80]))
        _prune(d, who)
    if _latest_ok == 0:
        raise BackupError("백업은 썼지만 latest 포인터를 못 썼어요 (%s)" % "; ".join(errors))

    return {
        "ok": True,
        "backupId": bid,
        "bytes": len(raw),
        "sha256": sha,
        "counts": body["counts"],
        "files": written,
        "verified": True,
        "warnings": errors,
    }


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
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "JSON 파싱 실패: %s" % str(exc)[:80]}
    # 261220-190: 사전이 아닌 JSON 백업은 죽지 말고 형식 아님으로 판정
    if not isinstance(body, dict):
        return {"ok": False, "error": "백업 형식이 아님"}
    keys = body.get("keys")
    if body.get("app") != "musewave" or not isinstance(keys, dict) or not keys:
        return {"ok": False, "error": "백업 형식이 아님"}
    if expect_keys and len(keys) != expect_keys:
        return {"ok": False, "error": "키 수 불일치 %d != %d" % (len(keys), expect_keys)}
    counts = body.get("counts")
    return {"ok": True, "sha256": sha, "bytes": len(raw), "keys": len(keys),
            "counts": counts if isinstance(counts, dict) and counts else _counts(keys),
            "backupId": body.get("backupId", "")}


def _list_files(d: str, who: str):
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    prefixes = {"musewave_%s_" % safe_id(who)}
    prefixes.update("musewave_%s_" % n for n in _legacy_names(who))  # 261220-md1343/1138 옛 한글 파일명도 찾는다
    for n in names:
        if not (any(n.startswith(px) for px in prefixes) and n.endswith(".json")):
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
    items = []
    seen = set()
    for src, d in (("nas", nas_dir), ("local", local_dir)):
        for it in _list_files(d, who):
            if it["file"] in seen:
                continue
            seen.add(it["file"])
            items.append({
                "backupId": (re.search(r"(\d{8}_\d{6}_\d{3})\.json$", it["file"]).group(1)
                             if re.search(r"(\d{8}_\d{6}_\d{3})\.json$", it["file"]) else it["file"]),
                "bytes": it["bytes"],
                "at": datetime.fromtimestamp(it["mtime"], KST).isoformat(),
                "where": src,
                "path": it["path"],
            })
    items.sort(key=lambda x: x["at"], reverse=True)
    latest = ""
    latest_error = ""
    for d in (nas_dir, local_dir):
        lp = os.path.join(d, "latest.json")
        if os.path.isfile(lp):
            try:
                _lb = json.load(open(lp, encoding="utf-8"))
                if not isinstance(_lb, dict) or not _lb.get("backupId"):
                    raise ValueError("latest 포인터 모양이 깨졌어요")
                latest = _lb.get("backupId", "")
            except Exception as exc:  # noqa: BLE001
                # 261220-1800A: 깨진 latest를 빈값 성공으로 숨기지 않는다
                latest = ""
                latest_error = "latest 포인터가 깨졌어요: %s" % str(exc)[:80]
            break
    return {"ok": not latest_error, "who": who, "nas": os.path.isdir(nas_dir), "latest": latest,
            "latest_error": latest_error,
            "count": len(items), "items": items[:max(1, limit)]}


def resolve(who: str, backup_id: str = "") -> str:
    """backup_id(또는 'latest')로 실제 파일 경로를 찾는다."""
    nas_dir, local_dir = _dirs(who)
    if not backup_id or backup_id == "latest":
        for d in (nas_dir, local_dir):
            p = os.path.join(d, "latest.json")
            if os.path.isfile(p):
                return p
        raise BackupError("복원할 백업이 없어요")
    if not re.match(r"^[0-9]{8}_[0-9]{6}_[0-9]{3}$", backup_id):
        raise BackupError("백업 id 형식이 이상해요")
    names = ["musewave_%s_%s.json" % (safe_id(who), backup_id)]
    names += ["musewave_%s_%s.json" % (n, backup_id) for n in _legacy_names(who)]  # 261220-md1343/1138
    for name in names:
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
    keys = clean_keys(body.get("keys"))
    return {"ok": True, "backupId": body.get("backupId", ""), "savedAt": body.get("savedAt", ""),
            "counts": _counts(keys), "keys": keys, "source": path}


def verify_all(who: str = "default") -> dict:
    nas_dir, local_dir = _dirs(who)
    results = []
    for it in _list_files(nas_dir, who) + _list_files(local_dir, who):
        if it["file"] == "latest.json":
            continue
        v = verify_file(it["path"])
        results.append({"file": it["file"], "ok": v["ok"], "error": v.get("error", "")})
    bad = [r for r in results if not r["ok"]]
    # 검수 대상이 하나도 없으면 통과가 아니라 실패로 본다 (검수 대상 없음)
    return {"ok": bool(results) and not bad, "checked": len(results), "bad": len(bad), "items": results[:50]}


def _main(argv=None):
    ap = argparse.ArgumentParser(description="MuseWave 개인 데이터 NAS 백업/복원")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_save = sub.add_parser("save")
    p_save.add_argument("--file", required=True)
    p_save.add_argument("--who", default="default")

    p_list = sub.add_parser("list")
    p_list.add_argument("--who", default="default")
    p_list.add_argument("--limit", type=int, default=20)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--who", default="default")
    p_ver.add_argument("--id", default="")

    p_res = sub.add_parser("restore")
    p_res.add_argument("--who", default="default")
    p_res.add_argument("--id", default="")
    p_res.add_argument("--out", default="")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "save":
            with open(args.file, encoding="utf-8") as f:
                payload = json.load(f)
            res = save(payload, args.who)
        elif args.cmd == "list":
            res = list_backups(args.who, args.limit)
        elif args.cmd == "verify":
            res = verify_all(args.who) if not args.id else verify_file(resolve(args.who, args.id))
        else:
            res = restore(args.who, args.id)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    json.dump({"app": "musewave", "version": 1, "keys": res["keys"]}, f, ensure_ascii=False)
    except BackupError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:200]}, ensure_ascii=False))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=None if args.cmd != "restore" else None)[:200000])
    return 0 if not (isinstance(res, dict) and res.get("ok") is False) else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(_main())
