#!/usr/bin/env python3
"""treasure_top3_0token.py — 0-token pure stdlib collector & friction grouper.

Features:
- 0 LLM calls guaranteed (pure Python standard library only).
- 3 lightweight sources (no Reddit scraping):
    1) Hacker News Algolia JSON API (Show HN / Ask HN keyword queries).
    2) Simon Willison Atom feed (xml.etree.ElementTree + keyword filter).
    3) Local N100 friction-log/JSONL parser (signature grouping).
- Global URL/SHA + keyword deduplication with flock + atomic seen-ledger write.
- Strict Top-3 output cap per run (MAX_OUTPUT_ITEMS = 3).
- Staging-only --staging-dir allowlist lock:
    * Rejects '..' traversal segments
    * Rejects symlink escape outside resolved staging root
    * Rejects canonical overwrite targets
    * Explicitly blocks/skips '/mnt/nas_10tb/인우/'
- 1-second rollback flag: TREASURE_TOP3_V1=0 skips execution safely (rc=0).
- Offline mocked --selftest suite (positive + negative cases, zero network).
"""

from __future__ import annotations

import argparse
import dataclasses
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

ENV_FLAG_NAME = "TREASURE_TOP3_V1"
MAX_OUTPUT_ITEMS = 3
DEFAULT_TIMEOUT_SEC = 8.0
DEFAULT_USER_AGENT = "N100-TreasureTop3-0Token/1.0 (+pure-stdlib)"

HN_API_ENDPOINT = "https://hn.algolia.com/api/v1/search"
SIMON_ATOM_URL = "https://simonwillison.net/atom/everything/"

DEFAULT_KEYWORDS: Tuple[str, ...] = (
    "sqlite",
    "homelab",
    "agent",
    "llm",
    "mcp",
    "python",
    "automation",
    "local-first",
)

FORBIDDEN_PATH_PREFIXES: Tuple[str, ...] = (
    "/mnt/nas_10tb/인우/",
    "/mnt/nas_10tb/인우",
)

CANONICAL_BASENAME_DENYLIST: Tuple[str, ...] = (
    "external_ingest_pipeline.py",
    "queue_board.py",
    "work_core.py",
    "core_lock.py",
    "tickets_wal.db",
)

FRICTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("PINGPONG_LIMIT", re.compile(r"\[핑퐁 상한\]")),
    ("TIMEOUT", re.compile(r"\b(?:timeout|timed out|TimeoutExpired)\b", re.IGNORECASE)),
    ("RC_NONZERO", re.compile(r"\brc\s*(?:!=|=)\s*[1-9]\d*\b|\bEXIT=[1-9]\d*\b")),
    ("INVALID", re.compile(r"\bINVALID\b")),
    ("EMPTY_AGENT", re.compile(r"\bEMPTY_AGENT\b")),
)

TOKEN_NORM_RE = re.compile(r"[a-z0-9가-힣]{2,}")
TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")
HEX_OR_NUM_RE = re.compile(r"\b(?:0x[0-9a-fA-F]+|[0-9a-fA-F]{12,}|\d+)\b")


class SafetyError(ValueError):
    """Raised when a staging path or safety invariant is violated."""


@dataclasses.dataclass(frozen=True)
class CandidateItem:
    source: str
    title: str
    url: str
    score: int
    summary: str
    signature_key: str
    published_at: str = ""
    raw_meta: Dict[str, Any] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "title": self.title,
            "url": self.url,
            "score": self.score,
            "summary": self.summary,
            "signature_key": self.signature_key,
            "published_at": self.published_at,
            "meta": self.raw_meta,
        }


def is_enabled() -> bool:
    return os.environ.get(ENV_FLAG_NAME, "1").strip() != "0"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme not in ("http", "https"):
        return raw.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_")
    ]
    query_pairs.sort()
    query = urllib.parse.urlencode(query_pairs)
    return urllib.parse.urlunsplit((parsed.scheme.lower(), netloc, path, query, ""))


def keyword_fingerprint(title: str) -> str:
    tokens = sorted(set(TOKEN_NORM_RE.findall((title or "").lower())))
    if not tokens:
        return ""
    return sha256_text(" ".join(tokens[:12]))[:16]


def compute_dedup_key(url: str, title: str, explicit_sig: str = "") -> str:
    if explicit_sig:
        return f"sig:{sha256_text(explicit_sig)[:24]}"
    norm_u = normalize_url(url)
    if norm_u:
        return f"url:{sha256_text(norm_u)[:24]}"
    return f"title:{sha256_text((title or '').strip().lower())[:24]}"


def _is_forbidden_path(raw_or_resolved: str) -> bool:
    normalized = raw_or_resolved.replace("\\", "/")
    for prefix in FORBIDDEN_PATH_PREFIXES:
        if normalized == prefix.rstrip("/") or normalized.startswith(prefix.rstrip("/") + "/"):
            return True
    return False


def validate_staging_dir(staging_dir: str, allowed_root: Optional[str] = None) -> Path:
    """Validate --staging-dir against traversal, symlink escape, and forbidden NAS path."""
    if not staging_dir or not staging_dir.strip():
        raise SafetyError("Empty --staging-dir is not allowed.")
    raw = staging_dir.strip()
    if ".." in Path(raw).parts:
        raise SafetyError(f"Path traversal ('..') rejected: {raw}")
    if _is_forbidden_path(raw):
        raise SafetyError(f"Forbidden protected path rejected: {raw}")

    candidate = Path(raw).expanduser()
    resolved = candidate.resolve(strict=False)
    resolved_str = str(resolved)
    if _is_forbidden_path(resolved_str):
        raise SafetyError(f"Resolved path enters forbidden protected path: {resolved_str}")

    if candidate.exists() and candidate.is_symlink():
        if allowed_root is not None:
            root_resolved = Path(allowed_root).expanduser().resolve(strict=False)
            try:
                resolved.relative_to(root_resolved)
            except ValueError as exc:
                raise SafetyError(f"Symlink escape outside allowed root rejected: {raw}") from exc

    if allowed_root is not None:
        root_resolved = Path(allowed_root).expanduser().resolve(strict=False)
        if _is_forbidden_path(str(root_resolved)):
            raise SafetyError(f"Forbidden allowed root rejected: {root_resolved}")
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise SafetyError(f"Staging dir outside allowed root rejected: {resolved_str}") from exc

    return resolved


def validate_output_file(staging_dir: Path, filename: str) -> Path:
    """Validate output file stays directly inside staging_dir and avoids canonical overwrite."""
    if not filename or "/" in filename or "\\" in filename or ".." in Path(filename).parts:
        raise SafetyError(f"Invalid output filename rejected: {filename}")
    if filename in CANONICAL_BASENAME_DENYLIST:
        raise SafetyError(f"Canonical filename overwrite rejected: {filename}")

    target = staging_dir / filename
    if target.exists() and target.is_symlink():
        raise SafetyError(f"Output symlink target rejected: {target}")
    resolved = target.resolve(strict=False)
    if _is_forbidden_path(str(resolved)):
        raise SafetyError(f"Output enters forbidden path: {resolved}")
    try:
        resolved.relative_to(staging_dir.resolve(strict=False))
    except ValueError as exc:
        raise SafetyError(f"Output escapes staging dir: {resolved}") from exc
    return resolved


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_treasure_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_seen_ledger(ledger_path: Path) -> Dict[str, Any]:
    if not ledger_path.exists():
        return {"seen_keys": [], "seen_kw_fps": []}
    try:
        raw = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"seen_keys": [], "seen_kw_fps": []}
        return {
            "seen_keys": list(raw.get("seen_keys", [])),
            "seen_kw_fps": list(raw.get("seen_kw_fps", [])),
        }
    except (OSError, json.JSONDecodeError):
        return {"seen_keys": [], "seen_kw_fps": []}


def save_seen_ledger_locked(ledger_path: Path, seen_keys: Iterable[str], seen_kw_fps: Iterable[str]) -> None:
    """Update seen ledger atomically under an exclusive flock."""
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_suffix(ledger_path.suffix + ".lock")
    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            current = load_seen_ledger(ledger_path)
            merged_keys = sorted(set(current["seen_keys"]).union(seen_keys))[-5000:]
            merged_fps = sorted(set(current["seen_kw_fps"]).union(seen_kw_fps))[-5000:]
            atomic_write_json(
                ledger_path,
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "seen_keys": merged_keys,
                    "seen_kw_fps": merged_fps,
                },
            )
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def default_http_get(url: str, timeout: float = DEFAULT_TIMEOUT_SEC) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def parse_hn_payload(raw_json: str, keywords: Sequence[str]) -> List[CandidateItem]:
    """Parse Algolia HN JSON response and score by points + num_comments."""
    data = json.loads(raw_json)
    hits = data.get("hits", []) if isinstance(data, dict) else []
    kw_lower = [k.lower() for k in keywords if k.strip()]
    items: List[CandidateItem] = []

    for hit in hits:
        if not isinstance(hit, dict):
            continue
        title = str(hit.get("title") or hit.get("story_title") or "").strip()
        if not title:
            continue
        url = str(hit.get("url") or "").strip()
        object_id = str(hit.get("objectID") or "").strip()
        if not url and object_id:
            url = f"https://news.ycombinator.com/item?id={object_id}"
        points = int(hit.get("points") or 0)
        comments = int(hit.get("num_comments") or 0)
        score = max(0, points) + max(0, comments)
        is_show_or_ask = title.lower().startswith(("show hn:", "ask hn:"))
        haystack = f"{title} {hit.get('story_text') or ''}".lower()
        kw_match = any(kw in haystack for kw in kw_lower)
        if not (is_show_or_ask or kw_match):
            continue
        sig = compute_dedup_key(url, title)
        items.append(
            CandidateItem(
                source="hn_algolia",
                title=title,
                url=url,
                score=score,
                summary=f"points={points}, comments={comments}",
                signature_key=sig,
                published_at=str(hit.get("created_at") or ""),
                raw_meta={"points": points, "num_comments": comments, "object_id": object_id},
            )
        )
    return items


def fetch_hn_candidates(
    keywords: Sequence[str],
    http_get: Callable[[str, float], str] = default_http_get,
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> Tuple[str, List[CandidateItem]]:
    query = " OR ".join(f'"{k}"' if " " in k else k for k in keywords[:5])
    params = urllib.parse.urlencode(
        {
            "query": query,
            "tags": "(show_hn,ask_hn)",
            "hitsPerPage": 15,
        }
    )
    url = f"{HN_API_ENDPOINT}?{params}"
    try:
        raw = http_get(url, timeout)
        return "OK", parse_hn_payload(raw, keywords)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return "UNKNOWN", []


def _strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_simon_atom(raw_xml: str, keywords: Sequence[str]) -> List[CandidateItem]:
    """Parse Simon Willison Atom feed using pure xml.etree.ElementTree."""
    root = ET.fromstring(raw_xml)
    kw_lower = [k.lower() for k in keywords if k.strip()]
    items: List[CandidateItem] = []

    for elem in root.iter():
        if _strip_ns(elem.tag) != "entry":
            continue
        title = ""
        link = ""
        summary = ""
        updated = ""
        for child in elem:
            name = _strip_ns(child.tag)
            if name == "title" and child.text:
                title = child.text.strip()
            elif name == "link":
                href = child.attrib.get("href", "").strip()
                rel = child.attrib.get("rel", "alternate").strip()
                if href and (not link or rel == "alternate"):
                    link = href
            elif name in ("summary", "content") and child.text and not summary:
                summary = re.sub(r"<[^>]+>", " ", child.text)
                summary = re.sub(r"\s+", " ", summary).strip()
            elif name in ("updated", "published") and child.text and not updated:
                updated = child.text.strip()

        if not title:
            continue
        haystack = f"{title} {summary}".lower()
        hits = [kw for kw in kw_lower if kw in haystack]
        if not hits:
            continue
        score = len(hits) * 10 + (5 if "python" in hits or "sqlite" in hits else 0)
        sig = compute_dedup_key(link, title)
        items.append(
            CandidateItem(
                source="simon_atom",
                title=title,
                url=link,
                score=score,
                summary=f"matched={','.join(hits[:5])}",
                signature_key=sig,
                published_at=updated,
                raw_meta={"matched_keywords": hits[:5]},
            )
        )
    return items


def fetch_simon_candidates(
    keywords: Sequence[str],
    http_get: Callable[[str, float], str] = default_http_get,
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> Tuple[str, List[CandidateItem]]:
    try:
        raw = http_get(SIMON_ATOM_URL, timeout)
        return "OK", parse_simon_atom(raw, keywords)
    except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError, ValueError):
        return "UNKNOWN", []


def _extract_friction_text(line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return ""
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict):
                parts = [
                    str(obj.get(k) or "")
                    for k in ("event", "error", "message", "msg", "status", "rc")
                ]
                return " ".join(p for p in parts if p).strip() or stripped
        except json.JSONDecodeError:
            return stripped
    return stripped


def _normalize_friction_signature(category: str, text: str) -> str:
    cleaned = TIMESTAMP_RE.sub("<TS>", text)
    cleaned = HEX_OR_NUM_RE.sub("<NUM>", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()[:96]
    return f"{category} :: {cleaned}"


def parse_friction_lines(lines: Iterable[str]) -> List[CandidateItem]:
    """Group recurring N100 friction log signatures and rank by count."""
    counter: Counter[str] = Counter()
    examples: Dict[str, str] = {}

    for line in lines:
        text = _extract_friction_text(line)
        if not text:
            continue
        matched_cat = None
        for cat, pat in FRICTION_PATTERNS:
            if pat.search(text):
                matched_cat = cat
                break
        if matched_cat is None:
            continue
        sig = _normalize_friction_signature(matched_cat, text)
        counter[sig] += 1
        examples.setdefault(sig, text[:140])

    items: List[CandidateItem] = []
    for sig, count in counter.most_common(10):
        category = sig.split(" :: ", 1)[0]
        dedup_key = compute_dedup_key("", sig, explicit_sig=sig)
        items.append(
            CandidateItem(
                source="n100_friction",
                title=f"[{category} x{count}] {examples[sig][:80]}",
                url="",
                score=count * 25,
                summary=f"occurrences={count}",
                signature_key=dedup_key,
                raw_meta={"category": category, "count": count},
            )
        )
    return items


def read_friction_log(log_path: Optional[str]) -> Tuple[str, List[CandidateItem]]:
    if not log_path:
        return "SKIPPED", []
    raw = log_path.strip()
    if _is_forbidden_path(raw) or ".." in Path(raw).parts:
        return "UNKNOWN", []
    path = Path(raw).expanduser()
    resolved = path.resolve(strict=False)
    if _is_forbidden_path(str(resolved)) or not resolved.is_file():
        return "UNKNOWN", []
    try:
        with resolved.open("r", encoding="utf-8", errors="replace") as handle:
            return "OK", parse_friction_lines(handle)
    except OSError:
        return "UNKNOWN", []


def select_top3(
    candidates: Sequence[CandidateItem],
    seen_keys: Iterable[str],
    seen_kw_fps: Iterable[str],
    max_items: int = MAX_OUTPUT_ITEMS,
) -> Tuple[List[CandidateItem], List[str], List[str]]:
    """Deduplicate by URL/SHA signature + keyword fingerprint and enforce strict Top-3 cap."""
    limit = min(max(0, max_items), MAX_OUTPUT_ITEMS)
    existing_keys = set(seen_keys)
    existing_fps = set(seen_kw_fps)
    ranked = sorted(candidates, key=lambda c: (-c.score, c.source, c.title))

    selected: List[CandidateItem] = []
    new_keys: List[str] = []
    new_fps: List[str] = []

    for item in ranked:
        if len(selected) >= limit:
            break
        if item.signature_key in existing_keys:
            continue
        kw_fp = keyword_fingerprint(item.title)
        if item.source != "n100_friction" and kw_fp and kw_fp in existing_fps:
            continue
        selected.append(item)
        existing_keys.add(item.signature_key)
        new_keys.append(item.signature_key)
        if item.source != "n100_friction" and kw_fp:
            existing_fps.add(kw_fp)
            new_fps.append(kw_fp)

    return selected, new_keys, new_fps


def run_pipeline(
    staging_dir: str,
    allowed_root: Optional[str] = None,
    friction_log: Optional[str] = None,
    keywords: Sequence[str] = DEFAULT_KEYWORDS,
    output_filename: str = "treasure_top3_latest.json",
    ledger_filename: str = "treasure_top3_seen.json",
    http_get: Callable[[str, float], str] = default_http_get,
    skip_network: bool = False,
) -> Dict[str, Any]:
    """Execute the 0-token pipeline. Returns structured result dictionary."""
    if not is_enabled():
        return {
            "status": "DISABLED_ROLLBACK",
            "env_flag": f"{ENV_FLAG_NAME}=0",
            "llm_calls": 0,
            "items": [],
        }

    safe_dir = validate_staging_dir(staging_dir, allowed_root=allowed_root)
    out_path = validate_output_file(safe_dir, output_filename)
    ledger_path = validate_output_file(safe_dir, ledger_filename)

    statuses: Dict[str, str] = {}
    all_candidates: List[CandidateItem] = []

    if skip_network:
        statuses["hn_algolia"] = "SKIPPED"
        statuses["simon_atom"] = "SKIPPED"
    else:
        hn_status, hn_items = fetch_hn_candidates(keywords, http_get=http_get)
        statuses["hn_algolia"] = hn_status
        all_candidates.extend(hn_items)

        atom_status, atom_items = fetch_simon_candidates(keywords, http_get=http_get)
        statuses["simon_atom"] = atom_status
        all_candidates.extend(atom_items)

    fric_status, fric_items = read_friction_log(friction_log)
    statuses["n100_friction"] = fric_status
    all_candidates.extend(fric_items)

    seen = load_seen_ledger(ledger_path)
    top_items, new_keys, new_fps = select_top3(
        all_candidates,
        seen_keys=seen["seen_keys"],
        seen_kw_fps=seen["seen_kw_fps"],
        max_items=MAX_OUTPUT_ITEMS,
    )

    if new_keys or new_fps:
        save_seen_ledger_locked(ledger_path, new_keys, new_fps)

    payload = {
        "schema": "treasure_top3_0token.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "OK",
        "llm_calls": 0,
        "max_items": MAX_OUTPUT_ITEMS,
        "sources": statuses,
        "candidate_count": len(all_candidates),
        "selected_count": len(top_items),
        "items": [item.to_dict() for item in top_items],
    }
    atomic_write_json(out_path, payload)
    return payload


def _run_selftest() -> int:
    """Offline mocked positive + negative verification suite (zero live network)."""
    sample_hn = json.dumps(
        {
            "hits": [
                {
                    "objectID": "101",
                    "title": "Show HN: Local SQLite agent cache in pure stdlib",
                    "url": "https://example.org/sqlite-agent?utm_source=hn",
                    "points": 120,
                    "num_comments": 45,
                    "created_at": "2026-12-28T01:00:00Z",
                },
                {
                    "objectID": "102",
                    "title": "Ask HN: Homelab backup automation patterns",
                    "url": "",
                    "points": 30,
                    "num_comments": 12,
                    "created_at": "2026-12-28T02:00:00Z",
                },
                {
                    "objectID": "103",
                    "title": "Random celebrity gossip unrelated",
                    "url": "https://example.org/gossip",
                    "points": 500,
                    "num_comments": 200,
                    "created_at": "2026-12-28T03:00:00Z",
                },
            ]
        }
    )

    sample_atom = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Simon Willison</title>
  <entry>
    <title>Fast SQLite tricks for Python automation</title>
    <link rel="alternate" href="https://simonwillison.net/2026/Dec/28/sqlite-python/" />
    <summary>Practical SQLite and Python local-first patterns.</summary>
    <updated>2026-12-28T04:00:00Z</updated>
  </entry>
  <entry>
    <title>Weekend coffee notes</title>
    <link rel="alternate" href="https://simonwillison.net/2026/Dec/28/coffee/" />
    <summary>No matching dev keywords here.</summary>
    <updated>2026-12-28T05:00:00Z</updated>
  </entry>
</feed>
"""

    def mock_http_ok(url: str, _timeout: float) -> str:
        if "hn.algolia.com" in url:
            return sample_hn
        if "simonwillison.net" in url:
            return sample_atom
        raise urllib.error.URLError("unexpected URL in selftest")

    def mock_http_fail(_url: str, _timeout: float) -> str:
        raise TimeoutError("simulated offline timeout")

    def mock_http_bad_xml(url: str, _timeout: float) -> str:
        if "simonwillison.net" in url:
            return "<feed><broken>"
        return sample_hn

    with tempfile.TemporaryDirectory(prefix="treasure_selftest_") as tmp:
        root = Path(tmp)
        staging = root / "staging"
        staging.mkdir()

        # 1. Positive: HN parsing & scoring (points + comments)
        hn_items = parse_hn_payload(sample_hn, DEFAULT_KEYWORDS)
        assert len(hn_items) == 2, f"expected 2 filtered HN items, got {len(hn_items)}"
        assert hn_items[0].score == 165, f"expected 120+45=165, got {hn_items[0].score}"

        # 2. Positive: Atom XML parsing & keyword filter
        atom_items = parse_simon_atom(sample_atom, DEFAULT_KEYWORDS)
        assert len(atom_items) == 1, f"expected 1 filtered Atom item, got {len(atom_items)}"
        assert "sqlite-python" in atom_items[0].url

        # 3. Positive: Friction log grouping (plain + JSONL)
        fric_log = root / "friction.jsonl"
        fric_log.write_text(
            "\n".join(
                [
                    "2026-12-28 01:00:01 [핑퐁 상한] worker_a retry=3",
                    "2026-12-28 01:00:02 [핑퐁 상한] worker_a retry=4",
                    "2026-12-28 01:00:03 [핑퐁 상한] worker_a retry=5",
                    '{"event": "timeout", "message": "runner timed out after 300s"}',
                    '{"event": "step", "status": "rc!=0", "message": "EMPTY_AGENT"}',
                    '{"event": "parse", "message": "INVALID json payload"}',
                    "normal info line ignored",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        fric_status, fric_items = read_friction_log(str(fric_log))
        assert fric_status == "OK" and len(fric_items) >= 3
        assert fric_items[0].raw_meta["category"] == "PINGPONG_LIMIT"
        assert fric_items[0].raw_meta["count"] == 3

        # 4. Positive: Full mocked run enforces strict Top-3 cap & llm_calls=0
        res1 = run_pipeline(
            staging_dir=str(staging),
            allowed_root=str(root),
            friction_log=str(fric_log),
            http_get=mock_http_ok,
        )
        assert res1["status"] == "OK"
        assert res1["llm_calls"] == 0
        assert res1["candidate_count"] > 3
        assert len(res1["items"]) == 3, f"expected Top-3 cap, got {len(res1['items'])}"

        # 5. Positive: Dedup skips already-seen items on repeat run
        seen_first = {item["signature_key"] for item in res1["items"]}
        res2 = run_pipeline(
            staging_dir=str(staging),
            allowed_root=str(root),
            friction_log=str(fric_log),
            http_get=mock_http_ok,
        )
        seen_second = {item["signature_key"] for item in res2["items"]}
        assert seen_first.isdisjoint(seen_second), "dedup failed: repeated item emitted"

        # 6. Negative: HN/Atom offline timeout -> UNKNOWN without crash
        hn_st, hn_res = fetch_hn_candidates(DEFAULT_KEYWORDS, http_get=mock_http_fail)
        assert hn_st == "UNKNOWN" and hn_res == []
        at_st, at_res = fetch_simon_candidates(DEFAULT_KEYWORDS, http_get=mock_http_fail)
        assert at_st == "UNKNOWN" and at_res == []

        # 7. Negative: Malformed Atom XML -> UNKNOWN without crash
        bad_st, bad_res = fetch_simon_candidates(DEFAULT_KEYWORDS, http_get=mock_http_bad_xml)
        assert bad_st == "UNKNOWN" and bad_res == []

        # 8. Negative: Path traversal '..' rejected
        for bad_path in (
            str(staging / ".." / "escape"),
            "/mnt/nas_10tb/인우/secret",
        ):
            try:
                validate_staging_dir(bad_path, allowed_root=str(root))
                raise AssertionError(f"expected SafetyError for {bad_path}")
            except SafetyError:
                pass

        # 9. Negative: Symlink escape rejected
        outside = root.parent / f"outside_{root.name}"
        sym = root / "sym_escape"
        sym.symlink_to(outside)
        try:
            validate_staging_dir(str(sym), allowed_root=str(root))
            raise AssertionError("expected SafetyError for symlink escape")
        except SafetyError:
            pass

        # 10. Negative: Canonical overwrite rejected
        try:
            validate_output_file(staging, "external_ingest_pipeline.py")
            raise AssertionError("expected SafetyError for canonical overwrite")
        except SafetyError:
            pass

        # 11. Positive: TREASURE_TOP3_V1=0 1-sec rollback flag
        prev_flag = os.environ.get(ENV_FLAG_NAME)
        os.environ[ENV_FLAG_NAME] = "0"
        try:
            rb = run_pipeline(
                staging_dir="/mnt/nas_10tb/인우/should_not_touch",
                http_get=mock_http_fail,
            )
            assert rb["status"] == "DISABLED_ROLLBACK"
            assert rb["llm_calls"] == 0
            assert rb["items"] == []
        finally:
            if prev_flag is None:
                os.environ.pop(ENV_FLAG_NAME, None)
            else:
                os.environ[ENV_FLAG_NAME] = prev_flag

    print("SELFTEST PASS: 11/11 checks ok (offline mocked, 0 LLM calls, rc=0)")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="0-token pure stdlib HN + Simon Willison Atom + N100 friction Top-3 collector"
    )
    parser.add_argument("--staging-dir", default="", help="Allowed staging output directory")
    parser.add_argument("--allowed-root", default=None, help="Optional enclosing allowlist root")
    parser.add_argument("--friction-log", default=None, help="Local friction log/JSONL path")
    parser.add_argument("--output-file", default="treasure_top3_latest.json", help="Output filename inside staging dir")
    parser.add_argument("--skip-network", action="store_true", help="Skip HN/Atom fetches")
    parser.add_argument("--selftest", action="store_true", help="Run offline mocked self-test suite")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.selftest:
        return _run_selftest()
    if not args.staging_dir:
        parser.error("--staging-dir is required unless --selftest is given")
    result = run_pipeline(
        staging_dir=args.staging_dir,
        allowed_root=args.allowed_root,
        friction_log=args.friction_log,
        output_filename=args.output_file,
        skip_network=args.skip_network,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
