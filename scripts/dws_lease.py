#!/usr/bin/env python3
"""Zero-token lease + handoff guard for browser/desktop/tool sessions (261217-DWS02).

Program/session-unit ownership only. Never stores cookies or credentials:
handoff payloads containing secret-like keys are rejected outright.
State: $DWS_STATE or ~/.hermes/dws_leases (one JSON file per resource).
Acquire is atomic via O_CREAT|O_EXCL; expired leases are reclaimable.
"""
import argparse, json, os, re, shutil, sys, tempfile, time
from pathlib import Path

SECRET_RE = re.compile(r"(cookie|token|password|passwd|secret|authorization|api[_-]?key)", re.I)

def state_dir():
    d = Path(os.environ.get("DWS_STATE", Path.home() / ".hermes" / "dws_leases"))
    d.mkdir(parents=True, exist_ok=True)
    return d

def path_for(resource):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", resource)
    return state_dir() / (safe + ".json")

def load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None

def acquire(resource, owner, ttl):
    p = path_for(resource)
    now = time.time()
    cur = load(p)
    if cur and cur.get("expires_at", 0) > now and cur.get("owner") != owner:
        return {"ok": False, "blocked": True, "resource": resource,
                "held_by": cur.get("owner"), "expires_at": cur.get("expires_at")}
    rec = {"resource": resource, "owner": owner, "acquired_at": now,
           "expires_at": now + ttl, "handoff": (cur or {}).get("handoff")}
    if cur and cur.get("expires_at", 0) > now and cur.get("owner") == owner:
        p.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "renewed": True, **rec}
    # atomic create; if an expired file exists, remove then retry once
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False))
            return {"ok": True, **rec}
        except FileExistsError:
            cur = load(p)
            if cur and cur.get("expires_at", 0) > now:
                return {"ok": False, "blocked": True, "resource": resource,
                        "held_by": cur.get("owner"), "expires_at": cur.get("expires_at")}
            try:
                p.unlink()
            except FileNotFoundError:
                pass
    return {"ok": False, "blocked": True, "resource": resource, "held_by": "race"}

def release(resource, owner):
    p = path_for(resource)
    cur = load(p)
    if not cur:
        return {"ok": True, "released": False, "reason": "no lease"}
    if cur.get("owner") != owner:
        return {"ok": False, "blocked": True, "held_by": cur.get("owner")}
    # keep handoff note for the next owner, drop ownership
    cur.update({"owner": None, "expires_at": 0, "released_at": time.time()})
    p.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "released": True, "resource": resource}

def handoff(resource, frm, to, step, url="", form_state=""):
    payload = {"from": frm, "to": to, "step": step, "url": url,
               "form_state": form_state, "at": time.time()}
    blob = json.dumps(payload)
    if SECRET_RE.search(blob):
        return {"ok": False, "rejected": True, "reason": "secret-like content refused; cookies/credentials are never copied"}
    p = path_for(resource)
    cur = load(p) or {"resource": resource, "owner": frm, "expires_at": 0}
    if cur.get("owner") not in (frm, None):
        return {"ok": False, "blocked": True, "held_by": cur.get("owner")}
    cur["handoff"] = payload
    cur["owner"] = None
    cur["expires_at"] = 0
    p.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "handoff": payload}

def status(resource=None):
    if resource:
        return {"ok": True, "lease": load(path_for(resource))}
    leases = [load(p) for p in sorted(state_dir().glob("*.json"))]
    now = time.time()
    return {"ok": True, "leases": leases,
            "active": sum(1 for l in leases if l and l.get("expires_at", 0) > now)}

TOOLS = {"browser": ["chromium", "google-chrome", "firefox"],
         "terminal": ["bash"], "python": ["python3"], "search": ["rg", "grep"],
         "image": ["convert", "magick"], "api": ["curl"]}

def tools():
    out = {}
    for kind, bins in TOOLS.items():
        found = next((b for b in bins if shutil.which(b)), None)
        out[kind] = {"available": bool(found), "bin": found}
    return {"ok": True, "tools": out,
            "available_kinds": sum(1 for v in out.values() if v["available"])}

def selftest():
    os.environ["DWS_STATE"] = tempfile.mkdtemp(prefix="dws_test_")
    r = {}
    r["a_acquire"] = acquire("browser:s1", "ai_a", 600)["ok"]
    r["b_blocked_same_session"] = acquire("browser:s1", "ai_b", 600).get("blocked", False)
    r["b_parallel_other_resource"] = acquire("desktop:editor", "ai_b", 600)["ok"]
    r["c_review_reads_status"] = status("browser:s1")["lease"]["owner"] == "ai_a"
    r["cookie_handoff_rejected"] = handoff("browser:s1", "ai_a", "ai_b", "x",
                                            form_state="cookie=abc").get("rejected", False)
    r["handoff_ok"] = handoff("browser:s1", "ai_a", "ai_b", "form half filled",
                               url="https://example.invalid/form",
                               form_state="name filled, submit pending")["ok"]
    got = acquire("browser:s1", "ai_b", 600)
    r["b_acquires_after_handoff"] = got["ok"] and got["handoff"]["step"] == "form half filled"
    r["release_wrong_owner_blocked"] = release("browser:s1", "ai_a").get("blocked", False)
    r["release_ok"] = release("browser:s1", "ai_b")["released"]
    r["tools_kinds_available"] = tools()["available_kinds"]
    r["passed"] = all(v is True for k, v in r.items() if k != "tools_kinds_available")
    return r

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("acquire", "release", "status"):
        s = sub.add_parser(name)
        s.add_argument("--resource", required=(name != "status"))
        if name != "status":
            s.add_argument("--owner", required=True)
        if name == "acquire":
            s.add_argument("--ttl", type=int, default=1800)
    h = sub.add_parser("handoff")
    h.add_argument("--resource", required=True); h.add_argument("--from", dest="frm", required=True)
    h.add_argument("--to", required=True); h.add_argument("--step", required=True)
    h.add_argument("--url", default=""); h.add_argument("--form-state", default="")
    sub.add_parser("tools"); sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "acquire": out = acquire(a.resource, a.owner, a.ttl)
    elif a.cmd == "release": out = release(a.resource, a.owner)
    elif a.cmd == "status": out = status(a.resource)
    elif a.cmd == "handoff": out = handoff(a.resource, a.frm, a.to, a.step, a.url, a.form_state)
    elif a.cmd == "tools": out = tools()
    else: out = selftest()
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok", out.get("passed")) else 1

if __name__ == "__main__":
    sys.exit(main())
