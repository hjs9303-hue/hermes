#!/usr/bin/env python3
"""Memory-bounded verification for large Hermes backup archives."""

from __future__ import annotations

import hashlib
import sys
import tarfile
from pathlib import Path


SOUL = ".hermes/SOUL_COMMON.md"
CONSTITUTION = ".hermes/governance/constitution.md"


def _hash_member(tf: tarfile.TarFile, member: tarfile.TarInfo) -> str | None:
    if not member.isfile() or member.issym() or member.islnk():
        return None
    stream = tf.extractfile(member)
    if stream is None:
        return None
    digest = hashlib.sha256()
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    return digest.hexdigest()


def soul_hash(path: Path) -> str:
    target_name: str | None = None
    with tarfile.open(path, "r:gz") as tf:
        for member in tf:
            if member.name == SOUL:
                if not member.issym():
                    return ""
                target_name = ".hermes/" + (member.linkname or "")
                continue
            if target_name and member.name == target_name:
                digest = _hash_member(tf, member)
                return digest or ""
    return ""


def verify_required(path: Path) -> int:
    errors: list[str] = []
    ok: list[str] = []
    soul_target: str | None = None
    soul_seen = False
    constitution_seen = False

    with tarfile.open(path, "r:gz") as tf:
        for member in tf:
            if member.name == SOUL:
                soul_seen = True
                if member.issym():
                    soul_target = ".hermes/" + (member.linkname or "")
                    ok.append("soul_link_target=" + (member.linkname or ""))
                else:
                    errors.append("soul_not_symlink")
                continue

            if member.name == CONSTITUTION:
                constitution_seen = True
                digest = _hash_member(tf, member)
                if digest:
                    ok.append("constitution_hash=" + digest)
                else:
                    errors.append("constitution_extract_fail")
                continue

            if soul_target and member.name == soul_target:
                digest = _hash_member(tf, member)
                if digest:
                    ok.append("soul_hash=" + digest)
                else:
                    errors.append("soul_target_extract_fail")

            # Early break when all required elements have been discovered and processed
            if constitution_seen and (not soul_target or any(item.startswith("soul_hash=") for item in ok)):
                break

    if not soul_seen:
        errors.append("soul_missing")
    elif soul_target and not any(item.startswith("soul_hash=") for item in ok):
        errors.append("soul_target_missing_or_not_regular")
    if not constitution_seen:
        errors.append("constitution_missing")

    print("ERRORS:" + ",".join(errors))
    print("OK:" + ",".join(ok))
    return 1 if errors else 0


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: backup_streaming_verify.py {soul-hash|required} ARCHIVE", file=sys.stderr)
        return 2
    path = Path(sys.argv[2])
    if not path.is_file():
        print("archive_missing", file=sys.stderr)
        return 1
    if sys.argv[1] == "soul-hash":
        print(soul_hash(path))
        return 0
    if sys.argv[1] == "required":
        return verify_required(path)
    print("unknown mode", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
