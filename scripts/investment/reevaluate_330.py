#!/usr/bin/env python3
"""
330개 후보 재평가 스크립트 v2
- 기존 5435 데이터는 변경하지 않음
- 수정된 검증기만 적용
- 기존 status vs 새 status 비교
"""
import psycopg2, json, re
from datetime import datetime, timezone
from verify_candidates import verify_candidate

DB_CONFIG = {
    'host': 'localhost',
    'port': 5435,
    'database': 'personalos',
    'user': 'osuser',
    'password': '@jwlw939812'
}

def load_candidates():
    """5435에서 nas_investment_chart_pipeline concept 모두 조회"""
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute("""
        SELECT c.concept_id, c.name, c.definition, c.quality, c.type
        FROM concepts c
        WHERE c.quality->>'source' = 'nas_investment_chart_pipeline'
        ORDER BY c.created_at
    """)
    rows = cur.fetchall()
    cur.close()
    conn.close()
    
    candidates = []
    for row in rows:
        cid, name, definition, quality, ctype = row
        candidates.append({
            'concept_id': cid,
            'name': name,
            'definition': definition,
            'quality': quality,
            'type': ctype,
            'old_status': quality.get('status', 'candidate'),
        })
    return candidates

def main():
    candidates = load_candidates()
    print(f'총 {len(candidates)}개 concept 재평가 시작')
    
    results = []
    stats = {
        '검증됨': 0,
        '부분 지식': 0,
        '정보 부족': 0,
        'candidate': 0,
    }
    changes = []
    
    for c in candidates:
        old_status = c.get('old_status', 'candidate')
        
        # 새 검증기 적용
        r = verify_candidate(c['definition'], c['definition'])
        new_status = r['등급']
        
        # 상태 변경 확인
        status_changed = (old_status != new_status)
        if status_changed:
            changes.append({
                'concept_id': c['concept_id'][:30],
                'name': c['name'][:50],
                'old': old_status,
                'new': new_status,
                'reason': r['이유'],
            })
        
        stats[new_status] = stats.get(new_status, 0) + 1
        
        results.append({
            'concept_id': c['concept_id'],
            'name': c['name'],
            'type': c['type'],
            'old_status': old_status,
            'new_status': new_status,
            'action': r['행동'],
            'filled_fields': r['채운_항목'],
            'reason': r['이유'],
            'passed': r['통과'][:5],
            'failed': r['실패'][:5],
        })
    
    # 결과 출력
    print('\n' + '='*80)
    print('330개 재평가 결과')
    print('='*80)
    print(f'전체: {len(results)}개')
    for level in ['검증됨', '부분 지식', '정보 부족', 'candidate']:
        count = stats.get(level, 0)
        print(f'  {level}: {count}')
    print(f'상태 변경: {len(changes)}건')
    
    # 검증됨 사례 상세
    verified = [r for r in results if r['new_status'] == '검증됨']
    if verified:
        print('\n[검증됨 사례]')
        for v in verified:
            print(f"\n  {v['concept_id'][:30]}...")
            print(f"  name: {v['name'][:60]}")
            print(f"  action: {v['action']}, filled: {v['filled_fields']}/7")
            print(f"  reason: {v['reason']}")
            print(f"  failed: {', '.join(v['failed'][:5])}")
    
    # 상태 변경 사례
    if changes:
        print(f'\n[상태 변경 건수: {len(changes)}]')
        for ch in changes[:20]:
            print(f"  {ch['concept_id']}... | {ch['old']} → {ch['new']} | {ch['reason']}")
        if len(changes) > 20:
            print(f'  ... 외 {len(changes)-20}건')
    
    # 결과 저장
    output_path = '/home/fred9303/.hermes/scripts/investment/reevaluation_result.json'
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump({
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'total': len(results),
            'stats': stats,
            'changes_count': len(changes),
            'results': results,
            'changes': changes[:50],
        }, f, ensure_ascii=False, indent=2)
    print(f'\n결과 저장: {output_path}')

if __name__ == '__main__':
    main()
