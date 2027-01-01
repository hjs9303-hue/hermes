#!/usr/bin/env python3
"""Unified 0-token security & connectivity scanner (shared standard: skills/sec-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/sec_bug_scan.py
  python3 ~/.hermes/scripts/sec_bug_scan.py --json
"""
import collections
import json
import os
import pathlib
import re
import stat
import sys
import time


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/state").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"


H = _resolve_hermes_home()


def _check_auth_state(hits: dict, now: float) -> None:
    """Check auth_health.json and auth_expiry.json without reading secret values."""
    ah_path = H / "state/auth_health.json"
    if ah_path.exists():
        try:
            ah = json.loads(ah_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(ah, dict):
                ns = str(ah.get("naver_status", ""))
                if ns and any(t in ns.upper() for t in ("401", "403", "EXPIRED", "FAIL", "ERROR")) and "NO_RECENT_401" not in ns.upper():
                    hits["auth_401_403_signs"].append(f"naver_status:{ns[:40]}")
                oauth = ah.get("oauth")
                if isinstance(oauth, dict):
                    for item in (oauth.get("expiring") or [])[:5]:
                        acct = item.get("account", "unknown") if isinstance(item, dict) else str(item)
                        hits["naver_yt_cookie_expiry"].append(f"oauth_expiring:{acct[:40]}")
                    for item in (oauth.get("failed") or [])[:5]:
                        acct = item.get("account", "unknown") if isinstance(item, dict) else str(item)
                        hits["auth_401_403_signs"].append(f"oauth_failed:{acct[:40]}")
                for k, v in ah.items():
                    kl = k.lower()
                    if any(t in kl for t in ("naver", "youtube", "yt", "google", "cookie", "token")):
                        if isinstance(v, dict) and (
                            v.get("expired")
                            or v.get("ok") is False
                            or str(v.get("status", "")).lower() in ("expired", "fail", "error")
                        ):
                            hits["naver_yt_cookie_expiry"].append(f"auth_health:{k}")
        except Exception as exc:
            hits["naver_yt_cookie_expiry"].append(f"auth_health_parse:{type(exc).__name__}")

    ae_path = H / "state/auth_expiry.json"
    if ae_path.exists():
        try:
            ae = json.loads(ae_path.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(ae, dict):
                for k, rec in ae.items():
                    if isinstance(rec, dict) and any(t in k.lower() for t in ("naver", "youtube", "yt", "google", "oauth", "cookie")):
                        exp = float(rec.get("expires_at") or 0)
                        if exp > 0 and (exp - now) <= 3 * 86400:
                            hits["naver_yt_cookie_expiry"].append(f"auth_expiry:{k}")
        except Exception as exc:
            hits["naver_yt_cookie_expiry"].append(f"auth_expiry_parse:{type(exc).__name__}")


def _check_logs(hits: dict, now: float) -> None:
    """Scan recent logs for 401/403 auth errors and Bridge/Tailscale SSL timeouts."""
    log_dir = H / "logs"
    if not log_dir.exists():
        return
    ssl_pat = re.compile(r"(SSL.*timeout|Tailscale.*timeout|bridge.*502|ConnectTimeoutError|ReadTimeoutError)", re.I)
    auth_pat = re.compile(r"\b(401\s+Unauthorized|403\s+Forbidden|invalid_grant|token\s+expired|cookie\s+expired)\b", re.I)
    for lp in sorted(log_dir.glob("*.log")):
        try:
            if now - lp.stat().st_mtime > 86400:
                continue
            tail = lp.read_text(encoding="utf-8", errors="ignore")[-4000:]
            ssl_matches = ssl_pat.findall(tail)
            if len(ssl_matches) >= 2:
                hits["bridge_tailscale_ssl_timeout"].append(f"{lp.name}:x{len(ssl_matches)}")
            if any(t in lp.name.lower() for t in ("naver", "youtube", "yt", "google", "collect", "auth", "social")):
                auth_matches = auth_pat.findall(tail)
                if len(auth_matches) >= 2:
                    hits["auth_401_403_signs"].append(f"{lp.name}:x{len(auth_matches)}")
        except OSError:
            pass


def _check_env_secrets_perms(hits: dict) -> None:
    """Check .env and secrets/ file permissions only (never read contents)."""
    targets = [H / ".env", H / "secrets"]
    secrets_dir = H / "secrets"
    if secrets_dir.exists() and secrets_dir.is_dir():
        try:
            for p in sorted(secrets_dir.iterdir()):
                targets.append(p)
        except OSError:
            pass
    for p in targets:
        try:
            if not p.exists():
                continue
            mode = stat.S_IMODE(p.stat().st_mode)
            if mode & 0o077:
                rel = str(p.relative_to(H))
                hits["env_secrets_perm_exposed"].append(f"{rel}:mode={oct(mode)}")
        except OSError:
            pass
    state_dir = H / "state"
    if state_dir.is_dir():
        for hp in sorted(state_dir.glob("*health*.json")):
            try:
                m = stat.S_IMODE(hp.stat().st_mode)
                if m & 0o077:
                    hits["health_file_perm_exposed"].append(f"{hp.name}:mode={oct(m)}")
            except OSError:
                pass


def _check_dashboard_auth(hits: dict) -> None:
    """Verify external dashboard ports (8082/8083) have auth secret configured."""
    dash_ports_hex = {"1F92", "1F93"}  # 8082, 8083
    bound_wildcard = set()
    tcp_path = pathlib.Path("/proc/net/tcp")
    if tcp_path.exists():
        try:
            for line in tcp_path.read_text(encoding="utf-8", errors="ignore").splitlines()[1:]:
                parts = line.split()
                if len(parts) < 4 or parts[3] != "0A":  # 0A = LISTEN
                    continue
                addr, port_hex = parts[1].split(":", 1)
                if port_hex.upper() in dash_ports_hex and addr == "00000000":
                    bound_wildcard.add(int(port_hex, 16))
        except OSError:
            pass

    if bound_wildcard:
        secret_file = H / "runtime/config/services/dash_auth_secret"
        pin_file = H / "runtime/config/services/dash_auth_pin"
        if not secret_file.exists() or not pin_file.exists():
            ports_s = ",".join(str(p) for p in sorted(bound_wildcard))
            hits["dashboard_external_auth_missing"].append(f"ports={ports_s}:auth_config_missing")


# ---- 261223-CORE-076: 공용앱 개인정보/인프라용어 누출 + /private 캐시·권한 검사 ----
_PUBLIC_APPS = ("music.html", "shift.html", "study.html", "invest.html", "health.html")
_PII_PATTERNS = (
    ("pii_account", re.compile(r"fred9303")),
    ("pii_salary", re.compile(r"115740|10\s?호봉")),
    ("pii_family", re.compile(r"유주|정심")),
    ("infra_term", re.compile(r"(?<![A-Za-z0-9])N100(?![A-Za-z0-9])|(?<![A-Za-z0-9])NAS(?![A-Za-z0-9])")),
    ("work_term", re.compile(r"사번|근무지")),
)


def _check_public_app_pii(hits: dict) -> None:
    """공용앱 정적 HTML 에 개인 식별자·서버 용어가 남아 있으면 누출로 센다(값은 안 찍고 건수만)."""
    dash = H / "services/runtime/dashboard"
    if not dash.exists():
        return
    for name in _PUBLIC_APPS:
        fp = dash / name
        if not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for tag, pat in _PII_PATTERNS:
            n = len(pat.findall(text))
            if n:
                hits["public_app_pii_leak"].append(f"{name}:{tag}:x{n}")


_PRIVATE_DIRS = ("private_vault", "services/runtime/dashboard/private_vault",
                 "services/runtime/dashboard/data/private", "state/private_vault")


def _check_private_vault(hits: dict) -> None:
    """개인 보안창구 데이터 폴더가 있으면 권한 0o700/0o600 인지, 정적 폴더 안에 있으면 노출로 센다."""
    dash = H / "services/runtime/dashboard"
    for rel in _PRIVATE_DIRS:
        d = H / rel
        if not d.exists():
            continue
        try:
            dmode = stat.S_IMODE(d.stat().st_mode)
            if dmode & 0o077:
                hits["private_vault_perm_exposed"].append(f"{rel}:dir={oct(dmode)}")
            if d.is_dir():
                for p in sorted(d.rglob("*")):
                    if p.is_dir():
                        continue
                    m = stat.S_IMODE(p.stat().st_mode)
                    if m & 0o077:
                        hits["private_vault_perm_exposed"].append(f"{p.name}:mode={oct(m)}")
        except OSError:
            continue
        try:
            d.relative_to(dash)
            hits["private_vault_static_exposed"].append(rel)
        except ValueError:
            pass


def _check_private_no_store(hits: dict) -> None:
    """대시보드 라우트에 /private 경로 핸들러가 있으면 Cache-Control no-store 를 보내는지 본다."""
    routes = H / "services/runtime/dashboard/routes"
    if not routes.exists():
        return
    for fp in sorted(routes.glob("*.py")):
        try:
            t = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "/private" not in t:
            continue
        if "no-store" not in t:
            hits["private_route_cache_exposed"].append(f"{fp.name}:/private_no_no_store")


def run_scan() -> dict:
    t0 = time.monotonic()
    hits = collections.defaultdict(list)
    now = time.time()

    _check_auth_state(hits, now)
    _check_logs(hits, now)
    _check_env_secrets_perms(hits)
    _check_dashboard_auth(hits)
    _check_public_app_pii(hits)
    _check_private_vault(hits)
    _check_private_no_store(hits)

    keys = (
        "naver_yt_cookie_expiry",
        "auth_401_403_signs",
        "env_secrets_perm_exposed",
        "health_file_perm_exposed",
        "dashboard_external_auth_missing",
        "bridge_tailscale_ssl_timeout",
        "public_app_pii_leak",
        "private_vault_perm_exposed",
        "private_vault_static_exposed",
        "private_route_cache_exposed",
    )
    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        # 261231-786 체크2: 적발 있으면 ok=False (롤백 BUG_SCAN_HONEST_V1=0)
        "ok": os.getenv("BUG_SCAN_HONEST_V1", "1") == "0" or sum(len(hits[k]) for k in keys) == 0,
        "elapsed_ms": elapsed_ms,
        "counts": {k: len(hits[k]) for k in keys},
        "samples": {k: hits[k][:10] for k in keys},
    }


def main() -> int:
    as_json = "--json" in sys.argv[1:]
    res = run_scan()
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"SEC_BUG_SCAN ok={res['ok']} elapsed={res['elapsed_ms']}ms")
        for k, v in res["counts"].items():
            print(f"  [{k}] {v}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
