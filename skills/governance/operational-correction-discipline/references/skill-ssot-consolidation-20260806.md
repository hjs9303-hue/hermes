# Skill SSOT Consolidation Reference

> Session: 2026-08-06
> Scope: scattered skill rules → per-skill `## Rules` consolidation

## Summary
- 14 governance/ops skills had rule content in scattered sections but no `## Rules` SSOT section.
- Consolidated into `## Rules` with RULE-<PREFIX><NN> pattern.
- Prefix map: AF, AM, AL, CL, CJ, DC, DE, DA, EB, GM, GR, KH, KI, KG

## Files Consolidated
- alarm-frequency-manager: 5 rules
- archive-migration-pattern: 7 rules
- asset-lifecycle-governance: 4 rules
- coordination-layer-pitfalls: 6 rules
- cron-job-operational-patterns: 11 rules
- data-contract-governance: 10 rules
- database-env-loader: 3 rules
- duplicate-asset-detector: 5 rules
- evidence-based-operations: 9 rules
- governance-migration-companion: 6 rules
- governance-restructure-pattern: 7 rules
- knowledge-hygiene-loop: 7 rules
- knowledge-index-regenerator: 5 rules
- knowledge-governance-layer: 8 rules

## Pitfalls
- Generic placeholder detection: `조건:` followed by `- <section name> 관련` indicates unconcrete rule.
- Section name extraction: use text after `## `, before first `:` or full line.
- Governance document role separation must be preserved during consolidation.

## Trigger
Use when skill rules are scattered across multiple sections in SKILL.md without a unified `## Rules` block.
