#!/usr/bin/env python3
"""Validate artifact delivery before any external send is attempted."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[1])).expanduser().resolve()


def artifact_hash(path: str | Path) -> str:
    target = Path(path)
    digest = hashlib.sha256()
    with target.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_delivery(path: str | Path, *, source_profile: str | None,
                      target_profile: str | None, target_bot_id: str | None,
                      chat_id: str | None) -> dict[str, str]:
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(target)
    if not source_profile or not target_profile:
        raise PermissionError("delivery requires source_profile and target_profile")
    if source_profile != target_profile:
        raise PermissionError(f"cross-profile delivery refused: {source_profile}->{target_profile}")
    if not target_bot_id:
        raise PermissionError("delivery requires verified target_bot_id")
    if not chat_id:
        raise PermissionError("delivery requires target chat_id")
    return {
        "schema": "hermes.delivery-contract.v1",
        "source_profile": source_profile,
        "target_profile": target_profile,
        "target_bot_id": str(target_bot_id),
        "chat_id": str(chat_id),
        "artifact": str(target),
        "artifact_sha256": artifact_hash(target),
    }
