"""Chapter-level evidence binding and publication contract for Book 2.0."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

from scripts.knowledge_base.book.evidence_snapshot import EvidenceSnapshot


DEFAULT_CHAPTER_CACHE = Path(__file__).parents[3] / "runtime" / "cache" / "book_chapters"


def bind_chapter_evidence(coverage: dict[str, Any], snapshot: EvidenceSnapshot) -> dict[str, Any]:
    """Replace mutable URLs with immutable snapshot card IDs for each chapter."""
    by_url = {card.url: card.card_id for card in snapshot.cards}
    bound = dict(coverage)
    chapters: list[dict[str, Any]] = []
    for raw in coverage.get("chapters", []) if isinstance(coverage.get("chapters"), list) else []:
        if not isinstance(raw, dict):
            continue
        row = dict(raw)
        row["evidence_cards"] = [
            by_url[url] for url in row.get("evidence_urls", [])
            if url in by_url
        ]
        row.pop("evidence_urls", None)
        chapters.append(row)
    bound["chapters"] = chapters
    return bound


@dataclass(frozen=True)
class ChapterValidation:
    passed: bool
    errors: tuple[str, ...]
    repairable_errors: tuple[str, ...] = ()
    source_errors: tuple[str, ...] = ()



def chapter_duplicate_errors(unit, prior_units):
    """Detect recycled argument and explanation, independent of headings/citations."""
    from difflib import SequenceMatcher
    errors = []
    for prior in prior_units:
        duplicates = []
        for field in ("reasoning", "explanation"):
            left = re.sub(r"[^0-9A-Za-z가-힣]", "", str(unit.get(field) or "").casefold())
            right = re.sub(r"[^0-9A-Za-z가-힣]", "", str(prior.get(field) or "").casefold())
            duplicates.append(min(len(left), len(right)) >= 120 and SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.9)
        if all(duplicates):
            errors.append(f"{unit.get('chapter_index')}장 논리·해설이 {prior.get('chapter_index')}장과 중복됨")
    return errors


def validate_chapter_units(units: object, coverage: dict[str, Any]) -> ChapterValidation:
    """Require each published unit to teach one evidenced, actual chapter."""
    rows = [row for row in units if isinstance(row, dict)] if isinstance(units, list) else []
    coverage_rows = {
        int(row.get("index")): row for row in coverage.get("chapters", [])
        if isinstance(row, dict) and str(row.get("index", "")).isdigit()
    }
    errors: list[str] = []
    repairable: list[str] = []
    source_errors: list[str] = []
    seen: set[int] = set()
    required = ("problem", "reasoning", "explanation", "limitations", "application", "connection", "review_question")
    for position, unit in enumerate(rows):
        duplicates = chapter_duplicate_errors(unit, rows[:position])
        errors.extend(duplicates)
        repairable.extend(duplicates)
        try:
            index = int(unit.get("chapter_index"))
        except (TypeError, ValueError):
            errors.append("장 번호가 없는 학습 단위")
            continue
        if index in seen:
            errors.append(f"{index}장 학습 단위 중복")
        seen.add(index)
        source = coverage_rows.get(index)
        if not source or source.get("status") not in {"chapter_grounded", "chapter_synthesized"}:
            errors.append(f"{index}장은 직접 또는 교차확인 근거가 없어 장별 해설로 발행할 수 없음")
            source_errors.append(errors[-1])
            continue
        allowed_cards = set(source.get("evidence_cards") or [])
        cited_cards = set(str(card) for card in unit.get("source_cards", []) if str(card))
        if not cited_cards or not cited_cards <= allowed_cards:
            errors.append(f"{index}장 근거 카드가 장별 근거 지도와 불일치")
        for field in required:
            if len(str(unit.get(field) or "").strip()) < 30:
                errors.append(f"{index}장 {field} 설명 부족")
                repairable.append(errors[-1])
        actual_cases = unit.get("actual_cases") if isinstance(unit.get("actual_cases"), list) else []
        if not actual_cases:
            errors.append(f"{index}장 실제 사례가 확인되지 않음")
            source_errors.append(errors[-1])
        elif any(
            not isinstance(case, dict)
            or not str(case.get("case") or "").strip()
            or not set(str(card) for card in case.get("source_cards", []) if str(card)) <= allowed_cards
            or not case.get("source_cards")
            for case in actual_cases
        ):
            errors.append(f"{index}장 실제 사례와 근거 카드 연결이 불완전")
        if unit.get("educational_example") and not unit.get("educational_example_is_ai"):
            errors.append(f"{index}장 교육용 가상 사례 표시 누락")
    grounded_indices = {
        index for index, row in coverage_rows.items()
        if row.get("status") in {"chapter_grounded", "chapter_synthesized"}
    }
    exclusions = coverage.get("publication_exclusions") or {}
    excluded = {int(key) for key, reason in exclusions.items() if str(key).isdigit() and str(reason).strip()}
    if excluded and coverage.get("release_scope") != "partial_textbook":
        errors.append("제외 장이 있는 교재는 부분 범위로만 발행 가능")
    if excluded & seen:
        errors.append("제외한 장의 본문이 발행 결과에 포함됨")
    missing = sorted(grounded_indices - seen - excluded)
    if missing:
        errors.append("직접 근거가 있지만 학습 단위가 없는 장: " + ", ".join(map(str, missing)))
    return ChapterValidation(not errors, tuple(errors), tuple(repairable), tuple(source_errors))


def partial_publication_plan(coverage, units, failures):
    """Retain useful verified chapters without disguising technical or citation failures."""
    if len(units) < 2 or not failures or any(item.get("kind") not in {"NEEDS_SOURCE", "NEEDS_REVISION"} for item in failures):
        return None
    plan = dict(coverage)
    plan["release_scope"] = "partial_textbook"
    plan["publication_exclusions"] = {
        str(item["chapter_index"]): "; ".join(item.get("errors") or ["장 설명 보완 필요"])
        for item in failures
    }
    return plan if validate_chapter_units(units, plan).passed else None


def _cache_path(book_key: str, cache_root: Path | None = None) -> Path:
    normalized = re.sub(r"\s+", " ", str(book_key or "").strip().casefold())
    name = sha256(normalized.encode("utf-8")).hexdigest()[:24] + ".json"
    return (cache_root or DEFAULT_CHAPTER_CACHE) / name


def chapter_fingerprint(row: dict[str, Any], snapshot: EvidenceSnapshot) -> str:
    """Fingerprint a cached unit against evidence that can change its claims.

    A grounded unit is already validated from its primary A/B card. Adding a
    supplemental explainer must not force a rewrite of that valid prose.
    Synthesized C-tier units still depend on their complete evidence set.
    """
    digests = {card.card_id: card.digest for card in snapshot.cards}
    card_ids = list(row.get("evidence_cards", []))
    if row.get("status") == "chapter_grounded":
        card_ids = card_ids[:1]
    payload = {
        "contract_version": 4,  # chapter connection and A/B/C evidence contract
        "index": row.get("index"),
        "title": row.get("title"),
        "status": row.get("status"),
        "cards": [(card_id, digests.get(card_id, "")) for card_id in card_ids],
    }
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def chapter_evidence_fingerprint(row: dict[str, Any], snapshot: EvidenceSnapshot) -> str:
    """Fingerprint every permitted card so new evidence reopens failed drafts."""
    digests = {card.card_id: card.digest for card in snapshot.cards}
    payload = {
        "contract_version": 5,  # fair per-card, title-term-focused writer context
        "index": row.get("index"),
        "title": row.get("title"),
        "status": row.get("status"),
        "cards": [
            (card_id, digests.get(card_id, ""))
            for card_id in row.get("evidence_cards", [])
        ],
    }
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _public_card_manifest(row: dict[str, Any], snapshot: EvidenceSnapshot) -> dict[str, dict[str, str]]:
    """Keep durable source identity alongside a cached public chapter.

    Transcript cleanup and search ordering often change a card digest even
    when the same public source remains.  A book edition is immutable, so
    that cosmetic churn must not repay the full chapter-writing cost.  Reader
    supplied material is intentionally excluded: any change to it requires a
    fresh validation.
    """
    by_id = {card.card_id: card for card in snapshot.cards}
    manifest: dict[str, dict[str, str]] = {}
    for card_id in row.get("evidence_cards", []):
        card = by_id.get(str(card_id))
        if card and card.role != "user_material":
            manifest[str(card_id)] = {"url": card.url, "role": card.role, "digest": card.digest}
    return manifest


def _rebind_compatible_public_unit(entry: dict[str, Any], unit: dict[str, Any], row: dict[str, Any], snapshot: EvidenceSnapshot) -> dict[str, Any] | None:
    """Accept a validated chapter when only its public-source wording moved.

    New or changed reader-provided text never uses this path.  New cache
    entries compare source URLs; the narrow legacy fallback supports the
    already validated cache format until it is rewritten with a manifest.
    """
    cited = {str(card_id) for card_id in unit.get("source_cards", []) if str(card_id)}
    if not cited:
        return None
    current_by_id = {card.card_id: card for card in snapshot.cards}
    stored = entry.get("public_evidence")
    if isinstance(stored, dict) and stored:
        current_sources = {
            (card.url, card.role): card.card_id
            for card in snapshot.cards if card.role != "user_material"
        }
        replacement = {}
        for card_id in cited:
            source = stored.get(card_id)
            if not isinstance(source, dict):
                return None
            current_id = current_sources.get((str(source.get("url") or ""), str(source.get("role") or "")))
            if not current_id:
                return None
            replacement[card_id] = current_id
        rebound = json.loads(json.dumps(unit, ensure_ascii=False))
        rebound["source_cards"] = [replacement.get(str(card_id), str(card_id)) for card_id in unit.get("source_cards", [])]
        for case in rebound.get("actual_cases", []):
            if isinstance(case, dict):
                case["source_cards"] = [replacement.get(str(card_id), str(card_id)) for card_id in case.get("source_cards", [])]
        return rebound if validate_chapter_units([rebound], {"chapters": [row]}).passed else None
    # Legacy entries have no durable URL manifest.  Their card references are
    # still checked against the current chapter map and may only be reused for
    # public evidence; the next successful save writes the stronger manifest.
    if any(current_by_id.get(card_id) is None or current_by_id[card_id].role == "user_material" for card_id in cited):
        return None
    return unit if cited <= set(str(card_id) for card_id in row.get("evidence_cards", [])) and validate_chapter_units([unit], {"chapters": [row]}).passed else None


def rebind_verified_public_units(
    units: object,
    previous_coverage: object,
    previous_manifest: object,
    coverage: dict[str, Any],
    snapshot: EvidenceSnapshot,
) -> list[dict[str, Any]]:
    """Rebind an older, already-published report to the current public cards.

    Reports created before the chapter cache stored durable source URLs only in
    their report metadata.  This bridge consumes that validated metadata once
    and immediately writes the modern cache format.  It never accepts reader
    material and requires chapter identity, status, and every cited public
    source to remain the same.
    """
    if not isinstance(units, list) or not isinstance(previous_coverage, dict) or not isinstance(previous_manifest, dict):
        return []
    old_cards = previous_manifest.get("cards")
    if not isinstance(old_cards, list):
        return []
    old_sources = {
        str(card.get("card_id")): {
            "url": str(card.get("url") or ""),
            "role": str(card.get("role") or ""),
        }
        for card in old_cards if isinstance(card, dict) and card.get("card_id")
    }
    old_rows = {
        str(row.get("index")): row for row in previous_coverage.get("chapters", [])
        if isinstance(row, dict) and str(row.get("index", "")).isdigit()
    }
    current_rows = {
        str(row.get("index")): row for row in coverage.get("chapters", [])
        if isinstance(row, dict) and str(row.get("index", "")).isdigit()
    }
    rebound: list[dict[str, Any]] = []
    for unit in units:
        if not isinstance(unit, dict) or not str(unit.get("chapter_index", "")).isdigit():
            continue
        key = str(unit["chapter_index"])
        old_row, current_row = old_rows.get(key), current_rows.get(key)
        if not old_row or not current_row:
            continue
        if old_row.get("title") != current_row.get("title") or old_row.get("status") != current_row.get("status"):
            continue
        if not validate_chapter_units([unit], {"chapters": [old_row]}).passed:
            continue
        cited = {str(card_id) for card_id in unit.get("source_cards", []) if str(card_id)}
        public_evidence = {card_id: old_sources[card_id] for card_id in cited if card_id in old_sources}
        if len(public_evidence) != len(cited) or any(not value["url"] or value["role"] == "user_material" for value in public_evidence.values()):
            continue
        compatible = _rebind_compatible_public_unit(
            {"public_evidence": public_evidence}, unit, current_row, snapshot,
        )
        if compatible:
            rebound.append(compatible)
    return rebound


def legacy_cache_indices(book_key: str, cache_root: Path | None = None) -> set[int]:
    """Expose only cache entries that predate durable public-source manifests."""
    path = _cache_path(book_key, cache_root)
    try:
        stored = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return set()
    entries = stored.get("chapters") if isinstance(stored.get("chapters"), dict) else {}
    result: set[int] = set()
    for key, entry in entries.items():
        if not isinstance(entry, dict) or entry.get("public_evidence"):
            continue
        try:
            result.add(int(key))
        except (TypeError, ValueError):
            continue
    return result


def load_reusable_chapter_units(
    book_key: str,
    coverage: dict[str, Any],
    snapshot: EvidenceSnapshot,
    cache_root: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return verified reusable units and grounded rows that need writing."""
    path = _cache_path(book_key, cache_root)
    try:
        stored = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        stored = {}
    entries = stored.get("chapters") if isinstance(stored.get("chapters"), dict) else {}
    reusable: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for row in coverage.get("chapters", []) if isinstance(coverage.get("chapters"), list) else []:
        if not isinstance(row, dict) or row.get("status") not in {"chapter_grounded", "chapter_synthesized"}:
            continue
        key = str(row.get("index"))
        entry = entries.get(key) if isinstance(entries.get(key), dict) else {}
        unit = entry.get("unit") if isinstance(entry.get("unit"), dict) else None
        one = {"chapters": [row]}
        reusable_unit = None
        if unit and entry.get("fingerprint") == chapter_fingerprint(row, snapshot) and validate_chapter_units([unit], one).passed:
            reusable_unit = unit
        elif unit:
            reusable_unit = _rebind_compatible_public_unit(entry, unit, row, snapshot)
        if reusable_unit:
            reusable.append(reusable_unit)
        else:
            pending.append(row)
    return reusable, pending


def save_chapter_units(
    book_key: str,
    units: list[dict[str, Any]],
    coverage: dict[str, Any],
    snapshot: EvidenceSnapshot,
    cache_root: Path | None = None,
) -> int:
    """Atomically cache only units that independently pass their chapter gate."""
    path = _cache_path(book_key, cache_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        stored = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        stored = {}
    entries = stored.get("chapters") if isinstance(stored.get("chapters"), dict) else {}
    rows = {
        int(row.get("index")): row for row in coverage.get("chapters", [])
        if isinstance(row, dict) and str(row.get("index", "")).isdigit()
    }
    saved = 0
    for unit in units:
        try:
            index = int(unit.get("chapter_index"))
        except (TypeError, ValueError):
            continue
        row = rows.get(index)
        if not row or not validate_chapter_units([unit], {"chapters": [row]}).passed:
            continue
        entries[str(index)] = {
            "fingerprint": chapter_fingerprint(row, snapshot),
            "unit": unit,
            "public_evidence": _public_card_manifest(row, snapshot),
        }
        saved += 1
    payload = {"version": 1, "book_key": book_key, "chapters": entries}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return saved


def chapter_failure_checkpoint(book_key, coverage, snapshot, failures=None, cache_root=None):
    """Keep unpublishable drafts separate from validated chapter units."""
    path = _cache_path(book_key, cache_root).with_suffix('.failures.json')
    try:
        stored = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError):
        stored = {}
    rows = {str(row.get('index')): row for row in coverage.get('chapters', []) if isinstance(row, dict)}
    if failures is not None:
        stored = {str(item['chapter_index']): {'fingerprint': chapter_evidence_fingerprint(rows[str(item['chapter_index'])], snapshot), 'failure': item}
                  for item in failures if str(item.get('chapter_index')) in rows}
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(stored, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)
    return {key: entry['failure'] for key, entry in stored.items()
            if key in rows and isinstance(entry, dict) and isinstance(entry.get('failure'), dict)
            and entry.get('fingerprint') == chapter_evidence_fingerprint(rows[key], snapshot)}


def source_failure_indices(book_key: str, cache_root: Path | None = None) -> set[int]:
    """Return only chapter numbers whose last validated draft lacked evidence.

    The stored draft and fingerprint remain private to the writer checkpoint.
    Research receives a chapter number as a search hint, never stale prose.
    """
    path = _cache_path(book_key, cache_root).with_suffix('.failures.json')
    try:
        stored = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError):
        return set()
    result: set[int] = set()
    for key, entry in stored.items() if isinstance(stored, dict) else []:
        failure = entry.get('failure') if isinstance(entry, dict) else None
        if not isinstance(failure, dict) or failure.get('kind') != 'NEEDS_SOURCE':
            continue
        try:
            result.add(int(failure.get('chapter_index', key)))
        except (TypeError, ValueError):
            continue
    return result
