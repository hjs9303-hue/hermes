#!/usr/bin/env python3
"""스킬 사용 기록을 세션 로그에서 읽어 skill_usage.json에 반영한다.

멱등성: 같은 로그 라인을 두 번 기록하지 않는다.
- 로그 라인에 'processed': true 가 있으면 건너뜀
- 기록 후 해당 라인에 'processed': true 를 추가해 다시 읽지 않도록 표시

SKILL_USAGE_HOOK_V1 (기본 1, 0이면 끔): 스킬 호출 지점이 남기는 1줄 append 로그
(~/.hermes/runtime/state/skill_usage_hook.jsonl)의 새 줄을 읽어 같은 기록 경로로
반영한다. 읽은 위치는 ~/.hermes/runtime/state/skill_usage_hook.offset 에 둔다.
"""

import os
import sys
from pathlib import Path
from skill_usage_recorder import record_skills
import json

SESSION_LOG = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'
HOOK_LOG = Path.home() / '.hermes/runtime/state/skill_usage_hook.jsonl'
HOOK_OFFSET = Path.home() / '.hermes/runtime/state/skill_usage_hook.offset'


def hook_enabled() -> bool:
    return os.environ.get('SKILL_USAGE_HOOK_V1', '1') != '0'


def read_hook_entries():
    """훅 append 로그의 새 줄을 세션 로그와 같은 모양의 항목으로 돌려준다."""
    if not hook_enabled() or not HOOK_LOG.exists():
        return []
    try:
        offset = int(HOOK_OFFSET.read_text().strip() or 0)
    except Exception:
        offset = 0
    size = HOOK_LOG.stat().st_size
    if size < offset:  # 로그가 새로 쓰였다
        offset = 0
    entries = []
    with HOOK_LOG.open('r', encoding='utf-8', errors='ignore') as f:
        f.seek(offset)
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            skill = e.get('skill') or e.get('name')
            if not skill:
                continue
            entries.append({'ts': e.get('ts', ''), 'skills': [skill],
                            'source': e.get('source', 'skill_hook')})
        new_offset = f.tell()
    HOOK_OFFSET.parent.mkdir(parents=True, exist_ok=True)
    HOOK_OFFSET.write_text(str(new_offset))
    return entries


def main() -> int:
    hook_entries = read_hook_entries()
    if not SESSION_LOG.exists() and not hook_entries:
        print('no session log')
        return 0

    lines = SESSION_LOG.read_text(encoding='utf-8', errors='ignore').splitlines() if SESSION_LOG.exists() else []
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

    # 훅 로그에서 온 새 항목도 같은 처리 줄에 합친다
    unprocessed.extend(hook_entries)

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
