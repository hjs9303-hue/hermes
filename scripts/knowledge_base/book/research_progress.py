"""Edition-scoped, atomic claims for bounded chapter source enrichment."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[3] / 'runtime' / 'book_research_progress'
RESEARCH_CONTRACT_VERSION = 8


def claim_chapter_gaps(book_key: str, chapters: list[dict], evidence: str, limit: int = 3) -> list[str]:
    """Prefer never-attempted chapters; at most two claims per evidence version.

    Reserve before collection so crashes/timeouts cannot cause infinite retries.
    File locking prevents simultaneous requests claiming the same first batch.
    A changed primary evidence snapshot permits a new bounded pass.
    """
    ROOT.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(book_key.encode()).hexdigest()
    path = ROOT / (key + '.json')
    fingerprint = hashlib.sha256(
        f'{RESEARCH_CONTRACT_VERSION}\n{evidence}'.encode()
    ).hexdigest()
    with (ROOT / (key + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads(path.read_text()) if path.exists() else {}
        except (ValueError, OSError):
            state = {}
        if state.get('fingerprint') != fingerprint:
            state = {
                'version': RESEARCH_CONTRACT_VERSION,
                'fingerprint': fingerprint,
                'attempts': {},
            }
        attempts = state['attempts']
        pending = list(dict.fromkeys(str(row.get('title') or '').strip() for row in chapters
            if row.get('status') not in {'chapter_grounded', 'chapter_synthesized'} and str(row.get('title') or '').strip()))
        eligible = [title for title in pending if attempts.get(title, 0) < 2]
        eligible.sort(key=lambda title: attempts.get(title, 0))
        selected = eligible[:limit]
        for title in selected:
            attempts[title] = attempts.get(title, 0) + 1
        fd, temporary = tempfile.mkstemp(dir=ROOT, prefix=key, suffix='.tmp')
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump(state, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return selected
