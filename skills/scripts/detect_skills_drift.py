#!/usr/bin/env python3
"""
Skills Drift Detector - 5년 유지 구조 드리프트 자동 감지
실행: python skills/scripts/detect_skills_drift.py
"""
import re, json, sys, yaml
from pathlib import Path
from collections import defaultdict

SKILL_DIR = Path(__file__).resolve().parent.parent
IDX_PATH = SKILL_DIR / 'skills_index.json'
# Bundled skills (from hermes-agent core) that are valid references but not in
# the profile skills index. These should NOT be flagged as broken references.
BUNDLED_SKILLS_PATH = Path.home() / '.hermes' / 'hermes-agent' / 'skills'

def _load_bundled_skill_names():
    """Load skill names from the bundled hermes-agent skills directory."""
    if not BUNDLED_SKILLS_PATH.exists():
        return set()
    names = set()
    for sf in BUNDLED_SKILLS_PATH.rglob('SKILL.md'):
        if not sf.is_file():
            continue
        try:
            text = sf.read_text(encoding='utf-8', errors='replace')[:4000]
            m = re.match(r'^---\s*\n(.*?)(?:\n?---\s*\n|$)', text, re.DOTALL)
            if m:
                fm = yaml.safe_load(m.group(1))
                if fm and fm.get('name'):
                    names.add(str(fm.get('name')))
        except Exception:
            pass
    return names

BUNDLED_SKILL_NAMES = _load_bundled_skill_names()

HUB_SKILLS = {
    'investigation-cache-architecture',       # governance: investigation/조사 캐시 3계층
    'skill-library-stewardship',              # governance: skill library health (successor to skill-knowledge-compound-maintainer)
    'canonical-structure-governance',         # governance: SSOT, runtime verification, structure
    'systemd-operational-verification',       # ops: runtime/service verification
    'evidence-based-system-modification',     # execution-change: E2E change workflow
    'investment-chart-engine-maintenance',    # investment: chart engine maintenance and contracts
}

def parse_skill(text):
    m = re.match(r'^---\s*\n(.*?)(?:\n?---\s*\n|$)', text, re.DOTALL)
    if not m:
        # No frontmatter — this is a valid body-only skill. Return None
        # name from directory; the drift detector treats None as a parse
        # failure only if the caller checks for a name. We return a dict
        # with name=None so callers can fall back to directory name.
        return None
    fm = m.group(1)
    name = cat = None
    related = []
    for line in fm.split('\n'):
        if line.startswith('name:'): name = line.split(':', 1)[1].strip()
        elif line.startswith('category:'): cat = line.split(':', 1)[1].strip()
    rel_m = re.search(r'^related_skills:\s*\n(?:\s+-\s+.*\n?)+', fm, re.MULTILINE)
    if rel_m:
        related = [i.strip() for i in re.findall(r'^\s+-\s+(.+)$', rel_m.group(0), re.MULTILINE)]
    return {'name': name, 'category': cat, 'related_skills': related}

def main():
    errors = []
    warnings = []

    # 1. Index vs disk sync
    if not IDX_PATH.exists():
        errors.append("skills_index.json not found - run rebuild first")
        sys.exit(1)

    idx_raw = json.loads(IDX_PATH.read_text())
    idx = idx_raw['skills']
    idx_total = idx_raw.get('meta', {}).get('total_skills', len(idx))
    idx_names = {s['name'] for s in idx}

    disk_names = set()
    for md in SKILL_DIR.rglob('SKILL.md'):
        if not md.is_file():
            continue  # Skip directory-named SKILL.md (artifact from backup snapshots)
        # Skip excluded directories (.trash, archive, .snapshot, etc.)
        if '.trash' in md.parts or 'archive' in md.parts or '.snapshot' in md.parts:
            continue
        disk_names.add(md.parent.name)

    missing_in_idx = disk_names - idx_names
    missing_on_disk = idx_names - disk_names
    if missing_in_idx:
        warnings.append(f"Skills on disk but not in index: {sorted(missing_in_idx)}")
    if missing_on_disk:
        errors.append(f"Skills in index but not on disk: {sorted(missing_on_disk)}")

    # 2. Frontmatter parse failures
    # Only flag as parse failure if the file has frontmatter delimiters but
    # is missing the required name field. Body-only skills (no frontmatter at
    # all) are valid and use the directory name as the skill name.
    parse_fails = []
    for md in SKILL_DIR.rglob('SKILL.md'):
        if not md.is_file():
            continue
        if '.trash' in md.parts or 'archive' in md.parts or '.snapshot' in md.parts:
            continue
        text = md.read_text()
        m = re.match(r'^---\s*\n(.*?)(?:\n?---\s*\n|$)', text, re.DOTALL)
        if m:  # Has frontmatter delimiters
            parsed = parse_skill(text)
            if not parsed or not parsed['name']:
                parse_fails.append(str(md.relative_to(SKILL_DIR)))
    
    if parse_fails:
        errors.append(f"Parse failures ({len(parse_fails)}): {parse_fails[:5]}")

    # 3. related_skills body drift
    body_drift = []
    for md in SKILL_DIR.rglob('SKILL.md'):
        if not md.is_file():
            continue
        if '.trash' in md.parts or 'archive' in md.parts or '.snapshot' in md.parts:
            continue
        text = md.read_text()
        m = re.match(r'^---\s*\n(.*?)(?:\n?---\s*\n|$)', text, re.DOTALL)
        if m:
            fm = m.group(1)
            body = text[m.end():]
            in_fm = bool(re.search(r'^related_skills:\s*\n(?:\s+-\s+.*\n?)+', fm, re.MULTILINE))
            in_body = bool(re.search(r'^related_skills:\s*\n(?:\s+-\s+.*\n?)+', body, re.MULTILINE))
            if in_body and not in_fm:
                body_drift.append(md.parent.name)
    
    if body_drift:
        errors.append(f"related_skills in body (not frontmatter): {body_drift}")

    # 4. Hub connectivity
    no_hub = []
    for s in idx:
        # Hub skills themselves are exempt
        if s['name'] in HUB_SKILLS:
            continue
        if not any(h in s.get('related_skills', []) for h in HUB_SKILLS):
            no_hub.append(s['name'])
    
    if len(no_hub) > 5:  # Threshold: >5 unconnected is concerning
        warnings.append(f"Unconnected skills: {len(no_hub)}/{idx_total} (threshold: 5)")

    # 5. Broken reference detection (복리구조 integrity)
    # Detect skills that reference other skills by name but the target is
    # not in the active index (archived, deleted, or misspelled). Bundled
    # hermes-agent skills (e.g. hermes-agent, claude-code) are valid cross-system
    # references and are excluded from this check.
    idx_name_set = idx_names | BUNDLED_SKILL_NAMES
    broken_refs = []
    for s in idx:
        for ref in s.get('related_skills', []):
            if ref and ref not in idx_name_set:
                broken_refs.append((s['name'], ref))
    if broken_refs:
        errors.append(f"Broken related_skills references ({len(broken_refs)}): {broken_refs[:10]}")

    # 6. Frontmatter field coverage (pipeline integrity)
    # Verify that every frontmatter field consumed by the runtime (snapshot,
    # system prompt) is actually populated. If a skill declares related_skills
    # in frontmatter but it's missing from the index snapshot, the compound
    # graph (복리구조) silently breaks — the model never sees the connection.
    snapshot_path = Path.home() / '.hermes' / '.skills_prompt_snapshot.json'
    if snapshot_path.exists():
        try:
            snap = json.loads(snapshot_path.read_text(encoding='utf-8'))
            snap_by_name = {s.get('frontmatter_name', s.get('skill_name', '')): s for s in snap.get('skills', [])}
            missing_fields = []
            for s in idx:
                snap_entry = snap_by_name.get(s['name'])
                if snap_entry is None:
                    continue
                if 'related_skills' not in snap_entry:
                    missing_fields.append(s['name'])
            if missing_fields:
                errors.append(f"related_skills missing from snapshot for {len(missing_fields)} skills (pipeline drift): {missing_fields[:5]}")
        except Exception:
            pass  # snapshot parse error is non-fatal here

    # Report
    print("=== Skills Drift Detection ===")
    if errors:
        print(f"ERRORS ({len(errors)}):")
        for e in errors:
            print(f"  - {e}")
    if warnings:
        print(f"WARNINGS ({len(warnings)}):")
        for w in warnings:
            print(f"  - {w}")
    if not errors and not warnings:
        print("OK: No drift detected.")
    elif not errors:
        print("\nResult: PASS (warnings only)")

    sys.exit(1 if errors else 0)

if __name__ == '__main__':
    main()
