#!/usr/bin/env python3
"""
Rebuild the skills index (skills_index.json) from on-disk SKILL.md frontmatter.

This is the canonical regeneration tool referenced by SKILLS_5YEAR_STRUCTURE_GOVERNANCE.md.
It scans the skills directory, parses frontmatter from every SKILL.md (excluding
.trash, archive, and other excluded paths), and writes a consolidated
skills_index.json that downstream tools (drift detector, learning graph)
can consume.

Usage:
    python3 skills/scripts/rebuild_skills_index.py
    python3 skills/scripts/rebuild_skills_index.py --skills-dir /path/to/skills

After running, always verify:
  1. skills_index.json mtime is recent (file was written)
  2. Parse failures == 0
  3. Index names match disk directory names exactly
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

# ── Excluded paths (must match agent.skill_utils.EXCLUDED_SKILL_DIRS) ────
EXCLUDED_SKILL_DIRS: Set[str] = {".archive", "archive", ".trash", "__pycache__", "node_modules",
                                  ".git", "_tiered", "_templates", "scripts",
                                  "index-cache", ".snapshot", ".backup"}


def parse_frontmatter(text: str) -> Dict[str, Any]:
    """Parse YAML frontmatter from markdown. Minimal hand-rolled parser
    to avoid depending on PyYAML being importable in all contexts."""
    frontmatter: Dict[str, Any] = {}
    # Strip BOM and leading blanks/comments
    if text.startswith("\ufeff"):
        text = text[1:]
    m = re.match(r"^---\s*\n(.*?)(?:\n?---\s*\n|$)", text, re.DOTALL)
    if not m:
        return frontmatter
    yaml_content = m.group(1)
    # Try PyYAML first, fall back to simple parser
    try:
        import yaml
        parsed = yaml.safe_load(yaml_content)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    # Fallback: simple key:value parsing
    current_key: Optional[str] = None
    current_value: List[str] = []
    for line in yaml_content.split("\n"):
        stripped = line.strip()
        if not stripped:
            if current_key:
                frontmatter[current_key] = "\n".join(current_value).strip()
                current_key = None
                current_value = []
            continue
        if stripped.startswith("name:"):
            frontmatter["name"] = stripped.split(":", 1)[1].strip().strip("\"'")
        elif stripped.startswith("category:"):
            frontmatter["category"] = stripped.split(":", 1)[1].strip().strip("\"'")
        elif stripped.startswith("description:"):
            frontmatter["description"] = stripped.split(":", 1)[1].strip().strip("\"'")
        elif stripped.startswith("index_description:"):
            frontmatter["index_description"] = stripped.split(":", 1)[1].strip().strip("\"'")
        elif stripped.startswith("related_skills:"):
            if current_key:
                frontmatter[current_key] = "\n".join(current_value).strip()
            current_key = "related_skills"
            current_value = []
            rest = stripped.split(":", 1)[1].strip()
            if rest:
                current_value.append(rest)
        elif stripped.startswith("- ") and current_key:
            current_value.append(stripped[2:].strip().strip("\"'-"))
        elif ":" in stripped:
            if current_key:
                frontmatter[current_key] = "\n".join(current_value).strip()
            current_key = None
            current_value = []
            # Try to parse as key: value
            key, val = stripped.split(":", 1)
            key = key.strip()
            val = val.strip().strip("\"'")
            if val:
                frontmatter[key] = val
    if current_key:
        frontmatter[current_key] = "\n".join(current_value).strip()
    return frontmatter


def _parse_related_skills(raw: Any) -> List[str]:
    """Parse related_skills from various formats."""
    if not raw:
        return []
    if isinstance(raw, str):
        items = [r.strip() for r in raw.strip("[]").split(",") if r.strip()]
    elif isinstance(raw, list):
        items = [str(r).strip() for r in raw if str(r).strip()]
    else:
        return []
    seen: Set[str] = set()
    result: List[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def is_excluded_path(path: Path) -> bool:
    """Check if a path should be excluded from indexing."""
    parts = path.parts
    return any(part in EXCLUDED_SKILL_DIRS for part in parts)


def scan_skills(skills_dir: Path) -> List[Dict[str, Any]]:
    """Scan all SKILL.md files and extract metadata."""
    skills: List[Dict[str, Any]] = []
    parse_errors: List[str] = []

    for skill_md in sorted(skills_dir.rglob("SKILL.md")):
        if not skill_md.is_file():
            continue
        if is_excluded_path(skill_md):
            continue

        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            parse_errors.append(f"Cannot read {skill_md}: {e}")
            continue

        try:
            fm = parse_frontmatter(text)
        except Exception as e:
            parse_errors.append(f"Cannot parse {skill_md}: {e}")
            continue

        # Derive name from directory if frontmatter name is missing
        rel = skill_md.relative_to(skills_dir)
        dir_name = skill_md.parent.name
        fm_name = str(fm.get("name", dir_name)).strip() or dir_name

        # Derive category from path (first directory component)
        parts = rel.parts
        if len(parts) >= 3:
            category = parts[0]
        else:
            category = "general"

        entry = {
            "name": fm_name,
            "category": fm.get("category", category),
            "dir_name": dir_name,
            "path": str(rel),
            "frontmatter_name": fm_name,
            "description": str(fm.get("description", "")).strip().strip("\"'") if fm.get("description") else "",
            "index_description": str(fm.get("index_description", "")).strip().strip("\"'") if fm.get("index_description") else "",
            "related_skills": _parse_related_skills(fm.get("related_skills")),
            "tags": fm.get("tags", []),
            "platforms": fm.get("platforms", []),
            "status": fm.get("status", "active"),
        }
        skills.append(entry)

    return skills, parse_errors


def build_index(skills: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Build the index structure."""
    # Detect name collisions
    name_map: Dict[str, List[str]] = {}
    for s in skills:
        name_map.setdefault(s["name"], []).append(s["path"])

    collisions = {k: v for k, v in name_map.items() if len(v) > 1}

    # Detect name vs dir name mismatches
    mismatches = [
        {"name": s["name"], "dir_name": s["dir_name"], "path": s["path"]}
        for s in skills if s["name"] != s["dir_name"]
    ]

    categories = sorted(set(s["category"] for s in skills))

    return {
        "meta": {
            "total_skills": len(skills),
            "categories": len(categories),
            "parse_failures": 0,  # Filled in by caller
            "name_dir_mismatches": len(mismatches),
            "name_collisions": len(collisions),
            "categories_list": categories,
        },
        "skills": skills,
        "collisions": collisions,
        "mismatches": mismatches,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild skills_index.json from SKILL.md files")
    parser.add_argument("--skills-dir", type=Path,
                        default=Path.home() / ".hermes" / "skills",
                        help="Skills directory to scan (default: ~/.hermes/skills)")
    parser.add_argument("--output", type=Path,
                        default=None,
                        help="Output path (default: <skills_dir>/skills_index.json)")
    args = parser.parse_args()

    skills_dir: Path = args.skills_dir.resolve()
    output_path: Path = args.output or (skills_dir / "skills_index.json")

    if not skills_dir.exists():
        print(f"ERROR: Skills directory does not exist: {skills_dir}", file=sys.stderr)
        return 1

    print(f"Scanning {skills_dir} for SKILL.md files...")
    skills, parse_errors = scan_skills(skills_dir)
    print(f"  Found {len(skills)} skills")
    if parse_errors:
        print(f"  Parse errors: {len(parse_errors)}")
        for err in parse_errors[:10]:
            print(f"    {err}")
        if len(parse_errors) > 10:
            print(f"    ... and {len(parse_errors) - 10} more")

    index = build_index(skills)
    index["meta"]["parse_failures"] = len(parse_errors)

    # Write atomically
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(index, indent=2, ensure_ascii=False, sort_keys=False), encoding="utf-8")
    tmp_path.replace(output_path)

    print(f"\nWrote {output_path}")
    print(f"  Total skills: {index['meta']['total_skills']}")
    print(f"  Categories: {index['meta']['categories']}")
    print(f"  Parse failures: {index['meta']['parse_failures']}")
    print(f"  Name/dir mismatches: {index['meta']['name_dir_mismatches']}")
    print(f"  Name collisions: {index['meta']['name_collisions']}")

    return 0 if not parse_errors else 1


if __name__ == "__main__":
    sys.exit(main())
