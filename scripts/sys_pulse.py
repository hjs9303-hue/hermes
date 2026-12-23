#!/usr/bin/env python3
import json, os, shutil, subprocess, sys, urllib.request
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    load = os.getloadavg()
    mem = subprocess.check_output(["free", "-m"], text=True, timeout=60).splitlines()[1].split()
    disks = {p: {k: getattr(shutil.disk_usage(p), k)//(1024**3) for k in ("total","used","free")} for p in ("/", "/mnt/nas_10tb", "/mnt/nas_4tb") if os.path.exists(p)}
    failed = subprocess.check_output(["systemctl", "--user", "--failed", "--no-legend"], text=True, timeout=60).strip().splitlines()
    try:
        proxy = json.loads(urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=3).read().decode())
        nv = proxy.get("nvidia", {})
        proxy_ok = {"healthy": nv.get("healthy"), "keys": nv.get("keys"), "cooldown": nv.get("keys_in_cooldown")}
    except Exception as e:
        proxy_ok = str(e)
    print(json.dumps({"load": [round(x,2) for x in load], "ram_mb": {"total": int(mem[1]), "used": int(mem[2]), "avail": int(mem[6])}, "disks_gb": disks, "failed_user_units": len(failed), "proxy": proxy_ok}, ensure_ascii=False, indent=2))
if __name__ == "__main__": sys.exit(main())
