#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0토큰 감지기 17종 → 3단 복리 루프 (티켓 261227-142)

1단(평소, 0토큰): 감지기 17종을 로컬에서 돈다. 모두 정상이면 무료 LLM 호출 0회.
2단(이상 순간): rc!=0 또는 경고>=1 인 감지기의 짧은 경고 JSON만 무료 LLM(free_llm_helper)에 넘겨
   [진짜 위험 / 오탐 / 진행중 중복] 3분류 + 쉬운 한글 2줄 요약 + 추천 행동을 받는다.
   이 스크립트는 아무것도 수정·삭제하지 않는다(권한 0, 읽기·기록만).
3단(일 1회): 하루치 경고 로그를 모아 반복 오탐·새 사각지대를 찾아 0토큰 규칙 1줄 초안을
   제안함에 파일로 남긴다(사람이 승인해야 코드로 흡수).

쓰는 법:
  python3 scan_llm_compound.py --run          # 1·2단(필요 시 3단)
  python3 scan_llm_compound.py --run --json
  python3 scan_llm_compound.py --test         # 합성 시험(정상 LLM 0회, 이상 3분류, 일 1회 초안)
  SCAN_LLM_COMPOUND_V1=0 → 즉시 rc=0 (롤백)
"""
import json
import os
import socket
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta

HERMES = os.path.expanduser("~/.hermes")
STATE = os.path.join(HERMES, "state")
SCRIPTS = os.path.join(HERMES, "scripts")
LOG_PATH = os.path.join(STATE, "scan_llm_compound_log.jsonl")
DAILY_STATE = os.path.join(STATE, "scan_llm_compound_daily.json")
PROPOSAL_DIR = os.path.join(HERMES, "local_queue", "백로그_큐", "제안함")
QUEUE = os.path.join(HERMES, "local_queue", "백로그_큐")

LABELS = ("진짜 위험", "오탐", "진행중 중복")


def enabled():
    return os.environ.get("SCAN_LLM_COMPOUND_V1", "1") != "0"


def _now():
    return datetime.now()


def _iso(dt=None):
    return (dt or _now()).strftime("%Y-%m-%dT%H:%M:%S%z")[:19] + "+09:00"


# ───────────── 1단: 0토큰 감지기 17종 (모두 로컬·읽기 전용) ─────────────

def _disk(path):
    st = os.statvfs(path)
    free = 100.0 * st.f_bavail / max(st.f_blocks, 1)
    return free >= 10.0, (1 if free < 10.0 else 0), "남은 공간 %.1f%%" % free


def _port(port, timeout=0.8):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        rc = s.connect_ex(("127.0.0.1", int(port)))
    finally:
        s.close()
    return rc == 0, (0 if rc == 0 else 1), "port %s %s" % (port, "open" if rc == 0 else "closed(rc=%s)" % rc)


def _http_healthz(url, timeout=3):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            code = getattr(r, "status", 200)
    except Exception as e:  # noqa: BLE001
        return False, 1, "요청 실패: %s" % type(e).__name__
    return code == 200, (0 if code == 200 else 1), "HTTP %s" % code


def _load_safe_archive():
    import importlib.util
    p = os.path.join(SCRIPTS, "safe_archive.py")
    spec = importlib.util.spec_from_file_location("safe_archive_mod", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stale_rules():
    mod = _load_safe_archive()
    res = mod.check_stale() or {}
    hits = int(res.get("rule_hit_count") or 0)
    miss = int(res.get("missing_script_count") or 0)
    ok = bool(res.get("ok")) and hits == 0 and miss == 0
    return ok, (0 if ok else max(1, hits + miss)), "규칙적중 %d · 없는스크립트 %d" % (hits, miss)


def _stale_registry():
    mod = _load_safe_archive()
    res = mod.check_registry() or {}
    miss = int(res.get("missing_count") or 0)
    ok = bool(res.get("ok")) and miss == 0
    return ok, (0 if ok else max(1, miss)), "등록 감지기 %s · 누락 %d" % (res.get("enabled"), miss)


def _llm_router_fresh():
    p = os.path.join(STATE, "llm_router.json")
    if not os.path.exists(p):
        return False, 1, "llm_router.json 없음"
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    upd = str(d.get("updated") or "")
    eps = d.get("endpoints") or {}
    age_days = 999
    try:
        age_days = (_now() - datetime.strptime(upd[:10], "%Y-%m-%d")).days
    except Exception as _io_exc:  # noqa: BLE001
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    ok = bool(eps) and age_days <= 14
    return ok, (0 if ok else 1), "updated=%s · endpoints=%d" % (upd[:16], len(eps) if isinstance(eps, (dict, list)) else 0)


def _pending_done():
    p = os.path.join(STATE, "pending_done_0tok.json")
    if not os.path.exists(p):
        return True, 0, "pending_done 파일 없음"
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except Exception:  # noqa: BLE001
        return False, 1, "pending_done 읽기 실패"
    items = d.get("items") if isinstance(d, dict) else d
    pend = 0
    if isinstance(items, list):
        pend = sum(1 for it in items if isinstance(it, dict) and str(it.get("state")) == "pending")
    ok = pend <= 20
    return ok, (0 if ok else 1), "대기 재생 %d건" % pend


def _board_lock_age():
    p = os.path.join(HERMES, "locks", "board.lock")
    if not os.path.exists(p):
        return True, 0, "board.lock 없음"
    age_min = (time.time() - os.path.getmtime(p)) / 60.0
    ok = age_min <= 15
    return ok, (0 if ok else 1), "board.lock 나이 %.1f분" % age_min


def _worker_status_human():
    d = os.path.join(HERMES, "worker_status")
    bad = 0
    if os.path.isdir(d):
        for fn in os.listdir(d):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    st = str(json.load(f).get("status") or "")
            except Exception:  # noqa: BLE001
                continue
            if st in ("human", "limit"):
                bad += 1
    ok = bad < 5
    return ok, (0 if ok else 1), "human/limit 일꾼 %d" % bad


def _doing_stale():
    d = os.path.join(QUEUE, "진행중")
    old = 0
    total = 0
    if os.path.isdir(d):
        for who in os.listdir(d):
            wd = os.path.join(d, who)
            if not os.path.isdir(wd):
                continue
            for fn in os.listdir(wd):
                if not fn.endswith(".md"):
                    continue
                total += 1
                p = os.path.join(wd, fn)
                if (time.time() - os.path.getmtime(p)) / 60.0 > 60:
                    old += 1
    ok = old < 3
    return ok, (0 if ok else 1), "진행중 %d건 중 60분 무기록 %d건" % (total, old)


def _load_avg():
    la = __import__('load_gate').raw_loads()[0]
    cpus = os.cpu_count() or 1
    ok = la < max(8.0, cpus * 4.0)
    return ok, (0 if ok else 1), "load1 %.2f (cpu %d)" % (la, cpus)


def _mem_avail():
    total = avail = 0
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                total = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1])
    pct = 100.0 * avail / max(total, 1)
    ok = pct >= 5.0
    return ok, (0 if ok else 1), "MemAvailable %.1f%%" % pct


_DETECTORS = [
    ("disk_root", "루트 디스크 여유", lambda: _disk("/")),
    ("disk_home", "홈 디스크 여유", lambda: _disk(os.path.expanduser("~"))),
    ("load_avg", "부하 평균", _load_avg),
    ("mem_avail", "메모리 여유", _mem_avail),
    ("port_bridge", "브리지 8090", lambda: _port(8090)),
    ("port_dashboard", "대시보드 8082", lambda: _port(8082)),
    ("port_ntfy", "ntfy 8093", lambda: _port(8093)),
    ("port_redis", "Redis 6379", lambda: _port(6379)),
    ("port_meili", "Meilisearch 7700", lambda: _port(7700)),
    ("dashboard_healthz", "대시보드 /healthz", lambda: _http_healthz("http://127.0.0.1:8082/healthz")),
    ("stale_path_rules", "구경로 규칙 표", _stale_rules),
    ("scan_registry", "감지기 등록표", _stale_registry),
    ("llm_router_fresh", "무료 LLM 라우터", _llm_router_fresh),
    ("pending_done", "0토큰 대행 대기", _pending_done),
    ("board_lock_age", "보드 락 나이", _board_lock_age),
    ("worker_status_human", "멈춘 일꾼 수", _worker_status_human),
    ("doing_stale", "진행중 무기록", _doing_stale),
]


def run_detectors():
    out = []
    for did, title, fn in _DETECTORS:
        try:
            ok, warn, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, warn, detail = False, 1, "예외 %s: %s" % (type(e).__name__, e)
        out.append({"id": did, "title": title, "ok": bool(ok), "warn": int(warn), "detail": str(detail)[:200]})
    return out


def needs_llm(results):
    """정상(모두 ok, warn 0)이면 False → 무료 LLM 호출 0회."""
    return any((not r.get("ok")) or int(r.get("warn") or 0) >= 1 for r in results)


def alert_payload(results, limit=8):
    bad = [r for r in results if (not r.get("ok")) or int(r.get("warn") or 0) >= 1]
    return {
        "at": _iso(),
        "count": len(bad),
        "items": [{"id": r["id"], "warn": int(r["warn"]), "detail": r["detail"][:160]} for r in bad[:limit]],
    }


# ───────────── 2단: 이상 순간 3분류 + 2줄 요약 (무료 LLM) ─────────────

CLASSIFY_PROMPT = (
    "너는 N100 서버의 0토큰 감지기 경고를 분류하는 도우미다. 아래 경고 JSON만 보고 판단하라.\n"
    "분류 라벨은 셋 중 하나: '진짜 위험' | '오탐' | '진행중 중복'.\n"
    "JSON 객체 하나만 출력: {\"label\": \"...\", \"summary2\": [\"쉬운 한글 1줄\", \"쉬운 한글 2줄\"], \"action\": \"사람이 할 일 한 줄\"}\n"
    "규칙: 수정·삭제를 지시하지 말고 '사람이 확인한다'는 수준의 추천만 쓴다. 전문용어는 풀어 쓴다.\n\n"
    "경고 JSON:\n%s"
)


def _norm_class(val):
    if not isinstance(val, dict):
        return None
    label = str(val.get("label") or "").strip()
    for cand in LABELS:
        if cand.replace(" ", "") in label.replace(" ", ""):
            label = cand
            break
    if not label:
        return None
    s = val.get("summary2") or val.get("summary") or []
    if isinstance(s, str):
        s = [x for x in s.splitlines() if x.strip()]
    s = [str(x).strip() for x in (s or []) if str(x).strip()][:2]
    action = str(val.get("action") or "").strip()
    return {"label": label, "summary2": s, "action": action[:200]}


_ZT_CRIT_IDS = frozenset({
    "disk_root", "disk_home", "mem_avail", "load_avg",
    "port_bridge", "port_dashboard", "port_ntfy", "port_redis", "port_meili",
    "dashboard_healthz",
})
_ZT_NOISE_IDS = frozenset({
    "stale_path_rules", "scan_registry", "pending_done", "board_lock_age",
})
_ZT_DUP_IDS = frozenset({
    "worker_status_human", "doing_stale", "stale_path_rules",
    "scan_registry", "pending_done", "board_lock_age",
})
_ZT_TITLE_BY_ID = {did: title for did, title, _ in _DETECTORS}
_ZT_DUP_KEYWORDS = {
    "stale_path_rules": ("구경로", "stale", "경로 규칙", "safe_archive"),
    "scan_registry": ("감지기", "scan_registry", "스캐너"),
    "pending_done": ("pending_done", "0토큰 대행", "대기 재생"),
    "board_lock_age": ("board.lock", "보드 락", "잠금"),
    "worker_status_human": ("멈춘 일꾼", "human", "worker_status"),
    "doing_stale": ("무기록", "진행중", "임대만료", "회수"),
}


def _scan_zt_enabled():
    """270101-IMPL2: 감지기 이상 0토큰 결정론 분류 스위치(롤백: SCAN_ZEROTOKEN_CLASSIFY_V1=0 또는 ENV=0)."""
    if str(os.environ.get("ENV", "1")).strip().lower() in ("0", "false", "off", "no"):
        return False
    return str(os.environ.get("SCAN_ZEROTOKEN_CLASSIFY_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _open_queue_titles():
    """queue.db 읽기 전용 조회: 진행중/대기 티켓 제목 목록(실패 시 빈 목록)."""
    qdb = os.path.join(STATE, "queue.db")
    if not os.path.isfile(qdb):
        return []
    try:
        import sqlite3
        con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=2.0)
        try:
            rows = con.execute("SELECT title FROM tickets WHERE status IN ('진행중','대기') LIMIT 200").fetchall()
            return [str(r[0] or "") for r in rows if r and r[0]]
        finally:
            con.close()
    except Exception:
        return []


def _record_scan_zt_receipt(action, meta):
    try:
        neon = os.path.join(SCRIPTS, "neon_live_c")
        if neon not in sys.path:
            sys.path.insert(0, neon)
        from zero_token_replacements.common_safety import record_receipt
        record_receipt("scan_anomaly_triage", action, meta)
    except Exception:
        pass


def classify_anomaly_zero_token(payload, open_titles=None):
    """고정 17종 감지기 경고의 결정론 3분류(0토큰).
    예외(미등록 감지기·내부 예외 문구·복합 혼합 경고·4건 이상 다중 장애·모호 항목)는 None → AI 안전 폴백."""
    if not _scan_zt_enabled() or not isinstance(payload, dict):
        return None
    items = payload.get("items") or []
    if not isinstance(items, list) or not items or len(items) >= 4:
        return None
    known_all = _ZT_CRIT_IDS | _ZT_NOISE_IDS | _ZT_DUP_IDS
    ids = []
    for it in items:
        if not isinstance(it, dict):
            return None
        did = str(it.get("id") or "").strip()
        detail = str(it.get("detail") or "").strip()
        if not did or did not in known_all or detail.startswith("예외 "):
            return None
        ids.append((did, detail))
    id_set = {d for d, _ in ids}
    has_crit = bool(id_set & _ZT_CRIT_IDS)
    has_non_crit = bool(id_set - _ZT_CRIT_IDS)
    if has_crit and has_non_crit:
        return None  # 혼합 복합 장애는 AI 판단으로 폴백
    first_id, first_det = ids[0]
    first_title = _ZT_TITLE_BY_ID.get(first_id, first_id)
    # 1) 진행중 중복 (열린 티켓 제목과 일치하는 비치명 감지기)
    if id_set <= _ZT_DUP_IDS:
        titles = open_titles if open_titles is not None else _open_queue_titles()
        low_titles = [t.lower() for t in titles]
        matched_all = True
        for did, _ in ids:
            kws = _ZT_DUP_KEYWORDS.get(did) or (did,)
            if not any(any(k.lower() in lt for k in kws) for lt in low_titles):
                matched_all = False
                break
        if matched_all and low_titles:
            return {
                "label": "진행중 중복",
                "summary2": [
                    "%s 경고가 현재 열린 작업과 겹쳐요." % first_title,
                    "세부 상태: %s" % first_det[:80],
                ],
                "action": "진행 중인 기존 작업이 끝난 뒤 경고가 사라지는지 사람이 확인한다.",
                "source": "zero_token_rule",
            }
    # 2) 치명 인프라 감지기 단일/동질 경고 -> 진짜 위험
    if id_set <= _ZT_CRIT_IDS:
        return {
            "label": "진짜 위험",
            "summary2": [
                "%s(%s) 이상이 확인됐어요." % (first_title, first_id),
                "현재 측정값: %s" % first_det[:80],
            ],
            "action": "해당 서비스·자원 상태를 사람이 즉시 확인한다.",
            "source": "zero_token_rule",
        }
    # 3) 알려진 규칙 드리프트·경미 대기 경고 -> 오탐
    if id_set <= _ZT_NOISE_IDS:
        return {
            "label": "오탐",
            "summary2": [
                "%s에서 반복되는 경미한 규칙 불일치가 감지됐어요." % first_title,
                "세부 상태: %s" % first_det[:80],
            ],
            "action": "규칙 표나 대기 상태를 사람이 한 번 확인해 제외 기준을 맞춘다.",
            "source": "zero_token_rule",
        }
    return None


def classify_anomaly(payload, call_fn=None, llm_calls=None, timeout=25, prefer_zero_token=None, open_titles=None):
    """경고 JSON → {label, summary2, action}. llm_calls 리스트를 주면 호출 횟수를 그 리스트에 남긴다."""
    use_zt = (call_fn is None) if prefer_zero_token is None else bool(prefer_zero_token)
    if use_zt:
        zt = classify_anomaly_zero_token(payload, open_titles=open_titles)
        if zt is not None:
            _record_scan_zt_receipt("zero_token_ok", {
                "label": zt["label"],
                "count": int(payload.get("count") or len(payload.get("items") or [])),
                "saved_tokens_est": 433,
                "saved_ms": 2500,
                "saved_bytes": len(json.dumps(payload, ensure_ascii=False).encode("utf-8")),
                "fallback": False,
                "rework": False,
            })
            return zt
        _record_scan_zt_receipt("ai_fallback", {
            "count": int(payload.get("count") or len(payload.get("items") or [])) if isinstance(payload, dict) else 0,
            "reason": "unknown_or_compound_anomaly",
            "saved_tokens_est": 0,
            "saved_ms": 0,
            "fallback": True,
            "rework": False,
        })
    prompt = CLASSIFY_PROMPT % json.dumps(payload, ensure_ascii=False)[:1500]

    def _call(p, mt, to):
        if llm_calls is not None:
            llm_calls.append(1)
        if call_fn is not None:
            return call_fn(p, mt, to)
        sys.path.insert(0, SCRIPTS)
        import free_llm_helper as fh  # 무료 라우터 정본
        return fh.free_round_robin(p, max_tokens=mt, timeout=to, agent="scan_llm_compound")

    try:
        sys.path.insert(0, SCRIPTS)
        import free_llm_helper as fh
        val = fh.ask_json(prompt, max_tokens=400, timeout=timeout, agent="scan_llm_compound", call_fn=_call)
    except Exception as e:  # noqa: BLE001
        return {"label": "판정불가", "summary2": ["무료 LLM 분류 실패: %s" % type(e).__name__], "action": "사람이 경고를 직접 확인"}
    got = _norm_class(val)
    if got is None:
        # 규칙 기반 폴백(0토큰)
        items = payload.get("items") or []
        first = items[0] if items else {}
        return {
            "label": "판정불가",
            "summary2": [
                "감지기 %d종이 경고를 냈어요." % int(payload.get("count") or 0),
                "첫 경고: %s (%s)" % (first.get("id", "?"), str(first.get("detail", ""))[:60]),
            ],
            "action": "사람이 경고를 직접 확인",
        }
    return got


def _log(rec):
    os.makedirs(STATE, exist_ok=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:  # noqa: BLE001
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


# ───────────── 3단: 일 1회 패턴 → 0토큰 규칙 1줄 초안 ─────────────

def daily_pattern_draft(log_path=None, out_dir=None, today=None, write=False):
    """하루치 경고 로그 → 반복 오탐·새 사각지대 → 0토큰 규칙 1줄 초안 목록."""
    log_path = log_path or LOG_PATH
    out_dir = out_dir or PROPOSAL_DIR
    today = today or _now().strftime("%Y-%m-%d")
    rows = []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if str(r.get("at", "")).startswith(today):
                    rows.append(r)
    by_id = {}
    for r in rows:
        for it in r.get("items") or []:
            k = it.get("id") or "?"
            d = by_id.setdefault(k, {"n": 0, "labels": {}, "detail": ""})
            d["n"] += 1
            d["labels"][r.get("label", "판정불가")] = d["labels"].get(r.get("label", "판정불가"), 0) + 1
            d["detail"] = it.get("detail", "")
    lines = []
    for k, d in sorted(by_id.items(), key=lambda x: -x[1]["n"]):
        fp = d["labels"].get("오탐", 0)
        if fp >= 2:
            lines.append("`%s` 경고 %d회 중 오탐 %d회 → 0토큰 규칙 초안: 이 감지기의 임계값·제외 조건을 1줄 규칙으로 조정 (%s)" % (k, d["n"], fp, d["detail"][:60]))
        elif d["labels"].get("진행중 중복", 0) >= 2:
            lines.append("`%s` 경고 %d회 중 진행중 중복 %d회 → 0토큰 규칙 초안: 진행중 티켓이 같은 파일을 잡으면 이 경고를 접는다 (%s)" % (k, d["n"], d["labels"].get("진행중 중복", 0), d["detail"][:60]))
        elif d["labels"].get("진짜 위험", 0) >= 1:
            lines.append("`%s` 진짜 위험 %d회 → 0토큰 규칙 초안: 같은 조건을 0토큰 검사 1줄로 추가 (%s)" % (k, d["labels"].get("진짜 위험", 0), d["detail"][:60]))
        elif d["n"] >= 1:
            lines.append("`%s` 오늘 처음 경고 %d회 → 사각지대 후보: 0토큰 검사 1줄 추가 제안 (%s)" % (k, d["n"], d["detail"][:60]))
    text = "\n".join(lines) if lines else "- 오늘 새 패턴 없음"
    path = None
    if write and lines:
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "%s_keyring_2_0토큰규칙초안.md" % today.replace("-", ""))
        if not os.path.exists(path):
            body = (
                "---\n"
                "title: \"0토큰 감지기 패턴 → 규칙 1줄 초안 (%s)\"\n"
                "source: \"scan_llm_compound.py daily_pattern_draft\"\n"
                "---\n\n"
                "사람 승인 전에는 코드로 흡수하지 않는다. 승인되면 해당 감지기의 0토큰 규칙으로 1줄 추가.\n\n"
                "%s\n" % (today, text)
            )
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
    return {"date": today, "rows": len(rows), "drafts": lines, "path": path}


def _daily_due(now=None):
    now = now or _now()
    if now.hour < 2 and now.hour >= 6:
        return False
    try:
        with open(DAILY_STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("date") != now.strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return True


def _daily_mark(now=None):
    now = now or _now()
    try:
        os.makedirs(STATE, exist_ok=True)
        with open(DAILY_STATE, "w", encoding="utf-8") as f:
            json.dump({"date": now.strftime("%Y-%m-%d"), "at": _iso(now)}, f)
    except Exception as _io_exc:  # noqa: BLE001
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def run(force_daily=False, do_classify=True):
    if not enabled():
        return {"skipped": "SCAN_LLM_COMPOUND_V1=0", "rc": 0}
    results = run_detectors()
    bad = [r for r in results if (not r["ok"]) or int(r["warn"] or 0) >= 1]
    out = {"at": _iso(), "detectors": len(results), "anomalies": len(bad), "llm_called": False}
    if needs_llm(results) and do_classify:
        payload = alert_payload(results)
        calls = []
        cls = classify_anomaly(payload, llm_calls=calls)
        out["llm_called"] = bool(calls)
        out["llm_calls"] = len(calls)
        out["label"] = cls["label"]
        out["summary2"] = cls["summary2"]
        out["action"] = cls["action"]
        _log({"at": out["at"], "label": cls["label"], "summary2": cls["summary2"], "action": cls["action"], "items": payload["items"]})
    else:
        out["label"] = "정상"
    if force_daily or _daily_due():
        d = daily_pattern_draft(write=True)
        out["daily"] = d
        _daily_mark()
    out["rc"] = 0
    return out


# ───────────── 합성 시험 ─────────────

def _selftest():
    ok = True
    # 1) 정상: LLM 호출 0회
    normal = [{"id": "x%d" % i, "title": "t", "ok": True, "warn": 0, "detail": "ok"} for i in range(17)]
    assert needs_llm(normal) is False
    calls = []
    if needs_llm(normal):
        classify_anomaly(alert_payload(normal), llm_calls=calls)
    assert len(calls) == 0, "정상인데 LLM 호출됨"
    print("OK 1) 정상 17종 → LLM 호출 0회")
    # 2) 이상: 3분류 + 2줄 요약 (스텁 LLM)
    anomaly = list(normal)
    anomaly[2] = {"id": "load_avg", "title": "부하 평균", "ok": False, "warn": 1, "detail": "load1 20.0 (cpu 8)"}
    assert needs_llm(anomaly) is True
    stub = lambda p, mt, to: '{"label":"진짜 위험","summary2":["서버 부하가 높아요.","일꾼이 몰려 있을 수 있어요."],"action":"사람이 부하를 확인"}'
    calls = []
    cls = classify_anomaly(alert_payload(anomaly), call_fn=stub, llm_calls=calls)
    assert cls["label"] == "진짜 위험" and len(cls["summary2"]) == 2, cls
    assert len(calls) >= 1
    print("OK 2) 이상 1건 → 3분류(%s) + 2줄 요약, rc=0" % cls["label"])
    # 3) 일 1회 패턴 초안
    with tempfile.TemporaryDirectory() as td:
        lp = os.path.join(td, "log.jsonl")
        with open(lp, "w", encoding="utf-8") as f:
            for i in range(3):
                f.write(json.dumps({"at": "2026-12-27T10:00:00+09:00", "label": "오탐",
                                    "items": [{"id": "board_lock_age", "detail": "board.lock 나이 30분"}]}, ensure_ascii=False) + "\n")
        d = daily_pattern_draft(log_path=lp, out_dir=td, today="2026-12-27", write=True)
        assert d["drafts"] and "0토큰 규칙 초안" in d["drafts"][0] and d["path"] and os.path.exists(d["path"]), d
        print("OK 3) 일 1회 패턴 → 규칙 1줄 초안 %d줄 생성" % len(d["drafts"]))
    # 4) 롤백 플래그
    os.environ["SCAN_LLM_COMPOUND_V1"] = "0"
    r = run()
    assert r.get("rc") == 0 and "skipped" in r, r
    os.environ.pop("SCAN_LLM_COMPOUND_V1", None)
    print("OK 4) SCAN_LLM_COMPOUND_V1=0 → rc=0 건너뜀")
    # 5) 감지기 17종
    assert len(_DETECTORS) == 17, len(_DETECTORS)
    print("OK 5) 감지기 %d종 등록" % len(_DETECTORS))
    print("VERDICT OK")
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--test" in argv:
        return _selftest()
    if not enabled():
        print(json.dumps({"skipped": "SCAN_LLM_COMPOUND_V1=0", "rc": 0}, ensure_ascii=False))
        return 0
    force_daily = "--daily" in argv
    res = run(force_daily=force_daily)
    if "--json" in argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        if res.get("anomalies"):
            print("이상 %d건 → %s | %s" % (res["anomalies"], res.get("label"), " / ".join(res.get("summary2") or [])))
        else:
            print("정상: 감지기 %d종 모두 통과 · LLM 호출 0회" % res.get("detectors", 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
