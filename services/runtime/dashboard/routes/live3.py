"""실시간 정보 3종 연동 (티켓 261217-9931 · pickle_2)

무엇을 하나
1) 일꾼 작업·점유·부하 — ~/.hermes/worker_status/*.json 을 1초마다 읽어 SSE 로 내보낸다.
2) 무료 모델 프록시(:18081) 신호등 — /health·/metrics 를 실측해 초록/노랑/빨강, 응답속도(ms),
   오류율(%), 키 여유, 쿨다운, 자동 우회 순서를 계산한다.
3) 0원 생활 레이더 상단 1줄 — life_modules(261217-9932)의 collect_all() 결과를 재사용한다.

정직 원칙
- 실측한 값만 숫자로 낸다. 없는 자료는 '미연동'으로 적고 지어내지 않는다.
- 이 파일은 server.py(0444)를 건드리지 않는다. collab.py 가 경로만 넘겨준다.
- 한 조각이 터져도 나머지 조각은 그대로 나간다(각각 try/except).
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
DASH = Path(__file__).resolve().parent.parent
WS_DIR = HOME / ".hermes" / "worker_status"
USAGE_LOG = HOME / ".hermes" / "logs" / "llm-usage.jsonl"
PROVIDERS_YAML = HOME / ".hermes" / "config" / "providers.yaml"
PROXY_BASE = "http://127.0.0.1:18081"

# 1초 스냅샷 계산을 한 번만 하고 모든 접속이 나눠 쓴다.
_LOCK = threading.RLock()
_SNAP = {"ts": 0.0, "data": None}
_SAMPLES = deque(maxlen=240)      # (ts, req, err, lat_count, lat_sum)
_USAGE = {"offset": 0, "rows": deque(maxlen=4000), "inited": False}
_START_TS = time.time()
_WORKER_RANK = {"작업": 0, "점유": 1, "대기": 2, "쉼": 3, "없음": 4}


def _now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


def _parse_iso(text):
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def _age_seconds(text):
    dt = _parse_iso(text)
    if dt is None:
        return None
    return max(0, int((datetime.now(KST) - dt).total_seconds()))


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- 사용량(부하)
def _usage_refresh():
    """llm-usage.jsonl 을 새로 붙은 줄만 읽어 (시각, 에이전트, 토큰) 으로 쌓는다."""
    try:
        if not USAGE_LOG.is_file():
            return
        size = USAGE_LOG.stat().st_size
        if size < _USAGE["offset"]:      # 파일이 새로 쓰였다
            _USAGE["offset"] = 0
            _USAGE["rows"].clear()
        if size == _USAGE["offset"]:
            return
        with USAGE_LOG.open("r", encoding="utf-8", errors="replace") as fh:
            fh.seek(_USAGE["offset"])
            chunk = fh.read()
            _USAGE["offset"] = fh.tell()
        for line in chunk.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if type(row.get("in")) is not int or type(row.get("out")) is not int:
                continue
            _USAGE["rows"].append({
                "ts": _parse_iso(row.get("ts")),
                "agent": str(row.get("agent") or ""),
                "provider": str(row.get("provider") or ""),
                "tokens": int(row["in"]) + int(row["out"]),
            })
        _USAGE["inited"] = True
    except Exception:  # noqa: BLE001
        pass


def _usage_recent(seconds):
    out = []
    cut = datetime.now(KST) - timedelta(seconds=seconds)
    for row in list(_USAGE["rows"]):
        ts = row.get("ts")
        if ts is not None and ts >= cut:
            out.append(row)
    return out


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _usage_by_worker(rows, worker_ids):
    """에이전트 이름에 일꾼 id 가 들어 있으면 그 일꾼 부하로 센다(안 맞으면 귀속 없음)."""
    buckets = {wid: {"calls": 0, "tokens": 0} for wid in worker_ids}
    unattributed = {"calls": 0, "tokens": 0}
    norm_ids = [(wid, _norm(wid)) for wid in worker_ids]
    for row in rows:
        agent = _norm(row.get("agent"))
        hit = None
        if agent:
            best = ""
            for wid, nd in norm_ids:
                if nd and nd in agent and len(nd) > len(best):
                    best, hit = nd, wid
        if hit:
            buckets[hit]["calls"] += 1
            buckets[hit]["tokens"] += row.get("tokens") or 0
        else:
            unattributed["calls"] += 1
            unattributed["tokens"] += row.get("tokens") or 0
    return buckets, unattributed


# ---------------------------------------------------------------- 일꾼 상태
def _worker_rows():
    rows = []
    if not WS_DIR.is_dir():
        return rows
    for path in WS_DIR.glob("*.json"):
        if path.name.startswith("_"):
            continue
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        wid = str(data.get("worker") or path.stem)
        status = str(data.get("status") or "").strip().lower()
        ticket = data.get("ticket")
        ticket_id = ""
        if isinstance(ticket, dict):
            ticket_id = str(ticket.get("id") or "")
        elif ticket:
            ticket_id = str(ticket)
        last = str(data.get("last_seen") or data.get("updated_at") or "")
        age = _age_seconds(last)
        try:
            mtime_age = int(time.time() - path.stat().st_mtime)
        except OSError:
            mtime_age = None
        # 파일이 방금 쓰였으면 '지금 살아 있다'로 본다(안쪽 시각은 늦게 갱신되는 경우가 있다).
        fresh = (age is not None and age <= 900) or (mtime_age is not None and mtime_age <= 300)
        if status in ("working", "busy", "running") or (ticket_id and status not in ("resting", "error")):
            state = "작업"
        elif status in ("resting", "sleep"):
            state = "쉼"
        elif status in ("error", "failed"):
            state = "없음"
        elif fresh:
            state = "대기"
        else:
            state = "없음"
        rows.append({
            "id": wid,
            "name": str(data.get("display_name") or wid),
            "status": status or "unknown",
            "state": state,
            "ticket": ticket_id,
            "slot": data.get("slot"),
            "concurrency": data.get("concurrency"),
            "note": str(data.get("note") or "")[:80],
            "last_seen": last,
            "age_s": age if age is not None else mtime_age,
            "fresh": fresh,
            "calls_5m": 0,
            "tokens_5m": 0,
        })
    rows.sort(key=lambda r: (_WORKER_RANK.get(r["state"], 9), str(r["id"])))
    return rows


def _workers_snapshot():
    rows = _worker_rows()
    _usage_refresh()
    recent = _usage_recent(300)
    buckets, unattributed = _usage_by_worker(recent, [r["id"] for r in rows])
    for row in rows:
        b = buckets.get(row["id"]) or {}
        row["calls_5m"] = b.get("calls", 0)
        row["tokens_5m"] = b.get("tokens", 0)
    counts = {"total": len(rows), "작업": 0, "점유": 0, "대기": 0, "쉼": 0, "없음": 0}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    counts["fresh"] = sum(1 for r in rows if r["fresh"])
    counts["working_with_ticket"] = sum(1 for r in rows if r["state"] == "작업" and r["ticket"])
    return {
        "total": counts["total"],
        "counts": counts,
        "rows": rows,
        "usage_5m": {"calls": sum(1 for _ in recent), "tokens": sum(r.get("tokens") or 0 for r in recent),
                     "unattributed_calls": unattributed["calls"],
                     "unattributed_tokens": unattributed["tokens"],
                     "window_s": 300},
        "source": str(WS_DIR),
    }


# ---------------------------------------------------------------- 프록시 신호등
def _http_json(url, timeout=0.8):
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        return {"__error__": str(exc)[:120]}


_METRIC_RE = re.compile(r'^hermes_proxy_(requests_total|request_latency_seconds_(?:count|sum))'
                        r'(?:\{(.*?)\})?\s+([0-9.eE+-]+)\s*$')


def _proxy_metrics():
    try:
        with urllib.request.urlopen(PROXY_BASE + "/metrics", timeout=1.5) as resp:
            text = resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return {"__error__": str(exc)[:120]}
    per = {}
    for line in text.splitlines():
        if not line.startswith("hermes_proxy_"):
            continue
        m = _METRIC_RE.match(line)
        if not m:
            continue
        kind, labels, value = m.group(1), m.group(2) or "", m.group(3)
        try:
            val = float(value)
        except ValueError:
            continue
        lab = {}
        for part in labels.split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                lab[k.strip()] = v.strip().strip('"')
        prov = lab.get("provider") or "all"
        cur = per.setdefault(prov, {"requests": 0, "errors": 0, "lat_count": 0.0, "lat_sum": 0.0})
        if kind == "requests_total":
            cur["requests"] += val
            status = lab.get("status") or ""
            if status and not status.startswith("2"):
                cur["errors"] += val
        elif kind == "request_latency_seconds_count":
            cur["lat_count"] += val
        elif kind == "request_latency_seconds_sum":
            cur["lat_sum"] += val
    return per


def _providers_yaml_routing():
    try:
        import yaml  # noqa: PLC0415
        data = yaml.safe_load(PROVIDERS_YAML.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}
    routing = data.get("routing") or {}
    default = routing.get("default") or {}
    order = [str(p) for p in (default.get("providers") or []) if p]
    tasks = []
    for name, cfg in (routing.get("tasks") or {}).items():
        if not isinstance(cfg, dict):
            continue
        fb = cfg.get("fallback_providers") or []
        names = []
        for item in fb:
            if isinstance(item, dict):
                names.append(str(item.get("provider") or ""))
            elif isinstance(item, str):
                names.append(item)
        names = [n for n in names if n]
        if names:
            tasks.append({"task": str(name), "fallback": names})
    return {"default_order": order, "tasks": tasks[:12]}


def _signal(state_rows, err_rate, avg_ms, reachable):
    enabled = [p for p in state_rows if p.get("enabled")]
    unhealthy = [p["name"] for p in enabled if not p.get("healthy")]
    cooling = [p["name"] for p in enabled if (p.get("keys_in_cooldown") or 0) > 0]
    if not reachable:
        return "red", "프록시가 응답하지 않아요"
    if enabled and len(unhealthy) == len(enabled):
        return "red", "무료 모델 제공자가 모두 응답하지 않아요"
    if (err_rate is not None and err_rate >= 20) or (avg_ms is not None and avg_ms >= 40000):
        return "red", "오류·지연이 커서 우회가 필요한 상태예요"
    if unhealthy or cooling or (err_rate is not None and err_rate >= 5) or (avg_ms is not None and avg_ms >= 20000):
        return "yellow", "일부 키·모델이 느리거나 쉬는 중이에요"
    return "green", "무료 모델 모두 정상"


def _proxy_snapshot():
    health = _http_json(PROXY_BASE + "/health")
    reachable = "__error__" not in health
    metrics = _proxy_metrics() if reachable else {}
    if "__error__" in metrics:
        metrics = {}
    queue = _http_json(PROXY_BASE + "/queue/stats") if reachable else {}

    per = {}
    for name, cfg in (health or {}).items():
        if not isinstance(cfg, dict):
            continue
        per[name] = {
            "name": name,
            "enabled": bool(cfg.get("enabled")),
            "healthy": bool(cfg.get("healthy")),
            "keys": cfg.get("keys"),
            "keys_available": cfg.get("keys_available"),
            "keys_in_cooldown": cfg.get("keys_in_cooldown") or 0,
            "in_flight": cfg.get("in_flight") or 0,
            "queue_depth": cfg.get("queue_depth") or 0,
            "error_count": cfg.get("error_count") or 0,
            "disabled_reason": cfg.get("disabled_reason"),
            "models": len((cfg.get("quarantined_models") or {})),
        }

    tot = {"requests": 0.0, "errors": 0.0, "lat_count": 0.0, "lat_sum": 0.0}
    for prov, m in metrics.items():
        if prov == "all":
            continue
        tot["requests"] += m.get("requests") or 0
        tot["errors"] += m.get("errors") or 0
        tot["lat_count"] += m.get("lat_count") or 0
        tot["lat_sum"] += m.get("lat_sum") or 0
        row = per.setdefault(prov, {"name": prov, "enabled": True, "healthy": True})
        row["requests"] = int(m.get("requests") or 0)
        row["errors"] = int(m.get("errors") or 0)
        row["avg_ms_cum"] = (round(m["lat_sum"] * 1000 / m["lat_count"]) if m.get("lat_count") else None)
    per_rows = sorted(per.values(), key=lambda r: str(r["name"]))

    # 최근 60초 실측(누적값의 차분)
    now = time.time()
    _SAMPLES.append((now, tot["requests"], tot["errors"], tot["lat_count"], tot["lat_sum"]))
    while _SAMPLES and now - _SAMPLES[0][0] > 90:
        _SAMPLES.popleft()
    avg_ms = None
    err_rate = None
    window = 60
    base = None
    for s in _SAMPLES:
        if now - s[0] <= window:
            base = s
            break
    if base and _SAMPLES:
        d_req = tot["requests"] - base[1]
        d_err = tot["errors"] - base[2]
        d_cnt = tot["lat_count"] - base[3]
        d_sum = tot["lat_sum"] - base[4]
        if d_req > 0:
            err_rate = round(d_err * 100.0 / d_req, 1)
        if d_cnt > 0:
            avg_ms = round(d_sum * 1000.0 / d_cnt)
        window = max(1, int(now - base[0]))
    if avg_ms is None and tot["lat_count"]:
        avg_ms = round(tot["lat_sum"] * 1000 / tot["lat_count"])
    if err_rate is None and tot["requests"]:
        err_rate = round(tot["errors"] * 100 / tot["requests"], 1)

    state, label = _signal(per_rows, err_rate, avg_ms, reachable)
    routing = _providers_yaml_routing()
    _usage_refresh()
    today = datetime.now(KST).date()
    today_tokens = {}
    for row in list(_USAGE["rows"]):
        ts = row.get("ts")
        if ts is not None and ts.date() == today:
            today_tokens[row.get("provider") or "?"] = today_tokens.get(row.get("provider") or "?", 0) + (row.get("tokens") or 0)

    return {
        "reachable": reachable,
        "error": health.get("__error__") if not reachable else "",
        "state": state,
        "label": label,
        "avg_ms": avg_ms,
        "error_rate_pct": err_rate,
        "requests_total": int(tot["requests"]),
        "errors_total": int(tot["errors"]),
        "window_s": window,
        "providers": per_rows,
        "queue": {k: queue.get(k) for k in ("active", "waiting", "limit", "background_active", "interactive_active", "shutting_down")
                  if isinstance(queue, dict) and k in queue},
        "fallback": routing,
        "today_tokens": today_tokens,
        "quota_note": "제공자 잔여 쿼터는 API로 주지 않아요 — 키 여유·쿨다운·오늘 사용 토큰으로만 판단합니다",
        "measured_at": _now_iso(),
    }


# ---------------------------------------------------------------- 0원 생활 레이더
def _life_pkg():
    pkg = sys.modules.get("dash_life_modules")
    if pkg is not None:
        return pkg
    import importlib.util  # noqa: PLC0415
    pkg_dir = DASH / "life_modules"
    init = pkg_dir / "__init__.py"
    if not init.is_file():
        return None
    spec = importlib.util.spec_from_file_location("dash_life_modules", str(init),
                                                 submodule_search_locations=[str(pkg_dir)])
    if spec is None or spec.loader is None:
        return None
    pkg = importlib.util.module_from_spec(spec)
    sys.modules["dash_life_modules"] = pkg
    try:
        spec.loader.exec_module(pkg)
    except Exception:  # noqa: BLE001
        sys.modules.pop("dash_life_modules", None)
        return None
    return pkg


def _life_snapshot():
    pkg = _life_pkg()
    if pkg is None:
        return {"ok": False, "state": "unknown",
                "text": "0원 생활 레이더를 읽지 못했어요(모듈 폴더 없음)",
                "items": [], "at": _now_iso()}
    data = pkg.collect_all() or {}
    cards = data.get("modules") or []
    by_id = {str(c.get("id")): c for c in cards if isinstance(c, dict)}
    parts, items = [], []
    rank = {"error": 0, "warn": 1, "unknown": 2, "": 3, "ok": 4}
    worst = "ok"
    LINE_IDS = ("attendance_money", "life_radar")   # 상단 1줄은 0원 적립·생활 마감만 짧게
    for cid in ("attendance_money", "life_radar", "fitness_health", "family_apps"):
        card = by_id.get(cid)
        if not card:
            continue
        head = str(card.get("headline") or "").strip()
        if head and cid in LINE_IDS:
            parts.append(head)
        elif head:
            items.append({"text": head, "state": str(card.get("state") or ""),
                          "meta": str(card.get("desc") or "")[:60], "from": str(card.get("title") or cid)})
        st = str(card.get("state") or "")
        if rank.get(st, 5) < rank.get(worst, 5):
            worst = st
        for it in (card.get("items") or [])[:3]:
            if not isinstance(it, dict):
                continue
            text = str(it.get("text") or "").strip()
            if not text:
                continue
            items.append({"text": text, "state": str(it.get("state") or ""),
                          "meta": str(it.get("meta") or "")[:60], "from": str(card.get("title") or cid)})
    items.sort(key=lambda i: rank.get(i["state"], 5))
    # 서버에 원천이 없는 항목은 '미연동'이라고 밝힌다(추측 금지)
    missing = "메일·택배 자료 미연동"
    text = " · ".join(parts) if parts else "0원 생활 레이더 자료가 아직 없어요"
    return {
        "ok": True,
        "state": worst if worst in ("warn", "error", "unknown") else "ok",
        "text": text,
        "missing": missing,
        "line": "%s · %s" % (text, missing),
        "items": items[:6],
        "modules": [{"id": str(c.get("id")), "title": str(c.get("title") or ""),
                     "state": str(c.get("state") or ""), "headline": str(c.get("headline") or "")}
                    for c in cards if isinstance(c, dict)],
        "at": str(data.get("generated_at") or _now_iso()),
        "source": "life_modules(/api/life-modules 재사용)",
    }


# ---------------------------------------------------------------- 스냅샷/SSE
def snapshot(force=False):
    now = time.time()
    with _LOCK:
        if not force and _SNAP["data"] is not None and now - _SNAP["ts"] < 1.0:
            return _SNAP["data"]
    data = {"ok": True, "ts": _now_iso(), "seq": int(now), "uptime_s": int(now - _START_TS)}
    try:
        data["workers"] = _workers_snapshot()
    except Exception as exc:  # noqa: BLE001
        data["workers"] = {"total": 0, "counts": {}, "rows": [], "error": str(exc)[:120]}
    try:
        data["proxy"] = _proxy_snapshot()
    except Exception as exc:  # noqa: BLE001
        data["proxy"] = {"reachable": False, "state": "red", "label": "프록시 상태를 읽지 못했어요",
                         "error": str(exc)[:120], "providers": []}
    try:
        data["life"] = _life_snapshot()
    except Exception as exc:  # noqa: BLE001
        data["life"] = {"ok": False, "state": "unknown", "text": "생활 레이더를 읽지 못했어요",
                        "line": "생활 레이더 읽기 실패", "items": [], "error": str(exc)[:120]}
    with _LOCK:
        _SNAP["ts"] = now
        _SNAP["data"] = data
    return data


def serve_json(handler):
    """GET /api/live3/snapshot — 한 번만 받아 보는 화면·점검용."""
    data = snapshot()
    try:
        from routes import standardize_api_envelope as _std_env
        data = _std_env(data, 200)
    except Exception:
        pass
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
    except Exception:  # noqa: BLE001
        pass
    return True


def serve_stream(handler, max_seconds=300):
    """GET /api/live3/stream — 1초마다 'live' 이벤트로 실시간 정보 3종을 민다."""
    import os  # noqa: PLC0415
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-cache")
        handler.send_header("Connection", "keep-alive")
        handler.send_header("X-Accel-Buffering", "no")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.end_headers()
    except (BrokenPipeError, ConnectionResetError):
        return True
    t0 = time.time()
    seq = 0
    try:
        handler.wfile.write(b"retry: 2000\n\n")
        handler.wfile.flush()
        while time.time() - t0 < max_seconds:
            t1 = time.time()
            data = snapshot()
            seq += 1
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            chunk = "id: %d\nevent: live\ndata: %s\n\n" % (seq, payload)
            handler.wfile.write(chunk.encode("utf-8"))
            handler.wfile.flush()
            wait = 1.0 - (time.time() - t1)
            if wait < 0:
                wait = 0
            time.sleep(max(0.2, wait))
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    except Exception:  # noqa: BLE001
        pass
    return True


def live3_get(handler, path, query=None):
    """collab.py 가 넘겨주는 진입점. 처리했으면 True."""
    if path in ("/api/live3/snapshot", "/api/live3"):
        return serve_json(handler)
    if path == "/api/live3/stream":
        return serve_stream(handler)
    return False
