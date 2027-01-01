#!/usr/bin/env python3
"""system_health_snapshot.py — 단일 system_health.json 정본 (261223-CORE-033)

워치(/watch)·대시보드(:8082)·0토큰 감시자가 모두 이 파일 하나만 읽는다.
- 신규 데몬 0 · 신규 크론 0: 대시보드가 /api/system-health 를 부를 때
  (또는 이 스크립트를 직접 부를 때) 계산해서 state/system_health.json 에 쓴다.
- 각 조각은 따로 try/except — 하나가 죽어도 나머지는 그대로 나간다.
- 롤백: SYSTEM_HEALTH_V1=0 이면 파일을 쓰지 않고 --print 만 동작.

쓰기: ~/.hermes/state/system_health.json
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HOME = os.path.expanduser("~")
STATE_DIR = os.path.join(HOME, ".hermes", "state")
OUT_PATH = os.path.join(STATE_DIR, "system_health.json")
LOCK_PATH = os.path.join(STATE_DIR, "limit_locks.json")
FRESH_PATH = os.path.join(HOME, ".hermes", "logs", "collector_freshness.json")
QUEUE_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
SCHEMA = "system_health.v1"
DISKS = ["/", "/mnt/nas_10tb", "/mnt/nas_4tb"]
FRESH_WARN_H = 6.0      # 수집기 신선도 경고선(시간)
FRESH_BAD_H = 24.0


def _now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


def _same_as_of_on():
    """261227-42 SAME_AS_OF_V1(=0 롤백): DB·폴더 수치를 한 기준시각(as_of)으로 묶어 낸다."""
    return os.environ.get("SAME_AS_OF_V1", "1") != "0"


def _age_h(path):
    try:
        return round((time.time() - os.path.getmtime(path)) / 3600.0, 2)
    except Exception:
        return None


def _bridge():
    """브리지(8090) 생존 — /ping 만 짧게."""
    out = {"ok": False, "detail": ""}
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8090/ping", timeout=1.5)
        out["ok"] = r.status == 200
        out["detail"] = "http %s" % r.status
    except Exception as exc:  # noqa: BLE001
        out["detail"] = str(exc)[:80]
    return out


def _eta_enabled():
    return os.environ.get("ETA_DEP_V1", "1") != "0"


def _calc_eta(wait, doing, done_1h):
    rem = (wait or 0) + (doing or 0)
    if done_1h is None or done_1h <= 0:
        line = "잔여 0건" if rem == 0 else f"측정 중 (최근 1시간 완료 0건 · 잔여 {rem}건)"
        return rem, None, None, line
    if rem == 0:
        return 0, 0.0, 0, f"잔여 0건 (시간당 {done_1h}건)"
    hrs = round(rem / done_1h, 1)
    mins = max(1, round(rem * 60 / done_1h))
    if mins < 60:
        tstr = f"약 {mins}분"
    else:
        h, m = divmod(mins, 60)
        tstr = f"약 {h}시간" if m == 0 else f"약 {h}시간 {m}분"
    return rem, hrs, mins, f"{tstr} (시간당 {done_1h}건 · 잔여 {rem}건)"


def _queue(as_of_epoch=None):
    """큐 건수 — 정본 queue.db 우선, 불가 시 폴더 listdir 폴백 (261224-5YR-NUM1).
    261227-42 SAME_AS_OF_V1=1: 모든 건수·최근 1시간 완료 컷오프를 같은 기준시각(as_of) 하나로 계산하고
    as_of·as_of_epoch·counts_source(queue_db|folder)·done_1h_source(queue_db|folder_mtime)를 같이 싣는다."""
    out = {"wait": None, "doing": None, "held": None, "done": None, "ok": False}
    _base_ts = time.time() if as_of_epoch is None else float(as_of_epoch)
    if _same_as_of_on():
        out["as_of"] = datetime.fromtimestamp(_base_ts, KST).isoformat(timespec="seconds")
        out["as_of_epoch"] = int(_base_ts)
    try:
        qdb_counts = {}
        try:
            _scripts_dir = os.path.dirname(os.path.abspath(__file__))
            if _scripts_dir not in sys.path:
                sys.path.insert(0, _scripts_dir)
            import qdb_query  # type: ignore
            qdb_counts = qdb_query.counts_all()
        except Exception:
            qdb_counts = {}
        if qdb_counts:
            out["wait"] = int(qdb_counts.get("대기", 0))
            out["held"] = int(qdb_counts.get("보류", 0))
            out["done"] = int(qdb_counts.get("완료", 0))
            out["doing"] = int(qdb_counts.get("진행중", 0))
            _counts_src = "queue_db"
        else:
            def _n(sub):
                p = os.path.join(QUEUE_ROOT, sub)
                return sum(1 for n in os.listdir(p) if n.endswith(".md"))
            out["wait"] = _n("대기")
            out["held"] = _n("보류")
            out["done"] = _n("완료")
            d = 0
            base = os.path.join(QUEUE_ROOT, "진행중")
            for n in os.listdir(base):
                dp = os.path.join(base, n)
                if os.path.isdir(dp):
                    d += sum(1 for f in os.listdir(dp) if f.endswith(".md"))
            out["doing"] = d
            _counts_src = "folder"
        if _same_as_of_on():
            out["counts_source"] = _counts_src
        if _eta_enabled():
            cutoff = _base_ts - 3600
            done_1h = None
            _done_src = "queue_db"
            qdb = os.path.join(STATE_DIR, "queue.db")
            if not os.path.isfile(qdb):
                qdb = "/home/fred9303/.hermes/state/queue.db"
            if os.path.isfile(qdb):
                try:
                    import sqlite3
                    _conn = sqlite3.connect(qdb, timeout=2.0)
                    try:
                        done_1h = int(_conn.execute(
                            "SELECT COUNT(*) FROM tickets WHERE folder='완료' AND updated_at >= ?",
                            (cutoff,),
                        ).fetchone()[0])
                    finally:
                        _conn.close()
                except Exception:
                    done_1h = None
            if done_1h is None:
                _done_src = "folder_mtime"
                done_1h = 0
                done_base = os.path.join(QUEUE_ROOT, "완료")
                if os.path.isdir(done_base):
                    for root, _, files in os.walk(done_base):
                        for fn in files:
                            if fn.endswith(".md") and ".bak" not in fn:
                                try:
                                    if os.path.getmtime(os.path.join(root, fn)) >= cutoff:
                                        done_1h += 1
                                except OSError:
                                    pass
            rem, hrs, mins, line = _calc_eta(out["wait"], out["doing"], done_1h)
            out["done_last_hour"] = done_1h
            out["remaining"] = rem
            out["eta_hours"] = hrs
            out["eta_mins"] = mins
            out["eta_line"] = line
            if _same_as_of_on():
                out["done_1h_source"] = _done_src
        out["ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:80]
    return out


def _worker_limits():
    """일꾼 한도 잠금(limit_locks.json) — 몇 명이 언제까지 잠겼나."""
    out = {"locked": None, "names": [], "max_until": None, "ok": False}
    try:
        with open(LOCK_PATH, encoding="utf-8") as f:
            d = json.load(f)
        now = time.time()
        names, max_ts = [], 0
        for who, v in (d or {}).items():
            ts = (v or {}).get("until_ts") or 0
            if ts and ts > now:
                names.append(who)
                max_ts = max(max_ts, ts)
        out["locked"] = len(names)
        out["names"] = sorted(names)
        if max_ts:
            out["max_until"] = datetime.fromtimestamp(max_ts, KST).isoformat(timespec="seconds")
        out["ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:80]
    return out


def _disk():
    out = {"ok": False, "volumes": {}}
    try:
        for p in DISKS:
            if not os.path.exists(p):
                continue
            u = shutil.disk_usage(p)
            out["volumes"][p] = {
                "used_gb": u.used // (1024 ** 3),
                "free_gb": u.free // (1024 ** 3),
                "total_gb": u.total // (1024 ** 3),
                "pct": round(100.0 * u.used / u.total, 1) if u.total else None,
            }
        out["ok"] = bool(out["volumes"])
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:80]
    return out


def _collectors():
    """수집기 신선도 — collector_freshness.json 의 checked_at 이 언제였나."""
    out = {"ok": False, "checked_at": None, "age_hours": None, "issues": None}
    try:
        with open(FRESH_PATH, encoding="utf-8") as f:
            d = json.load(f)
        out["checked_at"] = d.get("checked_at")
        out["issues"] = len(d.get("issues") or [])
        out["age_hours"] = _age_h(FRESH_PATH)
        out["ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:80]
    return out


def _read_cached_json(name):
    p = os.path.join(STATE_DIR, name)
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d, _age_h(p)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:80]}, None


def _ticket_hygiene():
    d, age = _read_cached_json("ticket_bug_scan_latest.json")
    if not d.get("ok"):
        return {"ok": False, "age_hours": age, "error": d.get("error", "missing")}
    return {"ok": True, "ts": d.get("ts"), "age_hours": age, "counts": d.get("counts"), "applied": d.get("applied")}


def _ast_quality():
    d, age = _read_cached_json("ast_bug_scan_latest.json")
    if "counts" not in d:
        return {"ok": False, "age_hours": age, "error": d.get("error", "missing")}
    c = d["counts"]
    return {
        "ok": c.get("syntax_error", 0) == 0 and c.get("dead_nas_glob_board", 0) == 0,
        "ts": d.get("ts"),
        "age_hours": age,
        "scanned": d.get("scanned"),
        "counts": c,
    }


def _nightly_6app():
    """261223-QA-NIGHTLY1: 03시 6대 앱 무인 회귀 결과(nightly_6app_qa.json)."""
    d, age = _read_cached_json("nightly_6app_qa.json")
    if "total" not in d:
        return {"ok": True, "age_hours": age, "note": "아직 회차 없음"}
    return {"ok": bool(d.get("ok")), "ts": d.get("ts"), "age_hours": age,
            "passed": d.get("passed"), "total": d.get("total"), "fails": d.get("fails") or []}


def _ui_scan():
    d, age = _read_cached_json("ui_bug_scan_latest.json")
    apps = d.get("apps")
    if not isinstance(apps, dict):
        return {"ok": False, "age_hours": age, "error": d.get("error", "missing")}
    bad = [k for k, v in apps.items() if not isinstance(v, dict) or v.get("err") or v.get("console_err", 0) > 0 or v.get("http_fail", 0) > 0]
    return {"ok": len(bad) == 0, "ts": d.get("ts"), "age_hours": age, "apps_checked": len(apps), "bad_apps": bad}


def _scan_section(filename):
    d, age = _read_cached_json(filename)
    if "counts" not in d or (os.getenv("HEALTH_HONEST_SCAN_V1", "1") == "0" and not d.get("ok")):
        return {"ok": False, "age_hours": age, "error": d.get("error", "missing")}
    c = d["counts"]
    return {
        "ok": sum(int(v or 0) for v in c.values()) == 0,
        "ts": d.get("ts"),
        "age_hours": age,
        "elapsed_ms": d.get("elapsed_ms"),
        "counts": c,
    }


def _sec_scan():
    return _scan_section("sec_bug_scan_latest.json")


def _sync_scan():
    return _scan_section("sync_bug_scan_latest.json")


def _perf_scan():
    return _scan_section("perf_bug_scan_latest.json")


def _data_scan():
    return _scan_section("data_bug_scan_latest.json")


def _api_route_scan():
    return _scan_section("api_route_scan_latest.json")


def _skill_scan():
    return _scan_section("skill_bug_scan_latest.json")


def _complaint_scan():
    return _scan_section("complaint_bug_scan_latest.json")


def _failed_units():
    """systemd --user 실패 유닛 개수 및 목록."""
    out = {"ok": False, "count": 0, "units": []}
    try:
        r = subprocess.run(
            ["systemctl", "--user", "--failed", "--no-legend", "--plain"],
            capture_output=True, text=True, timeout=5,
        )
        units = [ln.split()[0] for ln in (r.stdout or "").splitlines() if ln.strip()]
        out["units"] = units[:20]
        out["count"] = len(units)
        out["ok"] = len(units) == 0
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:80]
    return out


def _backup_status():
    """백업 실패 여부 — backup_modules_status.json 및 sync_scan 실제 실패(단순 module_missing 제외)."""
    out = {"ok": True, "failed": []}
    failed = []
    mod_path = os.path.join(STATE_DIR, "backup_modules_status.json")
    try:
        if os.path.isfile(mod_path):
            with open(mod_path, encoding="utf-8") as f:
                data = json.load(f)
            mods = (data or {}).get("modules") or {}
            for name, rec in mods.items():
                if not isinstance(rec, dict):
                    continue
                st = rec.get("status")
                rc = int(rec.get("last_rc") or 0)
                if st != "ok" or rc != 0:
                    failed.append(f"{name}:status={st},rc={rc}")
    except Exception as exc:  # noqa: BLE001
        failed.append(f"backup_status_err:{str(exc)[:40]}")

    sync_d, _ = _read_cached_json("sync_bug_scan_latest.json")
    samples = ((sync_d or {}).get("samples") or {}).get("backup_4tb_timeout_or_missing") or []
    for item in samples:
        s = str(item)
        if s.endswith(":module_missing"):
            continue
        if s not in failed:
            failed.append(s)

    out["failed"] = failed[:10]
    out["ok"] = len(failed) == 0
    return out


def _domain_routines():
    """수집/공부/투자 0토큰 루틴 상태를 허브 스냅샷에 합산."""
    out = {"ok": True, "collectors_age_h": _age_h(FRESH_PATH)}
    zr_receipt, zr_age = _read_cached_json("receipts/hub_core038_15m.json")
    if "ts" in zr_receipt:
        out["hub_15m_ts"] = zr_receipt.get("ts")
        out["hub_15m_rc"] = zr_receipt.get("rc")
        out["hub_15m_age_h"] = zr_age
    h1_receipt, h1_age = _read_cached_json("receipts/hub_core038_1h.json")
    if "ts" in h1_receipt:
        out["hub_1h_ts"] = h1_receipt.get("ts")
        out["hub_1h_rc"] = h1_receipt.get("rc")
        out["hub_1h_age_h"] = h1_age
    return out


def collect():
    as_of_epoch = time.time()
    sec = {}
    for key, fn in (("bridge", _bridge), ("queue", _queue), ("worker_limits", _worker_limits),
                    ("disk", _disk), ("collectors", _collectors),
                    ("failed_units", _failed_units), ("backup", _backup_status),
                    ("ticket_hygiene", _ticket_hygiene), ("ast_quality", _ast_quality),
                    ("ui_scan", _ui_scan), ("nightly_6app", _nightly_6app), ("sec_scan", _sec_scan),
                    ("sync_scan", _sync_scan), ("perf_scan", _perf_scan),
                    ("data_scan", _data_scan), ("api_route_scan", _api_route_scan),
                    ("skill_scan", _skill_scan), ("complaint_scan", _complaint_scan),
                    ("domain_routines", _domain_routines)):
        try:
            if key == "queue" and _same_as_of_on():
                sec[key] = fn(as_of_epoch=as_of_epoch)
            else:
                sec[key] = fn()
        except Exception as exc:  # noqa: BLE001
            sec[key] = {"ok": False, "error": str(exc)[:80]}
    issues = []
    if not sec["bridge"].get("ok"):
        issues.append("bridge_down")
    if not sec["queue"].get("ok"):
        issues.append("queue_unreadable")
    wl = sec["worker_limits"]
    if wl.get("ok") and (wl.get("locked") or 0) > 0:
        issues.append("worker_limit_locked:%s" % wl["locked"])
    for p, v in (sec["disk"].get("volumes") or {}).items():
        if (v.get("pct") or 0) >= 90:
            issues.append("disk_full:%s" % p)
    fu = sec.get("failed_units") or {}
    if (fu.get("count") or 0) > 0:
        issues.append("failed_units:%s" % fu["count"])
    bk = sec.get("backup") or {}
    if bk.get("failed"):
        issues.append("backup_failed:%s" % len(bk["failed"]))
    _n6 = sec.get("nightly_6app") or {}
    if _n6.get("ok") is False:
        issues.append("nightly_6app_fail:%d" % len(_n6.get("fails") or []))
    c = sec["collectors"]
    if c.get("ok") and c.get("age_hours") is not None:
        if c["age_hours"] >= FRESH_BAD_H:
            issues.append("collector_stale_bad")
        elif c["age_hours"] >= FRESH_WARN_H:
            issues.append("collector_stale")
    status = "ok"
    if issues:
        status = "bad" if any(
            i.endswith("_down") or "bad" in i or "disk_full" in i
            or i.startswith("failed_units:") or i.startswith("backup_failed:")
            for i in issues
        ) else "warn"
    res = {
        "schema": SCHEMA,
        "ts": _now_iso(),
        "ts_epoch": int(time.time()),
        "status": status,
        "issues": issues,
        "sections": sec,
    }
    if _same_as_of_on():
        # 261227-42: 이 스냅샷의 모든 수치가 같은 기준시각(as_of) 기준임을 명시
        res["as_of"] = datetime.fromtimestamp(as_of_epoch, KST).isoformat(timespec="seconds")
        res["as_of_epoch"] = int(as_of_epoch)
    if _eta_enabled():
        q = sec.get("queue") or {}
        if "eta_line" in q:
            res["eta"] = {
                "done_last_hour": q.get("done_last_hour"),
                "remaining": q.get("remaining"),
                "eta_hours": q.get("eta_hours"),
                "eta_mins": q.get("eta_mins"),
                "eta_line": q.get("eta_line"),
            }
    return res


def _is_night_quiet(now_dt=None):
    """23:00~07:00 KST 야간 무음 구간 여부."""
    dt = now_dt or datetime.now(KST)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    else:
        dt = dt.astimezone(KST)
    return dt.hour >= 23 or dt.hour < 7


def _extract_critical_alerts(d):
    """치명 경보 3종(FAILED_UNITS>0, 백업실패, 디스크>=90%)만 추출."""
    sec = (d or {}).get("sections") or {}
    alerts = []
    fu = sec.get("failed_units") or {}
    if (fu.get("count") or 0) > 0:
        names = ", ".join((fu.get("units") or [])[:3])
        detail = f" ({names})" if names else ""
        alerts.append(("failed_units", f"실패 유닛 {fu['count']}건{detail}"))

    bk = sec.get("backup") or {}
    bk_failed = bk.get("failed") or []
    if bk_failed:
        alerts.append(("backup_failed", f"백업 실패 {', '.join(bk_failed[:3])}"))

    vols = (sec.get("disk") or {}).get("volumes") or {}
    full = [f"{p} {v.get('pct')}%" for p, v in vols.items() if (v.get("pct") or 0) >= 90]
    if full:
        alerts.append(("disk_full", f"디스크 부족 {', '.join(full[:3])}"))
    return alerts


def _send_health_notice(title, body):
    """치명 경보는 ntfy_core_push.push_notice 정본 경로로 보낸다(force_push)."""
    try:
        import ntfy_core_push
    except ImportError:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import ntfy_core_push
    res = ntfy_core_push.push_notice("system_health", title, body, gap_min=0, again_hours=0, force_push=True, critical_incident=True)
    return bool(res.get("ok") and (res.get("sent") or res.get("feed_only")))


def _maybe_notify_ntfy(d, now_dt=None, send_fn=None):
    """치명 경보를 야간무음(23~07시)·1시간 중복차단 적용 후 1줄 푸시."""
    if os.environ.get("ALERT_NTFY_V1", "1") == "0":
        return {"sent": 0, "reason": "disabled"}
    alerts = _extract_critical_alerts(d)
    if not alerts:
        return {"sent": 0, "reason": "no_critical"}
    if os.getenv("QUIET_HOURS_00_06_V1", "0") != "1" and _is_night_quiet(now_dt):
        return {"sent": 0, "reason": "night_quiet", "alerts": [k for k, _ in alerts]}

    scripts_dir = os.path.dirname(os.path.abspath(__file__))
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from notify_dedup import should_send

    to_send = []
    skipped = []
    for kind, msg in alerts:
        ok, reason = should_send(
            "system_health", "jiwoo-alert", kind, msg,
            gap_min=60, again_hours=1, key=f"syshealth_crit:{kind}", critical=True,
        )
        if ok:
            to_send.append(msg)
        else:
            skipped.append((kind, reason))

    if not to_send:
        return {"sent": 0, "reason": "dedup", "skipped": skipped}

    one_line = "[N100 치명] " + " | ".join(to_send)
    sender = send_fn or _send_health_notice
    try:
        ok = bool(sender("N100 치명 경보", one_line))
        return {"sent": len(to_send) if ok else 0, "line": one_line, "ok": ok, "skipped": skipped}
    except Exception as exc:  # noqa: BLE001
        return {"sent": 0, "reason": f"send_err:{str(exc)[:60]}", "line": one_line}


def enabled():
    return os.environ.get("SYSTEM_HEALTH_V1", "1") != "0"


def refresh(force=False, max_age_s=60):
    """최신 스냅샷을 돌려준다. state/system_health.json 이 max_age_s 보다 젊으면 그대로 쓴다."""
    if not enabled():
        return None
    if not force:
        try:
            with open(OUT_PATH, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("schema") == SCHEMA and (time.time() - (d.get("ts_epoch") or 0)) < max_age_s:
                return d
        except Exception:
            pass
    d = collect()
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = OUT_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, OUT_PATH)
        try:
            os.chmod(OUT_PATH, 0o600)  # 261227 keyring_2: health 파일은 소유자 전용(sec_bug_scan)
        except OSError:
            pass
    except Exception as exc:  # noqa: BLE001
        d["write_error"] = str(exc)[:80]
    try:
        _maybe_notify_ntfy(d)
    except Exception:
        pass
    return d


def summary_line(d):
    """0토큰 감시자·워치용 한 줄 요약."""
    s = (d or {}).get("sections") or {}
    q = s.get("queue") or {}
    wl = s.get("worker_limits") or {}
    c = s.get("collectors") or {}
    eta = q.get("eta_line") or ((d or {}).get("eta") or {}).get("eta_line")
    eta_part = f" | 예상완료 {eta}" if eta else ""
    return ("[%s] 브리지=%s 큐 대기%s/진행%s/보류%s%s | 한도잠금 %s명 | 수집기 %s시간 전 | %s"
            % (d.get("status"), "OK" if (s.get("bridge") or {}).get("ok") else "X",
               q.get("wait"), q.get("doing"), q.get("held"), eta_part, wl.get("locked"),
               c.get("age_hours"), ",".join(d.get("issues") or []) or "이상없음"))


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true", dest="p")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--line", action="store_true")
    a = ap.parse_args()
    d = refresh(force=a.force)
    if d is None:
        print(json.dumps({"ok": False, "reason": "SYSTEM_HEALTH_V1=0"}))
        return 0
    if a.line:
        print(summary_line(d))
    elif a.p:
        print(json.dumps(d, ensure_ascii=False, indent=1))
    else:
        print(OUT_PATH)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
