#!/usr/bin/env python3
"""스킬 사용 기록 자동 집계 스크립트."""
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

SKILL_USAGE_PATH = Path.home() / '.hermes/runtime/state/skill_usage.json'
SESSION_LOG_PATH = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'

def ensure_file(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps({"version":1,"last_updated":datetime.now(timezone.utc).isoformat(),"total_skills":0,"skills":{}}, ensure_ascii=False))

def load_usage(path: Path) -> dict:
    ensure_file(path)
    return json.loads(path.read_text())

def save_usage(path: Path, data: dict):
    """운영 파일 보호장치를 적용해 저장한다."""
    # 보호 1: 운영 경로 검증
    expected = (Path.home() / '.hermes/runtime/state/skill_usage.json').resolve()
    if path.resolve() != expected:
        raise ValueError(f"운영 파일 경로 위반: {path} (expected: {expected})")

    # 보호 2: 빈 덮어쓰기 차단
    if not data.get('skills'):
        raise ValueError("운영 파일 덮어쓰기 차단: skills가 비어있음")

    # 보호 3: 쓰기 전 백업
    backup_path = path.parent / (path.name + '.bak')
    if path.exists():
        backup_path.write_bytes(path.read_bytes())

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def record_skills(skill_names):
    """운영 skill_usage.json에 사용 기록을 추가한다."""
    # 보호 4: 시험 데이터 필터
    skill_names = [n for n in skill_names if not str(n).startswith('test_')]
    if not skill_names:
        return

    data = load_usage(SKILL_USAGE_PATH)
    now = datetime.now(timezone.utc).isoformat()
    data['last_updated'] = now
    data['version'] = 2  # 갈래A 정본 스키마
    for name in skill_names:
        entry = data['skills'].setdefault(name, {
            'view_count': 0,
            'last_viewed_at': None,
            'last_used_at': None,
            'first_seen_at': now,
            'source': 'auto'
        })
        entry['view_count'] = entry.get('view_count', 0) + 1
        entry['last_viewed_at'] = now
        entry['last_used_at'] = now
    data['total_skills'] = len(data['skills'])
    save_usage(SKILL_USAGE_PATH, data)
    # append session log
    with SESSION_LOG_PATH.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'ts': now, 'skills': skill_names}, ensure_ascii=False) + '\n')

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python skill_usage_recorder.py skill1 skill2 ...')
        sys.exit(1)
    record_skills(sys.argv[1:])
    print(f'recorded: {sys.argv[1:]}')
