#!/usr/bin/env python3
"""telegram_knowledge_bridge.py — Telegram 메시지 → 5435 concepts/relations 브릿지."""
import json
import logging
from pathlib import Path
from datetime import datetime, timezone

HERMES_HOME = Path(__file__).resolve().parent.parent.parent
SAVE_MODULE_PATH = HERMES_HOME / "scripts" / "knowledge_base" / "save_to_5435.py"

_save_module = None

def _get_save_module():
    global _save_module
    if _save_module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("save_to_5435", SAVE_MODULE_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _save_module = mod
    return _save_module

def save_telegram_message_to_knowledge(message_id: int, text: str, channel_id: str = "unknown", source: str = "telegram-knowledge-bridge") -> dict:
    if not text or not text.strip():
        return {"status": "SKIP", "reason": "empty_text"}

    save = _get_save_module()
    concept_id_from = save.concept_id_from
    concept_name = text.strip()[:120]
    concept_id = concept_id_from(concept_name, domain="telegram", concept_type="knowledge_concept")

    concept = {
        "concept_id": concept_id,
        "name": concept_name,
        "definition": text.strip()[:500],
        "domain": "telegram",
        "type": "knowledge_concept",
        "aliases": [f"msg:{message_id}"],
        "tags": ["telegram", channel_id],
        "source_type": "telegram",
        "source_chunks": [
            {
                "document_id": str(message_id),
                "chunk_id": f"telegram-msg-{message_id}",
                "source_type": "telegram",
                "source_id": str(message_id),
                "text": text.strip()[:500],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        ],
        "evidence": [],
        "relations": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        save.save_concept(concept)
    except Exception as exc:
        return {"status": "FAILED", "error": str(exc)}

    return {"status": "SUCCESS", "concept_id": concept_id}

def main():
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger("telegram_bridge")
    logger.info("Telegram bridge started. No queue table defined yet. Check DB schema.")
    return 0

if __name__ == "__main__":
    import sys
    sys.exit(main())
