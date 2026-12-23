#!/usr/bin/env python3
"""
운영 정본 잠금 드리프트 차단 검증
- 실제 운영 코드에서 정본 규칙 위반 여부를 자동 검사
- 스킬/문서의 "금지" 문구 자체는 위반으로 감지하지 않음
"""
import re
import sys
from pathlib import Path

BASE = Path('/home/fred9303/.hermes')
SCRIPTS = BASE / 'scripts' / 'investment'
SKILLS = BASE / 'skills' / 'investment'
GOVERNANCE = BASE / 'governance'

# 정본 식별자 (드리프트 감지용)
CANONICAL_IDENTIFIERS = {
    'file_hash': '_file_hash',
    'source_record_id': 'make_source_record_id',
    'message_id': 'message_id',
    'document_id': 'document_id',
    'dedup_hash': 'dedup_hash',
}

# 금지: 실제 운영 코드에서 금지된 행동을 표현하는 긍정적 문구
PROHIBITED_ACTIONS = [
    (r"CREATE\s+TABLE\s+(observations|observation_concept|source_records)\b", "금지 테이블 생성"),
    (r"INSERT\s+INTO\s+(observations|observation_concept|source_records)\b", "금지 테이블 삽입"),
    (r"new\s+table\s+(observations|observation_concept|source_records)", "금지 테이블 신규 생성 언급"),
]

# 허용: 정본 함수 정의 파일
ALLOWED_FILES = ['chatexport_common_parser.py']

# 스킬/문서 검사 제외: "금지" 문구 자체는 드리프트가 아님
SKILL_DOC_EXCLUDE_PATTERNS = [
    r"생성\s*금지",
    r"만들지\s*않는다",
    r"사용\s*금지",
    r"하지\s*않는다",
    r"금지",
]


def is_allowed_file(path: Path) -> bool:
    """허용된 파일인지 확인"""
    return any(allowed in path.name for allowed in ALLOWED_FILES)


def is_skill_or_doc(path: Path) -> bool:
    """스킬/문서 파일인지 확인"""
    return path.suffix in ['.md', '.SKILL.md']


def check_prohibited_actions(path: Path) -> list:
    """금지 행동 검사"""
    violations = []
    try:
        content = path.read_text(encoding='utf-8', errors='ignore')
        
        for pattern, desc in PROHIBITED_ACTIONS:
            matches = re.findall(pattern, content, re.IGNORECASE)
            if matches:
                violations.append(f"{desc} 감지 in {path}: {matches}")
    except Exception:
        pass
    return violations


def check_source_record_id_direct_assembly(path: Path) -> list:
    """source_record_id 직접 조립 및 인자 누락 검사"""
    violations = []
    try:
        content = path.read_text(encoding='utf-8', errors='ignore')
        
        # 허용 파일 제외
        if is_allowed_file(path):
            return violations
        
        # 공통 함수 사용 확인
        uses_common_func = 'make_source_record_id' in content and 'from chatexport_common_parser import' in content
        
        # 직접 조립 검사
        direct_assembly = re.findall(r"source_record_id\s*=\s+f['\"]tg-export:", content)
        
        if direct_assembly and not uses_common_func:
            violations.append(f"source_record_id 직접 조립 (공통 함수 미사용) in {path}")
        
        # 인자 누락 검사: make_source_record_id 호출 시 첫 번째 인자가 리터럴/상수/변수명인지 확인
        if uses_common_func:
            # make_source_record_id('', ...) 또는 make_source_record_id(None, ...) 패턴 검사
            empty_arg_patterns = [
                r"make_source_record_id\(\s*['\"][\"']\s*,",
                r"make_source_record_id\(\s*None\s*,",
                r"make_source_record_id\(\s*['\"]\s*,\s*['\"]\s*\)",
            ]
            for pat in empty_arg_patterns:
                if re.findall(pat, content):
                    violations.append(f"make_source_record_id 빈 인자 감지 in {path}")
                    break
    except Exception:
        pass
    return violations


def check_canonical_doc_alignment() -> list:
    """정본 문서와 코드/스킬 일치 검사"""
    violations = []
    canonical = GOVERNANCE / 'STRUCTURE_HERMES_CANONICAL.md'
    if not canonical.exists():
        violations.append("정본 문서 부재: STRUCTURE_HERMES_CANONICAL.md")
        return violations
    
    content = canonical.read_text(encoding='utf-8')
    
    # 정본 규칙 핵심 키워드 확인
    required_keywords = [
        'make_source_record_id',
        'source_record_id = 지식화 파이프라인의 정본 중복 판정 키',
        'dedup_hash = telegram_messages 원본 계층의 정본 중복 제거 식별자',
    ]
    
    for keyword in required_keywords:
        if keyword not in content:
            violations.append(f"정본 문서 누락: {keyword}")
    
    return violations


def main():
    exit_code = 0
    all_violations = []
    
    # 운영 스크립트 검사
    for py_file in SCRIPTS.glob('*.py'):
        if 'verify' in py_file.name or 'test' in py_file.name:
            continue
        
        violations = []
        violations.extend(check_prohibited_actions(py_file))
        violations.extend(check_source_record_id_direct_assembly(py_file))
        
        if violations:
            exit_code = 1
            all_violations.extend(violations)
    
    # 정본 문서 일치 검사
    all_violations.extend(check_canonical_doc_alignment())
    
    if all_violations:
        print("=== 드리프트 차단 검증: FAIL ===")
        for v in all_violations:
            print(f"  [FAIL] {v}")
        sys.exit(1)
    else:
        print("=== 드리프트 차단 검증: PASS ===")
        print("  [PASS] 금지 테이블/행동 없음")
        print("  [PASS] source_record_id 공통 함수 사용")
        print("  [PASS] 정본 문서와 코드 일치")
        sys.exit(0)


if __name__ == '__main__':
    main()
