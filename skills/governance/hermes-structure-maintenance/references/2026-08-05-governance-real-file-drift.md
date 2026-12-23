# 2026-08-05 Governance Real-File Drift Audit

## Finding
`profiles/<name>/거버넌스/` below with real files instead of symlinks causes SSOT 드리프트.

| Profile | Real files | Broken symlinks |
|---------|-----------|-----------------|
| hermes_gpt12_bot | 33 | 0 |
| hermes_gpt3_bot | 33 | 0 |
| hermes_gpt4_bot | 34 | 0 |
| jiwoo_hermes_bot | 10 | 0 |
| jiwoo_investing_bot | 33 | 10 (archive only) |
| supervisor_bot | 34 | 0 |

## 5-year structure status
- skills: global single dir, SSOT compliant.
- cron: shared/jobs.json single file, SSOT compliant.
- config: ~/.hermes/config.yaml single file, SSOT compliant.
- 거버넌스: profile-local real files are the only meaningful 드리프트.

## Remediation
Before converting real files to symlinks, grep call sites to ensure no direct profile-local references exist.
