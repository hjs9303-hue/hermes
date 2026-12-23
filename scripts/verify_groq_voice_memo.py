#!/usr/bin/env python3
import hashlib, os, subprocess, tempfile
S = "/home/fred9303/.hermes/scripts/groq_voice_memo.py"
assert os.path.getsize(S) > 5000
subprocess.run(["python3", "-m", "py_compile", S], check=True)
d = tempfile.mkdtemp(prefix="groq_verify_")
card = os.path.join(d, "voice_memos.json")
open(card, "w", encoding="utf-8").write("[]")
before = hashlib.sha256(open(card, "rb").read()).hexdigest()
empty = os.path.join(d, "empty.wav"); open(empty, "wb").write(b"")
r = subprocess.run(["python3", S, empty, "-o", card], capture_output=True, text=True, timeout=30)
after = hashlib.sha256(open(card, "rb").read()).hexdigest()
assert r.returncode == 1 and before == after
h = subprocess.run(["python3", S, "--help"], capture_output=True, text=True, timeout=20)
assert h.returncode == 0 and "Groq Whisper" in h.stdout
print("GROQ_VOICE_OK bytes=%d empty_rc=1 card_unchanged=true help_rc=0" % os.path.getsize(S))
