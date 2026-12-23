# Ad-hoc Verification Loop Fix

## Problem

`검증-discipline` Rule 15 mandates ad-hoc 검증 after file changes. Without a 표준 test path, the system repeatedly:
1. Detects changed files.
2. Creates `/tmp/hermes-verify-*` script.
3. Runs it.
4. Forgets the result next turn.
5. Repeats from step 1.

This wastes turns, produces noisy output, and can trigger style-rule violations.

## Fix

Add a 표준 self-검증 entrypoint to the script itself:

```python
def self_verify():
    import json, sys
    from pathlib import Path
    # lightweight checks: syntax, imports, expected output shape
    ...

if __name__ == '__main__':
    if '--verify' in sys.argv:
        sys.exit(0 if self_verify() else 1)
```

Then update the governing 스킬/rule to:
- Check for `--verify` before creating ad-hoc scripts.
- Treat `--verify` exit code 0 as sufficient proof.
- Persist results to `런타임/검증/<script>_verify.json` so the next session can read them.

## When to apply

Any script that is edited more than once per month and is checked by Rule 15.
