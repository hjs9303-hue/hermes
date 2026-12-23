#!/usr/bin/env python3
"""261223-CORE-048 단일 워커 풀 검증 (0토큰, 출력 있음)."""
import sys, json, pathlib, subprocess
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import zr_modules.zr_queue as z

ok = True
out = {}
out["pool_enabled"] = z.worker_pool_40_enabled()
out["cfg_max_concurrent"] = z.get_pool_config().get("max_concurrent")
out["eff_load1_1.0"] = z.effective_max_concurrent(load1=1.0)
out["eff_load1_5.0"] = z.effective_max_concurrent(load1=5.0)
out["eff_load1_6.5"] = z.effective_max_concurrent(load1=6.5)
out["slot"] = list(z.can_acquire_pool_slot(load1=1.0))
out["active_count"] = z.active_pool_count()
out["migrate_dry_moved"] = len(z.migrate_active_pool(apply=False).get("moved", []))
out["key_pool_keys"] = len(z._default_key_pool().get("keys", {}))
out["pool_config_exists"] = pathlib.Path("/home/fred9303/.hermes/state/pool_config.json").exists()
out["paths_contract_queue_keys"] = all(k in json.loads(pathlib.Path("/home/fred9303/.hermes/state/paths_contract.json").read_text(encoding="utf-8")) for k in ("queue_waiting","queue_in_progress","queue_done","queue_hold"))

r = subprocess.run([sys.executable, "-c",
    "import sys,os; sys.path.insert(0,'/home/fred9303/.hermes/scripts'); os.environ['WORKER_POOL_40_V1']='0'; "
    "import zr_modules.zr_queue as z; print(z.worker_pool_40_enabled())"], capture_output=True, text=True, timeout=60)
out["kill_switch_off"] = (r.stdout.strip() == "False")

if not out["pool_enabled"]: ok = False
if out["cfg_max_concurrent"] != 6: ok = False
if out["eff_load1_1.0"] != 6: ok = False
if out["eff_load1_6.5"] != 1: ok = False
if out["migrate_dry_moved"] < 1: ok = False
if out["key_pool_keys"] != 5: ok = False
if not out["pool_config_exists"]: ok = False
if not out["paths_contract_queue_keys"]: ok = False
if not out["kill_switch_off"]: ok = False

print("CORE048 verify:", "PASS" if ok else "FAIL")
print(json.dumps(out, ensure_ascii=False))
sys.exit(0 if ok else 1)
