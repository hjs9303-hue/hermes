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

_ALL_FNS = {}
for _m in (zr_queue, zr_infra, zr_apps, zr_hygiene):
    for _k, _v in vars(_m).items():
        if callable(_v) and _k.startswith("r") and len(_k) > 3 and _k[1:3].isdigit() and _k[3] == "_":
            _ALL_FNS[_k] = _v
            globals()[_k] = _v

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
]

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
    if only:
        missing = [value for value in only if not any(value in fn.__name__ for fn in ROUTINES)]
        if missing:
            print("ZERO_ROUTINES: 일치하는 루틴 없음: " + ", ".join(missing), file=sys.stderr)
            return 2
    t0 = time.time()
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
    measure_routines = os.getenv("HERMES_ZERO_ROUTINE_TIMING", "1") != "0"
    routine_elapsed_ms = {}
    for fn in ROUTINES:
        name = fn.__name__
        if only and not any(o in name for o in only):
            continue
        if wall_budget > 0 and not only:
            _el = time.time() - t0
            _est = float(prev_ms.get(name) or 0) / 1000.0
            if _el >= wall_budget or (_el + _est) >= wall_budget:
                results.append({"name": name, "field": "예산", "ok": True,
                                "summary": "벽시계 예산 %.0fs 초과 예상(경과 %.0fs + 직전 %.0fs) — 다음 회차로 넘김" % (
                                    wall_budget, _el, _est), "detail": []})
                continue
        started = time.monotonic() if measure_routines else None
        try:
            results.append(fn(apply))
        except Exception as e:
            results.append({"name": name, "field": "?", "ok": False,
                            "summary": "ERR %s: %s" % (type(e).__name__, str(e)[:120]), "detail": []})
        finally:
            if started is not None:
                routine_elapsed_ms[name] = round((time.monotonic() - started) * 1000, 2)
    report = {"ts": datetime.now().isoformat(timespec="seconds"), "apply": apply,
              "elapsed_s": round(time.time() - t0, 1), "results": results,
              "ok": sum(1 for r in results if r.get("ok")),
              "ng": sum(1 for r in results if not r.get("ok"))}
    if measure_routines:
        report["routine_elapsed_ms"] = routine_elapsed_ms
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(report, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError:
        pass
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if report["ng"] == 0 else 2
    print("ZERO_ROUTINES %s apply=%s ok=%d ng=%d (%.1fs)" % (
        report["ts"], apply, report["ok"], report["ng"], report["elapsed_s"]))
    for r in results:
        print("  [%s] %-9s %s :: %s" % ("OK" if r.get("ok") else "NG", r.get("field", ""),
                                       r.get("name", "?"), r.get("summary", "")))
    return 0 if report["ng"] == 0 else 2


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_routines', 1, True)
    sys.exit(main())

