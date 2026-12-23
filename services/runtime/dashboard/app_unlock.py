"""app_unlock.py — 모든 앱 공용 비밀번호 하나로 잠그는 통일 잠금 모듈 (261217-72).

- 설정: ~/.hermes/runtime/config/services/app_unlock.json  (0600, 해시만 저장)
  {"salt": hex, "pw_hash": hex, "secret": hex, "ver": int, "created": iso, "updated": iso}
- 상태: ~/.hermes/runtime/state/app_unlock_fail.json  (실패 횟수·차단 시각, IP별)
- 쿠키: 이름 `unlock`, Path=/, HttpOnly, SameSite=Lax, 30일. 토큰 = "<exp>.<sig>"
  sig = hmac(secret, "app_unlock:<ver>:<exp>")
  비밀번호를 바꾸면 ver 를 올려 지난 쿠키(30일)를 모두 무효화한다.
- 비밀번호 규칙: 최소 8자, 영문·숫자·특수문자 중 2종 이상(문자+숫자 권장).
- 잠금 시도: 같은 IP 에서 5회 틀리면 60초 차단.
"""
import hashlib
import hmac
import json
import os
import re
import time
import threading
from pathlib import Path

CFG = Path(os.environ.get("APP_UNLOCK_CFG") or "/home/fred9303/.hermes/runtime/config/services/app_unlock.json")
STATE = Path(os.environ.get("APP_UNLOCK_STATE") or "/home/fred9303/.hermes/runtime/state/app_unlock_fail.json")
COOKIE = "unlock"
TTL_DAYS = 30
PBKDF2_ROUNDS = 150000
MAX_FAIL = 5
BLOCK_SEC = 60
_LOCK = threading.Lock()
_CACHE = {"mtime": 0.0, "data": None}


def _read_cfg():
    try:
        mt = CFG.stat().st_mtime
    except OSError:
        return None
    if _CACHE["data"] is not None and _CACHE["mtime"] == mt:
        return _CACHE["data"]
    try:
        d = json.loads(CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not d.get("pw_hash") or not d.get("salt") or not d.get("secret"):
        return None
    _CACHE["mtime"] = mt
    _CACHE["data"] = d
    return d


def is_set():
    return _read_cfg() is not None


def _hash(pw, salt_hex, rounds=PBKDF2_ROUNDS):
    return hashlib.pbkdf2_hmac(
        "sha256", str(pw).encode("utf-8"), bytes.fromhex(salt_hex), rounds
    ).hex()


def pw_rule(pw):
    """(ok, msg) — 최소 8자, 영문·숫자·특수문자 2종 이상."""
    pw = str(pw or "")
    if len(pw) < 8:
        return False, "8자 이상으로 정해 주세요."
    if len(pw) > 64:
        return False, "64자 이하로 정해 주세요."
    kinds = 0
    if re.search(r"[A-Za-z]", pw):
        kinds += 1
    if re.search(r"[0-9]", pw):
        kinds += 1
    if re.search(r"[^A-Za-z0-9]", pw):
        kinds += 1
    if kinds < 2:
        return False, "영문·숫자·특수문자 중 2종 이상을 섞어 주세요."
    if pw.strip() != pw:
        return False, "앞뒤 공백은 넣지 말아 주세요."
    return True, ""


def verify(pw):
    cfg = _read_cfg()
    if not cfg:
        return False
    try:
        salt = str(cfg.get("salt") or "")
        want = str(cfg.get("pw_hash") or "")
        rounds = int(cfg.get("rounds") or PBKDF2_ROUNDS)
        if not salt or not want or not pw:
            return False
        return hmac.compare_digest(_hash(pw, salt, rounds), want)
    except Exception:
        return False


def set_password(pw):
    """새 비밀번호를 해시로만 저장하고 ver 를 올려 이전 쿠키를 모두 무효화한다."""
    ok, msg = pw_rule(pw)
    if not ok:
        raise ValueError(msg)
    with _LOCK:
        cfg = _read_cfg() or {}
        salt = os.urandom(16).hex()
        secret = cfg.get("secret") or os.urandom(32).hex()
        ver = int(cfg.get("ver") or 0) + 1
        now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        data = {
            "salt": salt,
            "pw_hash": _hash(pw, salt, PBKDF2_ROUNDS),
            "rounds": PBKDF2_ROUNDS,
            "secret": secret,
            "ver": ver,
            "created": cfg.get("created") or now,
            "updated": now,
        }
        CFG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CFG.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        try:
            os.chmod(str(tmp), 0o600)
        except OSError:
            pass
        os.replace(tmp, CFG)
        try:
            os.chmod(str(CFG), 0o600)
        except OSError:
            pass
        _CACHE["mtime"] = CFG.stat().st_mtime
        _CACHE["data"] = data
        return True


def version():
    cfg = _read_cfg()
    return int((cfg or {}).get("ver") or 0)


def token_new(days=TTL_DAYS):
    cfg = _read_cfg()
    if not cfg:
        return ""
    exp = int(time.time()) + days * 86400
    sig = hmac.new(
        str(cfg["secret"]).encode("utf-8"),
        ("app_unlock:%d:%d" % (int(cfg.get("ver") or 0), exp)).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return "%d.%s" % (exp, sig)


def token_ok(token):
    cfg = _read_cfg()
    if not cfg or not token or "." not in token:
        return False
    exp_s, _, sig = token.partition(".")
    try:
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    want = hmac.new(
        str(cfg["secret"]).encode("utf-8"),
        ("app_unlock:%d:%s" % (int(cfg.get("ver") or 0), exp_s)).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return hmac.compare_digest(sig, want)


def cookie_token(headers):
    try:
        raw = headers.get("Cookie", "") if headers is not None else ""
    except Exception:
        raw = ""
    for part in (raw or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v.strip()
    return ""


def cookie_ok(headers):
    return token_ok(cookie_token(headers))


def cookie_header(days=TTL_DAYS):
    tok = token_new(days)
    if not tok:
        return ""
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax" % (COOKIE, tok, days * 86400)


def clear_cookie_header():
    return "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax" % COOKIE


# ---------- 실패 횟수 / 차단 ----------
def _fail_read():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _fail_write(d):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, STATE)
    except OSError:
        pass


def block_left(key):
    """남은 차단 초. 0 이면 통과."""
    now = int(time.time())
    d = _fail_read()
    e = d.get(str(key) or "-") or {}
    until = int(e.get("until") or 0)
    return max(0, until - now)


def record_fail(key):
    now = int(time.time())
    k = str(key) or "-"
    d = _fail_read()
    d = {kk: vv for kk, vv in d.items() if isinstance(vv, dict) and (int(vv.get("until") or 0) > now or int(vv.get("last") or 0) > now - 3600)}
    e = d.get(k) or {"count": 0}
    e["count"] = int(e.get("count") or 0) + 1
    e["last"] = now
    if e["count"] >= MAX_FAIL:
        e["until"] = now + BLOCK_SEC
        e["count"] = 0
    d[k] = e
    _fail_write(d)
    return block_left(k)


def clear_fails(key):
    k = str(key) or "-"
    d = _fail_read()
    if k in d:
        d.pop(k, None)
        _fail_write(d)


def client_key(handler):
    try:
        xff = (handler.headers.get("X-Forwarded-For", "") or "").split(",")[0].strip()
        if xff:
            return xff[:64]
    except Exception:
        pass
    try:
        return str(handler.client_address[0])[:64]
    except Exception:
        return "-"
