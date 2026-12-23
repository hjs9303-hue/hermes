#!/usr/bin/env python3
"""
Source label change procedure automation.
코드의 source 라벨 변경 시 DB 기존 데이터 영향 탐지 → 마이그레이션 → 런타임 검증까지 한 번에 수행.
"""
import os, sys, json, psycopg2
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
DB_ENV = HERMES_HOME / "runtime/config/db5435.env"


def load_db_config():
    cfg = {}
    for line in DB_ENV.read_text().splitlines():
        if '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            cfg[k] = v
    return cfg


def connect():
    cfg = load_db_config()
    return psycopg2.connect(
        host=cfg['DB_HOST'],
        port=int(cfg['DB_PORT']),
        dbname=cfg['DB_NAME'],
        user=cfg['DB_USER'],
        password=cfg['DB_PASSWORD'],
    )


def get_canonical_sources():
    from scripts.knowledge_base.save_to_5435 import _CANONICAL_RELATION_SOURCES
    return set(_CANONICAL_RELATION_SOURCES)


def detect_drift():
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT distinct quality->>'source' FROM concepts WHERE quality->>'source' IS NOT NULL ORDER BY 1"
    )
    concept_sources = set(r[0] for r in cur.fetchall())
    cur.execute(
        "SELECT distinct source FROM relations WHERE source IS NOT NULL AND trim(source) != '' ORDER BY 1"
    )
    relation_sources = set(r[0] for r in cur.fetchall())
    all_sources = concept_sources | relation_sources
    canonical = get_canonical_sources()
    non_canonical = all_sources - canonical
    cur.execute(
        "SELECT count(*) FROM concepts WHERE quality->>'source' = 'investment_pipeline_v1'"
    )
    v1_concepts = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM relations WHERE source = 'investment_pipeline_v1'")
    v1_relations = cur.fetchone()[0]
    cur.close()
    conn.close()
    return {
        'non_canonical': sorted(list(non_canonical)),
        'v1_concepts': v1_concepts,
        'v1_relations': v1_relations,
        'all_sources': sorted(list(all_sources)),
    }


def migrate_concept_source(old_src, new_src, dry_run=True):
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM concepts WHERE quality->>'source' = %s", (old_src,))
    cnt = cur.fetchone()[0]
    if not dry_run:
        cur.execute(
            "UPDATE concepts SET quality = quality || %s::jsonb WHERE quality->>'source' = %s",
            (json.dumps({"source": new_src}), old_src),
        )
        conn.commit()
    cur.close()
    conn.close()
    return cnt


def migrate_relation_source(old_src, new_src, dry_run=True):
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT count(*) FROM relations WHERE source = %s", (old_src,))
    cnt = cur.fetchone()[0]
    if not dry_run:
        cur.execute("UPDATE relations SET source = %s WHERE source = %s", (new_src, old_src))
        conn.commit()
    cur.close()
    conn.close()
    return cnt


if __name__ == '__main__':
    print('=== source label drift detection ===')
    result = detect_drift()
    print(json.dumps(result, indent=2, ensure_ascii=False))

    # CLI: migrate <old_source> <new_source> [--apply]
    if len(sys.argv) >= 3 and sys.argv[1] == 'migrate':
        old_src = sys.argv[2]
        new_src = sys.argv[3] if len(sys.argv) > 3 else None
        apply = '--apply' in sys.argv
        if not new_src:
            print('usage: source_label_migration.py migrate <old_source> <new_source> [--apply]')
            sys.exit(1)
        print(f'migrate concepts: {old_src} -> {new_src} (dry_run={not apply})')
        c = migrate_concept_source(old_src, new_src, dry_run=not apply)
        print(f'  concepts affected: {c}')
        print(f'migrate relations: {old_src} -> {new_src} (dry_run={not apply})')
        r = migrate_relation_source(old_src, new_src, dry_run=not apply)
        print(f'  relations affected: {r}')
