# Concept Graph Session Notes

## 2026-08-05 Debug Findings

### Heading Regex Failure

Symptom: `## 헷갈리는 개념 / 비교` section extraction returned empty string.

Root cause: `re.escape("헷갈리는 개념 / 비교")` escapes the space as literal `\ `, but markdown headings use flexible whitespace (` ` or `  ` or `\t`).

Fix:
```python
escaped = re.escape(heading).replace(r"\ ", r"\s+")
pattern = re.compile(rf"^##\s+{escaped}\s*\n(.*?)(?=\n##\s+|\Z)", re.MULTILINE | re.DOTALL)
```

### Subject Key Mapping

Symptom: Graph builder returned 0 edges for all subjects.

Root cause: `subject_key()` used top-level directory only, mapping `1_기계일반` to a single bucket. But `SUBJECT_MAP` keys were `1_기계일반/1-6_열역학` style, so mapping failed and returned the raw key string.

Fix: use two-level key:
```python
def subject_key(path: Path) -> str:
    rel = path.relative_to(ROOT)
    parts = list(rel.parts)
    key = "/".join(parts[:2]) if len(parts) >= 2 else parts[0]
    return SUBJECT_MAP.get(key, key)
```

### Graph Quality Failure Mode

Old builder: text-mention frequency produced hub nodes like `축`, `기어`, `변형률` across all files. These are valid mechanical concepts but were not educational neighbors for unrelated files like `EDM방전가공` or `정보_처리`.

New builder: education-priority edge extraction reduced this noise, but only after fixing subject-key mapping and heading regex.
