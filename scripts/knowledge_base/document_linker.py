#!/usr/bin/env python3
"""document linker v1: 개념/태그/출처 기반 관계 후보 생성 (자동 확정 금지)."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path
from typing import Any
from knowledge_base.knowledge_object import KnowledgeObject


def _get(obj: dict, *keys: str) -> Any:
    """dict에서 여러 키를 순서대로 탐색."""
    for k in keys:
        if k in obj and obj[k]:
            return obj[k]
    return None


def _doc_id(obj: dict) -> str:
    src = obj.get('source') or {}
    if isinstance(src, dict):
        return src.get('doc_id', '') or ''
    return ''


def _page(obj: dict) -> str:
    src = obj.get('source') or {}
    if isinstance(src, dict):
        return src.get('page_range', '') or ''
    return ''


def _page_num(p: str) -> int | None:
    if not p:
        return None
    m = ''.join(ch for ch in str(p) if ch.isdigit())
    return int(m) if m else None


def _title(obj: dict) -> str:
    return (_get(obj, 'title') or _get(obj, 'name') or '').strip().lower()


def _norm_text(s: str) -> str:
    return ' '.join(str(s).split()).lower()


def _relation_id(a: str, b: str, rel_type: str) -> str:
    key = f"{min(a,b)}::{max(a,b)}::{rel_type}"
    return 'REL-' + hashlib.sha256(key.encode()).hexdigest()[:12]


def build_links(objects: list[dict]) -> list[dict]:
    """Knowledge object dict 리스트에서 관계 후보를 생성한다.
    - 자동 병합/확정하지 않고 relation type='candidate'로 저장.
    """
    by_id = {o.get('id', ''): o for o in objects if o.get('id')}
    ids = list(by_id.keys())
    links: list[dict] = []
    seen_links: set[str] = set()

    def _add(src_id: str, tgt_id: str, rel_type: str, confidence: float, source: str, reason: str):
        if src_id == tgt_id:
            return
        key = f"{min(src_id,tgt_id)}::{max(src_id,tgt_id)}::{rel_type}"
        if key in seen_links:
            return
        seen_links.add(key)
        links.append({
            'relation_id': _relation_id(src_id, tgt_id, rel_type),
            'source_id': src_id,
            'target_id': tgt_id,
            'relation': rel_type,
            'confidence': round(confidence, 4),
            'source': source,
            'status': 'candidate',
            'reason': reason,
        })

    # 1) 동일 개념명 공유 → related
    concept_docs: dict[str, list[str]] = defaultdict(list)
    concept_objs: dict[str, dict] = {}
    for o in objects:
        t = _title(o)
        if not t:
            continue
        concept_docs[t].append(o.get('id', ''))
        concept_objs[t] = o

    for t, oids in concept_docs.items():
        doc_ids = {_doc_id(by_id.get(oid, {})) for oid in oids if oid}
        if len(doc_ids) >= 2:
            # 서로 다른 문서에 등장한 concept끼리 연결
            for i in range(len(oids)):
                for j in range(i + 1, len(oids)):
                    o1 = by_id.get(oids[i], {})
                    o2 = by_id.get(oids[j], {})
                    if _doc_id(o1) != _doc_id(o2):
                        _add(oids[i], oids[j], 'related', 0.95, 'shared_concept', f"shared_concept::{t}")

    # 2) 태그 교집량 → related candidate
    tag_to_ids: dict[str, list[str]] = defaultdict(list)
    for o in objects:
        for tag in (o.get('tags', []) or []):
            tag_to_ids[str(tag).lower()].append(o.get('id', ''))
    tag_scores: dict[str, float] = defaultdict(float)
    tag_pairs: dict[str, str] = {}
    for tag, oids in tag_to_ids.items():
        if len(oids) < 2:
            continue
        for i in range(len(oids)):
            for j in range(i + 1, len(oids)):
                pair = f"{min(oids[i], oids[j])}::{max(oids[i], oids[j])}"
                tag_scores[pair] += 1
                tag_pairs[pair] = tag
    for pair, score in tag_scores.items():
        a, b = pair.split('::')
        conf = min(score / 5.0, 1.0)
        if conf >= 0.2:
            _add(a, b, 'related', conf, 'tag_overlap', f"tag::{tag_pairs[pair]}")

    # 3) 출처 proximity (같은 페이지 또는 인접 페이지)
    page_map: dict[str, list[str]] = defaultdict(list)
    for o in objects:
        did = _doc_id(o)
        pg = _page(o)
        if did and pg:
            page_map[f"{did}::{pg}"].append(o.get('id', ''))
    for o in objects:
        did = _doc_id(o)
        pg = _page(o)
        oid = o.get('id', '')
        if not did or not pg or not oid:
            continue
        pn = _page_num(pg)
        for delta in (-1, 0, 1):
            if delta == 0:
                continue
            if pn is None:
                continue
            near = page_map.get(f"{did}::{pn + delta}", [])
            for nid in near:
                if nid != oid:
                    _add(oid, nid, 'expands', 0.6, 'page_proximity', f"page::{pg}->{pn+delta}")

    # 같은 페이지 보너스 (약한 related)
    for o in objects:
        did = _doc_id(o)
        pg = _page(o)
        oid = o.get('id', '')
        if not did or not pg or not oid:
            continue
        same = [x for x in page_map.get(f"{did}::{pg}", []) if x != oid]
        for nid in same:
            _add(oid, nid, 'related', 0.7, 'same_page', f"page::{pg}")

    # 4) concept 공유 + 같은 문서 → prerequisite candidate
    for t, oids in concept_docs.items():
        if len(oids) < 2:
            continue
        same_doc_pairs: list[tuple[str, str]] = []
        for i in range(len(oids)):
            for j in range(i + 1, len(oids)):
                o1 = by_id.get(oids[i], {})
                o2 = by_id.get(oids[j], {})
                if _doc_id(o1) == _doc_id(o2) and _doc_id(o1):
                    same_doc_pairs.append((oids[i], oids[j]))
        if len(same_doc_pairs) >= 2:
            for a, b in same_doc_pairs:
                _add(a, b, 'prerequisite', 0.5, 'same_concept_same_doc', f"concept_order::{t}")

    links.sort(key=lambda x: (-x['confidence'], x['source_id']))
    return links


def attach_links(registry_path: Path | str, links: list[dict]) -> dict:
    """relationship 후보를 registry에 직접 반영 (candidate만 추가)."""
    if isinstance(registry_path, str):
        registry_path = Path(registry_path)
    import json
    data = json.loads(registry_path.read_text(encoding='utf-8'))
    objects = data.setdefault('objects', {})
    for oid, obj in objects.items():
        obj.setdefault('relations', {})
        obj.setdefault('links', [])

    added = 0
    for link in links:
        a = objects.get(link['source_id'])
        b = objects.get(link['target_id'])
        if not a or not b:
            continue
        # 양방향 반영
        for src_id, tgt_id in [(link['source_id'], link['target_id']), (link['target_id'], link['source_id'])]:
            obj = objects[src_id]
            rels = obj.setdefault('relations', {})
            bucket = rels.setdefault(link['relation'], [])
            if tgt_id not in bucket:
                bucket.append(tgt_id)
            # links 리스트
            links_list = obj.setdefault('links', [])
            if not any(l.get('target_id') == tgt_id and l.get('relation') == link['relation'] for l in links_list):
                links_list.append({
                    'target_id': tgt_id,
                    'relation': link['relation'],
                    'weight': link['confidence'],
                    'source': 'auto_candidate',
                    'status': 'candidate',
                    'reason': link['reason'],
                })
            added += 1

    registry_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'status': 'ok', 'added_relations': added, 'candidate_count': len(links)}
