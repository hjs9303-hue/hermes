#!/usr/bin/env python3
"""keyring_3 받은 쪽지 중 '나에게 직접'(to == keyring_3) 온 최근 것만 JSON 으로 뽑는다."""
import json, sys
path = "/home/fred9303/.hermes/inbox/keyring_3.jsonl"
n = int(sys.argv[1]) if len(sys.argv) > 1 else 40
try:
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
except OSError:
    print("[]"); sys.exit(0)
mine = [r for r in rows if str(r.get("to") or "") == "keyring_3"]
out = [{"id": r.get("id"), "ts": r.get("ts"), "source": r.get("source"),
        "level": r.get("level"), "summary": str(r.get("summary") or "")[:800]} for r in mine[-n:]]
print(json.dumps(out, ensure_ascii=False))
