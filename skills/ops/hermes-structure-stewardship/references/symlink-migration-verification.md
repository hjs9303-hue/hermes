# Symlink Migration Verification Recipe

Use this when converting profile-local real directories/files to symlinks pointing to canonical.

## Trigger
- profile-local governance, skills, scripts, or runtime artifacts are real files/directories instead of symlinks
- User asks for "cleaner structure", "5-year maintainable design", or "symlink consolidation"

## Steps
1. Inventory bot-local real files and canonical files
2. Compute common relative paths and md5 hashes
3. Report diffs before any migration
4. Migrate only after user sees diff report
5. Verify with `readlink -f` after migration

## Verification script pattern
```python
from pathlib import Path
import hashlib

bot = Path('/home/fred9303/.hermes/profiles/<bot>/<target>')
canon = Path('/home/fred9303/.hermes/<target>')

bot_files = {p.relative_to(bot): p for p in bot.rglob('*') if p.is_file() and not p.is_symlink()}
canon_files = {p.relative_to(canon): p for p in canon.rglob('*') if p.is_file() and not p.is_symlink()}

common = set(bot_files.keys()) & set(canon_files.keys())
diffs = []
for rel in sorted(common):
    hb = hashlib.md5(bot_files[rel].read_bytes()).hexdigest()
    hc = hashlib.md5(canon_files[rel].read_bytes()).hexdigest()
    if hb != hc:
        diffs.append((str(rel), hb[:8], hc[:8]))

print(f'common={len(common)} diffs={len(diffs)}')
for name, hb, hc in diffs:
    print(f'  {name}: bot={hb} canon={hc}')
```

## Output interpretation
- `diffs=0`: safe to symlink, no content divergence
- `diffs>0`: review each file, decide sync/migrate/keep-separate before symlinking

## Common finding
- `.snapshot/`, session reports, and operational logs often exist only in bot-local
- These are operational data, not policy — preserve in place or archive separately
