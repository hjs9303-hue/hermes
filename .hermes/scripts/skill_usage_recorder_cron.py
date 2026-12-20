#!/usr/bin/env python3
"""스킬 사용 기록을 세션 로그에서 읽어 skill_usage.json에 반영한다.

멱등성: 같은 로그 라인을 두 번 기록하지 않는다.
- 로그 라인에 'processed': true 가 있으면 건너뜀
- 기록 후 해당 라인에 'processed': true 를 추가해 다시 읽지 않도록 표시
"""

import sys
from pathlib import Path
from skill_usage_recorder import record_skills
import json

SESSION_LOG = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'

def main() -> int:
    if not SESSION_LOG.exists():
        print('no session log')
        return 0

    lines = SESSION_LOG.read_text(encoding='utf-8', errors='ignore').splitlines()
    unprocessed = []
    processed_entries = []

    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue

        # 이미 처리된 라인은 건너뜀
        if entry.get('processed'):
            processed_entries.append(entry)
            continue

        unprocessed.append(entry)

    if not unprocessed:
        print('no new skills to record')
        return 0

    # 기록
    for entry in unprocessed:
        skills = entry.get('skills', [])
        if skills:
            record_skills(skills)
            # 기록 후 processed 표시
            entry['processed'] = True
            processed_entries.append(entry)

    # 로그 파일을 갱신: unprocessed 라인은 processed 표시와 함께 다시 쓰고,
    # 불량 라인은 그대로 보존
    SESSION_LOG.write_text(''.join(
        json.dumps(e, ensure_ascii=False) + '\n' for e in processed_entries
    ), encoding='utf-8')

    total_recorded = sum(len(e.get('skills', [])) for e in processed_entries if e.get('processed'))
    print(f'recorded {total_recorded} skill(s) from {len(unprocessed)} new entries')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
