#!/usr/bin/env python3
"""l5_shadow_sim.py — N100 L5 ENV=1 격리 가상 테스트 (운영 파일/DB 무영향, 0토큰).

Usage:
  python3 ~/.hermes/scripts/l5_shadow_sim.py
"""
import hashlib
import os
import sys
import tempfile
import time

SCRIPTS_DIR = os.path.expanduser("~/.hermes/scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

def main() -> int:
    os.environ.update({
        "CONTROL_PLANE_V1": "1",
        "FRESHNESS_CONTRACT_V1": "1",
        "IDENTITY_LINEAGE_V1": "1",
        "COUNTEREXAMPLE_LOOP_V1": "1",
        "PAINT_FACTORY_V1": "1",
        "FLAG_REGISTRY_V1": "1",
    })
    results = []
    with tempfile.TemporaryDirectory(prefix="l5_shadow_sim_") as td:
        # 1. control_plane_v1: claim collision block
        try:
            from zr_modules.control_plane_v1 import ControlPlane
            cp = ControlPlane(os.path.join(td, "cp.sqlite3"))
            cp.acquire_claim_with_lease("SIM-1", "pickle_4", "claim")
            blocked = ""
            try:
                cp.acquire_claim_with_lease("SIM-1", "keyring_2", "claim")
            except Exception as e:
                blocked = str(e)
            ok = "already_held" in blocked
            results.append(("control_plane_v1 충돌차단", ok, f"가로채기 차단={blocked[:48]}"))
        except Exception as e:
            results.append(("control_plane_v1 충돌차단", False, str(e)[:80]))

        # 2. freshness_contract_v1
        try:
            from zr_modules.freshness_contract_v1 import FreshnessRegistry
            fr = FreshnessRegistry()
            ev = fr.evaluate("CODEPACK_NEEDED_NOW", consumer="shadow_sim")
            ok = isinstance(ev, dict) and "status" in ev
            results.append(("freshness_contract_v1 신선도", ok, f"status={ev.get('status')} is_now={ev.get('is_now')}"))
        except Exception as e:
            results.append(("freshness_contract_v1 신선도", False, str(e)[:80]))

        # 3. identity_lineage_v1
        try:
            from zr_modules.identity_lineage_v1 import resolve_identity
            id_tk = resolve_identity(caller="sim", tid="261230-999", attempt=2, epoch=3)
            id_job = resolve_identity(caller="sim", job_id="cron_nightly")
            id_unk = resolve_identity(caller="sim")
            ok = (id_tk.lineage_id == "tk:261230-999:a2:e3"
                  and id_job.lineage_id == "job:cron_nightly"
                  and "warn:unattributed" in id_unk.lineage_id)
            results.append(("identity_lineage_v1 신원계보", ok, f"{id_tk.lineage_id} | {id_job.lineage_id} | {id_unk.lineage_id}"))
        except Exception as e:
            results.append(("identity_lineage_v1 신원계보", False, str(e)[:80]))

        # 4. counterexample_loop_v1: fake hash rejected + reopen on recurrence
        try:
            from zr_modules.counterexample_loop_v1 import CounterexampleLoop
            ce = CounterexampleLoop(state_path=os.path.join(td, "ce.json"))
            ce.register_case("SIM-BUG-1", "SIM-BUG-1", owner="pickle_4")
            fake_rejected = False
            try:
                ce.close_with_proof("SIM-BUG-1", author="sim", verifier="sim_verifier", test_sha256="abc123", rc=0)
            except Exception:
                fake_rejected = True
            real_sha = hashlib.sha256(b"real_test_proof").hexdigest()
            ce.close_with_proof("SIM-BUG-1", author="sim", verifier="sim_verifier", test_sha256=real_sha, rc=0)
            ce.record_failure_event("SIM-BUG-1", source="sim", evidence="re-triggered")
            s = ce.summary()
            ok = fake_rejected and s.get("open", 0) >= 1 and s.get("reopen_events", 0) >= 1
            results.append(("counterexample_loop_v1 자동부활", ok, f"가짜해시거부={fake_rejected} open={s.get('open')} reopen={s.get('reopen_events')}"))
        except Exception as e:
            results.append(("counterexample_loop_v1 자동부활", False, str(e)[:80]))

        # 5. paint_factory_v1
        try:
            from zr_modules.paint_factory_v1 import validate_paint_gate
            bad = validate_paint_gate(".x { color: #ff0000 !important; background: #123456; }")
            good = validate_paint_gate(".x { color: var(--fg); background: var(--bg); }")
            ok = (not bad.get("ok", True)) and bool(good.get("ok", False))
            results.append(("paint_factory_v1 페인트검사", ok, f"나쁜CSS차단={not bad.get('ok', True)} 좋은CSS통과={good.get('ok', False)}"))
        except Exception as e:
            results.append(("paint_factory_v1 페인트검사", False, str(e)[:80]))

        # 6. hermes_355_scoreboard_v1 (0-token read-only)
        try:
            from zr_modules.hermes_355_scoreboard_v1 import evaluate_25cells
            sb = evaluate_25cells(SCRIPTS_DIR)
            ok = sb.get("total_cells") == 25 and sb.get("token_state") == "TRUE_ZERO"
            results.append(("25칸 0토큰 점수판", ok, f"{sb.get('verified_cells')}/{sb.get('total_cells')} avg={sb.get('avg_score')} {sb.get('token_state')}"))
        except Exception as e:
            results.append(("25칸 0토큰 점수판", False, str(e)[:80]))

        # 7. /proc/meminfo fast read
        try:
            t0 = time.perf_counter()
            with open("/proc/meminfo", encoding="utf-8") as f:
                txt = f.read()
            dt_us = (time.perf_counter() - t0) * 1e6
            ok = "MemTotal:" in txt and "MemAvailable:" in txt
            results.append(("/proc/meminfo 고속조회", ok, f"{dt_us:.1f}us (free -b ~2,490us)"))
        except Exception as e:
            results.append(("/proc/meminfo 고속조회", False, str(e)[:80]))

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print(f"L5_SHADOW_SIM: {passed}/{total} PASS (isolated /tmp, live untouched)")
    for name, ok, detail in results:
        print(f"  {'PASS' if ok else 'FAIL'} | {name} | {detail}")
    return 0 if passed == total else 1

if __name__ == "__main__":
    raise SystemExit(main())
