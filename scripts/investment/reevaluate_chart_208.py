#!/usr/bin/env python3
"""
208개 Chart 재평가 스크립트
- 기존 5435 데이터는 변경하지 않음
- verify_candidates.py v2를 직접 import해서 적용
- 기존 status vs 새 status 비교
"""
from verify_candidates import verify_candidate

DB = {
    'host': 'localhost', 'port': 5435, 'dbname': 'personalos',
    'user': 'osuser', 'password': '@jwlw939812'
}

def main():
    conn = psycopg2.connect(**DB)
    cur = conn.cursor()

    # 1) Chart concept 전체 조회
    cur.execute("""
        SELECT concept_id, definition, quality
        FROM concepts
        WHERE quality->>'source' = 'nas_investment_chart_pipeline'
          AND type = 'observation_candidate'
        ORDER BY created_at
    """)
    rows = cur.fetchall()
    total = len(rows)
    print(f'전체 Chart candidate: {total}개')

    stats = {'검증됨': 0, '부분 지식': 0, '정보 부족': 0, '실패': 0, '변경': 0}
    changes = []
    verified_cases = []

    for idx, (cid, definition, quality) in enumerate(rows, 1):
        old_status = quality.get('status', '')
        # action_text 추출
        tm_match = re.search(r'매매법 후보:\s*(\{.*\})', definition, re.DOTALL)
        action_text = ''
        if tm_match:
            try:
                tm = json.loads(tm_match.group(1))
                action_text = tm.get('entry', '') or ''
            except Exception:
                pass

        # v2 검증기 적용
        result = verify_candidate(definition, action_text)
        new_status = result['등급']

        # 통계
        stats[new_status] = stats.get(new_status, 0) + 1

        # 변경 여부
        if old_status != new_status:
            stats['변경'] += 1
            changes.append({
                'concept_id': cid,
                'old': old_status,
                'new': new_status,
                'reason': result['이유'],
                'action': result.get('행동'),
                'failed': result.get('실패', []),
                'passed': result.get('통과', []),
            })

            # 검증됨인 경우 별도 기록
            if new_status == '검증됨':
                verified_cases.append({
                    'concept_id': cid,
                    'definition': definition[:300],
                    'action_text': action_text[:200],
                })

        if idx % 50 == 0:
            print(f'진행: {idx}/{total}')

    cur.close()
    conn.close()

    # 결과 보고
    print('\n' + '='*70)
    print('208개 Chart v2 재평가 결과')
    print('='*70)
    print(f'1. 전체 처리: {total}개')
    print(f'2. 검증됨: {stats.get("검증됨", 0)}개')
    print(f'3. 부분 지식: {stats.get("부분 지식", 0)}개')
    print(f'4. 정보 부족: {stats.get("정보 부족", 0)}개')
    print(f'5. 실패: {stats.get("실패", 0)}개')
    print(f'6. 기존 판정 → 새 판정 변경 건수: {stats["변경"]}개')

    if verified_cases:
        print(f'\n⚠️ 검증됨 {len(verified_cases)}개 발견 — 원문 대조 필요')
        for vc in verified_cases:
            print(f'\n  concept_id: {vc["concept_id"]}')
            print(f'  definition: {vc["definition"][:200]}')
            print(f'  action_text: {vc["action_text"][:150]}')

    if changes:
        print(f'\n--- 변경 사례 (상위 5개) ---')
        for c in changes[:5]:
            print(f'  {c["concept_id"][:20]}... {c["old"]} → {c["new"]} | 이유: {c["reason"][:60]}')

    # 저장
    report = {
        'total': total,
        'stats': stats,
        'changes': changes[:20],
        'verified_cases': verified_cases,
    }
    with open('/home/fred9303/.hermes/scripts/investment/chart_v2_reevaluate_report.json', 'w') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f'\n보고서 저장 완료: chart_v2_reevaluate_report.json')

if __name__ == '__main__':
    main()
