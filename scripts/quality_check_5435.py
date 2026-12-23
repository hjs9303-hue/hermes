#!/home/fred9303/.hermes/hermes-agent/.venv/bin/python
import os
import sys
import json
from datetime import datetime

# Load env from the 5435 canonical file without leaking secrets
env_path = '/home/fred9303/.hermes/runtime/config/db5435.env'
if os.path.exists(env_path):
    with open(env_path, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ[k] = v

DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = os.getenv('DB_PORT', '5435')
DB_USER = os.getenv('DB_USER', 'osuser')
DB_NAME = os.getenv('DB_NAME', 'personalos')
DB_PASSWORD = os.getenv('DB_PASSWORD', '')

if not DB_PASSWORD:
    print('실패: .env에 DB_PASSWORD가 설정되지 않았습니다.')
    sys.exit(1)

import psycopg2

conn = None
cur = None
try:
    conn = psycopg2.connect(
        host=DB_HOST,
        port=int(DB_PORT),
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=DB_NAME,
        connect_timeout=10
    )
    cur = conn.cursor()

    results = {}
    results['timestamp'] = datetime.now().isoformat()
    results['connection'] = 'OK'

    # Basic counts
    cur.execute('SELECT COUNT(*) FROM concepts')
    results['concept_count'] = cur.fetchone()[0]

    cur.execute('SELECT COUNT(*) FROM relations')
    results['relation_count'] = cur.fetchone()[0]

    cur.execute('SELECT COUNT(*) FROM knowledge_objects')
    results['knowledge_object_count'] = cur.fetchone()[0]

    # NULL current_status count
    cur.execute('SELECT COUNT(*) FROM concepts WHERE current_status IS NULL')
    results['current_status_null_count'] = cur.fetchone()[0]

    # source_type counts
    cur.execute('SELECT source_type, COUNT(*) FROM concepts GROUP BY source_type ORDER BY source_type')
    results['source_type_counts'] = {row[0] or 'NULL': row[1] for row in cur.fetchall()}

    # Orphan relations: source_id not in concepts
    cur.execute('SELECT COUNT(*) FROM relations r WHERE NOT EXISTS (SELECT 1 FROM concepts c WHERE c.concept_id = r.source_id)')
    results['orphan_source_count'] = cur.fetchone()[0]

    # Orphan relations: target_id not in concepts
    cur.execute('SELECT COUNT(*) FROM relations r WHERE NOT EXISTS (SELECT 1 FROM concepts c WHERE c.concept_id = r.target_id)')
    results['orphan_target_count'] = cur.fetchone()[0]

    # Self-referencing relations
    cur.execute('SELECT COUNT(*) FROM relations WHERE source_id = target_id')
    results['self_referencing_count'] = cur.fetchone()[0]

    # Check for previous run results table
    cur.execute("SELECT to_regclass('knowledge_quality_log')")
    has_log_table = cur.fetchone()[0] is not None

    if not has_log_table:
        cur.execute('''
            CREATE TABLE IF NOT EXISTS knowledge_quality_log (
                log_id SERIAL PRIMARY KEY,
                timestamp TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                concept_count INTEGER,
                relation_count INTEGER,
                knowledge_object_count INTEGER,
                current_status_null_count INTEGER,
                orphan_source_count INTEGER,
                orphan_target_count INTEGER,
                self_referencing_count INTEGER,
                source_type_counts TEXT,
                status TEXT,
                reason TEXT
            )
        ''')
        conn.commit()
        has_log_table = True

    if has_log_table:
        cur.execute('SELECT timestamp, orphan_source_count, orphan_target_count, self_referencing_count FROM knowledge_quality_log ORDER BY timestamp DESC LIMIT 1')
        prev = cur.fetchone()
        if prev:
            results['previous_run'] = {
                'timestamp': prev[0].isoformat() if prev[0] else None,
                'orphan_source': prev[1],
                'orphan_target': prev[2],
                'self_referencing': prev[3]
            }
            results['new_structural_anomalies'] = (
                max(0, results['orphan_source_count'] - (prev[1] or 0)) +
                max(0, results['orphan_target_count'] - (prev[2] or 0)) +
                max(0, results['self_referencing_count'] - (prev[3] or 0))
            )
        else:
            results['previous_run'] = None
            results['new_structural_anomalies'] = None

    # Insert current run into log table if it exists
    if has_log_table:
        cur.execute('''
            INSERT INTO knowledge_quality_log
            (timestamp, concept_count, relation_count, knowledge_object_count,
             current_status_null_count, orphan_source_count, orphan_target_count,
             self_referencing_count, source_type_counts, status, reason)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (
            datetime.now(),
            results.get('concept_count'),
            results.get('relation_count'),
            results.get('knowledge_object_count'),
            results.get('current_status_null_count'),
            results.get('orphan_source_count'),
            results.get('orphan_target_count'),
            results.get('self_referencing_count'),
            str(results.get('source_type_counts')),
            'PASS',
            ''
        ))
        conn.commit()

except Exception as e:
    if conn:
        conn.rollback()
    print(f'실패: DB 접근 또는 쿼리 오류: {e}')
    sys.exit(1)
finally:
    if cur:
        cur.close()
    if conn:
        conn.close()

# Judgment
status = 'PASS'
reasons = []

# Immediate alerts
if results.get('connection') != 'OK':
    status = 'FAIL'
    reasons.append('DB 연결 실패')

if results.get('orphan_source_count', 0) > 0:
    status = 'FAIL'
    reasons.append(f"고아 관계(소스): {results['orphan_source_count']}건")

if results.get('orphan_target_count', 0) > 0:
    status = 'FAIL'
    reasons.append(f"고아 관계(타겟): {results['orphan_target_count']}건")

if results.get('self_referencing_count', 0) > 0:
    status = 'FAIL'
    reasons.append(f"자기참조 관계: {results['self_referencing_count']}건")

# New structural anomalies increase
new_anomalies = results.get('new_structural_anomalies')
if new_anomalies is not None and new_anomalies > 0:
    if status != 'FAIL':
        status = 'WARN'
    reasons.append(f"이전 실행 대비 새로운 구조적 이상 증가: {new_anomalies}건")

# WARN conditions (not FAIL but need checking)
# current_status NULL is WARN only if significant or if there are other issues
# But by the rules, current_status NULL is observation, not warning by itself
# However, if there are other warnings, we should note it.

if status == 'PASS' and results.get('current_status_null_count', 0) > 0:
    # This is just observation, not WARN
    pass

if status == 'PASS':
    # 결과가 정상이면 알림을 보내지 않기 위해 파일로만 기록하고 종료
    from pathlib import Path
    log_path = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/quality_check_5435_last.json')
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps({'status': status, 'results': results}, ensure_ascii=False, default=str), encoding='utf-8')
    sys.exit(0)

# Build report
print(f"상태: {status}")
if reasons:
    print(f"원인: {'; '.join(reasons)}")
print(f"연결: {results.get('connection')}")
print(f"개념: {results.get('concept_count')}")
print(f"관계: {results.get('relation_count')}")
print(f"지식 객체: {results.get('knowledge_object_count')}")
print(f"현재 상태 NULL: {results.get('current_status_null_count')}")
print(f"고아 소스: {results.get('orphan_source_count')}")
print(f"고아 타겟: {results.get('orphan_target_count')}")
print(f"자기참조: {results.get('self_referencing_count')}")
source_type_map = {
    'combination_test': '조합 테스트',
    'decision_log': '결정 로그',
    'derived': '파생',
    'inferred': '추론',
    'investment_chat': '투자 대화',
    'investment_decision_replay': '투자 결정 재현',
    'investment_element_extraction': '투자 요소 추출',
    'investment_replay': '투자 재현',
    'investment_replay_v2': '투자 재현 v2',
    'investment_replay_v3': '투자 재현 v3',
    'news': '뉴스',
    'pdf': 'PDF',
    'reproduction_test': '재현 테스트',
    'telegram': '텔레그램',
    'telegram_chatexport': '텔레그램 내보내기',
    'NULL': '미정',
}
raw = results.get('source_type_counts', {})
mapped = {source_type_map.get(k, k): v for k, v in raw.items()}
print(f"출처 유형: {mapped}")
if results.get('previous_run'):
    print(f"이전 실행: {results['previous_run'].get('timestamp')}")
    print(f"새 구조적 이상: {results.get('new_structural_anomalies')}")
else:
    print("이전 실행: 없음 (비교 기준 없음)")
    print("새 구조적 이상: N/A")
