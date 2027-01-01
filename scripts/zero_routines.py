#!/usr/bin/env python3
"""zero_routines thin orchestrator (ZR_4SPLIT_V1: 4 domain modules)."""
import sys as _sys
from pathlib import Path as _Path
_HERE = str(_Path(__file__).resolve().parent)
if _HERE not in _sys.path:
    _sys.path.insert(0, _HERE)

from zr_modules.zr_core import *
from zr_modules import zr_queue, zr_infra, zr_apps, zr_hygiene
from zr_modules.zr_infra import run_5_contracts
import re as _zr_re

# === 261228 10대 개선 코드팩 #8 (중복 스캔): registry_contract — 정식 이름 우선, 숫자 별칭(r83)은 유일할 때만 ===
#   기존: _ALL_FNS 마지막 등록이 조용히 덮음(last-wins) · --only 는 부분문자 매칭(r83 이 2개 루틴에 걸림).
#   롤백: ZR_REGISTRY_CONTRACT_V1=0 → 예전 last-wins 등록 · 부분문자 --only 그대로. 신규 데몬/타이머 0.
def _zr_registry_contract_on():
    return os.environ.get("ZR_REGISTRY_CONTRACT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def registry_contract(entries, query):
    """루틴 이름 조회 계약(순수 함수): 정식 이름 우선, 숫자 별칭은 유일할 때만 OK."""
    by_name = {}
    if not isinstance(query, str) or not isinstance(entries, (tuple, list)):
        return 'UNKNOWN', None
    for row in entries:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            return 'UNKNOWN', None
        module, name, fn = row
        if not isinstance(name, str):
            return 'UNKNOWN', None
        if not _zr_re.fullmatch(r'r[0-9]{2}_.+', name):
            continue
        by_name.setdefault(name, []).append((module, fn))
    if query in by_name:
        names = [query]
    elif _zr_re.fullmatch(r'r[0-9]{2}', query):
        names = [n for n in by_name if n.startswith(query + '_')]
    else:
        return 'UNKNOWN', None
    if len(names) != 1 or len(by_name[names[0]]) != 1:
        return ('AMBIGUOUS' if names else 'UNKNOWN'), None
    return 'OK', by_name[names[0]][0][1]


_ALL_FNS = {}
_ALL_FNS_DUP = {}
for _m in (zr_queue, zr_infra, zr_apps, zr_hygiene):
    for _k, _v in vars(_m).items():
        if callable(_v) and _k.startswith("r") and len(_k) > 3 and _k[1:3].isdigit() and _k[3] == "_":
            if _k in _ALL_FNS and _zr_registry_contract_on():
                _ALL_FNS_DUP.setdefault(_k, [getattr(_ALL_FNS[_k], "__module__", "?")]).append(
                    getattr(_v, "__module__", "?"))
                continue  # 같은 정식 이름 중복: 뒤 모듈이 조용히 덮지 않는다
            _ALL_FNS[_k] = _v
            globals()[_k] = _v


def _zr_only_targets(only, names):
    """--only 값 → 실행할 정식 루틴 이름 집합. 계약 ON: 정식 이름 우선·숫자 별칭은 유일할 때만, 나머지 부분문자 유지."""
    targets, unknown, ambiguous = set(), [], []
    if not _zr_registry_contract_on():
        for o in only:
            hit = [n for n in names if o in n]
            if hit:
                targets.update(hit)
            else:
                unknown.append(o)
        return targets, unknown, ambiguous
    entries = [(getattr(_ALL_FNS.get(n), "__module__", ""), n, n) for n in names]
    for o in only:
        if o in _ALL_FNS or _zr_re.fullmatch(r"r[0-9]{2}", o):
            status, hit = registry_contract(entries, o)
            if status == "OK":
                targets.add(hit)
            elif status == "AMBIGUOUS":
                ambiguous.append(o)
            else:
                unknown.append(o)
        else:
            hit = [n for n in names if o in n]
            if hit:
                targets.update(hit)
            else:
                unknown.append(o)
    return targets, unknown, ambiguous

ROUTINES = [
    _ALL_FNS['r01_stalled_workers'],
    _ALL_FNS['r02_hold_unblock'],
    _ALL_FNS['r03_app_health'],
    _ALL_FNS['r04_music_unplayable'],
    _ALL_FNS['r05_archive_candidates'],
    _ALL_FNS['r06_meili_sync'],
    _ALL_FNS['r07_rogue_process'],
    _ALL_FNS['r08_shm_and_lock'],
    _ALL_FNS['r09_life_expiry'],
    _ALL_FNS['r10_line2_sync'],
    _ALL_FNS['r11_study_today10'],
    _ALL_FNS['r20_field_quiz'],
    _ALL_FNS['r12_dia_db_build'],
    _ALL_FNS['r13_nas_dedupe'],
    _ALL_FNS['r14_study_data_divergence'],
    _ALL_FNS['r15_invest_entry_points'],
    _ALL_FNS['r16_daily_cleanup'],
    _ALL_FNS['r28_research_map_index'],
    _ALL_FNS['r81_silent_failure_watch'],
    _ALL_FNS['r18_db_backup_integrity'],
    _ALL_FNS['r19_zombie_chrome_cleanup'],
    _ALL_FNS['r21_wait_ready_normalizer'],
    _ALL_FNS['r22_hold_due_reclaimer'],
    _ALL_FNS['r23_proposal_dedup_closer'],
    _ALL_FNS['r24_app_health_zero_check'],
    _ALL_FNS['r25_idle_p0_pump'],
    _ALL_FNS['r26_knowledge_mesh'],
    _ALL_FNS['r27_music_qa'],
    _ALL_FNS['r73_gemini_pack_ingest'],
    _ALL_FNS['r29_patch_verify_audit'],
    _ALL_FNS['r17_hq_inbox_watch'],
    _ALL_FNS['r30_compound_pattern_and_light_route'],
    _ALL_FNS['r31_self_heal_error_watch'],
    _ALL_FNS['r32_boot_lesson_inject'],
    _ALL_FNS['r33_dead_script_candidates'],
    _ALL_FNS['r34_invest_core3'],
    _ALL_FNS['r75_repeat_start_quarantine'],
    _ALL_FNS['r76_db_folder_sync'],
    _ALL_FNS['r37_quota_human_recover'],
    _ALL_FNS['r78_qa_leak_guard'],
    _ALL_FNS['r39_dialog_watch'],
    _ALL_FNS['r74_lifecycle_dday'],
    _ALL_FNS['r35_one_min_board'],
    _ALL_FNS['r36_backup_rehearsal'],
    _ALL_FNS['r77_skill_doc_size'],
    _ALL_FNS['r38_invest_brief3'],
    _ALL_FNS['r79_gdrive_sync'],
    _ALL_FNS['r40_orphan_guard'],
    _ALL_FNS['r41_hq_zero_ask'],
    _ALL_FNS['r42_proposal_merge_hint'],
    _ALL_FNS['r43_skill_hash_diff'],
    _ALL_FNS['r44_auto_cap_audit'],
    _ALL_FNS['r45_parent_auto_close'],
    _ALL_FNS['r46_bak_bloat_trim'],
    _ALL_FNS['r47_naver_auth_precheck'],
    _ALL_FNS['r48_bridge_health_probe'],
    _ALL_FNS['r49_dashboard_bak_trim'],
    _ALL_FNS['r50_tmp_script_hygiene'],
    _ALL_FNS['r51_root_ro_and_disk_guard'],
    _ALL_FNS['r52_queue_ready_ratio'],
    _ALL_FNS['r53_failed_timer_watch'],
    _ALL_FNS['r54_loop1_zero_promote'],
    _ALL_FNS['r55_rework_loop_breaker'],
    _ALL_FNS['r56_lesson_quality_gate'],
    _ALL_FNS['r57_recurrence_7d_probe'],
    _ALL_FNS['r58_dynamic_cap_sync'],
    _ALL_FNS['r59_hold_recovery_watch'],
    _ALL_FNS['r60_timer_hub_dispatch'],
    _ALL_FNS['r61_timer_hub_37_dispatch'],
    _ALL_FNS['r62_compound_wiring_audit'],
    _ALL_FNS['r63_business_contracts_and_outbox'],
    _ALL_FNS['r64_cron_queue_hub'],
    _ALL_FNS['r65_skill_enforcement_audit'],
    _ALL_FNS['r66_gemini_reply_auto_pull'],
    _ALL_FNS['r67_push_hold_prop_digest'],
    _ALL_FNS['r68_redis_hot_cache_sync'],
    _ALL_FNS['r80_auto_queue_hygiene'],
    _ALL_FNS['r69_sweep_open_asks'],
    _ALL_FNS['r70_hourly_attendance_check'],
    _ALL_FNS['r71_collect_complaints'],
    _ALL_FNS['r72_hourly_work_chat_settlement'],
    _ALL_FNS['r82_script_sprawl_gate'],
    _ALL_FNS['r83_mapping_folder_drift'],
    _ALL_FNS['r84_token_spike_guard'],
    _ALL_FNS['r85_503_model_quarantine_sync'],
    _ALL_FNS['r86_bak_bloat_gc'],
    _ALL_FNS['r87_hq_inbox_stale_watch'],
    _ALL_FNS['r88_script_call_graph'],
    _ALL_FNS['r89_hold_auto_heal'],
    _ALL_FNS['r90_weekly_bottleneck'],
    _ALL_FNS['r91_bak_tmp_sweep'],
    _ALL_FNS['r93_empty_zero_sweep'],
]
# === 261228 ZR_HOG_ALERT_V1 / ZR_HOG_QUARANTINE_V1: 무토큰 루틴 예산 독식(30%+) 1줄 경보 + 2회차 자동 격리 ===
#   - 한 회차에서 루틴 1개가 벽시계 예산(budget_s, 기본 240s)의 30% 이상(예: 72s+)을 쓰면
#     요약·로그에 "[HOG] <루틴명> <초>s (<비율>%)" 1줄 표기 + state/zero_routines_hog_last.json 한 곳에 기록.
#   - 격리: 직전 회차를 독식한 루틴은 다음 2회차만 skipped(ok=None, reason=hog_cooldown)로 건너뛰어
#     뒤의 루틴들이 굶지 않게 한다. 2회 쉬면 다시 정상 실행(영구 차단 아님).
#   - 안전 필수(r60/r61)는 `_always_dispatch`/HOG_NO_QUARANTINE 로 격리 면제.
#   - 롤백: ZR_HOG_ALERT_V1=0 (경보·기록·격리 전부 끔) · ZR_HOG_QUARANTINE_V1=0 (격리만 끔).
#   - 새 데몬·타이머·폴더 0개. 같은 루틴 새 경보 기록은 쿨다운(기본 6h)/비율 10%p 이상 변할 때만.
HOG_LAST_JSON = os.path.join(os.path.dirname(STATE), "zero_routines_hog_last.json")
# === 261228 CORE30-DORMANT-SLOT4: ZR_CALL_LEDGER_V1(=0 1초 롤백) ===
#   91개 루틴 실호출 횟수 전수 실측 장부.
#   - state/zero_routines_call_ledger.json: 루틴별 calls/full_calls/only_calls/ok/ng/skipped/total_ms/last_* 누적.
#   - state/zero_routines_run_history.jsonl: 회차별 1줄 요약(ts/apply/elapsed/ok/ng/skipped/invoked/slowest).
#   - _ALL_FNS 에 있으나 ROUTINES 에 없는 옛 루틴(현재 r92_ingest_isolate_dedup)은 dormant_routines 표식(삭제 0).
#   - 결과 dict 에 name 이 없던 예전 루틴도 fn.__name__ 으로 이름을 채워 장부 누락 0.
CALL_LEDGER_JSON = os.path.join(os.path.dirname(STATE), "zero_routines_call_ledger.json")
RUN_HISTORY_JSONL = os.path.join(os.path.dirname(STATE), "zero_routines_run_history.jsonl")
LEDGER_MAX_LINES = 2000


def _zr_ledger_enabled():
    return os.environ.get("ZR_CALL_LEDGER_V1", "1").strip() != "0"


def _zr_update_call_ledger(report, declared_names, partial=False):
    """이번 회차 results 로 루틴별 호출 장부 누적 갱신(원자적)."""
    if not _zr_ledger_enabled():
        return
    ts = report.get("ts") or datetime.now().isoformat(timespec="seconds")
    doc = {}
    try:
        with open(CALL_LEDGER_JSON, encoding="utf-8") as _lf:
            doc = json.load(_lf) or {}
        if not isinstance(doc, dict):
            doc = {}
    except Exception:
        doc = {}
    routines = doc.get("routines") if isinstance(doc.get("routines"), dict) else {}
    declared = list(declared_names)
    _declared_set = set(declared)
    # 261228 CORE30-DORMANT-SLOT4: ROUTINES 에 없는 합성 이름(단위시험의 slow_routine 등)은 장부에 넣지 않는다.
    for _k in list(routines):
        if _k not in _declared_set:
            routines.pop(_k, None)
    ms_map = report.get("routine_elapsed_ms") or {}
    invoked = 0
    for _r in (report.get("results") or []):
        if not isinstance(_r, dict):
            continue
        _n = _r.get("name")
        if not _n or _n not in _declared_set:
            continue
        _e = routines.get(_n) if isinstance(routines.get(_n), dict) else {}
        if not _e:
            _e = {"first_ts": ts, "calls": 0, "full_calls": 0, "only_calls": 0,
                  "ok": 0, "ng": 0, "skipped": 0, "total_ms": 0.0}
        if _r.get("skipped") is True:
            _e["skipped"] = int(_e.get("skipped") or 0) + 1
            _e["last_status"] = "SKIP"
        else:
            invoked += 1
            _e["calls"] = int(_e.get("calls") or 0) + 1
            if partial:
                _e["only_calls"] = int(_e.get("only_calls") or 0) + 1
            else:
                _e["full_calls"] = int(_e.get("full_calls") or 0) + 1
            _good = bool(_r.get("ok"))
            _e["ok" if _good else "ng"] = int(_e.get("ok" if _good else "ng") or 0) + 1
            _e["last_status"] = "OK" if _good else "NG"
        _ms = float(ms_map.get(_n) or 0.0)
        _e["total_ms"] = round(float(_e.get("total_ms") or 0.0) + _ms, 2)
        _e["last_ms"] = round(_ms, 2)
        _e["last_ts"] = ts
        _e["last_apply"] = bool(report.get("apply"))
        _e["last_summary"] = str(_r.get("summary") or "")[:200]
        routines[_n] = _e
    dormant = []
    try:
        for _k in sorted(set(globals().get("_ALL_FNS", {}) or {})):
            if _k not in _declared_set:
                dormant.append({"name": _k, "status": "DORMANT", "reason": "defined_not_in_ROUTINES",
                                "calls": 0, "note": "zr 모듈에 정의됐으나 ROUTINES 미등록 — 삭제 0, 표식만"})
    except Exception:
        dormant = []
    out = {
        "schema": "zero_routines_call_ledger.v1",
        "updated_ts": ts,
        "rollback_env": "ZR_CALL_LEDGER_V1",
        "declared_total": len(declared),
        "registered_total": len(declared),
        "routines_total": len(routines),
        "invoked_this_run": invoked,
        "routines": routines,
        "dormant_routines": dormant,
    }
    out["since"] = doc.get("since") or ts
    if doc.get("seeded_ts"):
        out["seeded_ts"] = doc["seeded_ts"]
    try:
        os.makedirs(os.path.dirname(CALL_LEDGER_JSON), exist_ok=True)
        _tmp = CALL_LEDGER_JSON + ".tmp.%d" % os.getpid()
        with open(_tmp, "w", encoding="utf-8") as _of:
            json.dump(out, _of, ensure_ascii=False, indent=1)
        os.replace(_tmp, CALL_LEDGER_JSON)
    except OSError:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    return out


def _zr_append_run_history(report, declared_names):
    if not _zr_ledger_enabled():
        return
    try:
        ms_map = report.get("routine_elapsed_ms") or {}
        top = sorted(((k, v) for k, v in ms_map.items()), key=lambda kv: -float(kv[1] or 0))[:3]
        row = {"ts": report.get("ts"), "apply": bool(report.get("apply")),
               "elapsed_s": report.get("elapsed_s"), "ok": report.get("ok"),
               "ng": report.get("ng"), "skipped": report.get("skipped", 0),
               "results_n": len(report.get("results") or []),
               "declared_total": len(declared_names),
               "slowest": [[k, round(float(v), 1)] for k, v in top]}
        lines = []
        try:
            with open(RUN_HISTORY_JSONL, encoding="utf-8") as _hf:
                lines = _hf.read().splitlines()
        except OSError:
            lines = []
        lines.append(json.dumps(row, ensure_ascii=False))
        if len(lines) > LEDGER_MAX_LINES:
            lines = lines[-LEDGER_MAX_LINES:]
        os.makedirs(os.path.dirname(RUN_HISTORY_JSONL), exist_ok=True)
        _tmp = RUN_HISTORY_JSONL + ".tmp.%d" % os.getpid()
        with open(_tmp, "w", encoding="utf-8") as _of:
            _of.write("\n".join(lines) + "\n")
        os.replace(_tmp, RUN_HISTORY_JSONL)
    except OSError:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)


HOG_ALERT_PCT_DEFAULT = 30.0
HOG_QUARANTINE_ROUNDS = 2
HOG_ALERT_COOLDOWN_SEC_DEFAULT = 6 * 3600
HOG_ALERT_PCT_CHANGE = 10.0
HOG_NO_QUARANTINE = ("r60_timer_hub_dispatch", "r61_timer_hub_37_dispatch")

# === 261228 SLOT3 R80_INDEPENDENT_BUDGET_V1 (=0 롤백) ===
#   r80(4칸 주차 PREREQ_PARK + 0토큰 밀키트 MEALKIT_PREPACK)은 핵심 로컬 작업이다.
#   앞선 루틴이 벽시계 예산(240s)을 다 써도, r80 은 자기 몫 예산(기본 15s) 안이면
#   건너뛰지 않고 실행한다(직전 회차 실측이 커도 무시). NAS preamble 격리(V1)로 r80 은 ~2-5s.
#   격리(hog_cooldown)에서도 빠진다.
def _autoq_independent_names():
    if os.environ.get("R80_INDEPENDENT_BUDGET_V1", "1").strip() == "0":
        return ()
    return ("r80_auto_queue_hygiene",)


def _autoq_reserve_sec():
    try:
        return max(0.0, float(os.environ.get("R80_RESERVE_SEC", "15") or 15))
    except (TypeError, ValueError):
        return 15.0



def _hog_line(h):
    """[HOG] <루틴명> <초>s (<비율>%) — 1줄 경보 문구."""
    _s = float(h.get("elapsed_s") or 0.0)
    return "[HOG] %s %.1fs (%.1f%%)" % (h.get("name", "?"), _s, float(h.get("pct") or 0.0))


def _hog_alert_record(routine_elapsed_ms, budget_s, apply_flag, state, quar, quar_dirty, always_dispatch):
    """이번 회차 독식(>=30% 예산) 루틴 목록을 돌려주고 state/zero_routines_hog_last.json 한 곳에 기록한다.
    quar 가 dict(격리 ON)면 독식 루틴(안전 필수 제외)에 다음 HOG_QUARANTINE_ROUNDS 회차 건너뜀 표시를 심는다."""
    try:
        pct_thr = float(os.environ.get("ZR_HOG_ALERT_PCT", HOG_ALERT_PCT_DEFAULT))
    except ValueError:
        pct_thr = HOG_ALERT_PCT_DEFAULT
    if pct_thr <= 0 or budget_s <= 0:
        return []
    try:
        cooldown = float(os.environ.get("ZR_HOG_ALERT_COOLDOWN_SEC", HOG_ALERT_COOLDOWN_SEC_DEFAULT))
    except ValueError:
        cooldown = HOG_ALERT_COOLDOWN_SEC_DEFAULT
    thr_s = budget_s * pct_thr / 100.0
    hogs = []
    for _n, _ms in (routine_elapsed_ms or {}).items():
        _sec = float(_ms or 0) / 1000.0
        if _sec > 0 and _sec >= thr_s:
            hogs.append({"name": _n, "elapsed_s": round(_sec, 1),
                         "pct": round(_sec * 100.0 / budget_s, 1)})
    hogs.sort(key=lambda h: (-h["elapsed_s"], h["name"]))
    state = state if isinstance(state, dict) else {}
    alerts = state.get("alerts") if isinstance(state.get("alerts"), dict) else {}
    now_ts = datetime.now().isoformat(timespec="seconds")
    now_epoch = time.time()
    if hogs:
        for h in hogs:
            _old = alerts.get(h["name"]) if isinstance(alerts.get(h["name"]), dict) else {}
            _age = now_epoch - float(_old.get("alerted_epoch") or 0)
            _dpct = abs(h["pct"] - float(_old.get("pct") or 0.0))
            _new = (not _old) or _age >= cooldown or _dpct >= HOG_ALERT_PCT_CHANGE
            h["new_alert"] = bool(_new)
            if _new:
                alerts[h["name"]] = {"ts": now_ts, "alerted_epoch": round(now_epoch, 1),
                                     "elapsed_s": h["elapsed_s"], "pct": h["pct"],
                                     "first_ts": _old.get("first_ts") or now_ts,
                                     "count": int(_old.get("count") or 0) + 1}
            if isinstance(quar, dict) and h["name"] not in always_dispatch and h["name"] not in HOG_NO_QUARANTINE:
                quar[h["name"]] = {"remaining": HOG_QUARANTINE_ROUNDS, "ts": now_ts,
                                   "elapsed_s": h["elapsed_s"], "pct": h["pct"]}
    if hogs or quar_dirty:
        try:
            _doc = {"ts": now_ts, "apply": bool(apply_flag), "budget_s": round(budget_s, 2),
                    "threshold_pct": pct_thr, "threshold_s": round(thr_s, 2),
                    "hogs": hogs, "alerts": alerts}
            if isinstance(quar, dict):
                _doc["quarantine"] = quar
            elif isinstance(state.get("quarantine"), dict):
                _doc["quarantine"] = state.get("quarantine")
            os.makedirs(os.path.dirname(HOG_LAST_JSON), exist_ok=True)
            _tmp = HOG_LAST_JSON + ".tmp.%d" % os.getpid()
            with open(_tmp, "w", encoding="utf-8") as _hf:
                json.dump(_doc, _hf, ensure_ascii=False, indent=1)
            os.replace(_tmp, HOG_LAST_JSON)
        except OSError:
            _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    return hogs



# === 261229 ZR_EVENT_GATE_V1 (261228-PARTS-REUSE1): 91개 주기 전수실행 -> 업무 도착 기준 호출 ===
#   뿌리: 타이머허브 1h + 상태깨우기 + 수동 확인이 겹쳐 16.4h에 전체 91개 실행 74회, 누적 8,131s.
#   구조: (1) 단일실행 잠금 - 같은 일을 이미 돌리는 중이면 중복 실행 대신 그 결과를 재사용(apply가 dry에 막히면 대기).
#         (2) 루틴별 최소간격+입력지문(queue.db/스크립트 자리)+최대나이 - 새 업무가 없으면 지난 결과 재사용(skipped 정직 표기),
#             최대나이를 넘기면 무조건 다시 실행해 영구 누락 0. 분류에 없는 새 루틴은 기본 항상 실행(안전 기본값).
#         (3) --only/--force 는 명시적 업무 도착이라 게이트 우회. 장부(last_ts)에서 첫 게이트 상태를 이어받아
#             패치 직후 전수 재실행 없이 시작한다.
#   롤백: ZR_EVENT_GATE_V1=0 (잠금·게이트 전부 끔, 예전 전수실행 그대로). 새 데몬/타이머/스크립트 0.
import fcntl as _zr_fcntl
GATE_JSON = os.path.join(os.path.dirname(STATE), "zero_routines_gate.json")
GATE_LOCK = os.path.join(os.path.dirname(STATE), "zero_routines_run.lock")
_ZR_ALWAYS = frozenset(("r01_stalled_workers", "r07_rogue_process", "r08_shm_and_lock",
                        "r19_zombie_chrome_cleanup", "r40_orphan_guard", "r44_auto_cap_audit",
                        "r48_bridge_health_probe", "r51_root_ro_and_disk_guard",
                        "r53_failed_timer_watch", "r56_lesson_quality_gate",
                        "r60_timer_hub_dispatch", "r61_timer_hub_37_dispatch",
                        "r75_repeat_start_quarantine", "r80_auto_queue_hygiene",
                        "r81_silent_failure_watch", "r31_self_heal_error_watch"))
# (최소간격초, 최대나이초, 지문영역, 루틴들) - 최소간격 안이거나 지문이 그대로면 재사용, 최대나이 넘으면 강제 실행
_ZR_CADENCE_GROUPS = (
    (21600, 86400, "scripts", ("r62_compound_wiring_audit", "r88_script_call_graph",
                               "r65_skill_enforcement_audit", "r83_mapping_folder_drift",
                               "r33_dead_script_candidates")),
    (21600, 86400, None, ("r13_nas_dedupe", "r27_music_qa", "r11_study_today10")),
    (21600, 86400, "queue", ("r26_knowledge_mesh",)),
    (7200, 21600, None, ("r63_business_contracts_and_outbox", "r79_gdrive_sync")),
    (3600, 14400, "queue", ("r67_push_hold_prop_digest",)),
    (3600, 14400, None, ("r06_meili_sync", "r76_db_folder_sync", "r68_redis_hot_cache_sync",
                         "r10_line2_sync", "r03_app_health", "r24_app_health_zero_check",
                         "r04_music_unplayable", "r14_study_data_divergence",
                         "r15_invest_entry_points", "r20_field_quiz", "r34_invest_core3",
                         "r38_invest_brief3", "r47_naver_auth_precheck", "r78_qa_leak_guard",
                         "r84_token_spike_guard", "r85_503_model_quarantine_sync",
                         "r05_archive_candidates", "r91_bak_tmp_sweep", "r86_bak_bloat_gc",
                         "r46_bak_bloat_trim", "r49_dashboard_bak_trim", "r50_tmp_script_hygiene",
                         "r39_dialog_watch", "r93_empty_zero_sweep")),
    (3600, 14400, "scripts", ("r28_research_map_index", "r43_skill_hash_diff",
                              "r77_skill_doc_size", "r82_script_sprawl_gate")),
    (1800, 7200, "queue", ("r02_hold_unblock", "r45_parent_auto_close", "r89_hold_auto_heal",
                           "r54_loop1_zero_promote", "r69_sweep_open_asks", "r71_collect_complaints",
                           "r23_proposal_dedup_closer", "r37_quota_human_recover",
                           "r55_rework_loop_breaker")),
    (1500, 3600, None, ("r64_cron_queue_hub",)),
    (900, 7200, "queue", ("r17_hq_inbox_watch", "r41_hq_zero_ask", "r87_hq_inbox_stale_watch",
                          "r66_gemini_reply_auto_pull", "r73_gemini_pack_ingest",
                          "r21_wait_ready_normalizer", "r22_hold_due_reclaimer",
                          "r25_idle_p0_pump", "r52_queue_ready_ratio",
                          "r30_compound_pattern_and_light_route", "r42_proposal_merge_hint",
                          "r58_dynamic_cap_sync", "r59_hold_recovery_watch")),
    (900, 7200, "scripts", ("r29_patch_verify_audit",)),
    (3300, 7200, None, ("r70_hourly_attendance_check", "r72_hourly_work_chat_settlement")),
    (21600, 86400, None, ("r09_life_expiry", "r74_lifecycle_dday")),
    (43200, 86400, None, ("r16_daily_cleanup", "r36_backup_rehearsal", "r90_weekly_bottleneck",
                          "r57_recurrence_7d_probe", "r18_db_backup_integrity",
                          "r12_dia_db_build", "r35_one_min_board", "r32_boot_lesson_inject")),
)
_ZR_CADENCE = {}
for _mn, _mx, _dom, _names in _ZR_CADENCE_GROUPS:
    for _n in _names:
        _ZR_CADENCE[_n] = (_mn, _mx, _dom)


def _zr_gate_on():
    return os.environ.get("ZR_EVENT_GATE_V1", "1").strip() != "0"


def _zr_fp(domain, cache):
    if domain is None:
        return None
    if domain in cache:
        return cache[domain]
    parts = []
    if domain == "queue":
        paths = [os.path.join(os.path.dirname(STATE), "queue.db")]
    else:
        _here = os.path.dirname(os.path.abspath(__file__))
        paths = [_here, os.path.join(_here, "zr_modules")]
    for _p in paths:
        try:
            _st = os.stat(_p)
            parts.append("%s:%d:%d" % (_p, _st.st_mtime_ns, _st.st_size))
        except OSError:
            parts.append(_p + ":missing")
    cache[domain] = "|".join(parts)
    return cache[domain]


def _zr_gate_load():
    try:
        with open(GATE_JSON, encoding="utf-8") as _f:
            _doc = json.load(_f)
        if isinstance(_doc, dict) and isinstance(_doc.get("routines"), dict):
            return _doc["routines"]
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    gate = {}
    try:  # 첫 도입: 실호출 장부의 마지막 실행 시각을 이어받는다(전수 재실행 없이 시작)
        with open(CALL_LEDGER_JSON, encoding="utf-8") as _f:
            _led = json.load(_f)
        for _name, _row in (_led.get("routines") or {}).items():
            try:
                _ts = datetime.fromisoformat(str(_row.get("last_ts"))).timestamp()
            except Exception:
                continue
            gate[_name] = {"ts_apply": _ts if _row.get("last_apply") else 0,
                           "ts_dry": 0 if _row.get("last_apply") else _ts,
                           "fp_apply": None, "fp_dry": None,
                           "ok": _row.get("last_status") == "OK",
                           "summary": str(_row.get("last_summary") or "")[:120],
                           "seeded": True}
    except Exception:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    return gate


def _zr_gate_decide(name, apply, gate, now, fp_cache):
    """(실행여부, 사유, 지난기록). 새 업무(지문 변화)+최소간격 경과, 또는 최대나이 초과일 때만 실행."""
    if name in _ZR_ALWAYS or name not in _ZR_CADENCE:
        return True, "always", {}
    mn, mx, dom = _ZR_CADENCE[name]
    entry = gate.get(name) or {}
    last = float(entry.get("ts_apply") or 0) if apply else max(
        float(entry.get("ts_apply") or 0), float(entry.get("ts_dry") or 0))
    if not last:
        return True, "first", entry
    age = now - last
    if age >= mx:
        return True, "max_age", entry
    if age < mn:
        return False, "cadence_reuse", entry
    stored_fp = entry.get("fp_apply") if apply else (entry.get("fp_apply") or entry.get("fp_dry"))
    if dom is not None and stored_fp is not None and _zr_fp(dom, fp_cache) != stored_fp:
        return True, "work_arrived", entry
    return False, "no_new_work_reuse", entry


def _zr_gate_record(gate, name, apply, now, fp_cache, res):
    mn_mx_dom = _ZR_CADENCE.get(name)
    entry = dict(gate.get(name) or {})
    entry["ts_apply" if apply else "ts_dry"] = now
    if mn_mx_dom is not None:
        entry["fp_apply" if apply else "fp_dry"] = _zr_fp(mn_mx_dom[2], fp_cache)
    if isinstance(res, dict):
        entry["ok"] = bool(res.get("ok"))
        entry["summary"] = str(res.get("summary") or "")[:120]
    entry.pop("seeded", None)
    gate[name] = entry


def _zr_gate_save(gate):
    try:
        os.makedirs(os.path.dirname(GATE_JSON), exist_ok=True)
        _tmp = GATE_JSON + ".tmp.%d" % os.getpid()
        with open(_tmp, "w", encoding="utf-8") as _f:
            json.dump({"schema": "zero_routines_gate.v1", "rollback_env": "ZR_EVENT_GATE_V1",
                       "updated_ts": datetime.now().isoformat(timespec="seconds"),
                       "routines": gate}, _f, ensure_ascii=False, indent=1)
        os.replace(_tmp, GATE_JSON)
    except OSError:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)


_ZR_LOCK_FD = None


def _zr_single_flight(apply):
    """같은 전체 실행이 이미 돌면 중복 실행하지 않는다. (재사용으로 종료할지 여부)"""
    global _ZR_LOCK_FD
    try:
        os.makedirs(os.path.dirname(GATE_LOCK), exist_ok=True)
        fd = open(GATE_LOCK, "a+", encoding="utf-8")
    except OSError:
        return False
    deadline = time.time() + 300
    while True:
        try:
            _zr_fcntl.flock(fd.fileno(), _zr_fcntl.LOCK_EX | _zr_fcntl.LOCK_NB)
            fd.seek(0)
            fd.truncate()
            fd.write("apply=%d pid=%d ts=%s\n" % (1 if apply else 0, os.getpid(),
                                                   datetime.now().isoformat(timespec="seconds")))
            fd.flush()
            _ZR_LOCK_FD = fd
            return False
        except OSError:
            holder_apply = False
            try:
                fd.seek(0)
                holder_apply = "apply=1" in fd.read()
            except OSError:
                pass
            if holder_apply or not apply:
                fd.close()
                return True  # 이미 도는 실행이 이 일을 덮는다 - 결과 재사용
            if time.time() >= deadline:
                fd.close()
                return True  # dry 실행이 5분 넘게 점유 - 다음 회차로 넘김(중복 실행 0)
            time.sleep(2)


def main():
    apply = ("--apply" in sys.argv) and ("--dry-run" not in sys.argv)
    as_json = "--json" in sys.argv
    only = []
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg.startswith("--only="):
            only.append(arg.split("=", 1)[1])
        elif arg == "--only":
            only.append(sys.argv[i + 1] if i + 1 < len(sys.argv) else "")
    if any(not value or value.startswith("--") for value in only):
        print("ZERO_ROUTINES: --only에 루틴 이름을 지정하세요", file=sys.stderr)
        return 2
    # 261219-889: 지식 그물망 조회 CLI — zero_routines.py --mesh-query <파일> [--json]
    if "--mesh-query" in sys.argv:
        _i = sys.argv.index("--mesh-query")
        _t = sys.argv[_i + 1] if _i + 1 < len(sys.argv) and not sys.argv[_i + 1].startswith("--") else ""
        if not _t:
            print("사용법: zero_routines.py --mesh-query <파일명> [--json]")
            return 2
        _node, _out = mesh_query(_t, as_json=as_json)
        print(_out)
        return 0 if _node is not None else 1
    # 261220-1168: 세션 첫 턴 주입 블록 — zero_routines.py --boot-inject
    if "--boot-inject" in sys.argv:
        _res = r32_boot_lesson_inject(apply=False)
        if not _res.get("ok"):
            print("BOOT_INJECT_FAIL " + str(_res.get("summary", ""))[:200])
            return 1
        try:
            print(pathlib.Path(BOOT_INJECT_MD).read_text(encoding="utf-8"))
        except OSError:
            print("BOOT_INJECT_FAIL 출력 파일을 읽을 수 없습니다: " + str(BOOT_INJECT_MD), file=sys.stderr)
            return 1
        return 0
    _only_targets = None
    if only:
        _only_targets, _only_unknown, _only_ambiguous = _zr_only_targets(only, [fn.__name__ for fn in ROUTINES])
        if _only_ambiguous:
            print("ZERO_ROUTINES: 모호한 숫자 별칭(정식 이름으로 지정하세요): " + ", ".join(_only_ambiguous),
                  file=sys.stderr)
            return 2
        if _only_unknown or not _only_targets:
            print("ZERO_ROUTINES: 일치하는 루틴 없음: " + ", ".join(_only_unknown or only), file=sys.stderr)
            return 2
    _gate_on = _zr_gate_on() and not only and "--force" not in sys.argv
    if _gate_on and _zr_single_flight(apply):
        print("ZERO_ROUTINES %s apply=%s reused=single_flight (이미 도는 전체 실행 결과 재사용, 중복 실행 0)"
              % (datetime.now().isoformat(timespec="seconds"), apply))
        return 0
    _gate = _zr_gate_load() if _gate_on else {}
    _fp_cache = {}
    _gate_skipped = 0
    t0 = time.time()
    # 261228 ZR_SKIP_HONEST_V1(=0 롤백): 예산 초과로 건너뛴 루틴은 ok=True 가 아니라 skipped(ok=None)로 분리 기록.
    _skip_honest = os.environ.get("ZR_SKIP_HONEST_V1", "1").strip() != "0"
    # 261227 LASTSHOT3 (zero-routines rc124 수리): 허브 1h 항목 타임아웃 300s 에 SIGKILL 로 잘려
    #   영수증이 통째로 버려지지 않게, 벽시계 예산(기본 240s)을 넘길 루틴은 건너뛰고 정상 종료한다.
    #   직전 같은 모드(apply) 실행의 routine_elapsed_ms 로 다음 루틴의 초과도 미리 본다.
    #   롤백: ZERO_ROUTINES_WALL_BUDGET_SEC=0
    try:
        wall_budget = float(os.environ.get("ZERO_ROUTINES_WALL_BUDGET_SEC", "240") or 0)
    except ValueError:
        wall_budget = 240.0
    prev_ms = {}
    if wall_budget > 0 and not only:
        try:
            _pv = json.load(open(STATE, encoding="utf-8"))
            if _pv.get("apply") == apply:
                prev_ms = _pv.get("routine_elapsed_ms") or {}
        except Exception:
            prev_ms = {}
    results = []
    # 261228: 타이머 허브 배정(r60/r61)은 벽시계 예산과 무관하게 항상 실행한다.
    #   예산 소진 뒤 건너뛰면 저녁 색인(신선도 14h)과 37허브 배정이 통째로 빠진다. 롤백: ZR_ALWAYS_DISPATCH_V1=0.
    _always_dispatch = (("r60_timer_hub_dispatch", "r61_timer_hub_37_dispatch")
                        if os.environ.get("ZR_ALWAYS_DISPATCH_V1", "1").strip() != "0" else ())
    # 261228 SLOT3: r80 은 핵심 로컬 작업(주차·밀키트) — 독립 예산(autoq_reserve)으로 스킵·격리 면제.
    #   261228 SLOT3(b): 헬퍼 이름에서 rNN_ 접두를 뺐다(자동루틴 r80_* 와 r62 rXX번호충돌 오탐 제거).
    _autoq_indep = _autoq_independent_names()
    _autoq_reserve = _autoq_reserve_sec()
    # 261228 ZR_HOG_ALERT_V1 / ZR_HOG_QUARANTINE_V1(=0 1초 롤백): 직전 회차 독식 루틴은 다음 2회차 격리.
    _hog_on = os.environ.get("ZR_HOG_ALERT_V1", "1").strip() != "0"
    _hog_q_on = (_hog_on and os.environ.get("ZR_HOG_QUARANTINE_V1", "1").strip() != "0"
                 and wall_budget > 0 and not only)
    _hog_state = {}
    if _hog_on and wall_budget > 0 and not only:
        try:
            with open(HOG_LAST_JSON, encoding="utf-8") as _hf:
                _hog_state = json.load(_hf) or {}
        except Exception:
            _hog_state = {}
    _hog_quar = dict(_hog_state.get("quarantine") or {}) if _hog_q_on else {}
    _hog_quar_dirty = False
    measure_routines = os.getenv("HERMES_ZERO_ROUTINE_TIMING", "1") != "0"
    routine_elapsed_ms = {}
    for fn in ROUTINES:
        name = fn.__name__
        if only and name not in _only_targets:
            continue
        if _gate_on:
            _run, _why, _prev = _zr_gate_decide(name, apply, _gate, time.time(), _fp_cache)
            if not _run:
                _gate_skipped += 1
                results.append({"name": name, "field": "업무도착", "ok": None, "skipped": True,
                                "status": "skipped", "reason": "event_gate:" + _why,
                                "summary": "새 업무 없음 - 지난 결과 재사용(%s): %s" % (
                                    _why, str(_prev.get("summary") or "")[:80]),
                                "detail": []})
                continue
        if _hog_q_on and name not in _always_dispatch and name not in _autoq_indep and name not in HOG_NO_QUARANTINE:
            _hq = _hog_quar.get(name)
            try:
                _hq_rem = int((_hq or {}).get("remaining") or 0)
            except Exception:
                _hq_rem = 0
            if _hq_rem > 0:
                results.append({"name": name, "field": "예산", "ok": None, "skipped": True,
                                "status": "skipped", "reason": "hog_cooldown",
                                "summary": "hog_cooldown — 직전 회차 예산 30%%+ 독식으로 %d회차 남음 건너뜀" % _hq_rem,
                                "detail": []})
                _hq["remaining"] = _hq_rem - 1
                if _hq["remaining"] <= 0:
                    _hog_quar.pop(name, None)
                _hog_quar_dirty = True
                continue
        if wall_budget > 0 and not only and name not in _always_dispatch:
            _el = time.time() - t0
            _est = float(prev_ms.get(name) or 0) / 1000.0
            if _el >= wall_budget or (_el + _est) >= wall_budget:
                if name in _autoq_indep and _el < (wall_budget + _autoq_reserve):
                    pass  # 261228 SLOT3: r80 독립 예산(예약 15s) 안 → 스킵하지 않고 실행
                else:
                    _skip_res = {"name": name, "field": "예산", "ok": True,
                                 "summary": "벽시계 예산 %.0fs 초과 예상(경과 %.0fs + 직전 %.0fs) — 다음 회차로 넘김" % (
                                     wall_budget, _el, _est), "detail": []}
                    if _skip_honest:
                        _skip_res["ok"] = None
                        _skip_res["skipped"] = True
                        _skip_res["status"] = "skipped"
                    results.append(_skip_res)
                    continue
        started = time.monotonic() if measure_routines else None
        try:
            _res = fn(apply)
            if isinstance(_res, dict):
                # 261228 CORE30-DORMANT-SLOT4: 예전 루틴 5개가 name 을 빼고 반환해 장부·집계에서 누락되던 것 수정.
                if not _res.get("name"):
                    _res["name"] = name
            results.append(_res)
            if _gate_on:
                _zr_gate_record(_gate, name, apply, time.time(), _fp_cache, _res)
        except Exception as e:
            _err = {"name": name, "field": "?", "ok": False,
                    "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []}
            results.append(_err)
            if _gate_on:
                _zr_gate_record(_gate, name, apply, time.time(), _fp_cache, _err)
        finally:
            if started is not None:
                routine_elapsed_ms[name] = round((time.monotonic() - started) * 1000, 2)
    hog_alerts = []
    if _hog_on and wall_budget > 0 and not only:
        try:
            hog_alerts = _hog_alert_record(routine_elapsed_ms, wall_budget, apply, _hog_state,
                                           _hog_quar if _hog_q_on else None, _hog_quar_dirty,
                                           _always_dispatch + _autoq_indep)
        except Exception:
            hog_alerts = []
    report = {"ts": datetime.now().isoformat(timespec="seconds"), "apply": apply,
              "elapsed_s": round(time.time() - t0, 1), "results": results,
              "ok": sum(1 for r in results if r.get("ok")),
              "ng": sum(1 for r in results if not r.get("ok") and r.get("skipped") is not True)}
    # 261229 알짜 코드팩 배선: zero_routine_honest_rc (ZR_HONEST_CODEPACK_V1=0 롤백·fail-open)
    try:
        if os.environ.get("ZR_HONEST_CODEPACK_V1", "1").strip() != "0":
            _hr_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
            if _hr_dir not in sys.path:
                sys.path.insert(0, _hr_dir)
            import codepack_extra_bridge_v1 as _hr_bridge
            _hr_sum = _hr_bridge.honest_summary(results)
            if _hr_sum:
                report["honest_rc"] = _hr_sum
    except Exception:
        pass
    if _skip_honest:
        report["ok"] = sum(1 for r in results if r.get("ok"))
        report["ng"] = sum(1 for r in results if not r.get("ok") and r.get("skipped") is not True)
        report["skipped"] = sum(1 for r in results if r.get("skipped") is True)
    if measure_routines:
        report["routine_elapsed_ms"] = routine_elapsed_ms
    if hog_alerts:
        report["hog_alerts"] = hog_alerts
    if _gate_on:
        report["event_gate"] = {"skipped_reused": _gate_skipped,
                                "executed": len(results) - _gate_skipped,
                                "rollback_env": "ZR_EVENT_GATE_V1"}
        _zr_gate_save(_gate)
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(report, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError:
        _ = None  # noqa: BLE001,S110 — 261229-612 best-effort(실패해도 본 흐름과 무관함을 명시)
    # 261228 CORE30-DORMANT-SLOT4: 실호출 장부·회차 이력 누적(롤백 ZR_CALL_LEDGER_V1=0). 실패해도 본 실행은 계속.
    try:
        _declared_names = [fn.__name__ for fn in ROUTINES]
        _zr_update_call_ledger(report, _declared_names, partial=bool(only))
        _zr_append_run_history(report, _declared_names)
    except Exception:
        pass
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ng"] == 0 else 2
    if _skip_honest:
        print("ZERO_ROUTINES %s apply=%s ok=%d ng=%d skipped=%d (%.1fs)" % (
            report["ts"], apply, report["ok"], report["ng"], report["skipped"], report["elapsed_s"]))
    else:
        print("ZERO_ROUTINES %s apply=%s ok=%d ng=%d (%.1fs)" % (
            report["ts"], apply, report["ok"], report["ng"], report["elapsed_s"]))
    for _h in hog_alerts:
        print(_hog_line(_h))
    for r in results:
        _tag = "SKIP" if r.get("skipped") is True else ("OK" if r.get("ok") else "NG")
        print("  [%s] %-9s %s :: %s" % (_tag, r.get("field", ""),
                                       r.get("name", "?"), r.get("summary", "")))
    return 0 if report["ng"] == 0 else 2


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_routines', 1, True)
    sys.exit(main())

