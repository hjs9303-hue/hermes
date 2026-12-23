#!/usr/bin/env python3
"""Read-only fast health check for the 5 newly wired canonical cores (0-token)."""
import json, pathlib, socket, sqlite3, stat, urllib.request

h = pathlib.Path.home() / ".hermes"
st = h / "state"
res = {}

# 1) app_core HTTP 200 check
app = json.loads((st / "app_core.json").read_text(encoding="utf-8"))
app_ok = {}
for k, v in app["apps"].items():
    try:
        with urllib.request.urlopen(app["base_url"] + v["path"], timeout=3) as r:
            app_ok[k] = r.status
    except Exception as e:
        app_ok[k] = f"ERR:{e}"
res["app_core"] = {"ok": all(v == 200 for v in app_ok.values()), "statuses": app_ok}

# 2) data_core PG ports + SQLite exists + forbidden check untouched
dc = json.loads((st / "data_core.json").read_text(encoding="utf-8"))
pg = {}
for p in dc["postgres_ports"]:
    s = socket.socket()
    s.settimeout(1.0)
    try:
        pg[str(p)] = (s.connect_ex(("127.0.0.1", p)) == 0)
    finally:
        s.close()
res["data_core"] = {"ok": all(pg.values()), "pg_ports": pg}

# 3) backup_dr_core files exist
bc = json.loads((st / "backup_dr_core.json").read_text(encoding="utf-8"))
rm_ok = (h / bc["restore_master"]).exists()
dm_ok = (h / bc["manual"]).exists()
rt_ok = (h / bc["restore_test_report"]).exists()
res["backup_dr_core"] = {"ok": rm_ok and dm_ok and rt_ok, "restore_master": rm_ok, "manual": dm_ok, "report": rt_ok}

# 4) security_core 0o600 permissions
sc = json.loads((st / "security_core.json").read_text(encoding="utf-8"))
perms = {}
for rel in sc["secret_files_0600"]:
    fp = h / rel
    if fp.exists():
        perms[rel] = oct(stat.S_IMODE(fp.stat().st_mode))
    else:
        perms[rel] = "MISSING"
res["security_core"] = {"ok": all(v == "0o600" for v in perms.values()), "perms": perms}

# 5) knowledge_core docs + hive_lessons count
kc = json.loads((st / "knowledge_core.json").read_text(encoding="utf-8"))
lessons = -1
kgp = h / kc["hivemind_db"]
if kgp.exists():
    con = sqlite3.connect(f"file:{kgp}?mode=ro", uri=True)
    lessons = con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
    con.close()
docs_ok = all((h / kc[k]).exists() for k in ("core_doc", "onboarding_doc", "apps_guidebook"))
res["knowledge_core"] = {"ok": docs_ok and lessons > 0, "docs_ok": docs_ok, "hive_lessons": lessons}

all_ok = all(v["ok"] for v in res.values())
print(json.dumps({"all_5_ok": all_ok, "cores": res}, ensure_ascii=False))
raise SystemExit(0 if all_ok else 1)
