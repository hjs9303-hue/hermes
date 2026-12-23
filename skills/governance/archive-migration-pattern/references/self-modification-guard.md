# Self Modification Guard

Problem:
- `archive_path_migrate.py` rewrote its own file because it scanned itself.
- This caused spurious "changed=1" on every run and made the report misleading.

Fix:
- Add `SELF_NAME` exclusion to `should_skip()` before scanning.
- Verify with a second run: changed count must be 0 if no other files need rewriting.

Pattern:
```python
SELF_NAME = 'archive_path_migrate.py'
if path.name == SELF_NAME:
    return True
```
