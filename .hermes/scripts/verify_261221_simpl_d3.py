#!/usr/bin/env python3
import json, pathlib
p = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/증거/261221-SIMPL-D3_orphan_classify_20261222.json"
d = json.loads(p.read_text(encoding="utf-8"))
assert d["total"] == d["keep"] + d["archive_candidate"] + d["hold"] == 832, d
assert d["archive_candidate"] == 54 and d["keep"] == 505 and d["hold"] == 273, d
print("OK", d["total"], d["keep"], d["archive_candidate"], d["hold"])
