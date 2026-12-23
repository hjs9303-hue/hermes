#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
STATE_DIR="$HERMES_HOME/runtime/state"
mkdir -p "$STATE_DIR"
ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
profiles=(jiwoo_hermes_bot jiwoo_investing_bot hermes_gpt3_bot hermes_gpt4_bot hermes_gpt12_bot supervisor_bot)
for p in "${profiles[@]}"; do
  db="$STATE_DIR/${p}_verification_evidence.db"
  if [ ! -f "$db" ]; then
    echo "[$ts] MISS $p $db" >> "$HERMES_HOME/runtime/logs/evidence_probe.log"
    continue
  fi
  size=$(stat -c%s "$db" 2>/dev/null || echo 0)
  if [ "$size" -le 0 ]; then
    echo "[$ts] EMPTY $p $db" >> "$HERMES_HOME/runtime/logs/evidence_probe.log"
    continue
  fi
  python3 - <<PY "$db" "$p" "$ts" >/dev/null 2>&1 || true
import sys, sqlite3
db=sys.argv[1]; p=sys.argv[2]; ts=sys.argv[3]
con=sqlite3.connect(db); cur=con.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS probe_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile TEXT, ts TEXT, kind TEXT, detail TEXT
)""")
cur.execute("INSERT INTO probe_events(profile,ts,kind,detail) VALUES(?,?,?,?)",
  (p, ts, 'health_probe', 'verification_evidence_probe'))
con.commit(); con.close()
PY
  echo "[$ts] OK $p size=$size" >> "$HERMES_HOME/runtime/logs/evidence_probe.log"
done
