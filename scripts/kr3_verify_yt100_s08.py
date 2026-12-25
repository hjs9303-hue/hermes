import pathlib, sys
p = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/yt100_shards/S08.md")
t = p.read_text(encoding="utf-8")
print("bytes", len(t), "lines", t.count("\n"))
assert len(t) > 3000
assert t.count("- **진짜 새 알짜**") >= 10
print("OK S08 shard verified")
