# Quarantine Inventory Session Reference

Date: 2026-08-06
Session: supervisor_bot

## Discovery

- Total quarantine entries: 11,389
- Broken symlinks: 87
- Categories: archive 10,537, history/snapshot 442, backup 148, broken 93, others 169
- Key finding: quarantine is an **archive store for deprecated assets**, not a deletion staging area.

## Policy Evidence

- DECISION-2026-07-13: Profile cleanup = archive move only, never delete
- DECISION-20260805_064031: quarantine-lifecycle cron proposed, 30-day observation then delete/restore
- LESSON-20260805_051858: readlink -f confirmation, quarantine path fixed values

## Classification Result (dry-run)

- ARCHIVE_CANDIDATE: 87
- OBSERVATION_30D: 6
- DELETE_CANDIDATE: 0

## Lesson

Auto-delete designs based on broken state alone are unsafe for Hermes quarantine.
Always verify quarantine role via DECISION/LESSON before designing automation.
