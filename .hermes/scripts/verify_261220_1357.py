import os, glob, sys

Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
ok = os.path.isdir(Q + "/archive") and os.path.getsize(Q + "/archive/INDEX.md") > 0
man = Q + "/_아카이브/_manifest_20261220_164442.jsonl"
ok = ok and os.path.exists(man) and sum(1 for _ in open(man, encoding="utf-8")) >= 369
bad = [f for f in glob.glob(Q + "/대기/*.md") if "1357" not in f and "(미지정)" in open(f, "rb").read(800).decode("utf-8", "replace")]
ok = ok and not bad
print("PASS" if ok else "FAIL", "archive", os.path.isdir(Q + "/archive"), "bad", len(bad))
sys.exit(0 if ok else 1)
