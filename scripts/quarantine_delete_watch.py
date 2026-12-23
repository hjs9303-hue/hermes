#!/usr/bin/env python3
from pathlib import Path
from datetime import datetime
import json, sys

def main():
    root=Path('/home/fred9303/.hermes/runtime/quarantine')
    manifest=root/'manifest.json'
    if not manifest.exists():
        print('quarantine_delete= manifest_missing')
        return
    data=json.loads(manifest.read_text())
    ts=data.get('timestamp')
    if not ts:
        print('quarantine_delete= timestamp_missing')
        return
    created=datetime.strptime(ts,'%Y%m%d_%H%M%S')
    age=(datetime.now()-created).total_seconds()/86400
    print(f'quarantine_age_days={age:.2f}')
    if age < 30:
        print('quarantine_delete= pending_observation')
    else:
        print('quarantine_delete= approval_required')

if __name__ == "__main__":
    # 261220-405: 도움말/오타 인자에도 격리 기간 점검이 돌지 않게 (삭제 실행·결정은 하지 않음)
    _args = sys.argv[1:]
    _usage = "사용법: quarantine_delete_watch.py  (무인자만 격리 삭제 감시자 한 회차, 삭제는 승인 필요)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    main()
