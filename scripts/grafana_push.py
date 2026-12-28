#!/usr/bin/env python3
"""N100 운영 지표 → Pushgateway(:9091) + 대시보드용 JSON 스냅샷

기존 n100_load1 / n100_mem_avail_gb / hermes_custom_tools_total 은 그대로 두고,
뉴스 백로그·OCR 진행률·NAS 마운트·실패 유닛·백업 신선도·디스크를 더한다.
같은 값을 ~/hot_cache/ops_status.json 에도 남겨 8082 대시보드가 읽는다.
"""
import json, os, shutil, subprocess, time, urllib.request
from pathlib import Path

HOME = Path.home()
STATUS_JSON = HOME / "hot_cache/ops_status.json"
OCR_DIR = HOME / "hot_cache/invest_ocr_out"
OCR_LIST = HOME / "hot_cache/tg_imgs.txt"
BACKUP_DIR = HOME / "nvme_backups"
DB_ENV = HOME / ".hermes/runtime/config/db5434.env"
PUSH_URL = "http://127.0.0.1:9091/metrics/job/pickle_n100_metrics"


def _psql(sql, timeout=6):
    """5434 hermes DB 한 줄 결과"""
    env = dict(os.environ)
    creds = {}
    try:
        for line in DB_ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith(("DB_HOST=", "DB_PORT=", "DB_NAME=", "DB_USER=", "DB_PASSWORD=")):
                k, _, v = line.partition("=")
                creds[k] = v.strip().strip('"').strip("'")
    except Exception:
        return None
    if not creds.get("DB_USER"):
        return None
    env["PGPASSWORD"] = creds.get("DB_PASSWORD", "")
    cmd = ["psql", "-h", creds.get("DB_HOST", "127.0.0.1"), "-p", creds.get("DB_PORT", "5434"),
           "-U", creds["DB_USER"], "-d", creds.get("DB_NAME", "hermes"), "-tAc", sql]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        if r.returncode != 0:
            return None
        out = (r.stdout or "").strip()
        return int(out) if out.lstrip("-").isdigit() else out
    except Exception:
        return None


def _mem_avail_gb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576.0
    except Exception:
        pass
    return 0.0


def _ocr_progress():
    done = len(list(OCR_DIR.glob("*.txt"))) if OCR_DIR.is_dir() else 0
    total = 0
    try:
        with open(OCR_LIST, encoding="utf-8", errors="replace") as f:
            total = sum(1 for line in f if line.strip())
    except Exception:
        total = 0
    return done, total


def _mount_ok(path):
    try:
        return 1 if os.path.ismount(path) else 0
    except Exception:
        return 0


def _free_gb(path):
    try:
        st = os.statvfs(path)
        return st.f_bavail * st.f_frsize / (1024 ** 3)
    except Exception:
        return 0.0


def _failed_units():
    total = 0
    names = []
    for args in (["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"],
                 ["systemctl", "--user", "--failed", "--no-legend", "--plain", "--no-pager"]):
        try:
            r = subprocess.run(args, capture_output=True, text=True, timeout=6)
            for line in (r.stdout or "").splitlines():
                parts = line.split()
                if parts and parts[0].endswith(".service") or parts and parts[0].endswith(".timer"):
                    total += 1
                    names.append(parts[0])
        except Exception:
            pass
    return total, names[:10]


def _latest_backup():
    try:
        files = sorted(BACKUP_DIR.glob("hermes_core_*.tar.zst"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            return None
        p = files[0]
        st = p.stat()
        return {"name": p.name, "size_mb": round(st.st_size / 1048576, 1),
                "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                "age_h": round((time.time() - st.st_mtime) / 3600, 1),
                "count": len(files)}
    except Exception:
        return None


BACKLOG_DONE = Path("/home/fred9303/.hermes/local_queue/백로그_큐/완료")
WATCH_SNAP = HOME / ".hermes/data/investment/watchlist_snapshot.json"


def _agent_done_counts():
    """261213-57: 에이전트별 완료 누적 건수(완료/ 폴더 frontmatter 의 completed_by/claimed_by)."""
    import re as _re
    counts = {}
    try:
        files = sorted(BACKLOG_DONE.rglob("*.md"))
    except OSError:
        return counts
    for f in files:
        try:
            head = f.read_text(encoding="utf-8", errors="ignore")[:800]
        except OSError:
            continue
        m = _re.search(r"(?m)^(?:completed_by|claimed_by):\s*\"?([^\"\s]+)\"?", head)
        who = m.group(1).strip().lower() if m else "unknown"
        if who in ("", "-", "none"):
            who = "unknown"
        counts[who] = counts.get(who, 0) + 1
    return counts


RADAR_STATE = HOME / ".hermes/runtime/state/chabun_radar_last.json"


def _radar_tickers():
    """261213-57: 대시보드 홈 6종목(차분 레이더) 가격·RSI 시계열용."""
    import json as _j
    out = {}
    try:
        d = _j.loads(RADAR_STATE.read_text(encoding="utf-8"))
    except Exception:
        return out
    for r in d.get("results") or []:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("sym") or "").strip().upper()
        if not sym:
            continue
        px = r.get("price")
        rsi = r.get("rsi")
        try:
            out[sym] = {"price": float(px), "rsi": float(rsi) if rsi is not None else None}
        except (TypeError, ValueError):
            continue
    return out


def _ticker_closes():
    """261213-57: 관심종목별 최근 종가(시계열 패널용)."""
    import json as _j
    out = {}
    try:
        d = _j.loads(WATCH_SNAP.read_text(encoding="utf-8"))
    except Exception:
        return out
    for item in d.get("symbols") or []:
        sym = str(item.get("symbol") or "").strip().upper()
        price = item.get("price")
        if not sym or price is None:
            continue
        try:
            out[sym] = float(price)
        except (TypeError, ValueError):
            continue
    return out


def collect():
    import load_gate as _lg_gp
    load1, _l5raw, load15 = _lg_gp.raw_loads()
    load5 = float(_lg_gp.check(persist=False).get("load1") or _l5raw)
    tools = len([f for f in os.listdir(HOME / ".hermes/scripts") if f.endswith(".py")])
    ocr_done, ocr_total = _ocr_progress()
    q_pending = _psql("select count(*) from public.processing_queue where status in ('pending','queued','processing')")
    raw_unprocessed = _psql("select count(*) from public.raw_news where is_processed = false")
    failed_n, failed_names = _failed_units()
    backup = _latest_backup()
    data = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "load1": round(load1, 2), "load5": round(load5, 2), "load15": round(load15, 2),
        "mem_avail_gb": round(_mem_avail_gb(), 2),
        "tools": tools,
        "news_queue_pending": q_pending,
        "news_raw_unprocessed": raw_unprocessed,
        "ocr_done": ocr_done, "ocr_total": ocr_total,
        "ocr_remaining": max(0, ocr_total - ocr_done),
        "nas_10tb_ok": _mount_ok("/mnt/nas_10tb"),
        "nas_4tb_ok": _mount_ok("/mnt/nas_4tb"),
        "nas_10tb_free_gb": round(_free_gb("/mnt/nas_10tb"), 1),
        "nas_4tb_free_gb": round(_free_gb("/mnt/nas_4tb"), 1),
        "root_free_gb": round(_free_gb("/"), 1),
        "failed_units": failed_n,
        "failed_unit_names": failed_names,
        "backup": backup,
        "agent_done": _agent_done_counts(),
        "ticker_close": _ticker_closes(),
        "radar": _radar_tickers(),
    }
    return data


def to_prom(d):
    lines = [
        f"n100_load1 {d['load1']}",
        f"n100_load5 {d['load5']}",
        f"n100_load15 {d['load15']}",
        f"n100_mem_avail_gb {d['mem_avail_gb']}",
        f"hermes_custom_tools_total {d['tools']}",
        f"hermes_ocr_done {d['ocr_done']}",
        f"hermes_ocr_total {d['ocr_total']}",
        f"hermes_ocr_remaining {d['ocr_remaining']}",
        f"hermes_nas_mount_ok{{share=\"nas_10tb\"}} {d['nas_10tb_ok']}",
        f"hermes_nas_mount_ok{{share=\"nas_4tb\"}} {d['nas_4tb_ok']}",
        f"hermes_nas_free_gb{{share=\"nas_10tb\"}} {d['nas_10tb_free_gb']}",
        f"hermes_nas_free_gb{{share=\"nas_4tb\"}} {d['nas_4tb_free_gb']}",
        f"hermes_root_free_gb {d['root_free_gb']}",
        f"hermes_failed_units {d['failed_units']}",
    ]
    if d["news_queue_pending"] is not None:
        lines.append(f"hermes_news_queue_pending {d['news_queue_pending']}")
    if d["news_raw_unprocessed"] is not None:
        lines.append(f"hermes_news_raw_unprocessed {d['news_raw_unprocessed']}")
    for _who, _n in sorted((d.get("agent_done") or {}).items()):
        lines.append(f'hermes_agent_done_total{{agent="{_who}"}} {_n}')
    for _sym, _px in sorted((d.get("ticker_close") or {}).items()):
        lines.append(f'hermes_ticker_close{{ticker="{_sym}"}} {_px}')
    for _sym, _v in sorted((d.get("radar") or {}).items()):
        lines.append(f'hermes_radar_price{{ticker="{_sym}"}} {_v["price"]}')
        if _v.get("rsi") is not None:
            lines.append(f'hermes_radar_rsi{{ticker="{_sym}"}} {_v["rsi"]}')
    if d["backup"]:
        lines.append(f"hermes_backup_age_hours {d['backup']['age_h']}")
        lines.append(f"hermes_backup_size_mb {d['backup']['size_mb']}")
        lines.append(f"hermes_backup_files {d['backup']['count']}")
    return "\n".join(lines) + "\n"


# === 261228 HUBTOP3-GRAFANA (구조개선-42): 실패 시 비차단 강등 · 롤백 GRAFANA_PUSH_DEGRADE_V1=0 ===
#   prewarm.service(`nas_trash_audit && nas_dup_exact && grafana_push`)와 state_wake 60s 훅에서
#   Pushgateway(:9091) 일시 장애로 rc=1 이 나면 prewarm 유닛 전체가 실패로 번졌다.
#   이제 푸시 실패·수집 예외는 ops_status.json 에 pushgateway.ok=false 만 남기고 rc=0 으로 강등한다(비차단).
#   =0 이면 예전처럼 rc=1. GRAFANA_PUSH_HTTP_TIMEOUT 으로 POST 타임아웃(기본 6s) 조정.
def _degrade_on(env=None):
    _env = env if env is not None else os.environ
    return str(_env.get("GRAFANA_PUSH_DEGRADE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _push_timeout(env=None):
    _env = env if env is not None else os.environ
    try:
        return max(1.0, float(_env.get("GRAFANA_PUSH_HTTP_TIMEOUT", "6") or 6))
    except (TypeError, ValueError):
        return 6.0


def main():
    collect_err = None
    d = None
    payload = ""
    try:
        _wire_docker_ops()
        d = collect()
        payload = to_prom(d)
    except Exception as e:  # 수집 실패도 비차단 — 최소 스냅샷만 남긴다
        collect_err = str(e)[:200]
        d = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "load1": 0.0, "load5": 0.0, "load15": 0.0,
             "mem_avail_gb": 0.0, "tools": 0, "news_queue_pending": None, "news_raw_unprocessed": None,
             "ocr_done": 0, "ocr_total": 0, "ocr_remaining": 0, "nas_10tb_ok": 0, "nas_4tb_ok": 0,
             "nas_10tb_free_gb": 0.0, "nas_4tb_free_gb": 0.0, "root_free_gb": 0.0, "failed_units": 0,
             "failed_unit_names": [], "backup": None, "agent_done": {}, "ticker_close": {}, "radar": {}}
    status = None
    err = None
    if collect_err is None:
        try:
            req = urllib.request.Request(PUSH_URL, data=payload.encode(), method="POST")
            with urllib.request.urlopen(req, timeout=_push_timeout()) as r:
                status = r.status
        except Exception as e:
            err = str(e)[:200]
    else:
        err = "collect:" + collect_err
    d["pushgateway"] = {"ok": status == 200, "status": status, "error": err}
    try:
        STATUS_JSON.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS_JSON.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATUS_JSON)
    except Exception as e:
        d["snapshot_error"] = str(e)[:150]
    degraded = (status != 200) and _degrade_on()
    print(json.dumps({"ok": status == 200, "status": status, "degraded": degraded,
                      "load1": d["load1"], "ocr": f"{d['ocr_done']}/{d['ocr_total']}",
                      "news_pending": d["news_queue_pending"], "failed": d["failed_units"],
                      "backup": (d["backup"] or {}).get("name"), "error": err}, ensure_ascii=False))
    if status == 200:
        return 0
    return 0 if degraded else 1



def _wire_docker_ops(max_age_s=300):
    """261223-WIRE-B1-DOCKER-OPS: 도커 부품 3종 실측을 5분마다 새로 만든다(무거우니 오래됐을 때만)."""
    try:
        st = HOME / ".hermes/state/docker_ops_wire.json"
        if st.exists() and (time.time() - st.stat().st_mtime) < max_age_s:
            return
        subprocess.run(["/usr/bin/python3", str(HOME / ".hermes/scripts/docker_ops_wire.py")],
                       capture_output=True, text=True, timeout=45)
    except Exception:
        pass

if __name__ == "__main__":
    raise SystemExit(main())
