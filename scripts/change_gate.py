#!/usr/bin/env python3
import hashlib,pathlib,sys
state=pathlib.Path.home()/'.hermes/change_gate_state.txt'
data=sys.stdin.read();h=hashlib.sha256(data.encode()).hexdigest()
old=state.read_text().strip() if state.exists() else ''
if h==old:
 print('NO_CHANGE');raise SystemExit(1)
state.write_text(h);print('CHANGED')
