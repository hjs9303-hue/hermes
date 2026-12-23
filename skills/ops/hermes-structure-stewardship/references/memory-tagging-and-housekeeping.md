# Memory Tagging and Housekeeping Reference

Long-term memory structure requires stable tags and automated cleanup. This reference documents the canonical tag set, housekeeping scripts, and cron integration.

## Canonical tags

- `[RULE]` operational policies, prohibitions, obligations
- `[ENV]` environment facts, paths, hardware, external constraints
- `[SKILL-REF]` pointers to skills/scripts; keep canonical detail in the skill file, not memory
- `[PREF]` user preferences and style corrections
- `[SESSION]` transient session context; prune after retention window

## Tag placement rules

1. Every new memory entry MUST start with a canonical tag.
2. When consolidating, merge same-tag duplicates by keeping the longer text.
3. Sort final memory by tag order: `[RULE]`, `[ENV]`, `[SKILL-REF]`, `[PREF]`, `[SESSION]`.
4. Untagged or Korean pseudo-tagged entries (`[운영규칙 ...]`) MUST be normalized during the next consolidation pass.
5. Auto housekeeping: run `memory_housekeeper.py` daily via cron to dedupe and reorder.

## Coverage target

≥80% tagged entries. Below that triggers manual normalization.

## Scripts

- `scripts/memory_housekeeper.py` — deterministic dedupe + tag ordering. Reads entries from stdin or file, writes consolidated entries to stdout.
- `scripts/memory_housekeeper_wrapper.py` — cron wrapper for no_agent jobs. Reads current memory, runs housekeeper, writes report to `/tmp/memory_housekeeping_report.txt`.

## Cron

Job name: `memory-housekeeper`
Schedule: `0 3 * * *`
Script: `memory_housekeeper_wrapper.py`
Repeat: `forever`

## Concurrency

Do not run housekeeping on memory files while another session is reading them. Use `flock` or `session_coordination.json` when running from cron.

## Related

- `memory-consolidation` skill for higher-level memory lifecycle
- `hermes-structure-stewardship` SKILL.md for symlink and SSOT policy
