# YAML Anti-Patterns 2026-08-05

This session hit these YAML creation failures repeatedly. Treat them as class-level rules.

## Single-Document Rule
- WRONG: `---` frontmatter, then body text, then another `---`
- RIGHT: `---` only at the very start, no second `---`
- If you need a visual separator in the body, use blank lines or indented block scalars.

## Description and Body Collision
- WRONG: multiline 정책 text in `description:`, or `key: value`-looking strings in body text that `safe_load` parses as mappings
- RIGHT: keep `description` to one sentence; put 정책 text under `rule: |` or outside YAML mappings

## Length Limits
- Keep `description` under 100 characters when possible
- Move long context into SKILL.md body text

## Verification After Creation
1. Run `yaml.safe_load()` on the new file
2. Assert expected top-level keys exist
3. Verify values match intent, not just parse success

## Binary-File False Negative
- `read_file` can return `Binary file` for UTF-8 text with encoding issues
- Fallback: `python3 -c "print(Path(p).read_bytes()[:N])"` for hex inspection, then `read_text(errors='replace')`
- If null bytes are present, rewrite the file entirely instead of patching
