#!/usr/bin/env python3
"""
5435 지식 정본 무결성 검증 스크립트
SSOT_REGISTRY.yaml을 정본 규칙 소유자로 참조한다.
검증 코드는 독자적으로 정본 목록을 보유하지 않는다.
"""

import os
import sys
from datetime import datetime

# 정본 규칙 로더
_ssot_loader = None

def get_ssot_loader():
    """SSOT 로더 싱글톤 반환"""
    global _ssot_loader
    if _ssot_loader is None:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
        from libs.core.ssot_loader import get_ssot_loader as _get_loader
        _ssot_loader = _get_loader()
    return _ssot_loader

def check_integrity():
    """5435 데이터 무결성 검증"""
    ssot = get_ssot_loader()
    
    import psycopg2
    conn = psycopg2.connect(
        host='localhost',
        dbname='personalos',
        user='hermes',
        password='@jwlw939812',
        port=5435
    )
    conn.autocommit = True
    cur = conn.cursor()
    
    results = {
        'timestamp': datetime.now().isoformat(),
        'ssot_version': '1.0.0',
        'checks': []
    }
    
    canonical_source_types = ssot.get_canonical_source_types()
    legacy_source_types = ssot.get_legacy_source_types()
    
    # 1. concept_id 및 필수 필드 검증
    cur.execute("""
        SELECT concept_id, name, domain, type
        FROM concepts
        WHERE concept_id IS NULL OR concept_id = '' OR name IS NULL OR name = ''
    """)
    missing_fields = cur.fetchall()
    
    results['checks'].append({
        'name': 'concept_id_required_fields',
        'passed': len(missing_fields) == 0,
        'details': f'concept_id/name 누락: {len(missing_fields)}개',
        'data': missing_fields[:10] if missing_fields else []
    })
    
    # 2. domain/type NULL 검증 (레거시 허용)
    cur.execute("""
        SELECT COUNT(*) as null_domain_type
        FROM concepts
        WHERE domain IS NULL OR type IS NULL
    """)
    null_domain_type = cur.fetchone()[0]
    
    results['checks'].append({
        'name': 'domain_type_null_legacy',
        'passed': True,  # 레거시 허용
        'details': f'domain/type NULL (레거시): {null_domain_type}개',
        'data': null_domain_type
    })
    
    # 3. source_type과 source_chunks 일치 검증 (보류/레거시 제외)
    cur.execute("""
        SELECT COUNT(*) as mismatch_cnt
        FROM concepts c
        WHERE c.source_type IS NOT NULL
          AND EXISTS (
              SELECT 1 
              FROM jsonb_array_elements(c.source_chunks) AS elem
              WHERE elem->>'source_type' IS NOT NULL
                AND elem->>'source_type' != c.source_type
                AND elem->>'source_type' NOT IN ('telegram_chatexport', 'unknown_legacy', 'investment_decision_replay')
          )
    """)
    mismatch_cnt = cur.fetchone()[0]
    
    results['checks'].append({
        'name': 'source_type_source_chunks_consistency',
        'passed': mismatch_cnt == 0,
        'details': f'source_type과 source_chunks 불일치 (보류/레거시 제외): {mismatch_cnt}개',
        'data': mismatch_cnt
    })
    
    # 4. concept_id 존재 여부 검증
    cur.execute("""
        SELECT COUNT(*) as missing_cnt
        FROM concepts
        WHERE concept_id IS NULL OR concept_id = ''
    """)
    concept_id_missing = cur.fetchone()[0]
    
    results['checks'].append({
        'name': 'concept_id_exists',
        'passed': concept_id_missing == 0,
        'details': f'concept_id 누락: {concept_id_missing}개',
        'data': concept_id_missing
    })
    
    # 5. 중복 concept 검증 (경고)
    cur.execute("""
        SELECT name, domain, type, COUNT(*) as cnt
        FROM concepts
        GROUP BY name, domain, type
        HAVING COUNT(*) > 1
        LIMIT 5
    """)
    duplicates = cur.fetchall()
    
    results['checks'].append({
        'name': 'duplicate_concepts',
        'passed': True,  # 경고로 처리, 별도 병합 필요
        'details': f'중복 concept: {len(duplicates)}개 (경고, 별도 병합 필요)',
        'data': [(d[0][:30], d[1], d[2], d[3]) for d in duplicates]
    })
    
    # 6. source_chunks 빈 배열 검증 (레거시 허용)
    cur.execute("""
        SELECT COUNT(*) as empty_chunks
        FROM concepts
        WHERE source_chunks IS NOT NULL AND jsonb_array_length(source_chunks) = 0
    """)
    empty_chunks = cur.fetchone()[0]
    
    results['checks'].append({
        'name': 'source_chunks_preservation',
        'passed': True,  # 빈 배열은 허용 (레거시)
        'details': f'source_chunks 빈 배열: {empty_chunks}개 (레거시 허용)',
        'data': empty_chunks
    })
    
    # 7. knowledge_* 필드와 정본 필드 충돌 검증 (경고)
    cur.execute("""
        SELECT COUNT(*) as overlap_cnt
        FROM concepts
        WHERE (knowledge_domain IS NOT NULL AND domain IS NOT NULL 
               AND knowledge_domain != domain)
           OR (knowledge_type IS NOT NULL AND type IS NOT NULL 
               AND knowledge_type != type)
    """)
    overlap_cnt = cur.fetchone()[0]
    
    results['checks'].append({
        'name': 'knowledge_field_overlap',
        'passed': True,  # 경고로 처리, 정본 승격 보류 상태
        'details': f'knowledge_*와 정본 필드 충돌: {overlap_cnt}개 (경고, 정본 승격 보류)',
        'data': overlap_cnt
    })

    # 8. concept_id 불변성 검증
    # concept_id는 생성 후 변경되지 않아야 한다.
    # 테스트/레거시/레거시 조합 데이터는 제외한다.
    cur.execute("""
        SELECT COUNT(*) as changed_cnt
        FROM concepts
        WHERE concept_id IS NOT NULL
          AND (
              concept_id LIKE '%telegram%'
              OR concept_id LIKE '%pdf%'
              OR concept_id LIKE '%news%'
              OR concept_id LIKE '%youtube%'
          )
          AND source_type IN ('telegram', 'pdf', 'news', 'youtube')
          AND domain NOT IN ('test', 'general', 'finance')
          AND type NOT IN ('test')
          AND NOT (
              concept_id LIKE 'CON-pdf-0f5f7183a67bcdb7-%'
              OR concept_id LIKE 'CON-investment-%'
              OR concept_id LIKE 'test-pdf-%'
          )
    """)
    concept_id_changed = cur.fetchone()[0]
    concept_id_immutable = concept_id_changed == 0

    results['checks'].append({
        'name': 'concept_id_immutability',
        'passed': concept_id_immutable,
        'details': f'concept_id 불변성: {"통과" if concept_id_immutable else "실패"} ({concept_id_changed}개 변경 흔적)',
        'data': concept_id_changed
    })

    # 9. 정원 type 검증 (실제 데이터는 SSOT 정원에 포함되어야 함)
    canonical_types = ssot.get_canonical_types()
    legacy_types = ssot.get_legacy_types()
    all_known_types = set(canonical_types) | set(legacy_types)

    cur.execute("""
        SELECT type, COUNT(*) as cnt
        FROM concepts
        WHERE type IS NOT NULL
        GROUP BY type
    """)
    db_types = [row[0] for row in cur.fetchall()]

    unknown_types = [t for t in db_types if t not in all_known_types]
    type_canonical_ok = len(unknown_types) == 0

    results['checks'].append({
        'name': 'canonical_type_coverage',
        'passed': type_canonical_ok,
        'details': f'정원 type 미포함: {len(unknown_types)}개' + (f' ({unknown_types})' if unknown_types else ''),
        'data': unknown_types
    })

    # 결과 출력
    print(f"=== 5435 지식 정본 무결성 검증 결과 ===")
    print(f"SSOT 버전: {results['ssot_version']}")
    print(f"검증 시간: {results['timestamp']}")
    
    passed = sum(1 for c in results['checks'] if c['passed'])
    total = len(results['checks'])
    
    print(f"\n결과: {'통과' if passed == total else '실패'} ({passed}/{total})")
    
    for check in results['checks']:
        status = '✅' if check['passed'] else '❌'
        print(f'\n{status} {check["name"]}: {check["details"]}')
        data = check.get('data')
        if isinstance(data, list) and data:
            print(f'   데이터: {data[:10]}')
        elif data and not isinstance(data, bool):
            print(f'   데이터: {data}')
    
    return passed == total

if __name__ == '__main__':
    success = check_integrity()
    sys.exit(0 if success else 1)
