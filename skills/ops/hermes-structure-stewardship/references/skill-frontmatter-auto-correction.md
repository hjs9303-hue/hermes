# Skill Frontmatter Auto-Correction

Use this when bulk-fixing SKILL.md metadata across many skills.

## Trigger
- skills frontmatter missing `tags:` or `related_skills:`
- Skills registry/autoload cannot filter or connect skills without these fields
- User asks for "structure cleanup", "skill metadata fix", or "frontmatter normalization"

## Correction rules
1. If `tags:` is missing, add `tags: ["auto-generated"]`
2. If `related_skills:` is missing, add `related_skills: []`
3. Do NOT infer tags from filename or content in the first pass
4. Content-based related skill recommendations are a 2nd pass

## Implementation pattern
```python
from pathlib import Path

for skill_md in Path('skills').rglob('**/SKILL.md'):
    txt = skill_md.read_text()
    if not txt.startswith('---'):
        continue
    if 'tags:' not in txt:
        txt = txt.replace('---', '---\ntags: ["auto-generated"]', 1)
    if 'related_skills:' not in txt:
        txt = txt.replace('---\n', '---\nrelated_skills: []\n', 1)
    skill_md.write_text(txt)
```

## Verification
- Count skills with valid frontmatter before/after
- Target: ≥80% coverage
- Below target: manual normalization pass needed
