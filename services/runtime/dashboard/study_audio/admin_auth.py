"""study_audio.admin_auth — 뮤직앱 관리자 비밀번호 서버 확인 (261213).

비밀번호는 music.html에 평문으로 있었어요. 이제 서버 설정 파일에만
해시로 두고, 화면 파일에는 없어요. 확인은 서버에서 하고, 맞으면
만료시간+서명이 든 쿠키(mw_admin)를 줘요. 공부방 세션(sa 쿠키)과
같은 방식이라 서버에 세션을 따로 저장하지 않아요.
공부방 세션도 믿어요. 공부방은 비밀번호 잠금이 걸린 가족용이라,
그 세션이 있으면 관리자 일도 돼요.
"""
import hashlib
import hmac
import json
import time
from pathlib import Path

_ADMIN_CFG = Path("/home/fred9303/.hermes/services/runtime/config/musewave_admin.json")
_ADMIN_COOKIE = "mw_admin"
_ADMIN_TTL = 12 * 3600  # 12시간
_ADMIN_CFG_CACHE = {"mtime": 0, "data": None}
_ADMIN_DENY_FILE = Path("/home/fred9303/.hermes/services/runtime/config/musewave_admin_denied.json")
_ADMIN_DENY = {"mtime": 0, "data": None}


def _admin_cfg():
    try:
        mtime = _ADMIN_CFG.stat().st_mtime
    except OSError:
        return None
    if _ADMIN_CFG_CACHE["data"] is not None and _ADMIN_CFG_CACHE["mtime"] == mtime:
        return _ADMIN_CFG_CACHE["data"]
    try:
        data = json.loads(_ADMIN_CFG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    _ADMIN_CFG_CACHE["mtime"] = mtime
    _ADMIN_CFG_CACHE["data"] = data
    return data


def _app_unlock():
    try:
        import app_unlock as _au
        return _au
    except Exception:
        return None


def _mw_admin_pw_ok(pw):
    # 261217-72: 모든 앱 공용 비밀번호(unlock)가 정해져 있으면 그것으로 확인한다
    _au = _app_unlock()
    if _au and _au.is_set():
        return _au.verify(pw)
    cfg = _admin_cfg()
    if not cfg:
        return False
    try:
        salt = str(cfg.get("salt") or "")
        want = str(cfg.get("pw_hash") or "")
        got = hashlib.sha256((salt + str(pw or "")).encode("utf-8")).hexdigest()
        return bool(salt and want and hmac.compare_digest(got, want))
    except Exception:
        return False


def _mw_admin_token_new():
    cfg = _admin_cfg()
    if not cfg or not cfg.get("secret"):
        return ""
    exp = int(time.time()) + _ADMIN_TTL
    sig = hmac.new(str(cfg["secret"]).encode("utf-8"),
                   ("mw_admin:" + str(exp)).encode("utf-8"),
                   hashlib.sha256).hexdigest()[:32]
    return "%d.%s" % (exp, sig)


def _mw_admin_token_ok(token):
    cfg = _admin_cfg()
    if not cfg or not cfg.get("secret") or not token or "." not in token:
        return False
    exp_s, _, sig = token.partition(".")
    try:
        exp = int(exp_s)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    want = hmac.new(str(cfg["secret"]).encode("utf-8"),
                    ("mw_admin:" + exp_s).encode("utf-8"),
                    hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, want):
        return False
    return not _admin_deny_hit(token)


def _admin_deny_load():
    try:
        mtime = _ADMIN_DENY_FILE.stat().st_mtime
    except OSError:
        return {}
    if _ADMIN_DENY["data"] is not None and _ADMIN_DENY["mtime"] == mtime:
        return _ADMIN_DENY["data"]
    try:
        data = json.loads(_ADMIN_DENY_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    now = int(time.time())
    data = {k: v for k, v in data.items() if isinstance(v, int) and v > now}
    _ADMIN_DENY["mtime"] = mtime
    _ADMIN_DENY["data"] = data
    return data


def _admin_deny_add(token, exp):
    try:
        h = hashlib.sha256(token.encode("utf-8")).hexdigest()
        data = _admin_deny_load()
        data[h] = exp
        tmp = _ADMIN_DENY_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(_ADMIN_DENY_FILE)
        try:
            _ADMIN_DENY_FILE.chmod(0o600)
        except OSError:
            pass
        _ADMIN_DENY["data"] = data
        try:
            _ADMIN_DENY["mtime"] = _ADMIN_DENY_FILE.stat().st_mtime
        except OSError:
            pass
    except OSError:
        pass


def _admin_deny_hit(token):
    try:
        h = hashlib.sha256(token.encode("utf-8")).hexdigest()
        return h in _admin_deny_load()
    except Exception:
        return False


def _mw_admin_token_of(h):
    try:
        raw = h.headers.get("Cookie", "") if hasattr(h, "headers") else ""
    except Exception:
        raw = ""
    for part in (raw or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == _ADMIN_COOKIE:
            return v.strip()
    return ""


def _mw_admin_ok(h):
    _au = _app_unlock()
    if _au and _au.is_set():
        try:
            if _au.cookie_ok(h.headers):
                return True
        except Exception:
            pass
    if _mw_admin_token_ok(_mw_admin_token_of(h)):
        return True
    try:
        if h._study_app_session_ok():
            return True
    except Exception:
        pass
    return False


def _mw_admin_send(h, obj, code=200, cookie=None):
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    h.send_response(code)
    h.send_header("Content-Type", "application/json; charset=utf-8")
    h.send_header("Content-Length", str(len(body)))
    h.send_header("Cache-Control", "no-store")
    if cookie:
        h.send_header("Set-Cookie", cookie)
    h.end_headers()
    try:
        h.wfile.write(body)
    except (BrokenPipeError, ConnectionResetError):
        pass


def _mw_admin_handle_login(h):
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    if n <= 0 or n > 4096:
        return _mw_admin_send(h, {"ok": False, "error": "bad_request"}, 400)
    try:
        body = json.loads(h.rfile.read(n).decode("utf-8"))
    except (ValueError, OSError):
        return _mw_admin_send(h, {"ok": False, "error": "bad_request"}, 400)
    if not isinstance(body, dict):
        return _mw_admin_send(h, {"ok": False, "error": "bad_request"}, 400)
    _au = _app_unlock()
    if _au and _au.is_set():
        # 261217-72: 통일 잠금 — 5회 틀리면 60초 막힘, 맞으면 unlock 쿠키를 준다
        key = _au.client_key(h)
        left = _au.block_left(key)
        if left > 0:
            return _mw_admin_send(h, {"ok": False, "error": "too_many_tries",
                                      "retry_after": left}, 429)
        if _au.verify(body.get("pw")):
            _au.clear_fails(key)
            return _mw_admin_send(h, {"ok": True}, 200, cookie=_au.cookie_header())
        _au.record_fail(key)
        return _mw_admin_send(h, {"ok": False, "error": "wrong_password"}, 401)
    if _mw_admin_pw_ok(body.get("pw")):
        token = _mw_admin_token_new()
        if not token:
            return _mw_admin_send(h, {"ok": False, "error": "not_configured"}, 500)
        cookie = "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax" % (
            _ADMIN_COOKIE, token, _ADMIN_TTL)
        return _mw_admin_send(h, {"ok": True}, 200, cookie=cookie)
    time.sleep(0.5)
    return _mw_admin_send(h, {"ok": False, "error": "wrong_password"}, 401)


def _mw_admin_handle_logout(h):
    token = _mw_admin_token_of(h)
    if token:
        exp_s, _, _sig = token.partition(".")
        try:
            exp = int(exp_s)
        except ValueError:
            exp = 0
        if exp > int(time.time()):
            _admin_deny_add(token, exp)
    cookie = "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax" % _ADMIN_COOKIE
    return _mw_admin_send(h, {"ok": True}, 200, cookie=cookie)


def _mw_admin_handle_status(h):
    return _mw_admin_send(h, {"ok": True, "admin": _mw_admin_ok(h)}, 200)
