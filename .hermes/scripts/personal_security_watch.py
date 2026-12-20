#!/usr/bin/env python3
"""개인 보안 위험 감시 (261217-OS06) — 기존 자료를 한 위험 판으로 모은다.

새 감시 서비스를 만들지 않고, 이미 도는 결과물만 읽는다:
- 비밀 스캔:   ~/.hermes/hq/last_secret_scan.json   (gitleaks, secret-scan-daily.timer)
- 비밀 유출검사: ~/.hermes/hq/last_secret_check.json (hq_secret_guard, 로그 토큰모양·비밀파일 감시)
- 비밀 목록:    ~/.hermes/registry/secrets/.secret_registry_index.json (+ .stale_secrets.json)
- 백업 복원시험: ~/.hermes/data/backup_restore_tests.json
- 백업 상태:    ~/.hermes/state/backup-health.state
- 실패 유닛:    systemctl --user --failed
- 인증서 만료:   musewave.tail62e386.ts.net TLS 인증서 남은 날(연결 실패 시 미연동)
- 이상 트래픽:  접근 로그 원천이 없어 '미연동'으로 적는다(지어내지 않음).

비밀 값은 절대 읽어서 출력·기록하지 않는다. 파일 이름·개수·시각만 다룬다.
사용: python3 personal_security_watch.py [--json] [--save]
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path("/home/fred9303/.hermes")
STATE_OUT = HOME / "state" / "personal_security_watch.json"
SCAN = HOME / "hq" / "last_secret_scan.json"
CHECK = HOME / "hq" / "last_secret_check.json"
REG = HOME / "registry" / "secrets" / ".secret_registry_index.json"
STALE = HOME / "registry" / "secrets" / ".stale_secrets.json"
RESTORE = HOME / "data" / "backup_restore_tests.json"
BACKUP_HEALTH = HOME / "state" / "backup-health.state"
CERT_HOST = "musewave.tail62e386.ts.net"

SECRET_MAX_AGE_DAYS = 90
SCAN_STALE_HOURS = 36


def _now():
    return datetime.now(KST)


def _dt(s):
    try:
        v = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if v.tzinfo is None:
            v = v.replace(tzinfo=KST)
        return v.astimezone(KST)
    except Exception:
        return None


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def _secret_scan(now, risks):
    d = _read(SCAN)
    out = {"available": False, "last_run_at": None, "age_hours": None,
           "findings": None, "paths": None, "cleanup_ticket": "", "schedule": "02:45"}
    if not isinstance(d, dict):
        risks.append({"level": "warn", "area": "비밀 스캔", "text": "gitleaks 결과 파일이 없어요(아직 안 돈 듯)"})
        return out
    out["available"] = True
    out["last_run_at"] = d.get("last_run_at")
    out["findings"] = d.get("total_findings")
    out["paths"] = d.get("found_paths_count")
    out["cleanup_ticket"] = Path(str(d.get("cleanup_ticket") or "")).name
    out["schedule"] = str(d.get("schedule") or "")
    at = _dt(d.get("last_run_at"))
    if at:
        out["age_hours"] = round((now - at).total_seconds() / 3600, 1)
        if out["age_hours"] > SCAN_STALE_HOURS:
            risks.append({"level": "warn", "area": "비밀 스캔", "text": "마지막 스캔이 %.0f시간 전 — 02:45 타이머가 도는지 확인" % out["age_hours"]})
    if (d.get("total_findings") or 0) > 0:
        risks.append({"level": "warn", "area": "비밀 스캔", "text": "gitleaks 발견 %s건 · 경로 %s곳 → 정리 티켓 %s" % (d.get("total_findings"), d.get("found_paths_count"), out["cleanup_ticket"] or "없음")})
    return out


def _secret_check(now, risks):
    d = _read(CHECK)
    out = {"available": False, "at": None, "exposed": None, "token_shaped": None, "files_watched": None, "direct_readers": 0}
    if not isinstance(d, dict):
        risks.append({"level": "warn", "area": "비밀 유출검사", "text": "hq_secret_guard 결과가 없어요"})
        return out
    out["available"] = True
    out["at"] = d.get("시각")
    out["exposed"] = len(d.get("비밀_값_노출") or [])
    out["token_shaped"] = d.get("로그의_토큰모양")
    out["files_watched"] = d.get("감시한_비밀파일")
    out["direct_readers"] = len(d.get("금고_직접읽기_스크립트") or [])
    if out["exposed"]:
        risks.append({"level": "high", "area": "비밀 유출검사", "text": "비밀 값이 노출된 자리 %d군데" % out["exposed"]})
    if out["token_shaped"]:
        risks.append({"level": "high", "area": "비밀 유출검사", "text": "로그에서 토큰 모양 %d건" % out["token_shaped"]})
    if out["direct_readers"]:
        risks.append({"level": "info", "area": "비밀 유출검사", "text": "금고를 거치지 않고 비밀 파일을 직접 읽는 스크립트 %d개" % out["direct_readers"]})
    return out


def _secrets(now, risks):
    reg = _read(REG)
    stale = _read(STALE)
    out = {"count": 0, "perm_ok": None, "vault_connected": 0, "stale": 0, "oldest_days": None, "oldest": ""}
    if not isinstance(reg, dict):
        risks.append({"level": "warn", "area": "비밀 목록", "text": "비밀 등록부가 없어요"})
        return out
    out["count"] = len(reg)
    bad = 0
    oldest = None
    for name, meta in reg.items():
        if not isinstance(meta, dict):
            continue
        if str(meta.get("perms") or "") != "600":
            bad += 1
        if meta.get("connected_to_vault"):
            out["vault_connected"] += 1
        fp = meta.get("file")
        try:
            if fp and os.path.exists(fp):
                age = (now.timestamp() - os.path.getmtime(fp)) / 86400.0
                if oldest is None or age > oldest[0]:
                    oldest = (age, name)
        except OSError:
            pass
    out["perm_ok"] = (bad == 0)
    if oldest:
        out["oldest_days"] = round(oldest[0], 1)
        out["oldest"] = oldest[1]
        if oldest[0] > SECRET_MAX_AGE_DAYS:
            risks.append({"level": "warn", "area": "키 만료", "text": "가장 오래된 비밀 %s 가 %.0f일 됨(기준 %d일) — 교체 검토" % (oldest[1], oldest[0], SECRET_MAX_AGE_DAYS)})
    if isinstance(stale, dict):
        out["stale"] = len(stale)
    if out["stale"]:
        risks.append({"level": "warn", "area": "키 만료", "text": "오래된 비밀 표시 %d개" % out["stale"]})
    if bad:
        risks.append({"level": "high", "area": "비밀 목록", "text": "권한이 600이 아닌 비밀 파일 %d개" % bad})
    return out


def _backup(now, risks):
    d = _read(RESTORE)
    out = {"available": False, "tests": 0, "failed": 0, "last_run_at": None, "state_ok": None, "failed_units": []}
    if isinstance(d, dict):
        out["available"] = True
        h = d.get("history") or []
        out["tests"] = len(h)
        fails = [x for x in h if not x.get("ok")]
        out["failed"] = len(fails)
        out["last_run_at"] = d.get("last_run")
        out["failed_units"] = [str(x.get("unit")) for x in fails][:5]
        if fails:
            risks.append({"level": "warn", "area": "백업 복원시험", "text": "복원시험 실패 %d건 (%s)" % (len(fails), ", ".join(out["failed_units"]))})
        at = _dt(out["last_run_at"])
        if at and (now - at).days >= 7:
            risks.append({"level": "warn", "area": "백업 복원시험", "text": "복원시험이 %d일째 안 돌았어요(마지막 %s)" % ((now - at).days, out["last_run_at"])})
    try:
        txt = BACKUP_HEALTH.read_text(encoding="utf-8")
        kv = dict(line.split("=", 1) for line in txt.splitlines() if "=" in line)
        out["state_ok"] = kv.get("failed") in ("0", 0)
        out["state_check_time"] = kv.get("check_time", "")
        if str(kv.get("failed", "0")) not in ("0",):
            risks.append({"level": "high", "area": "백업 상태", "text": "백업 상태 파일 실패 %s건" % kv.get("failed")})
        if kv.get("nas_mounted") == "no":
            risks.append({"level": "high", "area": "백업 상태", "text": "NAS 마운트가 끊겨 있어요"})
    except Exception:
        pass
    return out


def _failed_units(now, risks):
    try:
        r = subprocess.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"],
                           capture_output=True, text=True, timeout=5)
        lines = [l.split()[0] for l in (r.stdout or "").splitlines() if l.strip()]
    except Exception:
        lines = []
    if lines:
        risks.append({"level": "warn", "area": "실패 유닛", "text": "실패한 사용자 유닛 %d개: %s" % (len(lines), ", ".join(lines[:4]))})
    return {"failed_units": lines[:10], "count": len(lines)}


def _cert(now, risks):
    out = {"host": CERT_HOST, "days_left": None, "error": ""}
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((CERT_HOST, 443), timeout=4) as s:
            with ctx.wrap_socket(s, server_hostname=CERT_HOST) as ss:
                cert = ss.getpeercert()
        exp = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
        out["days_left"] = (exp - now).days
        if out["days_left"] < 14:
            risks.append({"level": "warn", "area": "인증서", "text": "%s 인증서 %d일 남음" % (CERT_HOST, out["days_left"])})
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)[:80]
    return out


def build_watch(now=None):
    now = now or _now()
    risks = []
    scan = _secret_scan(now, risks)
    chk = _secret_check(now, risks)
    sec = _secrets(now, risks)
    bak = _backup(now, risks)
    units = _failed_units(now, risks)
    cert = _cert(now, risks)

    high = sum(1 for r in risks if r["level"] == "high")
    warn = sum(1 for r in risks if r["level"] == "warn")
    state = "high" if high else ("warn" if warn else "ok")
    return {
        "ok": True, "generated_at": now.isoformat(timespec="seconds"),
        "state": state, "high": high, "warn": warn,
        "counts": {"risks": len(risks),
                   "secret_findings": scan.get("findings"),
                   "exposed_secrets": chk.get("exposed"),
                   "stale_secrets": sec.get("stale"),
                   "backup_failed_tests": bak.get("failed"),
                   "failed_units": units.get("count")},
        "risks": risks,
        "sections": {"secret_scan": scan, "secret_check": chk, "secrets": sec,
                     "backup": bak, "failed_units": units, "cert": cert},
        "not_connected": ["이상 트래픽(공개 접근 로그 원천 없음)", "계정 보안(비밀번호 유출·로그인 기록은 서버에 없음)"],
        "privacy": "비밀 값은 읽지도 출력하지도 않는다 — 이름·개수·시각만.",
    }


if __name__ == "__main__":
    m = build_watch()
    if "--save" in sys.argv:
        STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
        STATE_OUT.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(m, ensure_ascii=False, indent=1))
