#!/usr/bin/env python3
"""event_gate_hash.py — 0-token SHA-256 change gate.
Exit 0 = CHANGED (wake downstream); Exit 1 = UNCHANGED (skip, 0 tokens).
Rollback: EVENT_GATE_V1=0 always exits 0 (fail-open).
"""
import os, sys, json, hashlib, tempfile, argparse, time

STATE_PATH = os.path.expanduser("~/.hermes/state/event_gate_hashes.json")

def check_and_update(key: str, data_bytes: bytes, state_path: str = STATE_PATH, dry_run: bool = False):
    if os.environ.get("EVENT_GATE_V1", "1") == "0":
        return {"key": key, "changed": True, "reason": "DISABLED_BY_ENV", "rc": 0}
    h = hashlib.sha256(data_bytes).hexdigest()
    state = {}
    if os.path.exists(state_path):
        try:
            state = json.load(open(state_path, encoding="utf-8"))
        except Exception:
            state = {}
    prev = (state.get(key) or {}).get("sha256")
    changed = (prev != h)
    if changed and not dry_run:
        state[key] = {"sha256": h, "updated_at": int(time.time()), "bytes": len(data_bytes)}
        os.makedirs(os.path.dirname(state_path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".egate_", suffix=".json", dir=os.path.dirname(state_path))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
            f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, state_path)
    return {"key": key, "changed": changed, "sha256": h[:12], "prev": (prev[:12] if prev else None), "rc": 0 if changed else 1}

def selftest():
    import tempfile as tf
    with tf.TemporaryDirectory() as td:
        sp = os.path.join(td, "eg.json")
        r1 = check_and_update("k1", b"alpha", sp)
        r2 = check_and_update("k1", b"alpha", sp)
        r3 = check_and_update("k1", b"beta", sp)
        os.environ["EVENT_GATE_V1"] = "0"
        r4 = check_and_update("k1", b"beta", sp)
        del os.environ["EVENT_GATE_V1"]
        checks = [
            r1["changed"] is True and r1["rc"] == 0,
            r2["changed"] is False and r2["rc"] == 1,
            r3["changed"] is True and r3["rc"] == 0,
            r4["changed"] is True and r4["reason"] == "DISABLED_BY_ENV",
        ]
        print(json.dumps({"selftest": f"{sum(checks)}/{len(checks)} PASS", "all_ok": all(checks)}))
        return 0 if all(checks) else 1

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--key")
    ap.add_argument("--file")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        raise SystemExit(selftest())
    if not a.key or not a.file:
        ap.error("--key and --file required")
    data = open(a.file, "rb").read() if os.path.exists(a.file) else b"__MISSING__"
    res = check_and_update(a.key, data, dry_run=a.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    raise SystemExit(res["rc"])

if __name__ == "__main__":
    main()
