#!/usr/bin/env python3
"""Investigation map lookup/registration/update.

Canonical map:
- index: /home/fred9303/.hermes/governance/investigation/INDEX.yaml
- areas: /home/fred9303/.hermes/governance/investigation/AREAS/*.md

Layers:
- L1: INDEX.yaml + AREAS/*.md
- L2: runtime/state/investigation_facts.db
- L3: systemd timer hermes-investigation-maintenance.timer

SSOT references are declared in INDEX.yaml header.
"""
import sys
import os
import json
import re
import fcntl
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone

# Always use the canonical Hermes home for the investigation map, ignoring
# _HOME profile-local overrides. This tool reads/writes governance
# state that is shared across profiles, not profile-local data.
if Path("/home/fred9303/.hermes").exists():
    _HOME = Path("/home/fred9303/.hermes")
elif os.environ.get("HERMES_HOME"):
    _HOME = Path(os.environ["HERMES_HOME"])
    if _HOME.parent.name == "profiles":
        _HOME = _HOME.parent.parent
    elif _HOME.name == "profiles":
        _HOME = _HOME.parent
elif (Path.home() / ".hermes").exists():
    _HOME = Path.home() / ".hermes"
else:
    _HOME = Path(__file__).resolve().parents[1]

INDEX_PATH = _HOME / 'governance' / 'investigation' / 'INDEX.yaml'
AREAS_DIR = _HOME / 'governance' / 'investigation' / 'AREAS'


# ── 261230 빈틈3: 조회 4상태 (N100_BIBLE §13.2-3 · INVARIANTS §18) ─────────────────
#   FOUND / NOT_FOUND / STALE / ERROR — '검색 실패'를 '조사 이력 없음'으로 답하지 않는다.
#   · 예전: INDEX.yaml 이 통째로 없거나 교훈 색인이 깨져도 [] = '이력 없음'이었고,
#     2년 전 last_verified 도 최신처럼 통과했다(조용한 거짓 정상 → 같은 조사 반복).
#   · 지금: 출처별 실패를 errors 에 남기고, 오래된 근거는 freshness=STALE 로 표시한다.
#   · 1초 롤백: INVESTIGATION_4STATE_V1=0 → 예전 모양({'hits':[...]}, rc=0) 그대로.
STATE_ENV = "INVESTIGATION_4STATE_V1"
STALE_DAYS_ENV = "INVESTIGATION_STALE_DAYS"
FOUND, NOT_FOUND, STALE, ERROR = "FOUND", "NOT_FOUND", "STALE", "ERROR"
_ERRORS = []


def _state_on() -> bool:
    return os.environ.get(STATE_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _stale_days() -> int:
    try:
        return max(1, int(os.environ.get(STALE_DAYS_ENV, "90") or 90))
    except ValueError:
        return 90


def _note_error(source: str, exc, critical: bool = False) -> None:
    """검색 자체가 실패한 출처를 남긴다(결과 없음과 구분). 같은 실패는 1회만.

    critical=True(주 레지스트리 INDEX.yaml)면 ERROR(=rc 1)로 승격한다.
    보조 출처(교훈·결정 색인) 실패는 '부분 조회'로 STALE 에 남긴다 — 이력 없음(NOT_FOUND)은 아니다.
    """
    row = {"source": source, "critical": bool(critical),
           "error": ("%s: %s" % (type(exc).__name__, exc))[:200]
           if isinstance(exc, BaseException) else str(exc)[:200]}
    if row not in _ERRORS:
        _ERRORS.append(row)


def _freshness(hit: dict) -> dict:
    """근거의 나이 → FRESH / STALE / UNKNOWN (기준 INVESTIGATION_STALE_DAYS, 기본 90일)."""
    raw = str(hit.get("last_verified") or "").strip()[:10]
    if not raw:
        return {"freshness": "UNKNOWN", "age_days": None}
    try:
        d = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return {"freshness": "UNKNOWN", "age_days": None}
    age = (datetime.now(timezone.utc).date() - d).days
    return {"freshness": "STALE" if age > _stale_days() else "FRESH", "age_days": age}



def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_index() -> dict:
    if not INDEX_PATH.exists():
        # 261230: 레지스트리가 없다 = '조사 이력 0건'이 아니라 조회 실패다.
        if _state_on():
            _note_error('INDEX.yaml', 'missing:%s' % INDEX_PATH, critical=True)
        return {'version': '1.0', 'updated_at': _now_iso(), 'areas': {}}
    import yaml
    try:
        return yaml.safe_load(INDEX_PATH.read_text(encoding='utf-8')) or {}
    except Exception as exc:
        if _state_on():
            _note_error('INDEX.yaml', exc, critical=True)
        raise


# [DEDUP R5 2026-12-23] old shadowed _save_index (active def is L291):
# def _save_index(index: dict) -> None:
#     index['updated_at'] = _now_iso()
#     INDEX_PATH.write_text(
#         __import__('yaml').dump(index, allow_unicode=True, sort_keys=False),
#         encoding='utf-8'
#     )


def _clean_related_skills(meta: dict) -> None:
    """Remove related_skills entries that no longer exist in skills_index.json."""
    skills_index_path = _HOME / 'runtime' / 'registry' / 'skills_index.json'
    if not skills_index_path.exists():
        return
    try:
        data = json.loads(skills_index_path.read_text(encoding='utf-8'))
        valid_names = {s.get('name') for s in data.get('skills', []) if s.get('name')}
    except Exception:
        return
    rel = meta.get('related_skills')
    if not isinstance(rel, list):
        return
    cleaned = [r for r in rel if r in valid_names]
    if cleaned != rel:
        meta['related_skills'] = cleaned


def _derive_domain_from_path(rel_path: str) -> str:
    path = rel_path.lower()
    if 'governance/' in path:
        return 'governance'
    if path.startswith('libs/analysis/') or path.startswith('libs/jobs/') or 'hermes-agent/agent/' in path:
        return 'runtime'
    if 'database' in path or path.startswith('db-'):
        return 'database'
    if 'knowledge' in path or 'ocr' in path or 'youtube' in path or 'nas_learnings' in path:
        return 'knowledge'
    if 'skill' in path or 'skills' in path:
        return 'skills'
    return 'other'


def _hash_path(rel_path: str) -> str:
    import hashlib
    return hashlib.sha256(rel_path.encode('utf-8')).hexdigest()[:12]

def _search_areas(keyword_lower: str) -> list[dict]:
    try:
        index = _load_index()
    except Exception as exc:  # 261230: 깨진 INDEX.yaml 은 ERROR 로 남기고 나머지 출처는 계속 본다
        _note_error('INDEX.yaml', exc, critical=True)
        index = {'areas': {}}
    hits = []
    raw_areas = index.get('areas', {})
    if isinstance(raw_areas, dict):
        area_items = raw_areas.items()
    elif isinstance(raw_areas, list):
        area_items = []
        for item in raw_areas:
            if isinstance(item, dict):
                area_name = item.get('name', '')
                area_items.append((area_name, item))
    else:
        area_items = []
    for area_name, meta in area_items:
        path = _HOME / meta.get('path', '')
        text = ''
        if path.exists() and path.is_file():
            text = path.read_text(encoding='utf-8', errors='replace').lower()
        score = 0
        if keyword_lower in area_name.lower():
            score += 3
        for kw in meta.get('keywords', []):
            if keyword_lower in str(kw).lower():
                score += 2
        if keyword_lower in text:
            score += 1
        if score > 0:
            hits.append({
                'kind': 'area',
                'identifier': area_name,
                'score': score,
                'path': str(path),
                'status': meta.get('status'),
                'last_verified': meta.get('last_verified'),
                'domain': meta.get('domain'),
                'priority': meta.get('priority'),
                'lifecycle': meta.get('lifecycle'),
                'verification_contract': meta.get('verification_contract'),
                'canonical_for_path': bool(meta.get('canonical_for_path')),
                'duplicate_of': meta.get('duplicate_of') or None,
            })
    return hits


def _search_unindexed_area_files(keyword_lower: str, indexed_paths: set[str]) -> list[dict]:
    """Fallback-search area documents when INDEX.yaml is incomplete.

    The registry is preferred, but an incomplete registry must not make the
    canonical AREAS documents invisible to agents.  This is read-only and
    intentionally returns lower-confidence hits until the index is repaired.
    """
    hits = []
    for path in sorted(AREAS_DIR.glob('*.md')):
        rel_path = str(path.relative_to(_HOME))
        if rel_path in indexed_paths:
            continue
        text = path.read_text(encoding='utf-8', errors='replace').lower()
        stem = path.stem.lower()
        if keyword_lower not in stem and keyword_lower not in text:
            continue
        score = 2 if keyword_lower in stem else 1
        hits.append({
            'kind': 'area-file-fallback',
            'identifier': path.stem,
            'score': score,
            'path': str(path),
            'status': 'index-repair-needed',
            'last_verified': '',
            'domain': _derive_domain_from_path(rel_path),
            'priority': 'low',
            'lifecycle': 'active',
            'verification_contract': 'file-exists',
            'canonical_for_path': False,
            'duplicate_of': None,
        })
    return hits


def _search_lessons(keyword_lower: str) -> list[dict]:
    lessons_index_path = _HOME / 'governance' / 'lessons' / 'LESSON_INDEX.yaml'
    hits = []
    if not lessons_index_path.exists():
        return hits
    try:
        import yaml
        data = yaml.safe_load(lessons_index_path.read_text(encoding='utf-8')) or {}
    except Exception as exc:
        # 261230: 교훈 색인이 깨진 것을 '교훈 없음'으로 삼키지 않는다.
        if _state_on():
            _note_error('LESSON_INDEX', exc)
        return hits
    lessons = data.get('lessons', []) or []
    for lesson in lessons:
        lesson_id = lesson.get('id', '')
        title = lesson.get('title', '')
        summary = lesson.get('summary', '')
        file_name = lesson.get('file', '')
        related = lesson.get('related', []) or []
        related_text = ' '.join(str(x) for x in related)
        haystack = ' '.join([lesson_id, title, summary, file_name, related_text]).lower()
        score = 0
        if keyword_lower in title.lower():
            score += 3
        if keyword_lower in summary.lower():
            score += 2
        if keyword_lower in file_name.lower():
            score += 1
        if keyword_lower in related_text.lower():
            score += 1
        if score > 0:
            path = str(_HOME / 'governance' / 'lessons' / file_name)
            hits.append({'kind': 'lesson', 'identifier': lesson_id, 'score': score, 'path': path, 'status': str(lesson.get('status', '') or ''), 'last_verified': str(lesson.get('created', '') or '')})
    return hits


def _search_decisions(keyword_lower: str) -> list[dict]:
    decisions_dir = _HOME / 'governance' / 'decisions'
    hits = []
    if not decisions_dir.exists():
        return hits
    for path in decisions_dir.glob('TRACE-*.json'):
        text = ''
        if path.exists():
            text = path.read_text(encoding='utf-8', errors='replace').lower()
        base = path.stem
        score = 0
        if keyword_lower in base.lower():
            score += 3
        if keyword_lower in text:
            score += 1
        if score > 0:
            index_path = decisions_dir / 'INDEX.json'
            status = ''
            last_verified = ''
            if index_path.exists():
                try:
                    import yaml
                    data = yaml.safe_load(index_path.read_text(encoding='utf-8')) or {}
                    # 261230: INDEX.json 의 decisions 는 dict 일 때도 list 일 때도 있다(list 면 .get 이 터져
                    #    상태·검증일이 조용히 사라졌다). 둘 다 받는다.
                    raw = data.get('decisions', {}) if isinstance(data, dict) else {}
                    if isinstance(raw, dict):
                        meta = raw.get(base, {}) or {}
                    elif isinstance(raw, list):
                        meta = next((x for x in raw if isinstance(x, dict)
                                     and str(x.get('trace_id') or x.get('id') or '') == base), {}) or {}
                    else:
                        meta = {}
                    status = meta.get('status', '')
                    last_verified = meta.get('last_verified', '') or meta.get('updated_at', '')
                except Exception as exc:
                    # 261230: 결정 색인 상태를 못 읽은 것도 조용히 넘기지 않는다.
                    if _state_on():
                        _note_error('DECISION_INDEX', exc)
            hits.append({'kind': 'decision', 'identifier': base, 'score': score, 'path': str(path), 'status': status, 'last_verified': last_verified})
    return hits


def _search_incidents(keyword_lower: str) -> list[dict]:
    incidents_dir = _HOME / 'governance' / 'incidents'
    hits = []
    if not incidents_dir.exists():
        return hits
    for path in list(incidents_dir.glob('INCIDENT-*')) + list(incidents_dir.glob('*.md')):
        text = ''
        if path.exists():
            text = path.read_text(encoding='utf-8', errors='replace').lower()
        base = path.stem
        score = 0
        if keyword_lower in base.lower():
            score += 3
        if keyword_lower in text:
            score += 1
        if score > 0:
            hits.append({'kind': 'incident', 'identifier': base, 'score': score, 'path': str(path), 'status': '', 'last_verified': ''})
    return hits


def _normalize_areas(index: dict) -> dict:
    raw_areas = index.get('areas', {})
    if isinstance(raw_areas, dict):
        return raw_areas
    if isinstance(raw_areas, list):
        out = {}
        for item in raw_areas:
            if isinstance(item, dict):
                name = item.get('name') or item.get('identifier') or ''
                if name:
                    out[name] = item
        return out
    return {}


def _areas_to_list(areas: dict) -> list[dict]:
    out = []
    for name, meta in areas.items():
        item = dict(meta)
        item.setdefault('name', name)
        out.append(item)
    return out


def _save_index(index: dict) -> None:
    index['updated_at'] = _now_iso()
    areas = _normalize_areas(index)
    index['areas'] = _areas_to_list(areas)
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_path = INDEX_PATH.with_suffix(INDEX_PATH.suffix + '.lock')
    payload = __import__('yaml').dump(index, allow_unicode=True, sort_keys=False)
    with lock_path.open('w', encoding='utf-8') as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        if INDEX_PATH.exists():
            backup = INDEX_PATH.with_name(
                f"{INDEX_PATH.name}.bak_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
            )
            shutil.copy2(INDEX_PATH, backup)
        fd, temp_name = tempfile.mkstemp(prefix=f".{INDEX_PATH.name}.", dir=INDEX_PATH.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as temp_file:
                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_name, INDEX_PATH)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _summary() -> dict:
    index = _load_index()
    areas_dir = _HOME / 'governance' / 'investigation' / 'AREAS'
    area_files = [p.name for p in areas_dir.glob('*.md') if p.is_file()]
    missing_paths = []
    status_counts = {}
    area_items = _normalize_areas(index).items()
    for area_name, meta in area_items:
        path_str = meta.get('path', '')
        path_type = str(meta.get('path_type', '')).lower()
        if path_type in {'glob', 'directory', 'external'}:
            continue
        p = _HOME / path_str
        if not p.exists() or not p.is_file():
            missing_paths.append({'area': area_name, 'path': str(p)})
        s = meta.get('status', '') or 'empty'
        status_counts[s] = status_counts.get(s, 0) + 1
    return {
        'index_areas': len(area_items),
        'area_files': len(area_files),
        'missing_paths': missing_paths,
        'status_counts': status_counts,
    }


def validate() -> dict:
    """Validate registry coverage without changing any files."""
    canonical_statuses = {
        'discovered', 'unverified', 'active', 'verified', 'confirmed',
        'completed', 'deprecated', '폐기', '완료', '확정', '미확인',
        '진행중', '검증완료', '검증됨', '확인됨',
    }
    index = _load_index()
    areas = _normalize_areas(index)
    indexed_paths = [str(meta.get('path', '')) for meta in areas.values() if isinstance(meta, dict)]
    area_files = {str(p.relative_to(_HOME)) for p in AREAS_DIR.glob('*.md')}
    path_counts = {}
    for path in indexed_paths:
        path_counts[path] = path_counts.get(path, 0) + 1
    duplicate_paths = sorted(path for path, count in path_counts.items() if count > 1)
    missing_files = sorted(path for path in indexed_paths if path and path not in area_files and not (_HOME / path).exists())
    unindexed_files = sorted(path for path in area_files if path not in set(indexed_paths))
    invalid_status = sorted({
        str(meta.get('status'))
        for meta in areas.values()
        if isinstance(meta, dict) and not meta.get('status')
    })
    noncanonical_status = sorted({
        str(meta.get('status'))
        for meta in areas.values()
        if isinstance(meta, dict)
        and meta.get('status')
        and str(meta.get('status')) not in canonical_statuses
    })
    return {
        'ok': not duplicate_paths and not missing_files and not unindexed_files and not invalid_status,
        'indexed': len(indexed_paths),
        'area_files': len(area_files),
        'duplicate_paths': duplicate_paths,
        'missing_files': missing_files,
        'unindexed_files': unindexed_files,
        'invalid_status': invalid_status,
        'noncanonical_status': noncanonical_status,
    }


def search(keyword: str) -> list[dict]:
    """검색 결과 목록(기존 모양 유지). 상태가 필요한 호출부는 search_state() 를 쓴다."""
    return search_state(keyword)["hits"]


def search_state(keyword: str) -> dict:
    """{'state','hits','errors','stale_days'} — FOUND / NOT_FOUND / STALE / ERROR."""
    _ERRORS.clear()
    hits = _search(keyword)
    if _state_on():
        for h in hits:
            h.update(_freshness(h))
    errors = list(_ERRORS)
    fresh = [h for h in hits if h.get("freshness") == "FRESH"]
    critical = [e for e in errors if e.get("critical")]
    if critical:
        state = ERROR            # 주 레지스트리를 못 읽었다 = '이력 없음'이 아니다
    elif errors:
        state = STALE            # 보조 출처 실패 → 부분 조회(정상 결과로 팔지 않는다)
    elif hits and (fresh or not _state_on()):
        state = FOUND
    elif hits:
        state = STALE            # 히트는 있는데 최신 근거가 없다(오래됨/미확인)
    else:
        state = NOT_FOUND
    return {"state": state, "hits": hits, "errors": errors, "stale_days": _stale_days()}


def _search(keyword: str) -> list[dict]:
    keyword_lower = keyword.strip().lower()
    terms = []
    for term in re.findall(r"[가-힣A-Za-z0-9_-]{2,}", keyword_lower):
        if term not in terms:
            terms.append(term)
    if not terms:
        terms = [keyword_lower]
    hits = []
    # Search each meaningful term, then merge identical documents. This makes
    # natural requests such as "뉴스 파이프라인" useful without requiring
    # callers to know the map's exact keyword spelling.
    matches_by_term = {}
    for term in terms:
        matches_by_term[term] = _search_areas(term)
        hits.extend(matches_by_term[term])
    try:
        index = _load_index()
    except Exception as exc:  # 261230: 깨진 INDEX.yaml 은 ERROR 로 남기고, AREAS 낱장 조회는 계속한다
        _note_error('INDEX.yaml', exc, critical=True)
        index = {'areas': {}}
    indexed_paths = {
        str(meta.get('path', ''))
        for meta in _normalize_areas(index).values()
        if isinstance(meta, dict)
    }
    indexed_count = len(indexed_paths)
    area_file_count = len(list(AREAS_DIR.glob('*.md')))
    if indexed_count < area_file_count:
        for term in terms:
            hits.extend(_search_unindexed_area_files(term, indexed_paths))
    for term in terms:
        other_matches = (_search_lessons(term) + _search_decisions(term) + _search_incidents(term))
        matches_by_term[term].extend(other_matches)
        hits.extend(other_matches)
    hits = _dedup_hits(hits)
    # Deprecated records are historical evidence, not default guidance.
    # Keep them available in the registry but exclude them from normal lookup.
    hits = [h for h in hits if str(h.get('status', '')).lower() not in {'deprecated', '폐기', 'expired', '만료됨'}]
    status_rank = {
        'confirmed': 5, '확정': 5, '확인됨': 5,
        'verified': 4, '검증됨': 4, '검증완료': 4,
        'completed': 3, '완료': 3,
        'active': 2, '진행중': 2, 'discovered': 1, '발견됨': 1,
        'unverified': 0, '미확인': 0,
    }

    def rank(hit: dict) -> tuple:
        status = str(hit.get('status', '')).lower()
        priority = {'high': 2, 'medium': 1, 'low': 0}.get(str(hit.get('priority', '')).lower(), 0)
        verified = str(hit.get('last_verified', '') or '')
        return (
            int(hit.get('score', 0)),
            status_rank.get(status, 0),
            priority,
            int(bool(hit.get('canonical_for_path'))),
            verified,
        )

    # Add a small intersection bonus when the same result matches multiple
    # query terms. The lookup remains local and bounded; no extra model call.
    term_hits = {}
    for term in terms:
        for hit in matches_by_term[term]:
            key = (hit.get('kind'), hit.get('identifier'), hit.get('path'))
            term_hits.setdefault(key, set()).add(term)
    for hit in hits:
        key = (hit.get('kind'), hit.get('identifier'), hit.get('path'))
        hit['term_match_count'] = len(term_hits.get(key, set()))
        hit['score'] = int(hit.get('score', 0)) + max(0, hit['term_match_count'] - 1)
    hits.sort(key=rank, reverse=True)
    return hits


def _dedup_hits(hits: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for hit in hits:
        key = (hit.get('kind'), hit.get('identifier'), hit.get('path'))
        if key in seen:
            continue
        seen.add(key)
        unique.append(hit)
    return unique


def _normalize_status(value: str) -> str:
    mapping = {
        '미확인': 'unverified',
        '확인': 'confirmed',
        '확인필요': 'verified',
        '확정': 'confirmed',
        '완료': 'completed',
        '폐기': 'deprecated',
        '발견됨': 'discovered',
        '문제': 'active',
        '실패': 'active',
        '검증완료': 'verified',
        '미확인-조사필요': 'unverified',
        '만료됨': 'expired',
    }
    return mapping.get(value, value)


def register(area: str, title: str, path: str, status: str, last_verified: str, keywords: list[str] | None = None, source_session: str = "", source_file: str = "", source_line: str = "", related_skills: list[str] | None = None) -> dict:
    status = _normalize_status(status)
    index = _load_index()
    rel_path = path
    if Path(path).is_absolute() and str(Path(path)).startswith(str(_HOME)):
        rel_path = str(Path(path).relative_to(_HOME))
    path_obj = _HOME / rel_path
    path_exists = path_obj.exists()
    is_dir = path_exists and path_obj.is_dir()
    path_type = "directory" if is_dir else ("file" if path_exists else "external")
    domain = _derive_domain_from_path(rel_path)
    priority = "high" if status in {"미확인", "문제", "발견됨"} else "medium"
    verification_contract = "directory-exists" if is_dir else ("file-exists" if path_exists else "runtime-proof-unavailable")
    meta = {
        'title': title,
        'path': rel_path,
        'path_type': path_type,
        'status': status,
        'last_verified': last_verified,
        'currently_valid': True,
        'lifecycle': 'active',
        'domain': domain,
        'priority': priority,
        'verification_contract': verification_contract,
        'keywords': keywords or [area],
        'source_session': source_session,
        'source_file': source_file,
        'source_line': source_line,
        'related_skills': related_skills or [],
        'canonical_for_path': True,
        'dedupe_action': 'canonical',
        'path_stable_id': _hash_path(rel_path),
    }
    # Reconcile canonical/duplicate for this path
    existing = _normalize_areas(index)
    same_path = [name for name, m in existing.items() if m.get('path') == rel_path and name != area]
    if same_path:
        canonical_name = sorted(same_path + [area])[0]
        if area == canonical_name:
            meta['canonical_for_path'] = True
            meta['duplicate_of'] = None
            meta['dedupe_action'] = 'canonical'
        else:
            meta['canonical_for_path'] = False
            meta['duplicate_of'] = canonical_name
            meta['dedupe_action'] = 'merge-into-canonical'
    existing[area] = meta
    index['areas'] = _areas_to_list(existing)
    _clean_related_skills(meta)
    _save_index(index)
    return {'ok': True, 'area': area}


def update(area: str, **fields) -> dict:
    index = _load_index()
    area_meta = _normalize_areas(index).get(area)
    if not area_meta:
        return {'ok': False, 'error': f'area not found: {area}'}
    if 'status' in fields:
        fields['status'] = _normalize_status(fields['status'])
    area_meta.update(fields)
    _clean_related_skills(area_meta)
    _save_index(index)
    return {'ok': True, 'area': area, 'updated': fields}


def expire(area: str) -> dict:
    return update(area, currently_valid=False, status='만료됨')


def _safe(d):
    if isinstance(d, dict):
        return {k: _safe(v) for k, v in d.items()}
    if isinstance(d, list):
        return [_safe(v) for v in d]
    if hasattr(d, 'isoformat'):
        return d.isoformat()
    return d


def main() -> int:
    if len(sys.argv) < 2:
        print('usage: investigation_lookup.py search|register|update|expire ...', file=sys.stderr)
        return 2
    cmd = sys.argv[1]
    if cmd == 'search' and len(sys.argv) >= 3:
        res = search_state(sys.argv[2])
        if not _state_on():
            print(__import__('json').dumps(_safe({'hits': res['hits']}), ensure_ascii=False))
            return 0
        # 261230: ERROR 는 rc=1 — '이력 없음(rc=0)'으로 보고하지 않는다.
        print(__import__('json').dumps(_safe({'state': res['state'], 'hits': res['hits'],
                                              'errors': res['errors'], 'stale_days': res['stale_days']}),
                                        ensure_ascii=False))
        return 1 if res['state'] == ERROR else 0
    if cmd == 'register' and len(sys.argv) >= 7:
      keywords = []
      extra = {}
      for item in sys.argv[7:]:
        if '=' in item:
          k, v = item.split('=', 1)
          extra[k] = v
        else:
          keywords.append(item)
      print(__import__('json').dumps(register(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6], keywords, **extra), ensure_ascii=False))
      return 0
    if cmd == 'update' and len(sys.argv) >= 3:
      fields = {}
      for item in sys.argv[3:]:
        if '=' in item:
          k, v = item.split('=', 1)
          fields[k] = v
      print(__import__('json').dumps(update(sys.argv[2], **fields), ensure_ascii=False))
      return 0
    if cmd == 'expire' and len(sys.argv) >= 3:
        print(__import__('json').dumps(expire(sys.argv[2]), ensure_ascii=False))
        return 0
    if cmd == 'summary':
        print(__import__('json').dumps(_safe(_summary()), ensure_ascii=False))
        return 0
    if cmd == 'validate':
        result = validate()
        print(__import__('json').dumps(_safe(result), ensure_ascii=False))
        return 0 if result['ok'] else 1
    print('unknown command', file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
