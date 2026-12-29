#!/usr/bin/env python3
"""sys_ledger.py — ultra-lightweight 0-token CPU & RAM task-manager ledger.
Writes 1 JSON line every run to ~/.hermes/state/sys_ledger.jsonl (auto-trims >7d)
and updates latest snapshot JSON for dashboard consumption.
Rollback: SYS_LEDGER_V1=0
"""
import datetime, json, os, pathlib, subprocess, time

if os.environ.get("SYS_LEDGER_V1", "1").strip().lower() in ("0", "false", "off", "no"):
    raise SystemExit(0)

H = pathlib.Path("/home/fred9303/.hermes")
LEDGER = H / "state" / "sys_ledger.jsonl"
DASH_JSON = H / "services" / "runtime" / "dashboard" / "home-v2" / "data" / "sys_ledger_latest.json"
MAX_LINES = 5040  # 2min * 5040 = 7 days

def read_psi(kind):
    out = {}
    p = f"/proc/pressure/{kind}"
    if os.path.exists(p):
        for ln in open(p):
            if ln.startswith("some "):
                for tok in ln.split()[1:]:
                    if "=" in tok:
                        k, v = tok.split("=", 1)
                        if k != "total":
                            out[k] = float(v)
    return out

def read_mem():
    kv = {}
    for ln in open("/proc/meminfo"):
        parts = ln.split()
        if len(parts) >= 2:
            kv[parts[0].rstrip(":")] = int(parts[1])  # kB
    total = kv.get("MemTotal", 0)
    avail = kv.get("MemAvailable", 0)
    used = max(0, total - avail)
    swap_t = kv.get("SwapTotal", 0)
    swap_f = kv.get("SwapFree", 0)
    return {
        "total_mb": round(total / 1024, 1),
        "used_mb": round(used / 1024, 1),
        "avail_mb": round(avail / 1024, 1),
        "used_pct": round(used * 100.0 / total, 1) if total else 0.0,
        "swap_used_mb": round((swap_t - swap_f) / 1024, 1),
    }

def short_cmd(args):
    parts = args.split()
    for p in parts:
        if p.endswith(".py") or p.endswith(".sh"):
            return os.path.basename(p)
    return os.path.basename(parts[0]) if parts else "unknown"

def top_procs(sort_key, n=5):
    r = subprocess.run(
        ["ps", "-eo", "pid,pcpu,pmem,rss,args", f"--sort=-{sort_key}"],
        capture_output=True, text=True, timeout=5
    )
    items = []
    for ln in (r.stdout or "").splitlines()[1:]:
        parts = ln.strip().split(None, 4)
        if len(parts) < 5:
            continue
        pid, pcpu, pmem, rss, args = parts
        if "sys_ledger.py" in args or parts[4].startswith("ps -eo"):
            continue
        items.append({
            "pid": int(pid),
            "name": short_cmd(args),
            "cpu_pct": float(pcpu),
            "mem_pct": float(pmem),
            "rss_mb": round(int(rss) / 1024, 1),
        })
        if len(items) >= n:
            break
    return items

now = datetime.datetime.now().astimezone()
try:
    import load_gate as _lg_ledger  # 261229 L9: loadavg 측정 정본은 공용 load_gate 경유
    load = list(_lg_ledger.raw_loads()[:3])
except Exception:
    load = [0.0, 0.0, 0.0]
cpu_psi = read_psi("cpu")
mem_psi = read_psi("memory")
io_psi = read_psi("io")
mem = read_mem()
top_cpu = top_procs("pcpu", 5)
top_mem = top_procs("rss", 5)

rec = {
    "ts": now.isoformat(timespec="seconds"),
    "load": [float(x) for x in load],
    "cpu_psi": cpu_psi,
    "mem_psi": mem_psi,
    "io_psi": io_psi,
    "mem": mem,
    "top_cpu": top_cpu,
    "top_mem": top_mem,
    "warn_cpu": cpu_psi.get("avg300", 0.0) >= 40.0,
    "warn_mem": mem.get("used_pct", 0.0) >= 85.0,
}

LEDGER.parent.mkdir(parents=True, exist_ok=True)
with open(LEDGER, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

# Trim only periodically when oversized
lines = LEDGER.read_text(encoding="utf-8").splitlines()
if len(lines) > MAX_LINES + 200:
    tmp = LEDGER.with_suffix(".jsonl.tmp")
    tmp.write_text("\n".join(lines[-MAX_LINES:]) + "\n", encoding="utf-8")
    os.replace(tmp, LEDGER)

# Build compact latest + last 30 points (1h) sparkline for dashboard
recent = []
for ln in lines[-30:]:
    try:
        d = json.loads(ln)
        recent.append({
            "t": d["ts"][11:16],
            "c": d["cpu_psi"].get("avg10", 0.0),
            "c5": d["cpu_psi"].get("avg300", 0.0),
            "m": d["mem"].get("used_pct", 0.0),
            "l": d["load"][0],
        })
    except Exception:
        pass

DASH_JSON.parent.mkdir(parents=True, exist_ok=True)
tmp_j = DASH_JSON.with_suffix(".json.tmp")
tmp_j.write_text(json.dumps({"latest": rec, "recent_1h": recent}, ensure_ascii=False, indent=2), encoding="utf-8")
os.replace(tmp_j, DASH_JSON)
print(json.dumps(rec, ensure_ascii=False))
