#!/usr/bin/env python3
import re, sqlite3, subprocess, sys
out = subprocess.run(["/home/fred9303/.hermes/scripts/n100_tune_check.sh"], capture_output=True, text=True, timeout=20).stdout.strip()
m_sw = re.search(r"swappiness=(\d+)", out)
m_fts = re.search(r"fts_docs=(\d+)", out)
assert m_sw and m_sw.group(1) == "10", out
assert m_fts and int(m_fts.group(1)) >= 1000, out
assert open("/proc/sys/vm/swappiness").read().strip() == "10"
con = sqlite3.connect("/home/fred9303/.hermes/data/nvme_fts_index.db")
jm = con.execute("PRAGMA journal_mode").fetchone()[0]
con.close()
assert str(jm).lower() == "wal", jm
print("N100_TUNE_OK " + out)
