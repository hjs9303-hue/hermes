"""Single production entry point for the Telegram reading-report flow."""
from __future__ import annotations
import importlib.util
import json
import asyncio
import os
import subprocess
import signal
import tempfile
import re
import html
import difflib
import hashlib
import logging
from typing import Callable
from urllib.request import Request, urlopen
from urllib.parse import urlparse
import urllib.parse
from dataclasses import asdict
from pathlib import Path
from scripts.knowledge_base.book_report_validator import BookMeta, LOCAL_BASE, render_report_md, save_report, validate_report
from scripts.knowledge_base.book_textbook_contract import (
    build_book_textbook_sections,
    validate_book_textbook_sections,
)
from scripts.knowledge_base.book.evidence_snapshot import EvidenceSnapshot
from scripts.knowledge_base.book.writer_contract import resolve_claim_sources
from scripts.knowledge_base.book.claim_evidence_validator import validate_claim_evidence
from scripts.knowledge_base.book.writer_adapter import codex_command, writer_environment, writer_model_provider
from scripts.knowledge_base.book.report_composer import compose_learning_sections
from scripts.knowledge_base.book.learning_context import normalize_learning_context
from scripts.knowledge_base.book.coverage_map import reconcile_bibliography_gaps


_LOG = logging.getLogger(__name__)
from scripts.knowledge_base.book.chapter_contract import (
    bind_chapter_evidence,
    chapter_failure_checkpoint,
    partial_publication_plan,
    legacy_cache_indices,
    load_reusable_chapter_units,
    rebind_verified_public_units,
    save_chapter_units,
    validate_chapter_units,
)
from scripts.knowledge_base.book.chapter_writer import (
    WriterUnavailable,
    write_pending_chapters,
    chapter_synthesis_context,
    repair_synthesis_summary,
)

_SCRIPT = Path(__file__).parents[2] / "skills/knowledge-storage/book-report/scripts/book_report.py"
_COMPACT_WRITER_SCHEMA = Path(__file__).parent / "book" / "book_writer_compact_schema.json"
_CHAPTER_WRITER_SCHEMA = Path(__file__).parent / "book" / "chapter_writer_schema.json"
logger = logging.getLogger("hermes.book_report")

# ---- split parts (generated) ----
from ._report_parts.library import *  # noqa: F401,F403
from ._report_parts.library import _hydrate_legacy_chapter_cache, _resolved_report_author, _save_catalogue_starter_guide, _write_recovery_manifest  # noqa: F401
from ._report_parts.library import _CHAPTER_WRITER_SCHEMA, _COMPACT_WRITER_SCHEMA, _LOG, _ORIG_MODULE_FILE, _SCRIPT, logger  # noqa: F401
from ._report_parts.llm import *  # noqa: F401,F403
from ._report_parts.llm import _as_strings, _book_search_queries, _bounded_timeout, _c_grade_summary, _codex_writer_workdir, _compact_source_index, _engine, _enrich_from_aladin, _evidence_narrative, _evidence_only_report, _expand_claim_cards_from_evidence, _extract_source_claims, _find_report_contamination, _generate_full_report, _generate_one_chapter, _genre_sections, _is_bundle_candidate, _is_relevant_result, _learning_claims, _llm_intent_queries, _normalized_title, _parse_json_object, _preserves_query_identifiers, _query_tokens, _result_match_score, _run_codex_json, _sanitize_generated_data, _search_book_sources, _simplify_candidate_title, _sources, _validate_core_report  # noqa: F401
from ._report_parts.llm import CODEX_FALLBACK_TIMEOUT_SECONDS, MODEL_TIMEOUT_SECONDS, _BOOK_INTENT_WORDS, _CHAPTER_WRITER_SCHEMA, _COMPACT_WRITER_SCHEMA, _GENRES, _LOG, _MODES, _ORIG_MODULE_FILE, _SCRIPT, logger  # noqa: F401
