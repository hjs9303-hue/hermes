#!/usr/bin/env python3
"""
Rebuild skills_index.json from the canonical skill root.

Roots scanned:
- /skills

Canonicalization:
- skills_index is a derived artifact of ~/.hermes/skills, not an independent source.
- It can be regenerated at any time from the single skill root.

Normalization:
- All skills get description/index_description/trigger
- Auto-derive related_skills from cross-references in skill bodies

Self-healing: if index is missing or corrupt, this script rebuilds from scratch.
"""
import re, sys, json, hashlib, subprocess, os, tempfile
from pathlib import Path

try:
    import yaml
except Exception as e:
    print(f'FAIL yaml_import: {e}')
    sys.exit(1)

BASE = Path(__file__).resolve().parents[1]
SKILL_ROOTS = [
    BASE / 'skills',
    BASE / 'governance' / 'RULE' / 'skills',
]
GOV_RULE_DIR = BASE / 'governance' / 'RULE' / 'skills'

# Reuse the improved frontmatter parser from skill_utils so the index
# generator recovers the same merged fields as the runtime loader.
try:
    import sys as _sys
    _agent_root = str(BASE / 'hermes-agent')
    if _agent_root not in _sys.path:
        _sys.path.insert(0, _agent_root)
    from agent.skill_utils import parse_frontmatter
except Exception:
    parse_frontmatter = None  # type: ignore
# Profile skill directories are symlinks to the canonical root in the current
# runtime.  Do not scan them as additional roots: that creates false duplicate
# skills and makes the index disagree with the loader.
_resolved_roots = []
for _root in SKILL_ROOTS:
    if _root.exists() and _root.is_dir() and _root.resolve() not in _resolved_roots:
        _resolved_roots.append(_root.resolve())
SKILL_ROOTS = [Path(r) for r in _resolved_roots]

DEFAULT_STATUS = 'L2 (Production Ready)'
DEFAULT_METADATA_VERSION = 2


def _has_body_ref(full_path: Path, self_name: str) -> bool:
    """Check if a skill's body contains skill_view or skill_manage call."""
    try:
        text = full_path.read_text(encoding='utf-8', errors='ignore')
        return ('skill_view' in text or 'skill_manage' in text)
    except Exception:
        return False


def _derive_trigger(doc: dict) -> list:
    """Derive trigger keywords from skill metadata fields.

    Preference order: description > index_description > hermes.tags.
    Filters stopwords and preserves only meaningful tokens.
    """
    STOP = {
        'the','and','for','with','from','this','that','when','your','you',
        'can','use','using','into','into','have','has','been','will','would',
        'should','could','may','might','must','are','was','were','not','but',
        'than','then','them','they','their','its','our','out','all','any',
        'each','few','more','most','other','some','such','only','same','also',
        'just','because','about','over','after','before','between','through',
        'during','without','again','there','here','where','what','which','who',
        'whom','whose','why','how','both','each','every','many','much','too',
        'very','own','make','made','take','took','come','came','give','given',
        'keep','kept','look','looked','help','helped','tell','told','ask','asked',
        'work','worked','need','needed','try','tried','call','called','want',
        'wanted','like','liked','feel','felt','set','put','end','get','got',
        'add','added','run','running','see','seen','know','known','think',
        'thought','find','found','say','said','show','shown','read','reading',
        'write','writing','open','opened','close','closed','start','started',
        'stop','stopped','change','changed','create','created','build','built',
        'test','testing','fix','fixed','check','checking','verify','verifying'
    }
    meta = doc.get('metadata')
    if isinstance(meta, dict):
        hermes = meta.get('hermes')
        if isinstance(hermes, dict) and hermes.get('tags'):
            return [str(t) for t in hermes['tags'][:8]]
    desc_val = doc.get('description') or ''
    idx_val = doc.get('index_description') or ''
    if isinstance(desc_val, list):
        desc = ' '.join(str(x) for x in desc_val)
    else:
        desc = str(desc_val)
    if isinstance(idx_val, list):
        idx_desc = ' '.join(str(x) for x in idx_val)
    else:
        idx_desc = str(idx_val)
    text = ' '.join([desc, idx_desc])
    # keep Korean, ASCII word chars, numbers; split on whitespace
    words = re.findall(r"[A-Za-z]{2,}|[\uAC00-\uD7A3]{2,}|[0-9]+", text)
    seen = set()
    trig = []
    for w in words:
        w_lower = w.lower()
        if w_lower not in STOP and w not in seen:
            seen.add(w)
            trig.append(w)
        if len(trig) >= 5:
            break
    return trig


def _derive_related(text: str, all_skill_names: set, self_name: str = '') -> list:
    """Extract skill references from skill body text."""
    refs = re.findall(r"skill_view\(name=['\"]([^'\"]+)['\"]\)", text)
    # Restrict backtick extraction to plausible skill-name tokens and exclude
    # markdown list artifacts, path fragments, and long non-skill strings.
    # Allow leading digits because canonical skill names like `5434-5435-promotion-verification`
    # begin with digits.
    backticks = re.findall(r"`([a-z0-9][a-z0-9-]{1,62})`", text)
    filtered = []
    skip_prefixes = ('-', '*', '>', '#', '.', '/', '\\', '~')
    for token in backticks:
        low = token.lower()
        if any(low.startswith(p) for p in skip_prefixes):
            continue
        if '/' in token or '\\' in token or token.startswith('..'):
            continue
        if token not in all_skill_names:
            continue
        if token == self_name:
            continue
        filtered.append(token)
    combined = set(refs + filtered)
    return [r for r in sorted(combined) if r in all_skill_names and r != self_name][:8]


def _derive_category_from_path(path: Path) -> str:
    """Derive a skill category from its directory structure."""
    try:
        rel = path.relative_to(BASE)
    except Exception:
        return 'root'
    parts = [p for p in rel.parts if p not in {'skills', 'profiles', 'governance', 'RULE'} and not p.startswith('.')]
    if not parts:
        return 'root'
    # Skip profile segment if present
    if parts[0].startswith('profile') and len(parts) > 1:
        parts = parts[1:]
    # governance/RULE/skills/<prefix>-<name>/SKILL.md -> <prefix>가 category
    # e.g. governance/RULE/skills/system-maintenance-backup/SKILL.md -> category='system-maintenance'
    # e.g. governance/RULE/skills/analysis-judgment-investigation/SKILL.md -> category='analysis-judgment'
    if rel.parts and len(rel.parts) >= 2 and rel.parts[0] == 'governance':
        if len(parts) >= 1:
            prefix_full = parts[0]
            # "system-maintenance-backup" -> "system-maintenance"
            # "analysis-judgment-investigation" -> "analysis-judgment"
            # "user-request-handling-telegram" -> "user-request-handling"
            if '-' in prefix_full:
                return '-'.join(prefix_full.split('-')[:2])
            return prefix_full
        return 'root'
    # Use first meaningful directory-like segment as category
    # Exclude top-level single-skill dirs by heuristic: if next part exists, current is category
    if len(parts) >= 2 and (BASE / 'skills' / parts[0]).is_dir():
        return parts[0]
    return 'root'


def _normalize(doc: dict, text: str, all_skill_names: set, all_archive_names: set, path: Path) -> dict:
    desc_val = doc.get('description')
    if isinstance(desc_val, list):
        desc = ' '.join(str(x) for x in desc_val).strip()
    else:
        desc = (desc_val or '').strip()
    if not desc:
        idx_val = doc.get('index_description')
        if isinstance(idx_val, list):
            desc = ' '.join(str(x) for x in idx_val).strip()
        else:
            desc = (idx_val or '').strip()
    # Extract first meaningful line from body, skipping frontmatter fences.
    # Some skills duplicate fields in body after closing `---`, so body
    # is a better source than raw text.
    first = ''
    fm_end = re.search(r"\n---\s*\n", text)
    body_text = text[fm_end.end():] if fm_end else text
    for line in body_text.splitlines():
        s = line.strip()
        if s and s != '---':
            first = s
            break
    first = re.sub(r'\*\*(.*?)\*\*', r'\1', first)
    first = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', first)
    idx_val = doc.get('index_description')
    if isinstance(idx_val, list):
        idx = ' '.join(str(x) for x in idx_val).strip()
    elif idx_val:
        idx = str(idx_val)
    else:
        idx = first[:120] + ('...' if len(first) > 120 else '')
    trigger = doc.get('trigger') or []
    if isinstance(trigger, str):
        trigger = [t.strip() for t in re.split(r'[,\n]', trigger) if t.strip()]
    elif not isinstance(trigger, list):
        trigger = []
    derived_trigger = doc.get('triggers') or _derive_trigger({'description': desc, 'index_description': idx, 'metadata': doc.get('metadata')})
    if not trigger:
        trigger = derived_trigger
    else:
        # Supplement sparse frontmatter triggers with derived keywords.
        seen = {t.lower() for t in trigger if isinstance(t, str)}
        for t in derived_trigger:
            if isinstance(t, str) and t.lower() not in seen and len(trigger) < 10:
                trigger.append(t)
    raw_related = doc.get('related_skills')
    derived_related = _derive_related(text, all_skill_names, doc.get('name', ''))
    # Exclude archive skills from derived related links so active graphs
    # do not gain edges into archived entries.
    derived_related = [r for r in derived_related if r not in all_archive_names]
    # Validate raw frontmatter related_skills: drop malformed entries and
    # non-existent skill names before merging. Handle malformed list items
    # and accidental string values from bad frontmatter.
    cleaned_raw = []
    if isinstance(raw_related, list):
        for item in raw_related:
            if not isinstance(item, str):
                continue
            item = item.strip()
            if not item or item.lower() in {'-', '*', '>', '#', ''}:
                continue
            if '/' in item or '\\' in item or item.startswith('..'):
                continue
            if item in all_archive_names:
                continue
            if item in all_skill_names:
                cleaned_raw.append(item)
    elif isinstance(raw_related, str):
        val = raw_related.strip()
        if val and val.lower() not in {'-', '*', '>', '#', ''}:
            # parse_frontmatter may return a raw multi-line string for
            # YAML list blocks; split into items and validate each.
            if '\n' in val or val.startswith('- '):
                for line in val.splitlines():
                    line = line.strip()
                    if not line or line.startswith('- '):
                        item = line[2:].strip() if line.startswith('- ') else ''
                    else:
                        item = line
                    if not item or item.lower() in {'*', '>', '#', ''}:
                        continue
                    if '/' in item or '\\' in item or item.startswith('..'):
                        continue
                    if item in all_archive_names:
                        continue
                    if item in all_skill_names:
                        cleaned_raw.append(item)
            else:
                if val in all_skill_names and val not in all_archive_names:
                    cleaned_raw.append(val)
    if not cleaned_raw:
        merged = derived_related[:8]
    else:
        merged = list(dict.fromkeys(cleaned_raw + derived_related))[:8]
    # Category determination: governance/RULE/skills/<prefix>-<name>/SKILL.md
    # The directory prefix is the authoritative category, overriding any
    # hardcoded category field in frontmatter (which is often stale/incorrect).
    rel_for_cat = str(path.relative_to(BASE))
    if rel_for_cat.startswith('governance/'):
        parts = [p for p in rel_for_cat.split('/') if p not in {'governance', 'RULE', 'skills'} and not p.startswith('.')]
        if parts and '-' in parts[0]:
            # "system-maintenance-batch-parallel-execution" -> "system-maintenance"
            prefix_cat = '-'.join(parts[0].split('-')[:2])
            category = prefix_cat
            explicit_category = True
        else:
            explicit_category = bool(doc.get('category') and str(doc.get('category')).strip().lower() not in {'', 'unknown', 'governance'})
            if not explicit_category:
                category = _derive_category_from_path(path) if parts else 'root'
    else:
        category = doc.get('category')
        explicit_category = bool(category and str(category).strip().lower() not in {'', 'unknown'})
        if not explicit_category:
            category = _derive_category_from_path(path)
    out = dict(doc)
    out['description'] = desc
    out['index_description'] = idx.strip()
    out['trigger'] = trigger[:10]
    out['category'] = category
    out['derived_category'] = not explicit_category
    out.setdefault('status', DEFAULT_STATUS)
    out.setdefault('metadata_version', DEFAULT_METADATA_VERSION)
    # Always overwrite related_skills so malformed source frontmatter is
    # replaced with the cleaned/derived set. Avoids preserving bad strings.
    out['related_skills'] = merged
    return out


skills = {}
duplicates = {}
seen_hashes = {}

EXCLUDED_DIR_PARTS = {
    '.git', '.github', '.hub', '.archive', '.venv', 'venv', 'node_modules',
    'site-packages', '__pycache__', '.tox', '.nox', '.pytest_cache', '.mypy_cache', '.ruff_cache',
}
EXCLUDED_TRASH_PARTS = {'.trash_backup_*', 'deleted_skills', 'deleted_skills_remaining', '.trash'}
SUPPORT_DIRS = {'references', 'templates', 'assets', 'scripts'}
GOV_RULE_DIR_NAME = 'governance'


def _is_excluded(path: Path) -> bool:
    parts = path.parts
    if any(part in EXCLUDED_DIR_PARTS for part in parts):
        return True
    for part in parts:
        if part.startswith('.trash_backup_') or part in EXCLUDED_TRASH_PARTS:
            return True
    for idx, part in enumerate(parts[:-1]):
        if part in SUPPORT_DIRS and idx > 0 and (Path(*parts[:idx]) / 'SKILL.md').exists():
            return True
    return False


# First pass: collect all skill names for cross-reference.
# Archive skills are excluded from cross-referencing so active skills
# do not derive related_skills links into archived entries.
all_names = set()
all_archive_names = set()
for root in SKILL_ROOTS:
    for p in sorted(root.rglob('SKILL.md')):
        if _is_excluded(p):
            continue
        try:
            text = p.resolve().read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        try:
            doc, _ = parse_frontmatter(text)
        except Exception:
            continue
        if not isinstance(doc, dict) or not doc.get('name'):
            continue
        rel = str(p.relative_to(BASE))
        is_archive = '/archive/' in rel or (doc.get('category') or '').lower() == 'archive'
        if is_archive:
            all_archive_names.add(doc['name'])
        else:
            all_names.add(doc['name'])

# Second pass: build index with related_skills.
# Archive skills are still indexed, but their related_skills are filtered
# to exclude archive targets so active graphs stay clean.
for root in SKILL_ROOTS:
    for p in sorted(root.rglob('SKILL.md')):
        if _is_excluded(p):
            continue
        try:
            real = p.resolve()
        except Exception:
            continue
        text = real.read_text(encoding='utf-8', errors='ignore')
        try:
            doc, _ = parse_frontmatter(text)
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        doc = _normalize(doc, text, all_names, all_archive_names, p)
        rel = str(p.relative_to(BASE))
        is_archive = '/archive/' in rel or (doc.get('category') or '').lower() == 'archive'
        if is_archive:
            doc['related_skills'] = [r for r in (doc.get('related_skills') or []) if r not in all_archive_names]
            doc['related_skills'] = doc['related_skills'][:8]
        name = doc.get('name') or p.parent.name
        h = hashlib.sha256(text.encode('utf-8', errors='ignore')).hexdigest()
        rel = str(p.relative_to(BASE))

        if name not in skills:
            skills[name] = {
                'name': name,
                'path': rel,
                'hash': h,
                'category': doc.get('category'),
                'derived_category': doc.get('derived_category', False),
                'status': doc.get('status'),
                'description': doc.get('description'),
                'index_description': doc.get('index_description'),
                'trigger': doc.get('trigger') or [],
                'related_skills': doc.get('related_skills') or [],
                'metadata_version': doc.get('metadata_version'),
                'scope': 'global',
                'canonical_path': rel,
            }
            seen_hashes[name] = h
        else:
            # If the existing entry is from skills/ or profiles/ and this is from governance/RULE/skills/,
            # prefer the governance/RULE version as the canonical source for the same skill.
            existing_path = skills[name].get('path', '')
            if rel.startswith('governance/') and not existing_path.startswith('governance/'):
                # Replace with governance/RULE version
                skills[name] = {
                    'name': name,
                    'path': rel,
                    'hash': h,
                    'category': doc.get('category'),
                    'derived_category': doc.get('derived_category', False),
                    'status': doc.get('status'),
                    'description': doc.get('description'),
                    'index_description': doc.get('index_description'),
                    'trigger': doc.get('trigger') or [],
                    'related_skills': doc.get('related_skills') or [],
                    'metadata_version': doc.get('metadata_version'),
                    'scope': 'global',
                    'canonical_path': rel,
                }
                seen_hashes[name] = h
                duplicates.setdefault(name, []).append(rel)
            else:
                if h == seen_hashes.get(name):
                    duplicates.setdefault(name, []).append(rel)
                else:
                    duplicates.setdefault(name, []).append(rel)

# Load task index
task_index = {}
task_path = BASE / 'runtime/registry/skill_task_index.json'
if task_path.exists():
    try:
        task_index = json.loads(task_path.read_text(encoding='utf-8')).get('map', {})
    except Exception:
        task_index = {}

good = 0
for s in skills.values():
    if s.get('description') and s.get('index_description') and len(s.get('trigger') or []) >= 3:
        good += 1
quality_score = round(good / max(len(skills), 1), 2)

# Hub graph: connect isolated skills to category hubs.
# Hubs are computed from the current graph after indexing, so no
# hardcoded stale map is needed.
hub_connections = 0
default_hub = 'knowledge-pipeline-stewardship'

# Compute actual hubs from the indexed graph so categories connect to
# the current most-connected skill without any hardcoded stale map.
cat_skills = {}
for n, data in skills.items():
    c = data.get('category')
    if c:
        cat_skills.setdefault(c, []).append(n)
actual_hubs = {}
for cat_name, members in cat_skills.items():
    if not members:
        continue
    best = max(members, key=lambda n: len(skills[n].get('related_skills') or []))
    actual_hubs[cat_name] = best

for s in skills.values():
    name = s.get('name', '')
    rel = s.get('related_skills') or []
    cat = s.get('category', '')
    # Connect to the category hub (highest-connected skill in this category).
    hub = actual_hubs.get(cat) or default_hub
    if hub == name:
        # This skill is the sole member of its category; connect it to
        # the global default hub so it is not left isolated.
        hub = default_hub
    if hub and hub in skills and hub not in rel:
        rel.append(hub)
    # Strengthen weak connections to at least 3.
    if len(rel) < 3:
        # 2. category peer (up to 1)
        cat_peers = [n for n in skills if n != name and n not in rel and skills[n].get('category') == cat]
        cat_peers.sort(key=lambda n: len(skills[n].get('related_skills') or []), reverse=True)
        for peer in cat_peers[:1]:
            if peer not in rel:
                rel.append(peer)
        # 3. 2-hop neighbors from current connections
        if len(rel) < 3:
            for neighbor in list(rel):
                for n2 in skills[neighbor].get('related_skills') or []:
                    if n2 != name and n2 not in rel and n2 in skills:
                        rel.append(n2)
                        if len(rel) >= 3:
                            break
                if len(rel) >= 3:
                    break
        # 4. fallback: any connected skill not already linked
        if len(rel) < 3:
            for n, data in skills.items():
                if n != name and n not in rel:
                    rel.append(n)
                    if len(rel) >= 3:
                        break
    s['related_skills'] = list(dict.fromkeys(rel))[:8]
    hub_connections += 1

# Source skills are read-only. Normalization applies only to the derived index.

# Preserve runtime-derived metadata across rebuilds when possible.
usage_file = BASE / 'runtime/state/skill_usage.json'
prev_index = {}
prev_usage = {}
idx_path = BASE / 'runtime/registry/skills_index.json'
legacy_idx_path = BASE / 'skills/skills_index.json'
for candidate in (idx_path, legacy_idx_path):
    if candidate.exists():
        try:
            prev_index = json.loads(candidate.read_text(encoding='utf-8'))
        except Exception:
            prev_index = {}
        break
if usage_file.exists():
    try:
        prev_usage = json.loads(usage_file.read_text(encoding='utf-8')).get('skills', {})
    except Exception:
        prev_usage = {}
prev_by_name = {s.get('name'): s for s in prev_index.get('skills', []) if isinstance(s, dict)}

def _build_runtime_refs() -> set:
    refs=set()
    for root in (BASE/'hermes-agent/agent', BASE/'hermes-agent/tools', BASE/'hermes-agent/cron', BASE/'hermes-agent/gateway', BASE/'hermes-agent/hermes_cli', BASE/'scripts', BASE/'resources/cron'):
        if not root.exists():
            continue
        for fp in root.rglob('*'):
            if not fp.is_file() or fp.suffix not in {'.py','.sh','.bash','.yaml','.yml','.json','.md'}:
                continue
            try:
                txt=fp.read_text(errors='ignore')
            except Exception:
                continue
            for m in re.finditer(r'skill_(?:view|manage)\(name=[\'"]([^\'"]+)[\'"]', txt):
                refs.add(m.group(1))
    return refs


def _usage_stats(name):
    rec = prev_usage.get(name)
    if isinstance(rec, dict):
        return {
            'calls': rec.get('calls') or 0,
            'success': rec.get('success') or 0,
            'failure': rec.get('failure') or 0,
            'last_used': rec.get('last_used') or rec.get('last_used_at'),
            'average_confidence': rec.get('average_confidence'),
        }
    old = prev_by_name.get(name, {}).get('usage')
    if isinstance(old, dict):
        return old
    return {'calls': 0, 'success': 0, 'failure': 0, 'last_used': None, 'average_confidence': None}

_RUNTIME_REFS = _build_runtime_refs()

for s in skills.values():
    s['usage'] = _usage_stats(s['name'])
    prev_meta = prev_by_name.get(s['name'], {})
    s['deprecated'] = prev_meta.get('deprecated', False)
    s['duplicate_of'] = prev_meta.get('duplicate_of')
    s['duplicate_group_representative'] = prev_meta.get('duplicate_group_representative', s['name'])
    s['consumer_count'] = prev_meta.get('consumer_count', 0)
    s['load_path'] = prev_meta.get('load_path', s.get('path'))
    s['last_runtime_verified'] = prev_meta.get('last_runtime_verified')

new_index = {
    'total': len(skills),
    'skills': sorted(skills.values(), key=lambda x: x['name']),
    'duplicates': duplicates,
    'task_index': task_index,
    'usage': {'last_updated': None, 'skills': {}},
    'quality': {
        'score': quality_score,
        'good': good,
        'total': len(skills),
        'last_autofill': None,
        'notes': 'Single-root index; skills are read-only after creation',
    },
    'fallback': {
        'enabled': True,
        'note': 'If this index is missing or corrupt, scan ~/.hermes/skills directly',
    },
}
idx_path = BASE / 'runtime/registry/skills_index.json'
idx_path.parent.mkdir(parents=True, exist_ok=True)
# Validate a sibling candidate before atomically publishing. Failure leaves
# the existing index and compatibility paths untouched.
candidate = None
try:
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                     dir=idx_path.parent, prefix='.skills_index-',
                                     suffix='.json', delete=False) as out:
        candidate = Path(out.name)
        json.dump(new_index, out, ensure_ascii=False, indent=2)
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())
    gate = subprocess.run(
        [sys.executable, str(BASE / 'scripts/skill_index_quality_gate.py'),
         '--index', str(candidate)], capture_output=True, text=True)
    print(gate.stdout.strip())
    if gate.returncode != 0:
        print(f'QUALITY_GATE_FAILED: {gate.stderr.strip()}')
        sys.exit(1)
    candidate.chmod(idx_path.stat().st_mode & 0o777 if idx_path.exists() else 0o644)
    os.replace(candidate, idx_path)
finally:
    if candidate is not None:
        candidate.unlink(missing_ok=True)

print(f'wrote_skills_index total={len(skills)} duplicates={len(duplicates)} quality_score={quality_score} hub_connections={hub_connections}')
print('write_back: disabled (source skills are read-only)')
body_ref_missing = sum(1 for s in skills.values() if not _has_body_ref(BASE / s.get('path',''), s.get('name','')))
print(f'body_ref_missing: {body_ref_missing} of {len(skills)} skills missing body skill_view/skill_manage call')
