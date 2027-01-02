#!/usr/bin/env python3
import json, os, pathlib, sqlite3, subprocess, sys, datetime

# 270102 OPS_STALL_0TOK: 15분 정체 감지 + 최근 30분 변화 요약 + 본체 서버 반영 조절 표시(0토큰).
# 롤백(1초): OPS_STALL_0TOK=0 → 새 필드(summary_30m·stall_check·host.apply_throttle)를 비우고 기존 출력 그대로.
OPS_STALL_ENABLED = os.environ.get("OPS_STALL_0TOK", "1").strip() != "0"
STALL_WINDOW_SEC = 900          # 정체 판정 창: 15분
SUMMARY_WINDOW_SEC = 1800       # 요약 창: 30분
APPLY_THROTTLE_PSI_PCT = 40.0   # CPU PSI avg10 40% 이상 → slow
APPLY_THROTTLE_LOAD1 = 6.0      # load1 6.0 이상 → slow
STALL_NOISE_PREFIXES = ("시간대기", "제외")  # 자동 시간대기·제외 스윕은 진척 아님

# 270102-RECOVERY-02: 15분 정체 시 안전 치유(화이트리스트) 1회 + 텔레그램 알림. 롤백: OPS_STALL_NOTIFY=0
STALL_NOTIFY_ENABLED = os.environ.get("OPS_STALL_NOTIFY", "1").strip() != "0"
STALL_NOTIFY_CHAT = "5579592681"
STALL_ALERT_COOLDOWN_SEC = 1800
STALL_NOTIFY_STATE = pathlib.Path.home() / ".hermes" / "state" / "home_ops_stall_notify.json"

# 270102-OPS-SSOT-20M-01: 20개 지표·5코어·4단 흐름·자가발전·성과 타임라인 단일 정본(0토큰).
# 롤백(1초): OPS_20M_SCHEMA_V1=0 → ops20 블록을 쓰지 않는다.
OPS_20M_ENABLED = os.environ.get("OPS_20M_SCHEMA_V1", "1").strip() != "0"
OPS_20M_SCHEMA = "homev2.ops20.v1"

# 270102-WIRE-ROI-01: queue_roi_rank_0tok 관찰 전용 연결(배정 순서 무변경).
# 롤백(1초): QUEUE_ROI_WIRE_V1=0 -> queue_roi_observe 블록을 쓰지 않는다.
QUEUE_ROI_WIRE_ENABLED = os.environ.get("QUEUE_ROI_WIRE_V1", "1").strip() != "0"
QUEUE_ROI_WIRE_TTL_SEC = 600
QUEUE_ROI_WIRE_CACHE = pathlib.Path.home() / ".hermes" / "state" / "queue_roi_observe_cache.json"
QUEUE_ROI_WIRE_SCRIPT = pathlib.Path.home() / ".hermes" / "scripts" / "queue_roi_rank_0tok.py"

# 270102-OPS-GROWTH-ENGINE-04: 미활용 자산 탐지·연결선 건강검사·활용 순위·결합 후보(0토큰, 관찰전용).
# 롤백(1초): OPS_GROWTH_ENGINE_V1=0 -> ops_growth_observe 블록을 쓰지 않는다.
OPS_GROWTH_WIRE_ENABLED = os.environ.get("OPS_GROWTH_ENGINE_V1", "1").strip() != "0"
OPS_GROWTH_WIRE_TTL_SEC = 1800
OPS_GROWTH_WIRE_CACHE = pathlib.Path.home() / ".hermes" / "state" / "ops_growth_observe_cache.json"
OPS_GROWTH_WIRE_SCRIPT = pathlib.Path.home() / ".hermes" / "scripts" / "ops_growth_engine_0tok.py"


def _ops20_age_min(rel, now_ep):
    p = H / rel
    try:
        return round((now_ep - p.stat().st_mtime) / 60.0, 1) if p.exists() else None
    except Exception:
        return None


def build_ops20(ops, existing, now_ts, now_ep, host, models, loop, approval, compound, qcounts):
    host = host or {}
    loop = loop or {}
    approval = approval or {}
    compound = compound or {}
    models = models or {}
    qcounts = qcounts or {}
    actual = existing.get("actual") if isinstance(existing.get("actual"), dict) else {}
    rbus = existing.get("redis_bus") if isinstance(existing.get("redis_bus"), dict) else {}
    errors = []

    def m(mid, name, value, unit, source, age=None, limit=60):
        if value is None:
            st = "unmeasured"
        elif age is not None and age > limit:
            st = "stale"
        else:
            st = "ok"
        return {"id": mid, "name": name, "value": value, "unit": unit,
                "status": st, "source": source, "age_min": age}

    ages = {rel: _ops20_age_min(rel, now_ep) for rel in (
        "state/stats_core_snapshot.json", "state/ui_audit_5apps_0tok_latest.json",
        "state/auto_discovery_last.json", "state/scripts_layer_map.json")}
    quota_left = [v.get("left_5h_pct") for v in models.values()
                  if isinstance(v, dict) and v.get("left_5h_pct") is not None]
    metrics = [
        m("load1", "부하 load1", host.get("load1"), "", "load_gate.raw_loads()"),
        m("psi_cpu", "CPU PSI avg10", host.get("psi"), "%", "/proc/pressure/cpu"),
        m("ram_pct", "메모리 사용률", host.get("ram_pct"), "%", "/proc/meminfo"),
        m("disk_pct", "루트 디스크 사용률", host.get("disk_pct"), "%", "df -P /"),
        m("workers_active", "가동 워커", (ops.get("workers") or {}).get("active"), "명", "queue.db tickets"),
        m("done_1h_verified", "1시간 완료(검증)", ops.get("done_1h_verified"), "건", "queue.db events"),
        m("loop_ok", "자가점검 루프 정상", loop.get("ok"), "/%s" % loop.get("total"), "loop 신선도"),
        m("approval_high_risk", "고위험 승인 대기", approval.get("high_risk"), "건", "결정대기 티켓"),
        m("lessons_total", "복리 교훈 총량", compound.get("lessons_total"), "건", "kg.db hive_lessons"),
        m("lessons_reused", "복리 교훈 재사용", compound.get("lessons_reused"), "건", "kg.db hive_lessons"),
        m("roi_connected", "ROI 계산 연결", compound.get("roi_connected"), "", "roi_calculator.py 존재"),
        m("waiting", "대기 티켓", qcounts.get("waiting"), "건", "queue.db tickets.status=대기"),
        m("running", "진행중 티켓", qcounts.get("running"), "건", "queue.db tickets.status=진행중"),
        m("done_today", "오늘 완료", actual.get("done_today"), "건", "homev2 actual.done_today"),
        m("held", "보류 티켓", qcounts.get("held"), "건", "queue.db tickets.status=보류"),
        m("model_left_5h_min", "모델 5시간 한도 최소 잔여", (min(quota_left) if quota_left else None), "%", "quota_ledger_latest.json"),
        m("stats_snapshot_age", "통계 스냅샷 나이", ages["state/stats_core_snapshot.json"], "분", "state/stats_core_snapshot.json", ages["state/stats_core_snapshot.json"], 120),
        m("ui_audit_age", "UI 감사 나이", ages["state/ui_audit_5apps_0tok_latest.json"], "분", "state/ui_audit_5apps_0tok_latest.json", ages["state/ui_audit_5apps_0tok_latest.json"], 1440),
        m("auto_discovery_age", "자동탐색 나이", ages["state/auto_discovery_last.json"], "분", "state/auto_discovery_last.json", ages["state/auto_discovery_last.json"], 180),
        m("scripts_layer_map_age", "스크립트 지도 나이", ages["state/scripts_layer_map.json"], "분", "state/scripts_layer_map.json", ages["state/scripts_layer_map.json"], 1440),
    ]
    by = {x["id"]: x for x in metrics}

    def core(name, state, detail, source):
        return {"name": name, "status": ("ok" if state is True else ("stale" if state is False else "unmeasured")),
                "detail": detail, "source": source}

    cores = [
        core("데이터", True if (by["waiting"]["status"] == "ok" and by["lessons_total"]["status"] == "ok") else None,
             "대기 %s건 · 교훈 %s건" % (by["waiting"]["value"], by["lessons_total"]["value"]), "queue.db+kg.db"),
        core("연락", (True if rbus.get("alive") else False) if rbus else None,
             "redis bus alive=%s seq=%s" % (rbus.get("alive"), rbus.get("seq")), "homev2 redis_bus"),
        core("판단", True if by["approval_high_risk"]["status"] == "ok" else None,
             "고위험 승인 대기 %s건" % approval.get("high_risk"), "결정대기 티켓"),
        core("실행", (by["workers_active"]["value"] or 0) > 0 if by["workers_active"]["value"] is not None else None,
             "가동 워커 %s명 · 진행중 %s건" % (by["workers_active"]["value"], by["running"]["value"]), "queue.db"),
        core("검증", True if by["done_1h_verified"]["status"] == "ok" else None,
             "1시간 검증완료 %s건 · 루프 %s/%s" % (by["done_1h_verified"]["value"], loop.get("ok"), loop.get("total")), "queue.db+loop"),
    ]

    flow = {
        "waiting": qcounts.get("waiting"),
        "running": qcounts.get("running"),
        "verify": {"receipts_24h": actual.get("receipts_24h"), "ok_24h": actual.get("receipts_24h_ok"), "source": "work_core_runs 24h"},
        "done_today": actual.get("done_today"),
    }
    flow["status"] = "ok" if qcounts.get("waiting") is not None else "unmeasured"

    r24 = actual.get("receipts_24h")
    r24ok = actual.get("receipts_24h_ok")
    succ = round(100.0 * r24ok / r24, 1) if (r24 and r24ok is not None) else None
    disc_age = ages["state/auto_discovery_last.json"]
    last_run = qcounts.get("_last_run")
    try:
        last_run_iso = datetime.datetime.fromtimestamp(float(last_run)).strftime("%Y-%m-%dT%H:%M:%S") if last_run else None
    except Exception:
        last_run_iso = None
    self_dev = {"stages": [
        {"stage": "감지", "last_run_at": (datetime.datetime.fromtimestamp(now_ep - disc_age * 60).strftime("%Y-%m-%dT%H:%M:%S") if disc_age is not None else None),
         "success_rate": None, "stall_min": None, "improvement": None,
         "status": ("ok" if disc_age is not None and disc_age <= 180 else ("stale" if disc_age is not None else "unmeasured"))},
        {"stage": "배정", "last_run_at": last_run_iso, "success_rate": None, "stall_min": None, "improvement": None,
         "status": ("ok" if last_run_iso else "unmeasured")},
        {"stage": "실행", "last_run_at": last_run_iso, "success_rate": None, "stall_min": (ops.get("stall_check") or {}).get("waiting"), "improvement": None,
         "status": ("ok" if qcounts.get("running") is not None else "unmeasured")},
        {"stage": "검증", "last_run_at": now_ts.strftime("%Y-%m-%dT%H:%M:%S"), "success_rate": succ, "stall_min": None, "improvement": None,
         "status": ("ok" if succ is not None else "unmeasured")},
        {"stage": "성과", "last_run_at": None, "success_rate": None, "stall_min": None, "improvement": actual.get("done_delta"),
         "status": ("ok" if actual.get("done_delta") is not None else "unmeasured")},
    ]}

    timeline = []
    for mid, before_k, after_k, delta_k in (
            ("done_today", "done_yesterday", "done_today", "done_delta"),
            ("blocked", None, "blocked", "blocked_delta"),
            ("decision", None, "decision", "decision_delta")):
        after = actual.get(after_k)
        delta = actual.get(delta_k)
        before = actual.get(before_k) if before_k else ((after - delta) if (after is not None and delta is not None) else None)
        if after is None:
            continue
        timeline.append({"metric": mid, "before": before, "after": after, "delta": delta, "source": "homev2 actual"})

    return {
        "schema": OPS_20M_SCHEMA,
        "generated_at": now_ts.strftime("%Y-%m-%dT%H:%M:%S"),
        "received_at": now_ts.strftime("%Y-%m-%dT%H:%M:%S"),
        "connection": {"ok": len(errors) == 0, "errors": errors},
        "metrics": metrics,
        "cores": cores,
        "flow": flow,
        "self_dev": self_dev,
        "timeline": timeline,
    }


def apply_throttle_state(psi, load1):
    """본체 서버 반영 속도 조절 상태: CPU PSI>=40% 또는 load1>=6.0 이면 'slow', 그 미만 'normal'."""
    try:
        p = float(psi)
    except (TypeError, ValueError):
        p = 0.0
    try:
        l = float(load1)
    except (TypeError, ValueError):
        l = 0.0
    return "slow" if (p >= APPLY_THROTTLE_PSI_PCT or l >= APPLY_THROTTLE_LOAD1) else "normal"


def _is_real_update(detail):
    """진척·갱신으로 셀 실제 상태 변화(완료·자동 스윕 시간대기/제외는 별도 처리로 제외)."""
    d = (detail or "").strip()
    if not d or d.startswith(STALL_NOISE_PREFIXES) or d.startswith("완료"):
        return False
    return True


def judge_stall_state(waiting, done_15m, events_15m, apply_throttle):
    """normal=진척 있음 / idle=대기 없이 조용 / stall=대기 있는데 15분간 진척 0(단, slow 조절 중이면 정체 아님)."""
    if (done_15m + events_15m) > 0:
        return "normal"
    if waiting <= 0:
        return "idle"
    if apply_throttle == "slow":
        return "normal"
    return "stall"


def collect_stall_metrics(qdb_path, now_ep):
    """queue.db 하나만 읽는다(대시보드 파일 mtime 등 자동 갱신은 보지 않음 → 오탐 0)."""
    out = {"waiting": 0, "done_15m": 0, "events_15m": 0, "done_30m": 0, "updates_30m": 0, "active_30m": 0}
    if not pathlib.Path(qdb_path).exists():
        return out
    con = sqlite3.connect(str(qdb_path), timeout=5)
    try:
        out["waiting"] = con.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0]
        for (d,) in con.execute("SELECT detail FROM events WHERE ts>=? AND kind='transition'", (now_ep - STALL_WINDOW_SEC,)).fetchall():
            d = d or ""
            if d.startswith("완료"):
                out["done_15m"] += 1
            elif _is_real_update(d):
                out["events_15m"] += 1
        for (d,) in con.execute("SELECT detail FROM events WHERE ts>=? AND kind='transition'", (now_ep - SUMMARY_WINDOW_SEC,)).fetchall():
            d = d or ""
            if d.startswith("완료"):
                out["done_30m"] += 1
            elif _is_real_update(d):
                out["updates_30m"] += 1
        rows = con.execute("SELECT claimed_by, updated_at FROM tickets WHERE status='진행중'").fetchall()
        out["active_30m"] = len({r[0] for r in rows if r[0] and isinstance(r[1], (int, float)) and (now_ep - r[1]) <= SUMMARY_WINDOW_SEC})
    finally:
        con.close()
    return out


def attach_stall_fields(ops, host, metrics, apply_throttle, enabled):
    """새 필드를 ops/host에 붙인다. enabled=False(OPS_STALL_0TOK=0)면 아무것도 붙이지 않는다."""
    if not enabled:
        return ops
    host["apply_throttle"] = apply_throttle
    state = judge_stall_state(metrics.get("waiting", 0), metrics.get("done_15m", 0), metrics.get("events_15m", 0), apply_throttle)
    summary = "최근 30분 완료 %d건 · 갱신 %d건 · 가동 %d명" % (
        int(metrics.get("done_30m", 0)), int(metrics.get("updates_30m", 0)), int(metrics.get("active_30m", 0)))
    if apply_throttle == "slow":
        summary += " · 서버 부하로 반영 조절 중"
    ops["summary_30m"] = summary
    ops["stall_check"] = {
        "waiting": int(metrics.get("waiting", 0)),
        "done_15m": int(metrics.get("done_15m", 0)),
        "events_15m": int(metrics.get("events_15m", 0)),
        "state": state,
        "apply_throttle": apply_throttle,
    }
    return ops


def _read_load1():
    """부하 측정은 load_gate.raw_loads() 정본 경유(L9 direct_loadavg_bypass 회피). 실패는 0.0."""
    try:
        scripts_dir = str(pathlib.Path.home() / ".hermes" / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import load_gate as _lg
        return float(_lg.raw_loads()[0])
    except Exception:
        return 0.0


def _stall_default_send(text):
    """공용 텔레그램 발송(성공하면 True). 실패하면 예외를 삼키고 False."""
    try:
        hermes_home = str(pathlib.Path.home() / ".hermes")
        if hermes_home not in sys.path:
            sys.path.insert(0, hermes_home)
        from scripts.telegram_sender import send_message
        send_message(text, chat_id=STALL_NOTIFY_CHAT)
        return True
    except Exception:
        return False


def _stall_default_heal(now_ep):
    """기존 화이트리스트 안전 치유(auto_heal) 1회. 실패하면 빈 목록."""
    try:
        scripts_dir = str(pathlib.Path.home() / ".hermes" / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from zr_modules import anomaly_supervisor as _asup
        return list(_asup.auto_heal(pathlib.Path.home() / ".hermes", now_ep, "STALL", dry_run=False) or [])
    except Exception:
        return []


def stall_notify_step(ops, now_ep, state_path=None, send_fn=None, heal_fn=None, enabled=None):
    """정체(stall)면 안전 치유 1회 + 결과 알림(30분 쿨다운). 30분 요약은 바뀌었을 때만 30분에 한 번 보낸다.
    반환: 이번에 보낸 알림 종류 목록."""
    if enabled is None:
        enabled = STALL_NOTIFY_ENABLED
    if not enabled:
        return []
    state_path = state_path or STALL_NOTIFY_STATE
    send_fn = send_fn or _stall_default_send
    heal_fn = heal_fn or _stall_default_heal
    try:
        st = json.loads(pathlib.Path(state_path).read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except Exception:
        st = {}
    sent = []
    sc = ops.get("stall_check") or {}
    if sc.get("state") == "stall":
        if now_ep - float(st.get("last_alert_ts") or 0) >= STALL_ALERT_COOLDOWN_SEC:
            try:
                acts = heal_fn(now_ep) or []
            except Exception:
                acts = []
            msg = "⏸ 15분 정체 감지 — 대기 %s건 · 진척 0건. 안전 치유 %d건 실행." % (
                int(sc.get("waiting") or 0), len(acts))
            ok = bool(send_fn(msg))
            st["last_alert_ts"] = now_ep
            st["last_heal_actions"] = len(acts)
            st["last_send_ok"] = ok
            sent.append("stall")
    summary = ops.get("summary_30m") or ""
    if summary and summary != st.get("last_summary") and now_ep - float(st.get("last_summary_ts") or 0) >= STALL_ALERT_COOLDOWN_SEC:
        ok = bool(send_fn("📊 " + summary))
        if ok:
            st["last_summary"] = summary
            st["last_summary_ts"] = now_ep
        sent.append("summary")
    try:
        pathlib.Path(state_path).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(state_path).write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return sent



def _queue_roi_default_runner():
    r = subprocess.run([sys.executable, str(QUEUE_ROI_WIRE_SCRIPT), "--json"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError("queue_roi_rank_0tok rc=%s %s" % (r.returncode, (r.stderr or "")[:160]))
    return json.loads(r.stdout)


def queue_roi_observe_step(now_ep, cache_path=None, runner=None, enabled=None, ttl_sec=None):
    # ROI 순위를 관찰 전용 요약으로만 붙인다. 배정·순서에는 쓰지 않는다.
    if enabled is None:
        enabled = QUEUE_ROI_WIRE_ENABLED
    if not enabled:
        return None
    cache_path = pathlib.Path(cache_path or QUEUE_ROI_WIRE_CACHE)
    ttl = QUEUE_ROI_WIRE_TTL_SEC if ttl_sec is None else ttl_sec
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("observe_only") and now_ep - float(cached.get("cached_at_ep") or 0) < ttl:
            out = dict(cached)
            out["cached"] = True
            return out
    except Exception:
        pass
    try:
        raw = (runner or _queue_roi_default_runner)()
    except Exception as exc:
        return {"observe_only": True, "ok": False, "cached": False,
                "error": ("%s: %s" % (type(exc).__name__, exc))[:200]}
    items = raw.get("items") or []
    summary = {
        "observe_only": True, "ok": True, "cached": False, "cached_at_ep": now_ep,
        "generated_at": raw.get("generated_at"), "sorted": raw.get("sorted"),
        "fallback": raw.get("fallback"), "measured": raw.get("measured"),
        "unmeasured": raw.get("unmeasured"), "unmeasured_ratio": raw.get("unmeasured_ratio"),
        "queue": raw.get("queue"),
        "top5": [{"rank": it.get("rank"), "id": it.get("id"), "score": it.get("score"),
                  "measured": it.get("measured")} for it in items[:5]],
    }
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache_path)
    except Exception:
        pass
    return summary


def _ops_growth_default_runner():
    r = subprocess.run([sys.executable, str(OPS_GROWTH_WIRE_SCRIPT), "--json"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError("ops_growth_engine_0tok rc=%s %s" % (r.returncode, (r.stderr or "")[:160]))
    return json.loads(r.stdout)


def _ops_growth_trim(doc):
    u = doc.get("unused") or {}
    c = doc.get("connection_health") or {}
    ut = doc.get("utilization") or {}
    cb = doc.get("combo_candidates") or {}
    return {
        "observe_only": True, "ok": doc.get("ok"), "schema": doc.get("schema"),
        "generated_at": doc.get("generated_at"),
        "unused": {"detected": u.get("detected"), "by_source": u.get("by_source"),
                   "top": (u.get("top") or [])[:5]},
        "connection_health": {"counts": c.get("counts"), "total": c.get("total"),
                              "utilization_pct": c.get("utilization_pct"),
                              "worst": (c.get("worst") or [])[:5], "wiring": c.get("wiring")},
        "utilization": {"by_refs": (ut.get("by_refs") or [])[:5],
                        "by_runtime_7d": (ut.get("by_runtime_7d") or [])[:5],
                        "lesson_apply_rate": ut.get("lesson_apply_rate")},
        "combo_candidates": {"count": cb.get("count"), "top": (cb.get("top") or [])[:5]},
        "warnings": doc.get("warnings") or [],
    }


def ops_growth_observe_step(now_ep, cache_path=None, runner=None, enabled=None, ttl_sec=None):
    # 성장 엔진 요약을 관찰 전용으로만 붙인다. 배정·순서에는 쓰지 않는다.
    if enabled is None:
        enabled = OPS_GROWTH_WIRE_ENABLED
    if not enabled:
        return None
    cache_path = pathlib.Path(cache_path or OPS_GROWTH_WIRE_CACHE)
    ttl = OPS_GROWTH_WIRE_TTL_SEC if ttl_sec is None else ttl_sec
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("observe_only") and now_ep - float(cached.get("cached_at_ep") or 0) < ttl:
            out = dict(cached)
            out["cached"] = True
            return out
    except Exception:
        pass
    try:
        raw = (runner or _ops_growth_default_runner)()
    except Exception as exc:
        return {"observe_only": True, "ok": False, "cached": False,
                "error": ("%s: %s" % (type(exc).__name__, exc))[:200]}
    summary = _ops_growth_trim(raw)
    summary.update({"cached": False, "cached_at_ep": now_ep})
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache_path)
    except Exception:
        pass
    return summary


def run_self_test():
    """가상 시각·가상 queue.db로 normal/idle/stall 판정과 apply_throttle 경계, 오탐 0건을 검증."""
    import tempfile
    results = []

    def ck(name, cond, detail=""):
        results.append((name, bool(cond), str(detail)))
        return bool(cond)

    with tempfile.TemporaryDirectory(prefix="ops_stall_selftest_") as td:
        tdp = pathlib.Path(td)
        db = tdp / "queue.db"
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT, generation TEXT DEFAULT '')")
        con.execute("CREATE TABLE tickets(filename TEXT UNIQUE, id TEXT PRIMARY KEY, folder TEXT, status TEXT, owner TEXT, claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT, updated_at REAL)")
        con.commit()
        vnow = 1798840000.0

        def run_case(events=(), tickets=(), psi=8.14, load1=3.47, enabled=True):
            con.execute("DELETE FROM events")
            con.execute("DELETE FROM tickets")
            con.executemany("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)", list(events))
            con.executemany("INSERT INTO tickets(id,status,claimed_by,updated_at) VALUES (?,?,?,?)", list(tickets))
            con.commit()
            m = collect_stall_metrics(db, vnow)
            host, ops = {}, {}
            attach_stall_fields(ops, host, m, apply_throttle_state(psi, load1), enabled)
            return m, host, ops

        wait4 = [("W1", "대기", None, vnow - 100), ("W2", "대기", None, vnow - 100),
                 ("W3", "대기", None, vnow - 100), ("W4", "대기", None, vnow - 100)]
        false_pos = 0

        # 1) normal: 15분 안 완료 1건
        m, host, ops = run_case([(vnow - 300, "transition", "T1", "완료 완료/기타/a.md")], wait4)
        ck("normal_done", m["done_15m"] == 1 and m["events_15m"] == 0 and ops["stall_check"]["state"] == "normal",
           f"m={m} state={ops['stall_check']['state']}")
        ck("summary_normal", ops["summary_30m"] == "최근 30분 완료 1건 · 갱신 0건 · 가동 0명", ops.get("summary_30m"))

        # 2) normal: 15분 안 진행중 전이(진척)
        m, host, ops = run_case([(vnow - 100, "transition", "T1", "진행중 진행중/keyring_3/a.md")], wait4)
        ck("normal_claim", m["events_15m"] == 1 and m["done_15m"] == 0 and ops["stall_check"]["state"] == "normal",
           f"m={m} state={ops['stall_check']['state']}")

        # 3) idle: 대기 없음 + 이벤트 없음
        m, host, ops = run_case([], [])
        ck("idle_empty", m["waiting"] == 0 and ops["stall_check"]["state"] == "idle", f"m={m} state={ops['stall_check']['state']}")

        # 4) idle: 대기 없고 진행중 티켓 갱신도 오래됨
        m, host, ops = run_case([], [("P1", "진행중", "w1", vnow - 5000)])
        ck("idle_old_work", ops["stall_check"]["state"] == "idle" and m["active_30m"] == 0, f"m={m} state={ops['stall_check']['state']}")

        # 5) stall: 대기 4건, 15분 내 진척 0 (완료는 15분 밖·30분 안 1건)
        m, host, ops = run_case([(vnow - 1200, "transition", "T1", "완료 완료/기타/a.md")], wait4)
        if ops["stall_check"]["state"] != "stall":
            false_pos += 1
        ck("stall_basic", m["waiting"] == 4 and m["done_15m"] == 0 and m["events_15m"] == 0
           and ops["stall_check"]["state"] == "stall" and "완료 1건" in ops["summary_30m"], f"m={m} state={ops['stall_check']['state']}")

        # 6) 오탐 0: 자동 시간대기/제외 스윕·sync 이벤트는 진척이 아니다 → stall 유지
        sweep = [(vnow - 60, "transition", "W1", "시간대기 시간대기/x.md"),
                 (vnow - 61, "transition", "W2", "제외 시간대기/y.md"),
                 (vnow - 62, "sync", "N3", "4410건 동기화")]
        m, host, ops = run_case(sweep, wait4)
        if ops["stall_check"]["state"] != "stall":
            false_pos += 1
        ck("no_false_normal_sweep", m["events_15m"] == 0 and ops["stall_check"]["state"] == "stall", f"m={m} state={ops['stall_check']['state']}")

        # 7) 오탐 0: 대시보드 파일 mtime 자동 갱신은 판정에 영향 없음
        fake_ops = tdp / "homev2_ops_summary.json"
        fake_ops.write_text("{}", encoding="utf-8")
        mt1 = fake_ops.stat().st_mtime
        m, host, ops = run_case(sweep, wait4)
        s1 = ops["stall_check"]["state"]
        fake_ops.write_text('{"x":1}', encoding="utf-8")
        os.utime(fake_ops, (mt1 + 60, mt1 + 60))
        m2, host2, ops2 = run_case(sweep, wait4)
        s2 = ops2["stall_check"]["state"]
        if s2 != "stall":
            false_pos += 1
        ck("no_false_normal_mtime", s1 == "stall" and s2 == "stall" and fake_ops.stat().st_mtime != mt1, f"s1={s1} s2={s2}")

        # 8) 경계: 15분 창 ts>=now-900 만 포함 (899초 전 포함 → normal, 901초 전 제외 → stall)
        m, host, ops = run_case([(vnow - 899, "transition", "T1", "진행중 진행중/w/a.md")], wait4)
        ck("boundary_in_899", m["events_15m"] == 1 and ops["stall_check"]["state"] == "normal", f"m={m}")
        m, host, ops = run_case([(vnow - 901, "transition", "T1", "진행중 진행중/w/a.md")], wait4)
        if ops["stall_check"]["state"] != "stall":
            false_pos += 1
        ck("boundary_out_901", m["events_15m"] == 0 and ops["stall_check"]["state"] == "stall", f"m={m}")

        # 9) 완료 이벤트는 done_15m에만 세고 events_15m에 중복으로 세지 않는다
        m, host, ops = run_case([(vnow - 10, "transition", "T1", "완료 완료/a.md")], wait4)
        ck("done_not_double_counted", m["done_15m"] == 1 and m["events_15m"] == 0, f"m={m}")

        # 10) apply_throttle=slow: 서버 부하 크면 진척 0이어도 정체 아님(normal) + 표시 문구
        m, host, ops = run_case([], wait4, psi=55.0, load1=2.0)
        ck("slow_suppresses_stall", host.get("apply_throttle") == "slow"
           and ops["stall_check"]["state"] == "normal" and ops["stall_check"]["apply_throttle"] == "slow"
           and ops["summary_30m"].endswith("서버 부하로 반영 조절 중"), f"host={host} ops={ops}")
        m, host, ops = run_case([], wait4, psi=5.0, load1=6.5)
        ck("slow_by_load1", host.get("apply_throttle") == "slow" and ops["stall_check"]["state"] == "normal", f"host={host}")

        # 11) apply_throttle 경계값
        ck("throttle_psi_40_slow", apply_throttle_state(40.0, 1.0) == "slow", apply_throttle_state(40.0, 1.0))
        ck("throttle_psi_39_9_normal", apply_throttle_state(39.9, 5.99) == "normal", apply_throttle_state(39.9, 5.99))
        ck("throttle_load_6_slow", apply_throttle_state(1.0, 6.0) == "slow", apply_throttle_state(1.0, 6.0))
        ck("throttle_load_5_99_normal", apply_throttle_state(1.0, 5.99) == "normal", apply_throttle_state(1.0, 5.99))
        ck("throttle_none_normal", apply_throttle_state(None, None) == "normal", apply_throttle_state(None, None))

        # 12) OPS_STALL_0TOK=0: 새 필드를 비워 기존 출력 그대로
        m, host, ops = run_case([(vnow - 10, "transition", "T1", "완료 완료/a.md")], wait4, psi=55.0, enabled=False)
        ck("flag_off_empty", ops == {} and host == {}, f"host={host} ops={ops}")

        # 13) summary_30m 30분 창·가동 인원·노이즈 제외
        ev = [(vnow - 100, "transition", "T1", "완료 완료/a.md"),
              (vnow - 200, "transition", "T2", "완료 완료/b.md"),
              (vnow - 300, "transition", "T3", "진행중 진행중/w/c.md"),
              (vnow - 400, "transition", "T3", "대기 대기/c.md"),
              (vnow - 500, "transition", "T4", "보류 보류/d.md"),
              (vnow - 600, "transition", "T5", "시간대기 시간대기/e.md"),
              (vnow - 1900, "transition", "T6", "완료 완료/old.md")]
        tk = [("P1", "진행중", "w1", vnow - 100), ("P2", "진행중", "w2", vnow - 1700), ("P3", "진행중", "w3", vnow - 2500)]
        m, host, ops = run_case(ev, tk)
        ck("summary_30m_window", m["done_30m"] == 2 and m["updates_30m"] == 3 and m["active_30m"] == 2
           and ops["summary_30m"] == "최근 30분 완료 2건 · 갱신 3건 · 가동 2명", f"m={m} summary={ops.get('summary_30m')}")

        # 14) 정체 알림·안전치유 1회 + 30분 쿨다운, 요약은 바뀔 때만
        stp = tdp / "notify_state.json"
        sent_msgs, heals = [], []

        def fake_send(t):
            sent_msgs.append(t)
            return True

        def fake_heal(n):
            heals.append(n)
            return [{"action": "x"}]

        ops1 = {"summary_30m": "요약 A", "stall_check": {"state": "stall", "waiting": 3}}
        s1 = stall_notify_step(ops1, vnow, stp, send_fn=fake_send, heal_fn=fake_heal)
        ck("notify_stall_once", heals == [vnow] and len(sent_msgs) == 2 and s1 == ["stall", "summary"], f"sent={sent_msgs}")
        sent_msgs.clear()
        s2 = stall_notify_step(ops1, vnow + 60, stp, send_fn=fake_send, heal_fn=fake_heal)
        ck("notify_cooldown", heals == [vnow] and sent_msgs == [] and s2 == [], f"sent={sent_msgs}")
        ops2 = {"summary_30m": "요약 B", "stall_check": {"state": "normal"}}
        stall_notify_step(ops2, vnow + 1801, stp, send_fn=fake_send, heal_fn=fake_heal)
        ck("notify_summary_changed", len(sent_msgs) == 1 and "요약 B" in sent_msgs[0], f"sent={sent_msgs}")
        sent_msgs.clear()
        stall_notify_step(ops2, vnow + 3601, stp, send_fn=fake_send, heal_fn=fake_heal)
        ck("notify_summary_same_silent", sent_msgs == [], f"sent={sent_msgs}")
        sent_msgs.clear()
        stall_notify_step(ops1, vnow + 3601, stp, send_fn=fake_send, heal_fn=fake_heal, enabled=False)
        ck("notify_flag_off", sent_msgs == [] and len(heals) == 1, f"sent={sent_msgs}")


        # 15) ROI 관찰 연결: 첫 실행·TTL 캐시·롤백·실패 격리
        roi_calls = []

        def fake_roi():
            roi_calls.append(1)
            return {"generated_at": "2027-01-02T14:30:00+09:00", "sorted": True,
                    "fallback": False, "measured": 2, "unmeasured": 1,
                    "unmeasured_ratio": 0.3333, "queue": {"executable": 3},
                    "items": [{"rank": 1, "id": "T-ROI-1", "score": 66.0, "measured": True}]}

        roi_cache = tdp / "roi_cache.json"
        s1 = queue_roi_observe_step(vnow, roi_cache, runner=fake_roi, enabled=True)
        s2 = queue_roi_observe_step(vnow + 60, roi_cache, runner=fake_roi, enabled=True)
        ck("roi_wire_first", bool(s1 and s1.get("ok") and s1.get("measured") == 2
                                  and s1["top5"][0]["id"] == "T-ROI-1"), f"s1={s1}")
        ck("roi_wire_cache_ttl", len(roi_calls) == 1 and bool(s2 and s2.get("cached")),
           f"calls={len(roi_calls)} s2={s2}")
        ck("roi_wire_rollback",
           queue_roi_observe_step(vnow, roi_cache, runner=fake_roi, enabled=False) is None)

        def bad_roi():
            raise RuntimeError("boom")

        s3 = queue_roi_observe_step(vnow + 10000, tdp / "roi_cache2.json",
                                    runner=bad_roi, enabled=True)
        ck("roi_wire_failure_isolated",
           bool(s3 and s3.get("observe_only") and not s3.get("ok")), f"s3={s3}")

        def fake_growth():
            return {"schema": "ops_growth.v1", "observe_only": True, "ok": True,
                    "generated_at": "t", "unused": {"detected": 1, "by_source": {}, "top": []},
                    "connection_health": {"counts": {"green": 2}, "total": 2,
                                          "utilization_pct": 100.0, "worst": []},
                    "utilization": {"by_refs": [], "by_runtime_7d": [], "lesson_apply_rate": {}},
                    "combo_candidates": {"count": 0, "top": []}, "warnings": []}

        gcache = tdp / "growth_cache.json"
        gcalls = [0]

        def g_runner():
            gcalls[0] += 1
            return fake_growth()

        g1 = ops_growth_observe_step(vnow, gcache, runner=g_runner, enabled=True)
        g2 = ops_growth_observe_step(vnow + 60, gcache, runner=g_runner, enabled=True)
        ck("growth_wire_first", bool(g1 and g1.get("ok") and g1.get("observe_only")), f"g1={g1}")
        ck("growth_wire_cache_ttl", gcalls[0] == 1 and bool(g2 and g2.get("cached")),
           f"calls={gcalls[0]}")
        ck("growth_wire_rollback",
           ops_growth_observe_step(vnow, gcache, runner=g_runner, enabled=False) is None)

        def bad_growth():
            raise RuntimeError("boom")

        g3 = ops_growth_observe_step(vnow + 10000, tdp / "growth_cache2.json",
                                     runner=bad_growth, enabled=True)
        ck("growth_wire_failure_isolated",
           bool(g3 and g3.get("observe_only") and not g3.get("ok")), f"g3={g3}")

        con.close()

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    for name, ok, detail in results:
        print(("[PASS] " if ok else "[FAIL] ") + name + ((" :: " + detail) if (detail and not ok) else ""))
    print("SELF-TEST %d/%d PASS · 오탐 %d건" % (passed, total, false_pos))
    return passed == total and false_pos == 0


if "--self-test" in sys.argv:
    sys.exit(0 if run_self_test() else 1)

H = pathlib.Path.home() / ".hermes"
D = H / "services/runtime/dashboard"
ops_file = D / "homev2_ops_summary.json"

now_ts = datetime.datetime.now()
now_ep = now_ts.timestamp()

done_1h = active_workers = idle_workers = 0
qdb = H / "state/queue.db"
if qdb.exists():
    con = sqlite3.connect(str(qdb), timeout=5)
    try:
        done_1h = con.execute("SELECT COUNT(*) FROM events WHERE ts >= ? AND detail LIKE '완료%'", (now_ep - 3600,)).fetchone()[0]
        rows = con.execute("SELECT claimed_by, updated_at FROM tickets WHERE status='진행중'").fetchall()
        active_set = {r[0] for r in rows if r[0] and isinstance(r[1], (int, float)) and (now_ep - r[1]) <= 600}
        all_set = {r[0] for r in rows if r[0]}
        active_workers = len(active_set)
        idle_workers = max(0, len(all_set) - active_workers)
    finally:
        con.close()

models = {
    "codex_auto_2": {"left_5h_pct": None, "left_7d_pct": None},
    "codex_auto_3": {"left_5h_pct": None, "left_7d_pct": None},
    "gemini_agy": {"left_5h_pct": None, "left_7d_pct": None},
}
ql = H / "state/receipts/quota_ledger_latest.json"
if ql.exists():
    try:
        qd = json.loads(ql.read_text(errors="replace"))
        accts = qd.get("accounts") or qd
        for src_k, dst_k in [("codex_auto_2", "codex_auto_2"), ("codex_auto_3", "codex_auto_3"), ("gemini_pro", "gemini_agy")]:
            v = accts.get(src_k) if isinstance(accts, dict) else None
            if isinstance(v, dict):
                if v.get("primary_5h_used_percent") is not None:
                    models[dst_k]["left_5h_pct"] = round(100 - float(v["primary_5h_used_percent"]), 1)
                if v.get("secondary_7d_used_percent") is not None:
                    models[dst_k]["left_7d_pct"] = round(100 - float(v["secondary_7d_used_percent"]), 1)
    except Exception:
        pass

load1 = round(_read_load1(), 2)
psi_cpu = float(pathlib.Path("/proc/pressure/cpu").read_text().splitlines()[0].split("avg10=")[1].split()[0])
mi = {}
for l in pathlib.Path("/proc/meminfo").read_text().splitlines():
    p = l.split()
    if len(p) >= 2:
        mi[p[0].rstrip(":")] = int(p[1])
ram_pct = round((1 - mi.get("MemAvailable", 0) / max(mi.get("MemTotal", 1), 1)) * 100, 1)
df_out = subprocess.run(["df", "-P", "/"], capture_output=True, text=True, timeout=5).stdout.splitlines()[-1].split()
disk_pct = int(df_out[4].rstrip("%")) if len(df_out) >= 5 else None

hi_kw = ("삭제", "결제", "비용", "비밀", "토큰", "외부", "캘린더", "위험", "보안", "인증", "계정", "쿠키", "PRIMO_DNA")
dec_dir = H / "local_queue/백로그_큐/결정대기"
hi_cnt = sum(1 for f in dec_dir.glob("*.md") if any(k in f.read_text(errors="replace")[:1500] for k in hi_kw)) if dec_dir.exists() else 0

def _fresh(path_rel, max_min):
    p = H / path_rel
    return p.exists() and ((now_ep - p.stat().st_mtime) / 60.0) <= max_min

loop_ok = sum([
    _fresh("state/receipts/quota_ledger_latest.json", 60),
    _fresh("state/gemini_quota_report.json", 60),
    _fresh("data/kg.db", 120),
    _fresh("state/scripts_layer_map.json", 1440),
    _fresh("state/auto_discovery_last.json", 180),
    (H / "scripts/dep_unlock.py").exists(),
    (H / "scripts/queue_priority_norm.py").exists(),
    (H / "scripts/auto_assign.py").exists(),
    (H / "scripts/block_translator_and_stop_line.py").exists(),
    (H / "scripts/consult_gate_0tok.py").exists(),
])
loop_total = 10
loop_broken = max(0, loop_total - loop_ok)

existing = {}
if ops_file.exists():
    try:
        existing = json.loads(ops_file.read_text(encoding="utf-8"))
    except Exception:
        existing = {}

comp_total = comp_reused = 0
kg_p = H / "data/kg.db"
if kg_p.exists():
    try:
        kc = sqlite3.connect(str(kg_p), timeout=3)
        comp_total = kc.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
        comp_reused = kc.execute("SELECT COUNT(*) FROM hive_lessons WHERE COALESCE(reuse_count,0) > 0").fetchone()[0]
        kc.close()
    except Exception:
        pass
roi_ready = (H / "scripts/roi_calculator.py").exists()
host = {"slots_per_account": 5, "load1": load1, "psi": psi_cpu, "ram_pct": ram_pct, "disk_pct": disk_pct}
ops = {
    "enabled": True,
    "generated_at": now_ts.strftime("%Y-%m-%d %H:%M"),
    "done_1h_verified": done_1h,
    "workers": {"active": active_workers, "idle": idle_workers},
    "models": models,
    "host": host,
    "loop": {"total": loop_total, "ok": loop_ok, "broken": loop_broken, "frozen": 0},
    "approval": {"high_risk": hi_cnt, "unnecessary": 0},
    "compound": {"lessons_total": comp_total, "lessons_reused": comp_reused, "roi_connected": roi_ready},
    "apps": [
        {"name": "공부", "href": "/study-v2/"},
        {"name": "교번", "href": "/shift"},
        {"name": "음악", "href": "/music"},
        {"name": "투자서재", "href": "/invest_library.html"},
    ],
}
if OPS_STALL_ENABLED:
    try:
        attach_stall_fields(ops, host, collect_stall_metrics(qdb, now_ep), apply_throttle_state(psi_cpu, load1), True)
    except Exception:
        # 정체 감지 계산 실패 시 기존 출력만 남긴다(대시보드 갱신은 계속).
        host.pop("apply_throttle", None)
        ops.pop("summary_30m", None)
        ops.pop("stall_check", None)
    try:
        stall_notify_step(ops, now_ep)
    except Exception:
        pass
qcounts = {}
try:
    _qc = sqlite3.connect(str(qdb), timeout=3)
    for _k, _v in (("waiting", "대기"), ("running", "진행중"), ("held", "보류")):
        qcounts[_k] = _qc.execute("SELECT COUNT(*) FROM tickets WHERE status=?", (_v,)).fetchone()[0]
    qcounts["_last_run"] = _qc.execute("SELECT MAX(updated_at) FROM tickets WHERE status='진행중'").fetchone()[0]
    _qc.close()
except Exception:
    qcounts = {}
if OPS_20M_ENABLED:
    try:
        existing["ops20"] = build_ops20(ops, existing, now_ts, now_ep, host, models, ops.get("loop"), ops.get("approval"), ops.get("compound"), qcounts)
    except Exception as _e20:
        existing["ops20"] = {"schema": OPS_20M_SCHEMA, "generated_at": now_ts.strftime("%Y-%m-%dT%H:%M:%S"),
                             "connection": {"ok": False, "errors": [str(_e20)[:200]]},
                             "metrics": [], "cores": [], "flow": {}, "self_dev": {}, "timeline": []}
else:
    existing.pop("ops20", None)

if QUEUE_ROI_WIRE_ENABLED:
    try:
        _roi_observe = queue_roi_observe_step(now_ep)
        if _roi_observe is not None:
            ops["queue_roi_observe"] = _roi_observe
    except Exception:
        ops.pop("queue_roi_observe", None)
else:
    ops.pop("queue_roi_observe", None)
if OPS_GROWTH_WIRE_ENABLED:
    try:
        _growth_observe = ops_growth_observe_step(now_ep)
        if _growth_observe is not None:
            ops["ops_growth_observe"] = _growth_observe
    except Exception:
        ops.pop("ops_growth_observe", None)
else:
    ops.pop("ops_growth_observe", None)
existing["ops"] = ops
tmp = ops_file.with_suffix(".json.tmp")
tmp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
tmp.replace(ops_file)
