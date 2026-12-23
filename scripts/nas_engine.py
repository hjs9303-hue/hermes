#!/usr/bin/env python3
"""Read-only Synology DSM status, backup task, snapshot, security and
update-check helper.

Usage:
    python3 nas_engine.py status
    python3 nas_engine.py backup
    python3 nas_engine.py snapshot
    python3 nas_engine.py security
    python3 nas_engine.py update

Reads the DSM account from /etc/.smbcreds, logs in over HTTPS, reads system,
volume, Hyper Backup task, share snapshot and security information, logs out,
and prints one JSON object on stdout. Only reads are performed: no backup is
started, stopped or deleted, no snapshot is created, deleted or changed, no
firewall, auto-block, account or two-factor setting is modified, and no update
is downloaded, installed, upgraded or scheduled.

Transient network failures (timeouts and connection errors) are retried once
after one second. The retry reuses the same logged-in session.
"""

import errno
import http.cookiejar
import json
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

NAS_URL = "https://192.168.219.118:5001/webapi/"
CREDS_PATH = "/etc/.smbcreds"
TIMEOUT = 15
RETRY_DELAY = 1
SNAPSHOT_API = "SYNO.Core.Share.Snapshot"
SHARE_API = "SYNO.Core.Share"
SNAPSHOT_PERMISSION_MESSAGE = (
    "권한이 없어 스냅샷 정보를 읽지 못했습니다 (계정에 관리자 권한 없음)"
)
SNAPSHOT_PERMISSION_CODES = {403, 105}
SNAPSHOT_SHARE_ADDITIONAL = json.dumps([
    "vol_path",
    "support_snapshot",
    "snapshot_count",
    "snapshot_info",
    "enable_snapshot",
])

# Security API names were confirmed against SYNO.API.Info on DSM 7.1.1.
SECURITY_FIREWALL_API = "SYNO.Core.Security.Firewall"
SECURITY_FIREWALL_PROFILE_API = "SYNO.Core.Security.Firewall.Profile"
SECURITY_AUTOBLOCK_API = "SYNO.Core.Security.AutoBlock"
SECURITY_AUTHENTICATOR_API = "SYNO.SecureSignIn.Authenticator.Info"

# Update-check APIs and versions were confirmed against SYNO.API.Info on this
# NAS (DSM 7.1.1). Only read-only methods are called: check/list, never
# download/upgrade/install/start.
UPDATE_DSM_API = "SYNO.Core.Upgrade.Server"
UPDATE_DSM_MIN_VERSION = 4
UPDATE_PACKAGE_API = "SYNO.Core.Package"
UPDATE_PACKAGE_SERVER_API = "SYNO.Core.Package.Server"
UPDATE_PACKAGE_ADDITIONAL = json.dumps([
    "status",
    "installed_info",
    "startable",
    "dsm_apps",
    "install_type",
])


class NasError(Exception):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def load_credentials():
    try:
        with open(CREDS_PATH, "r", encoding="utf-8") as handle:
            text = handle.read()
    except PermissionError:
        try:
            text = subprocess.check_output(
                ["sudo", "-n", "cat", CREDS_PATH], text=True
            , timeout=60)
        except Exception as exc:
            raise NasError(f"자격 증명 파일을 읽을 수 없습니다: {exc}")
    except OSError as exc:
        raise NasError(f"자격 증명 파일을 열 수 없습니다: {exc}")

    values = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()

    username = values.get("username")
    password = values.get("password")
    if not username or not password:
        raise NasError("자격 증명 파일에 username 또는 password가 없습니다.")
    return username, password


def build_opener():
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.HTTPSHandler(context=context),
    )


def _parse_json(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise NasError("NAS 응답이 올바른 JSON이 아닙니다.")


def _retryable_connection_error(exc):
    """True for transient network failures worth one short retry."""
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, ConnectionError):
        return True
    if isinstance(exc, urllib.error.URLError):
        return _retryable_connection_error(exc.reason)
    if isinstance(exc, OSError) and exc.errno in (
        errno.ECONNREFUSED,
        errno.ECONNRESET,
        errno.EPIPE,
        errno.ETIMEDOUT,
        errno.EHOSTUNREACH,
        errno.ENETUNREACH,
    ):
        return True
    return False


def _connection_message(exc):
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, (TimeoutError, socket.timeout)):
        return "NAS 응답이 시간 내에 오지 않았습니다."
    if isinstance(reason, ConnectionError):
        return f"NAS 연결이 끊겼습니다: {reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"NAS에 연결하지 못했습니다: {reason}"
    return f"NAS 연결이 실패했습니다: {exc}"


def post(opener, path, params):
    """POST a DSM API call, retrying transient network failures once."""
    body = urllib.parse.urlencode(params).encode("utf-8")
    request = urllib.request.Request(
        NAS_URL + path,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    last_error = None
    for attempt in (0, 1):
        try:
            with opener.open(request, timeout=TIMEOUT) as response:
                raw = response.read().decode("utf-8", "replace")
            return _parse_json(raw)
        except urllib.error.HTTPError as exc:
            # A gateway timeout (504) or unavailable service (502/503) can be
            # transient. Other HTTP errors are returned as-is.
            if attempt == 0 and exc.code in (502, 503, 504):
                exc.read()
                time.sleep(RETRY_DELAY)
                continue
            raw = exc.read().decode("utf-8", "replace")
            return _parse_json(raw)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
            last_error = exc
            if attempt == 0 and _retryable_connection_error(exc):
                time.sleep(RETRY_DELAY)
                continue
            raise NasError(_connection_message(exc))
    raise NasError(_connection_message(last_error))


def login(opener, username, password):
    result = post(
        opener,
        "auth.cgi",
        {
            "api": "SYNO.API.Auth",
            "version": "6",
            "method": "login",
            "account": username,
            "passwd": password,
            "session": "DSM",
            "format": "cookie",
        },
    )
    if not result.get("success"):
        code = (result.get("error") or {}).get("code")
        raise NasError(
            f"NAS 로그인에 실패했습니다 (오류 코드 {code}).", code=code
        )
    return (result.get("data") or {}).get("sid")


def logout(opener):
    result = post(
        opener,
        "auth.cgi",
        {
            "api": "SYNO.API.Auth",
            "version": "6",
            "method": "logout",
            "session": "DSM",
        },
    )
    if not result.get("success"):
        code = (result.get("error") or {}).get("code")
        raise NasError(
            f"NAS 로그아웃에 실패했습니다 (오류 코드 {code}).", code=code
        )


def api(opener, sid, api_name, version, method, extra=None):
    params = {
        "api": api_name,
        "version": str(version),
        "method": method,
    }
    if sid:
        params["sid"] = sid
    if extra:
        params.update(extra)

    result = post(opener, "query.cgi", params)
    if not result.get("success"):
        code = (result.get("error") or {}).get("code")
        raise NasError(
            f"{api_name} {method} 요청에 실패했습니다 (오류 코드 {code}).",
            code=code,
        )
    return result.get("data") or {}


def to_int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def read_system(opener, sid):
    data = api(opener, sid, "SYNO.Core.System", 1, "info")
    model = (data.get("model") or "").strip()
    dsm = (data.get("firmware_ver") or "").strip()
    uptime = (data.get("up_time") or "").strip()
    if not model or not dsm or not uptime:
        raise NasError(
            "NAS 시스템 정보에서 모델, DSM 버전, 가동시간을 확인하지 못했습니다."
        )
    return model, dsm, uptime


def read_volumes(opener, sid):
    data = api(
        opener,
        sid,
        "SYNO.Core.Storage.Volume",
        1,
        "list",
        {"limit": "-1", "offset": "0", "location": "internal"},
    )

    volumes = []
    for item in data.get("volumes") or []:
        total = to_int(item.get("size_total_byte"))
        free = to_int(item.get("size_free_byte"))
        if total <= 0:
            continue

        used = max(0, total - free)
        used_pct = round(used / total * 100, 1)
        name = (
            (item.get("display_name") or "").strip()
            or (item.get("volume_path") or "").strip()
        )
        if not name:
            continue
        volumes.append({"name": name, "used_pct": used_pct})

    if not volumes:
        raise NasError("NAS 볼륨 정보를 확인하지 못했습니다.")
    return volumes


def backup_result_label(value):
    """Map a Synology last_bkp_result code to 성공 / 실패 / 모름."""
    text = str(value or "").strip().lower()
    if not text:
        return "모름"
    if text in ("done", "success", "successful", "completed"):
        return "성공"
    if text in ("fail", "failed", "failure", "interrupt", "canceled", "cancelled"):
        return "실패"
    if "fail" in text or "partial" in text or "interrupt" in text:
        return "실패"
    return "모름"


def read_backup_tasks(opener, sid):
    """List Hyper Backup tasks with their last run time and result."""
    attempts = (
        ["last_bkp_time", "last_bkp_end_time", "last_bkp_result", "next_bkp_time", "schedule"],
        ["last_bkp_time", "last_bkp_end_time", "last_bkp_result", "next_bkp_time"],
    )
    data = None
    last_error = None
    for extra in attempts:
        try:
            data = api(
                opener,
                sid,
                "SYNO.Backup.Task",
                1,
                "list",
                {"additional": json.dumps(extra)},
            )
            break
        except NasError as exc:
            last_error = exc
    if data is None:
        raise last_error

    tasks = []
    for item in data.get("task_list") or []:
        last_run = (
            (item.get("last_bkp_time") or "").strip()
            or (item.get("last_bkp_end_time") or "").strip()
        )
        schedule = item.get("schedule") or {}
        tasks.append({
            "name": (item.get("name") or "").strip(),
            "type": (item.get("data_type") or "").strip() or "unknown",
            "last_run": last_run or "모름",
            "last_result": backup_result_label(item.get("last_bkp_result")),
            "enabled": bool(schedule.get("schedule_enable", True)),
        })
    return tasks


def _api_info(opener, sid, query):
    return api(opener, sid, "SYNO.API.Info", 1, "query", {"query": query})


def _snapshot_api_version(info, api_name):
    entry = info.get(api_name) or {}
    max_version = to_int(entry.get("maxVersion"))
    return 2 if max_version >= 2 else 1


def resolve_snapshot_api(opener, sid):
    """Return (api_name, version), confirming the API through SYNO.API.Info."""
    try:
        info = _api_info(opener, sid, SNAPSHOT_API)
    except NasError:
        info = {}
    if isinstance(info, dict) and SNAPSHOT_API in info:
        return SNAPSHOT_API, _snapshot_api_version(info, SNAPSHOT_API)

    # The exact lookup can fail on some DSM builds; list all APIs and pick a
    # share snapshot API from the candidates.
    try:
        all_info = _api_info(opener, sid, "")
    except NasError:
        all_info = {}
    if isinstance(all_info, dict) and all_info:
        candidates = sorted(
            name
            for name in all_info
            if "snapshot" in name.lower() and "share" in name.lower()
        )
        if candidates:
            api_name = candidates[0]
            return api_name, _snapshot_api_version(all_info, api_name)

    # Last resort: the documented API, so the verb fails clearly if absent.
    return SNAPSHOT_API, 2


def _list_share_snapshots(opener, sid, api_name, version, share_name):
    data = api(
        opener,
        sid,
        api_name,
        version,
        "list",
        {
            "name": share_name,
            "offset": "0",
            "limit": "-1",
            "additional": json.dumps(["desc", "lock", "schedule_snapshot"]),
        },
    )
    return data.get("snapshots") or []


def _snapshot_epoch(item):
    for key in ("create_time", "snapshot_time", "time_create"):
        value = item.get(key)
        if isinstance(value, (int, float)):
            number = float(value)
        elif isinstance(value, str) and value.strip().lstrip("+-").isdigit():
            number = float(value.strip())
        else:
            continue
        try:
            return datetime.fromtimestamp(number, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _latest_snapshot_time(snapshots):
    timed = [(_snapshot_epoch(item), index) for index, item in enumerate(snapshots)]
    timed = [(stamp, index) for stamp, index in timed if stamp is not None]
    if timed:
        _, index = max(timed, key=lambda pair: pair[0])
        item = snapshots[index]
    else:
        # DSM returns share snapshots newest first.
        item = snapshots[0]
    value = item.get("time")
    if value not in (None, ""):
        return str(value)
    stamp = _snapshot_epoch(item)
    if stamp is not None:
        return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    for key in ("create_time", "snapshot_time", "time_create"):
        value = item.get(key)
        if value not in (None, ""):
            return str(value)
    return "모름"


def _share_snapshot_enabled(opener, sid, api_name, share_name, snapshots):
    try:
        schedule = api(opener, sid, api_name, 1, "get_schedule", {"name": share_name})
    except NasError:
        # Snapshots exist, so the share is snapshot-enabled even if the
        # schedule endpoint is unavailable.
        return True
    enabled = schedule.get("enable_snapshot_schedule")
    if enabled is None:
        return bool(snapshots)
    return bool(enabled)


def _is_permission_error(exc):
    return isinstance(exc, NasError) and exc.code in SNAPSHOT_PERMISSION_CODES


def _share_snapshot_support(share):
    """Return the DSM share-level snapshot support flag, or None if absent."""
    value = share.get("support_snapshot")
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _snapshot_count_from_share(share):
    """Return a DSM-provided snapshot count, or None when it does not expose one."""
    info = share.get("snapshot_info")
    if isinstance(info, str):
        try:
            info = json.loads(info)
        except json.JSONDecodeError:
            info = None
    if isinstance(info, dict):
        raw = info.get("snapshot_count")
    else:
        raw = share.get("snapshot_count")
    if raw is None or raw == "":
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def read_share_snapshot_metadata(opener, sid):
    """Read shares and any snapshot-related fields DSM exposes for them.

    Returns (shares, counts), where counts maps a share name to an integer
    snapshot count or None when the DSM does not provide that field.  The
    additional fields are optional: a DSM that does not know them simply
    omits them instead of failing.
    """
    data = api(
        opener,
        sid,
        SHARE_API,
        1,
        "list",
        {"limit": "-1", "offset": "0", "additional": SNAPSHOT_SHARE_ADDITIONAL},
    )
    shares = data.get("shares") or []
    counts = {}
    for share in shares:
        name = (share.get("name") or "").strip()
        if name:
            counts[name] = _snapshot_count_from_share(share)
    return shares, counts


def read_snapshot_targets(opener, sid):
    """List shares that have snapshots, with count, latest time and schedule."""
    api_name, version = resolve_snapshot_api(opener, sid)
    try:
        shares, counts = read_share_snapshot_metadata(opener, sid)
    except NasError as exc:
        if _is_permission_error(exc):
            raise NasError(SNAPSHOT_PERMISSION_MESSAGE, code=exc.code)
        raise
    if not shares:
        raise NasError("공유폴더 목록을 확인하지 못했습니다.")

    targets = []
    for share in shares:
        name = (share.get("name") or "").strip()
        if not name:
            continue
        try:
            snapshots = _list_share_snapshots(opener, sid, api_name, version, name)
        except NasError as exc:
            if not _is_permission_error(exc):
                raise
            count = counts.get(name)
            if count is not None and count > 0:
                # The share endpoint reports snapshots the list endpoint did
                # not return; report the count instead of a false empty.
                targets.append({
                    "target": name,
                    "count": count,
                    "latest": "모름",
                    "enabled": _share_snapshot_enabled(opener, sid, api_name, name, []),
                })
                continue
            raise NasError(SNAPSHOT_PERMISSION_MESSAGE, code=exc.code)

        if not snapshots:
            count = counts.get(name)
            if count is not None and count > 0:
                # The share endpoint reports snapshots the list endpoint did
                # not return; report the count instead of a false empty.
                targets.append({
                    "target": name,
                    "count": count,
                    "latest": "모름",
                    "enabled": _share_snapshot_enabled(opener, sid, api_name, name, []),
                })
            continue

        targets.append({
            "target": name,
            "count": len(snapshots),
            "latest": _latest_snapshot_time(snapshots),
            "enabled": _share_snapshot_enabled(opener, sid, api_name, name, snapshots),
        })

    if not targets:
        support_values = [
            _share_snapshot_support(share)
            for share in shares
            if (share.get("name") or "").strip()
        ]
        count_values = [
            counts.get((share.get("name") or "").strip())
            for share in shares
            if (share.get("name") or "").strip()
        ]
        counts_complete = bool(count_values) and all(
            value is not None for value in count_values
        )
        if (
            support_values
            and all(value is False for value in support_values)
            and not counts_complete
        ):
            # Every share says snapshots are unsupported and the DSM did not
            # provide a complete count.  That is not the same as a verified
            # empty list, so fail instead of reporting a false "no snapshots".
            raise NasError(
                "볼륨이 ext4라 스냅샷 기능이 없습니다(권한 문제 아님)."
            )

    targets.sort(key=lambda item: item["target"])
    return targets


def _to_bool(value):
    """Return a DSM boolean as True/False, or None when it cannot be read."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("true", "1", "yes", "on"):
            return True
        if text in ("false", "0", "no", "off"):
            return False
    return None


def _optional_int(value):
    """Return an integer from a DSM numeric value, or None when absent/invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _copy_optional_int(source, key, target, target_key):
    """Copy a numeric field only when the DSM response contains that key."""
    if key not in source:
        return
    target[target_key] = _optional_int(source.get(key))


def _count_profile_rules(profile):
    """Count every rule listed in a firewall profile."""
    total = 0

    def walk(node):
        nonlocal total
        if isinstance(node, dict):
            rules = node.get("rules")
            if isinstance(rules, list):
                total += len(rules)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(profile)
    return total


def _security_api_version(opener, sid, api_name):
    """Return the API's maximum version from SYNO.API.Info, or None."""
    try:
        info = _api_info(opener, sid, api_name)
    except NasError:
        return None
    if not isinstance(info, dict) or api_name not in info:
        return None
    version = to_int(info[api_name].get("maxVersion"))
    return version or 1


def _security_error_text(exc):
    """Turn a DSM/NAS error into a short Korean explanation."""
    code = getattr(exc, "code", None)
    reasons = {
        101: "파라미터가 잘못되었습니다",
        102: "API가 없습니다",
        103: "메서드가 없습니다",
        105: "권한이 없습니다",
        114: "지원되지 않습니다",
        119: "사용자 권한이 없습니다",
        403: "권한이 없습니다",
    }
    if code is None:
        return str(exc)
    return f"오류 코드 {code}: {reasons.get(code, '알 수 없는 오류')}"


def _read_security_firewall(opener, sid, notes):
    """Read the enabled firewall state and, when possible, its profile rule count."""
    version = _security_api_version(opener, sid, SECURITY_FIREWALL_API)
    if version is None:
        raise NasError(
            "방화벽 API(SYNO.Core.Security.Firewall)를 "
            "SYNO.API.Info에서 찾을 수 없습니다."
        )
    try:
        data = api(opener, sid, SECURITY_FIREWALL_API, version, "get")
    except NasError as exc:
        raise NasError(
            f"방화벽 상태를 읽지 못했습니다 ({_security_error_text(exc)}).",
            code=exc.code,
        ) from exc
    enabled = _to_bool(data.get("enable_firewall"))
    if enabled is None:
        raise NasError(
            "방화벽 켜짐 상태를 읽지 못했습니다 "
            "(enable_firewall 값이 없거나 해석할 수 없습니다)."
        )

    result = {"enabled": enabled}
    profile_name = str(data.get("profile_name") or "").strip()
    if profile_name:
        result["profile"] = profile_name
        profile_version = _security_api_version(
            opener, sid, SECURITY_FIREWALL_PROFILE_API
        )
        if profile_version is None:
            notes.append(
                "방화벽 규칙 수를 읽지 못했습니다 "
                "(방화벽 프로필 API가 SYNO.API.Info에 없습니다)."
            )
        else:
            try:
                profile = api(
                    opener,
                    sid,
                    SECURITY_FIREWALL_PROFILE_API,
                    profile_version,
                    "get",
                    {"name": profile_name},
                )
                result["rules"] = _count_profile_rules(profile)
            except NasError as exc:
                notes.append(
                    "방화벽 규칙 수를 읽지 못했습니다 "
                    f"({_security_error_text(exc).rstrip('.')})."
                )
    return result


def _read_security_autoblock(opener, sid):
    """Read the auto-block enable state and its configured thresholds."""
    version = _security_api_version(opener, sid, SECURITY_AUTOBLOCK_API)
    if version is None:
        raise NasError(
            "자동 차단 API(SYNO.Core.Security.AutoBlock)를 "
            "SYNO.API.Info에서 찾을 수 없습니다."
        )
    try:
        data = api(opener, sid, SECURITY_AUTOBLOCK_API, version, "get")
    except NasError as exc:
        raise NasError(
            f"자동 차단 상태를 읽지 못했습니다 ({_security_error_text(exc)}).",
            code=exc.code,
        ) from exc
    enabled = _to_bool(data.get("enable"))
    if enabled is None:
        raise NasError(
            "자동 차단 켜짐 상태를 읽지 못했습니다 "
            "(enable 값이 없거나 해석할 수 없습니다)."
        )

    result = {"enabled": enabled}
    _copy_optional_int(data, "attempts", result, "attempts")
    _copy_optional_int(data, "within_mins", result, "window_minutes")
    _copy_optional_int(data, "expire_day", result, "ban_days")
    return result


def _read_security_two_factor(opener, sid):
    """Read the Secure SignIn package/authentication state when available."""
    version = _security_api_version(opener, sid, SECURITY_AUTHENTICATOR_API)
    if version is None:
        raise NasError(
            "2단계 인증 API(SYNO.SecureSignIn.Authenticator.Info)를 "
            "SYNO.API.Info에서 찾을 수 없습니다."
        )
    try:
        data = api(opener, sid, SECURITY_AUTHENTICATOR_API, version, "get")
    except NasError as exc:
        raise NasError(_security_error_text(exc), code=exc.code) from exc
    package = _to_bool(data.get("pkg_enable"))
    secure = _to_bool(data.get("sa_enable"))
    if package is None and secure is None:
        raise NasError(
            "2단계 인증 상태를 읽지 못했습니다 "
            "(pkg_enable/sa_enable 값이 없거나 해석할 수 없습니다)."
        )

    if package is True and secure is True:
        state = "켜짐"
    elif package is False and secure is False:
        state = "꺼짐"
    else:
        state = "부분 켜짐"

    details = []
    if package is not None:
        details.append(
            f"Secure SignIn 패키지 {'켜짐' if package else '꺼짐'}"
        )
    if secure is not None:
        details.append(
            f"Secure Authentication {'켜짐' if secure else '꺼짐'}"
        )
    return {"state": state, "detail": ", ".join(details)}


def read_security(opener, sid):
    """Build the read-only security JSON.

    Firewall and auto-block are required: if either cannot be read, NasError
    propagates and the caller exits with code 1. Optional details such as the
    firewall rule count and two-factor status are omitted with a note when the
    NAS does not expose them, so an absent value is never reported as a read
    failure of the required checks.
    """
    notes = []
    firewall = _read_security_firewall(opener, sid, notes)
    autoblock = _read_security_autoblock(opener, sid)

    result = {
        "ok": True,
        "firewall": "켜짐" if firewall["enabled"] else "꺼짐",
        "autoblock": "켜짐" if autoblock["enabled"] else "꺼짐",
    }
    if firewall.get("profile"):
        result["firewall_profile"] = firewall["profile"]
    if "rules" in firewall:
        result["firewall_rules"] = firewall["rules"]
    if "attempts" in autoblock:
        result["autoblock_attempts"] = autoblock["attempts"]
    if "window_minutes" in autoblock:
        result["autoblock_window_minutes"] = autoblock["window_minutes"]
    if "ban_days" in autoblock:
        result["autoblock_ban_days"] = autoblock["ban_days"]

    try:
        two_factor = _read_security_two_factor(opener, sid)
    except NasError as exc:
        two_factor = None
        notes.append(
            "2단계 인증 상태를 읽지 못했습니다 "
            f"({_security_error_text(exc).rstrip('.')})."
        )
    if two_factor is not None:
        result["two_factor"] = two_factor["state"]
        result["two_factor_detail"] = two_factor["detail"]

    if notes:
        result["notes"] = notes
    result["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    return result


def read_update(opener, sid):
    """Build the read-only update-check JSON.

    Both checks are reads: the update server is asked whether a newer DSM
    exists and Package Center's catalog is compared with installed packages.
    No download, install, upgrade, reboot or schedule change is made.
    """
    _, current, _ = read_system(opener, sid)
    firmware = _read_update_firmware(opener, sid)
    result = {
        "ok": True,
        "available": firmware["available"],
        "current": current,
        "packages": _read_update_packages(opener, sid),
    }
    if firmware["available"]:
        result["latest"] = firmware["latest"]
    return result


def _api_max_version(opener, sid, api_name):
    """Return the API's maximum version from SYNO.API.Info, or None."""
    try:
        info = _api_info(opener, sid, api_name)
    except NasError:
        return None
    if not isinstance(info, dict) or api_name not in info:
        return None
    version = to_int(info[api_name].get("maxVersion"))
    return version or None


def _version_tuple(value):
    """Build a sortable tuple from a Synology package version.

    Versions look like 1.3.2-1037: the part after the dash is the build
    number, compared numerically so 1.3.2-1037 beats 1.3.2-1031.
    """
    text = str(value or "").strip()
    main, _, build = text.partition("-")
    parts = []
    for piece in main.split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    try:
        build_number = int(build or 0)
    except ValueError:
        build_number = 0
    return tuple(parts[:3]) + (build_number,)


def _read_update_firmware(opener, sid):
    """Check whether a newer DSM is offered by Synology's update server."""
    max_version = _api_max_version(opener, sid, UPDATE_DSM_API)
    if max_version is None:
        raise NasError(
            f"DSM 업데이트 확인 API({UPDATE_DSM_API})를 "
            "SYNO.API.Info에서 찾을 수 없습니다."
        )
    if max_version < UPDATE_DSM_MIN_VERSION:
        raise NasError(
            f"DSM 업데이트 확인 API({UPDATE_DSM_API})의 버전이 "
            f"{UPDATE_DSM_MIN_VERSION}보다 낮습니다."
        )
    try:
        data = api(opener, sid, UPDATE_DSM_API, max_version, "check")
    except NasError as exc:
        raise NasError(
            f"DSM 업데이트 여부를 읽지 못했습니다 "
            f"({_security_error_text(exc)}).",
            code=exc.code,
        ) from exc
    update = data.get("update") or {}
    available = _to_bool(update.get("available"))
    if available is None:
        raise NasError(
            "DSM 업데이트 여부를 읽지 못했습니다 "
            "(available 값이 없거나 해석할 수 없습니다)."
        )
    latest = str(update.get("version") or "").strip()
    if available and not latest:
        raise NasError("새 DSM 버전 응답은 받았지만 버전 문자열이 없습니다.")
    return {"available": available, "latest": latest or None}


def _read_update_packages(opener, sid):
    """List installed packages whose Package Center version is newer.

    The installed list and the package catalog are read only; nothing is
    downloaded or installed.
    """
    installed_data = api(
        opener,
        sid,
        UPDATE_PACKAGE_API,
        2,
        "list",
        {"additional": UPDATE_PACKAGE_ADDITIONAL},
    )
    catalog_data = api(opener, sid, UPDATE_PACKAGE_SERVER_API, 2, "list")

    installed = {}
    for item in installed_data.get("packages") or []:
        package_id = str(item.get("id") or "").strip()
        version = str(item.get("version") or "").strip()
        if package_id and version:
            installed[package_id] = item

    catalog = {}
    for item in catalog_data.get("packages") or []:
        package_id = str(item.get("id") or "").strip()
        if package_id:
            catalog[package_id] = item

    updates = []
    for package_id, item in installed.items():
        newest = catalog.get(package_id)
        if newest is None:
            continue
        current = str(item.get("version") or "").strip()
        latest = str(newest.get("version") or "").strip()
        if not current or not latest:
            continue
        if newest.get("qinst") is False or newest.get("qupgrade") is False:
            # The catalog marks these as not installable / not upgradable.
            continue
        if not _version_tuple(latest) > _version_tuple(current):
            continue
        updates.append({
            "name": str(item.get("name") or package_id).strip(),
            "current": current,
            "latest": latest,
        })
    updates.sort(key=lambda entry: entry["name"])
    return updates


def main(argv):
    if len(argv) != 2 or argv[1] not in (
        "status",
        "backup",
        "snapshot",
        "security",
        "update",
    ):
        print(
            json.dumps(
                {
                    "ok": False,
                    "why": "사용법: nas_engine.py status | backup | snapshot | security | update",
                },
                ensure_ascii=False,
            )
        )
        return 1

    opener = None
    sid = None
    logged_in = False

    try:
        username, password = load_credentials()
        opener = build_opener()
        sid = login(opener, username, password)
        logged_in = True

        if argv[1] == "backup":
            tasks = read_backup_tasks(opener, sid)
            print(json.dumps({"ok": True, "tasks": tasks}, ensure_ascii=False))
            return 0

        if argv[1] == "snapshot":
            snapshots = read_snapshot_targets(opener, sid)
            print(json.dumps({"ok": True, "snapshots": snapshots}, ensure_ascii=False))
            return 0

        if argv[1] == "security":
            result = read_security(opener, sid)
            print(json.dumps(result, ensure_ascii=False))
            return 0

        if argv[1] == "update":
            result = read_update(opener, sid)
            print(json.dumps(result, ensure_ascii=False))
            return 0

        model, dsm, uptime = read_system(opener, sid)
        volumes = read_volumes(opener, sid)

        result = {
            "ok": True,
            "model": model,
            "dsm": dsm,
            "uptime": uptime,
            "volumes": volumes,
        }
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except NasError as exc:
        print(json.dumps({"ok": False, "why": str(exc)}, ensure_ascii=False))
        return 1
    except Exception as exc:
        print(
            json.dumps(
                {"ok": False, "why": f"예상치 못한 오류: {exc}"},
                ensure_ascii=False,
            )
        )
        return 1
    finally:
        if opener is not None and logged_in:
            try:
                logout(opener)
            except Exception:
                print("경고: NAS 로그아웃에 실패했습니다.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main(sys.argv))