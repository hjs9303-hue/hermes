#!/usr/bin/env python3
"""Canonical Knowledge Registry v1.1.

정본: /home/fred9303/.hermes/runtime/registry/knowledge_registry.json
역할: 전체 Knowledge Object 인덱스 단일 진실원.
"""
from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
from datetime import datetime
from typing import Optional

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

try:
    from knowledge_base.knowledge_object import KnowledgeObject, KnowledgeObjectType, RelationshipType
except Exception:  # 실행 환경 보강 시 import 실패 허용
    KnowledgeObject = None

CANONICAL_REGISTRY = HERMES_HOME / "runtime/registry/knowledge_registry.json"
BACKUP_DIR = HERMES_HOME / "archive/knowledge_registry_backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


class CanonicalRegistry:
    def __init__(self, path: Path = CANONICAL_REGISTRY):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return {
                'schema_version': 'knowledge_registry.v1',
                'object_schema_version': '1.1',
                'canonical_path': str(self.path),
                'created_at': datetime.now().isoformat(),
                'updated_at': datetime.now().isoformat(),
                'objects': {},          # id -> object dict
                'content_hashes': {},   # content_hash -> id
                'doc_index': {},        # source_path -> [id]
                'stats': {
                    'total_objects': 0,
                    'by_source_type': {},
                    'duplicate_count': 0,
                    'related_count': 0,
                }
            }
        return json.loads(self.path.read_text(encoding='utf-8'))

    def _save(self, backup: bool = True):
        self.data['updated_at'] = datetime.now().isoformat()
        if backup and self.path.exists():
            ts = datetime.now().strftime('%Y%m%d-%H%M%S')
            (BACKUP_DIR / f'knowledge_registry_{ts}.json').write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8'
            )
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')

    def _uniq_id(self, obj: dict) -> str:
        if obj.get('id'):
            return obj['id']
        raw = f"{obj.get('title','')}:{obj.get('content','')[:100]}:{obj.get('source',{}).get('path','')}"
        return 'KO-' + hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _normalize_content(self, content: str) -> str:
        return '\n'.join(line.strip() for line in content.splitlines() if line.strip())

    def _content_hash(self, obj: dict) -> str:
        content = obj.get('content', '')
        normalized = self._normalize_content(content)
        return hashlib.sha256(normalized.encode()).hexdigest()

    def register(self, obj: dict) -> dict:
        obj = dict(obj)
        obj.setdefault('schema_version', '1.1')
        obj['id'] = self._uniq_id(obj)
        source = obj.get('source') or {}
        source_path = source.get('path', '')
        if not source and source_path:
            obj['source'] = {'path': source_path}

        if not obj.get('content_hash'):
            obj['content_hash'] = self._content_hash(obj)
        if not obj.get('created_at'):
            obj['created_at'] = datetime.now().isoformat()
        obj['updated_at'] = datetime.now().isoformat()

        existing = self.data['objects'].get(obj['id'])
        if existing and existing.get('content_hash') == obj.get('content_hash'):
            # exact duplicate
            return {'status': 'duplicate', 'id': obj['id'], 'existing_id': obj['id']}

        # relation check
        relation = 'new'
        related_target = None
        ch = obj.get('content_hash')
        if ch and ch in self.data.get('content_hashes', {}):
            relation = 'duplicate'
            related_target = self.data['content_hashes'][ch]
        else:
            for eid, eobj in self.data['objects'].items():
                if eobj.get('content_hash') and obj.get('content_hash') and eobj['content_hash'] == obj['content_hash']:
                    relation = 'duplicate'
                    related_target = eid
                    break

        obj['relation_status'] = relation
        if relation == 'duplicate' and related_target:
            obj.setdefault('links', [])
            obj['links'].append({'target_id': related_target, 'relation': 'same_as', 'weight': 1.0})
            self.data['stats']['duplicate_count'] += 1
        elif relation == 'related':
            self.data['stats']['related_count'] += 1

        # update indices
        self.data['objects'][obj['id']] = obj
        if ch:
            self.data.setdefault('content_hashes', {})[ch] = obj['id']
        if source_path:
            self.data.setdefault('doc_index', {}).setdefault(source_path, [])
            if obj['id'] not in self.data['doc_index'][source_path]:
                self.data['doc_index'][source_path].append(obj['id'])

        st = self.data['stats']
        st['total_objects'] = len(self.data['objects'])
        src_type = (source.get('source_type') or 'unknown')
        st['by_source_type'][src_type] = st['by_source_type'].get(src_type, 0) + 1

        self._save(backup=True)
        return {'status': relation, 'id': obj['id'], 'schema_version': obj['schema_version']}

    def get(self, obj_id: str) -> Optional[dict]:
        return self.data.get('objects', {}).get(obj_id)

    def search(self, source_path: str = '', tag: str = '', q: str = ''):
        objects = list(self.data.get('objects', {}).values())
        if source_path:
            ids = set(self.data.get('doc_index', {}).get(source_path, []))
            objects = [o for o in objects if o.get('id') in ids]
        if tag:
            objects = [o for o in objects if tag in o.get('tags', [])]
        if q:
            ql = q.lower()
            objects = [o for o in objects if ql in (o.get('title','') + o.get('content','')).lower()]
        return objects

    def health(self) -> dict:
        st = self.data.get('stats', {})
        return {
            'canonical_path': str(self.path),
            'exists': self.path.exists(),
            'total_objects': st.get('total_objects', 0),
            'duplicate_count': st.get('duplicate_count', 0),
            'related_count': st.get('related_count', 0),
            'by_source_type': st.get('by_source_type', {}),
            'object_schema_version': self.data.get('object_schema_version', '1.0'),
            'updated_at': self.data.get('updated_at'),
        }


def main():
    import sys
    registry = CanonicalRegistry()
    if len(sys.argv) > 1 and sys.argv[1] == 'health':
        sys.exit(emit(registry.health()))
    else:
        sys.exit(emit(registry.health()))


if __name__ == '__main__':
    main()
