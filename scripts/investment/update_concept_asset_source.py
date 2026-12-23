#!/usr/bin/env python3
"""
concept asset_source 정규화 업데이트 스크립트

concepts.source_type이 unknown/불명/NULL인 레코드에 대해
normalize_for_judgment()를 적용하고 반환된 asset_source로 업데이트한다.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import psycopg2

HERMES_HOME = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERMES_HOME))
sys.path.insert(0, str(HERMES_HOME / 'scripts/knowledge_base'))

from investment_validation_normalizer import normalize_for_judgment  # noqa: E402
from save_to_5435 import get_connection, save_concept  # noqa: E402


def fetch_targets(cur, limit=None):
    """source_type이 unknown/불명/NULL인 concepts 조회"""
    q = """
        SELECT concept_id, name, definition, domain, type, aliases, tags, source_chunks, evidence
        FROM concepts
        WHERE source_type IS NULL
           OR source_type = 'unknown'
           OR source_type = '불명'
        ORDER BY concept_id
    """
    if limit:
        q += f" LIMIT {limit}"
    cur.execute(q)
    return cur.fetchall()


def concept_to_dict(row):
    """DB row -> concept dict for normalizer"""
    concept_id, name, definition, domain, ctype, aliases, tags, source_chunks, evidence = row
    return {
        'concept_id': concept_id,
        'name': name,
        'definition': definition or '',
        'domain': domain or 'general',
        'type': ctype,
        'aliases': aliases or [],
        'tags': tags or [],
        'source_chunks': source_chunks or [],
        'evidence': evidence or {},
    }


def infer_asset_from_concept_id(concept_id):
    """concept_id에서 자산 심볼 추출 (asset-* 타입용)"""
    if not concept_id:
        return None
    upper = concept_id.upper()
    for sym in ['BTC', 'ETH', 'SOL', 'TSLA']:
        if sym in upper:
            return sym
    return None


def update_concept_source_type(concept_id, source_type):
    """save_to_5435 게이트를 통해 concept의 source_type만 업데이트한다."""
    conn = get_connection()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, definition, domain, type, aliases, tags, source_chunks, evidence FROM concepts WHERE concept_id = %s",
                (concept_id,),
            )
            row = cur.fetchone()
            if not row:
                return 'not_found'
            concept = {
                'concept_id': concept_id,
                'name': row[0],
                'definition': row[1] or '',
                'domain': row[2] or 'general',
                'type': row[3],
                'aliases': row[4] or [],
                'tags': row[5] or [],
                'source_chunks': row[6] or [],
                'evidence': row[7] or {},
                'source_type': source_type,
            }
            save_concept(concept)
            conn.commit()
            return 'updated'
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def process_row(cur, concept_id, name, definition, domain, ctype, aliases, tags, source_chunks, evidence, dry_run=True):
    """단일 레코드 정규화 및 업데이트"""
    concept = concept_to_dict((concept_id, name, definition, domain, ctype, aliases, tags, source_chunks, evidence))

    # asset 타입 특수 처리: concept_id에서 심볼 추출
    if ctype == 'asset':
        asset = infer_asset_from_concept_id(concept_id)
        if asset:
            source_type = 'structural'
            if not dry_run:
                return source_type, update_concept_source_type(concept_id, source_type)
            return source_type, 'asset_type_concept_id'
        else:
            return 'unknown', 'asset_no_symbol'

    try:
        norm = normalize_for_judgment(concept)
    except Exception as e:
        return 'unknown', f'normalize_error:{str(e)[:50]}'

    if not norm.get('normalized'):
        return 'unknown', norm.get('reason', 'unknown')

    asset_source = norm.get('asset_source')
    if not asset_source:
        return 'unknown', 'no_asset_source'

    # 정원 source_type만 허용
    canonical_source_types = {'news', 'pdf', 'telegram', 'youtube', 'investment_decision_replay', 'structural'}
    if asset_source not in canonical_source_types:
        return asset_source, 'skipped_non_canonical'

    # source_type 업데이트
    if dry_run:
        return asset_source, 'ready'
    else:
        result = update_concept_source_type(concept_id, asset_source)
        return asset_source, result


def main():
    dry_run = '--apply' not in sys.argv
    limit = None
    for arg in sys.argv[1:]:
        if arg.startswith('--limit='):
            limit = int(arg.split('=')[1])

    conn = get_connection()
    cur = conn.cursor()

    rows = fetch_targets(cur, limit=limit)
    print(f"대상 레코드: {len(rows)}건 (dry_run={dry_run})")
    results = Counter()
    details = []
    errors = []

    for row in rows:
        try:
            concept_id = row[0]
            source_type, reason = process_row(cur, *row, dry_run=dry_run)
            results[source_type] += 1
            details.append((concept_id, source_type, reason))
        except Exception as e:
            errors.append((concept_id, str(e)[:80]))
            results['error'] += 1

    if not dry_run:
        print(f"커밋 완료")
    else:
        print(f"[DRY RUN] 실제 업데이트는 --apply로 실행")

    print(f"\n=== 분포 ===")
    for k, v in sorted(results.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}건")

    if errors:
        print(f"\n=== 오류 ({len(errors)}건) ===")
        for cid, err in errors[:10]:
            print(f"  {cid}: {err}")

    # 샘플 출력
    print(f"\n=== 샘플 (처음 10건) ===")
    for cid, st, reason in details[:10]:
        print(f"  {cid} | {st} | {reason}")

    cur.close()
    conn.close()


if __name__ == '__main__':
    main()
