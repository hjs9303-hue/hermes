#!/usr/bin/env python3
"""duplicate detector v1: 이름/내용 기반 중복 후보 생성 (자동 병합 금지)."""
from __future__ import annotations

import re, hashlib
from pathlib import Path
from typing import Any
from difflib import SequenceMatcher

from knowledge_base.knowledge_object import KnowledgeObject


# 약어 후보 패턴: 영어 약어 + 한국어 전체명이 같은 문서 내 공존할 수 있음
_ABBREV_PATTERNS = re.compile(r'\b([A-Z]{2,})\b')


def _normalize_name(name: str) -> str:
    if not name:
        return ""
    s = name.strip().lower()
    s = re.sub(r'[\s\-_/]+', '', s)
    s = re.sub(r'[^\uac00-\ud7a3a-z0-9]', '', s)
    return s


def _content_hash(text: str) -> str:
    if not text:
        return ""
    normalized = '\n'.join(line.strip() for line in text.splitlines() if line.strip())
    return hashlib.sha256(normalized.encode()).hexdigest()


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def find_duplicates(objects: list[dict], name_threshold: float = 0.88, content_threshold: float = 0.85) -> list[dict]:
    """Knowledge object dict 리스트에서 중복 후보를 생성한다.
    - status는 항상 'candidate' (자동 병합하지 않음)
    """
    seen: set[str] = set()
    candidates: list[dict] = []

    # 1) 정확히 같은 이름
    name_groups: dict[str, list[int]] = {}
    for i, obj in enumerate(objects):
        key = _normalize_name(obj.get('title', '') or obj.get('name', ''))
        if not key:
            continue
        name_groups.setdefault(key, []).append(i)

    for key, idxs in name_groups.items():
        if len(idxs) < 2:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i1, i2 = idxs[a], idxs[b]
                pair = (min(i1, i2), max(i1, i2))
                if pair in seen:
                    continue
                seen.add(pair)
                candidates.append({
                    'concept_a': _short(obj := objects[i1]),
                    'concept_b': _short(obj := objects[i2]),
                    'similarity_score': 1.0,
                    'match_reason': 'same_name',
                    'status': 'candidate',
                    'name_norm': key,
                })

    # 2) 유사 이름
    titles = [(i, _normalize_name(obj.get('title', '') or obj.get('name', ''))) for i, obj in enumerate(objects)]
    for i, (idx_a, na) in enumerate(titles):
        if not na:
            continue
        for j, (idx_b, nb) in enumerate(titles[i + 1:], i + 1):
            if not nb:
                continue
            pair = (min(idx_a, idx_b), max(idx_a, idx_b))
            if pair in seen:
                continue
            score = _similarity(na, nb)
            if score >= name_threshold:
                seen.add(pair)
                candidates.append({
                    'concept_a': _short(objects[idx_a]),
                    'concept_b': _short(objects[idx_b]),
                    'similarity_score': round(score, 4),
                    'match_reason': 'similar_name',
                    'status': 'candidate',
                    'name_norm_a': na,
                    'name_norm_b': nb,
                })

    # 3) 내용 해시 정확 일치
    hash_groups: dict[str, list[int]] = {}
    for i, obj in enumerate(objects):
        ch = _content_hash(obj.get('content', '') or obj.get('name', ''))
        if ch:
            hash_groups.setdefault(ch, []).append(i)
    for idxs in hash_groups.values():
        if len(idxs) < 2:
            continue
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                i1, i2 = idxs[a], idxs[b]
                pair = (min(i1, i2), max(i1, i2))
                if pair in seen:
                    continue
                seen.add(pair)
                candidates.append({
                    'concept_a': _short(objects[i1]),
                    'concept_b': _short(objects[i2]),
                    'similarity_score': 1.0,
                    'match_reason': 'same_content_hash',
                    'status': 'candidate',
                })

    # 4) 간단한 내용 유사도 (긴 텍스트만)
    for i, obj in enumerate(objects):
        ci = _normalize_name(obj.get('content', '') or obj.get('name', ''))
        if len(ci) < 20:
            continue
        for j, obj2 in enumerate(objects[i + 1:], i + 1):
            cj = _normalize_name(obj2.get('content', '') or obj2.get('name', ''))
            if len(cj) < 20:
                continue
            pair = (min(i, j), max(i, j))
            if pair in seen:
                continue
            score = _similarity(ci, cj)
            if score >= content_threshold:
                seen.add(pair)
                candidates.append({
                    'concept_a': _short(obj),
                    'concept_b': _short(obj2),
                    'similarity_score': round(score, 4),
                    'match_reason': 'similar_content',
                    'status': 'candidate',
                })

    return candidates


def _short(obj: dict) -> dict:
    return {
        'id': obj.get('id', ''),
        'title': obj.get('title', ''),
        'name': obj.get('name', ''),
        'obj_type': obj.get('obj_type', ''),
        'source_type': (obj.get('source') or {}).get('source_type', ''),
        'source_path': (obj.get('source') or {}).get('path', ''),
    }
