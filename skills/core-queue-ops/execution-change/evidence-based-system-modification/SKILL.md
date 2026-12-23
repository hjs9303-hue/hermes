---
name: evidence-based-system-modification
description: "증거 기반 시스템 변경 워크플로. 서비스/모듈/설정 변경 전 실측, 변경 후 검증을 강제한다."
index_description: "시스템 변경 전 실측 기반 증거 수집과 변경 후 검증을 강제하는 워크플로."
trigger:
  - "시스템 변경"
  - "변경 전 실측"
  - "변경 후 검증"
  - "production change"
category: execution-change
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - systemd-operational-verification
  - investigation-cache-architecture
  - improvement-proposal-evidence-standard
  - knowledge-pipeline-closure-verification
  - process-success-business-failure-detection
  - backup-performance-investigation
  - operational-rebuild-safety
---

## Phase 0: Baseline Capture

Before any change, record the current steady state:
- services: `systemctl --user is-active` for all related units
- processes: `pgrep -af` for related module names
- config: SHA256, sizes, and timestamps of canonical files; record baseline functional output of the target (e.g., a search query or health check result)
- runtime: live function of the target
- dependencies: imports, systemd requires, cron references
- data: existence and recent write timestamps of related DB tables/files

Store baseline as evidence. Do not infer baseline from docs. Baseline must include both static artifacts (hashes/sizes) and dynamic behavior (one real functional invocation).

---

## Phase 1: Live Evidence Investigation

Investigate using only live operational evidence. Exclude archive/, runtime/snapshots/, backups/, repos/.

Evidence sources (priority order):
1. `systemctl` / `journalctl` / `/proc/<pid>/cmdline` / `/proc/<pid>/environ`
2. Live DB queries against the actual runtime database
3. Live import graph from actual runtime `sys.path`
4. Live service dependencies from actual unit files

Minimum evidence for any claim: 2 independent sources that agree.

---

## Phase 2: Retirement Eligibility Gate

A component may be retired only when ALL are confirmed:
- [ ] Service is inactive or was never started
- [ ] No live process imports or executes the module
- [ ] No live reader/writer in actual runtime code
- [ ] No live cron or systemd schedule triggers it
- [ ] No live downstream consumer would lose data or function
- [ ] Functional replacement is already live and verified (if applicable)

If any item is UNKNOWN, retirement is blocked until resolved.

### Dispatcher-Specific Retirement Gate

For a dispatcher/messaging daemon, additionally confirm:
- [ ] Its dedicated DB/table either does not exist or has no recent writes
- [ ] Its message status flow is handled elsewhere
- [ ] No live consumer reads its stored messages
- [ ] No `/test` or health endpoint is consumed by external systems

---

## Phase 3: Safe Retirement Sequence

Execute in this exact order:
1. Stop service: `systemctl --user stop <unit>`
2. Disable service: `systemctl --user disable <unit>`
3. Wait for process exit: `pgrep -af <module>` returns nothing
4. Remove unit file
5. Remove code/config/env files (each as a separate step)
6. `systemctl --user daemon-reload`
7. Search repo excluding archive/snapshot for remaining references
8. Update only execution-affecting references (registry, service maps)
9. Do NOT touch docs, session notes, or historical references unless they drive live execution

---

## Phase 3a: Operational Change Impact Gate

Before Phase 4 execution, run the change impact analyzer against the target path. This is mandatory for any edit that touches configs, services, cron jobs, or shared libraries.

**Invocation**
```bash
python3 /home/fred9303/.hermes/libs/core/change_impact_analyzer.py <target_path>
```
Do not pass `--help`; the analyzer treats the target path as a positional argument.

**Output contract**
- `direct_targets`: files directly modified
- `affected_services`: services that reload/restart from the change
- `affected_jobs`: cron jobs impacted
- `risk_level`: `L3` / `L2` / `L1` / `L0`
- `summary`: plain-language impact description

**Risk interpretation**
- `L3 (Critical)`: global env or service mapping changes. Requires explicit human approval before proceeding.
- `L2 (Warning)`: worker scripts, service files, or cron jobs affected. Proceed with restart plan.
- `L1 (Info)`: isolated modules or docs. Standard Phase 4 flow.
- `L0`: no downstream impact.

If the analyzer reports L2 or above, add an explicit restart/reload step to the Phase 4 plan and verify service health afterward.

**Script aliases**
- `/home/fred9303/.hermes/scripts/change_impact.py`
- `/home/fred9303/.hermes/scripts/change_impact_assessor.py`

Use whichever exists; they wrap the same core analyzer.

---

## Phase 4: Change Execution Rules

- One logical change per step; verify after each step.
- Never batch deletions. One file removed → one verification.
- Prefer the smallest safe diff. If a path fix can be a single-line constant change, do not touch adjacent logic, flags, or documentation in the same edit.
- Do not regenerate canonical files wholesale. Edit only the necessary fields.
- Before writing any config, diff proposed new content against current content.
- If the diff contains unexpected changes, abort and investigate.
- Never create symlinks, new abstracted paths, or duplicate canonical copies to "fix" missing files.
- Honor explicit scope boundaries: if the user excludes specific files or subsystems from this change, leave them untouched even if they are adjacent or related.

### Canonical Path Drift

When a path referenced in docs/registry differs from the live execution path:
- The live execution path is canonical.
- Fix the registry/docs to match reality.
- Never create missing files or symlinks to satisfy stale references.

---

## Phase 5: Post-Change Verification

Run ALL of these after any change. PASS/FAIL each explicitly:
- [ ] `systemctl --user is-active` for all affected services
- [ ] One real end-to-end function test
- [ ] No 409 / duplicate / collision errors in `journalctl`
- [ ] Token / credential paths unchanged unless deliberately changed
- [ ] No new archive/snapshot artifacts created
- [ ] No unintended config drift (diff against baseline)
- [ ] Cross-reference grep returns no live broken paths
- [ ] Related skills still load
- [ ] Service loaded new code (`cmdline` + source mtime)

If any check is FAIL, enter repair loop before reporting.

---

## Phase 6: Repair Loop

On verification failure:
1. Stop further changes
2. Diagnose from live evidence
3. Fix in smallest safe unit
4. Re-run Phase 5
5. Repeat until PASS or block on external dependency

Do not declare completion while any check is FAIL or UNVERIFIED.

---

## Phase 6a: 악조건 시험 (Stress Test)

기본 검증 통과만으로 다음 단계로 넘어가지 않는다. 다음 악조건 중 해당하는 항목을 포함해 시험한다.

### 시험 항목
1. **긴 응답**: 대본 40k+ 환경에서 정상 동작 확인
2. **병렬 호출**: 여러 도구/파일을 동시에 호출할 때 정상 동작 확인
3. **타임아웃 near-edge**: 시간 제한에 가까운 조건에서 정상 동작 확인
4. **컨텍스트 끝 20%**: 토큰 사용률이 높은 상태에서 정상 동작 확인

### 시험 방법
- 실제 도구 호출로 악조건을 재현한다.
- 추론이나 예상으로 대체하지 않는다.
- 시험 결과를 검증 결과에 포함한다.

### 보고 형식
- 악조건 시험 결과: PASS / FAIL
- 실패 시: 실패한 조건과 원인을 보고하고, Phase 6 Repair Loop로 이동

### 주의사항
- 검증기 자체도 긴 응답에서 실패할 수 있다. 검증 결과를 신뢰할 수 있는지 확인한다.
- 악조건 시험을 생략한 긍정 표현은 금지하다.

---

## Phase 7: Completion Report

Report only after all Phase 5 checks are PASS.

```
변경
- removed: ...
- modified: ...
- preserved: ...

검증
- 실행 경로 PASS
- 기능 PASS
- 경로/참조 PASS
- 정본 PASS
- 스킬 PASS
- 서비스 PASS

부작용
- 의도하지 않은 변경 없음

최종 판정: PASS
```

No report is better than a false PASS. UNVERIFIED → report as incomplete with the blocking reason.

---

## Pitfalls

1. 표 정렬 깨짐: 마크다운 표의 셀 구분 `|` 가 아닌 `|||` 등으로 라인이 시작하면 서브 row처럼 붙어 보이고 diff가 어긋난다. governance markdown 표는 반드시 행 단위로 `| ... | ... |` 패턴을 유지한다.
2. 범위 자동 확장: 사용자가 '개선해' 라고 하면 관련 모든 개선을 자동 실행하는 습관. 작업 시작 전 목표와 종료조건을 최소 1개 선언하고, 발견된 별개 문제는 현재 목표 완료 후 별도 제안한다.
3. 스크립트 사전 검증 부재: 파일 구조를 먼저 조사하지 않고 패턴 기반 검증 스크립트를 작성하면 false-positive가 대량 발생한다. 스캔 범위·제외 경로·정확한 패턴을 실행 전에 확정한다.
4. cron 중복: 기능이 비슷한 job을 등록 전 검색하지 않으면 중복 cron이 공존한다. 등록 전 기존 job을 조회해 스케줄·스크립트·프롬프트 중복 여부를 확인한다.
5. 설정 검증 민감도: `.env`에 존재하지 않는 선택적 항목을 required처럼 검증하면 첫 실행부터 FAIL이 발생한다. optional 항목은 warn-only로 처리하고, 필요할 때만 `--strict`로 승격한다.
6. **`.gitignore` whitelist 누락**: `.hermes/scripts/`가 `.gitignore`에서 `!`으로 허용되더라도, 새 스크립트 파일을 추가할 때마다 `.gitignore` whitelist에 명시적으로 등록해야 한다. 그렇지 않으면 `git add`가 무시하고 추적되지 않는다. **세션 2026-09-08**: `session_lock_integration.py`와 `SESSION_START_PROTOCOL.md`가 이 패턴으로 인해 1일간 git 추적에서 제외됨.
7. Name-as-function: filename does not define function. Inspect actual code behavior.
8. Doc-as-truth: docs and registries drift. Live execution is canonical.
9. Deletion-as-completion: verifying the system still works is the task.
10. Symlink-as-fix: creating symlinks hides drift. Fix the reference.
11. Scope-creep: keep cleanup scoped; do not redesign untouched subsystems.
12. Config-regeneration: edit necessary fields only; never overwrite whole files.
13. Pre-change assumption: verify unused status with live DB and process evidence.
14. Token-storage redesign as side effect: that is a separate project.
15. Skill-doc drift: if a skill references removed code/paths, update it in the same change.
16. Batch-modification pressure: when the user explicitly requests minimal change or forbids batch edits, honor that boundary even if multiple files appear related. Fix one file, verify, then stop.
17. DB-name confusion: when a system uses multiple databases with overlapping table names, always qualify with DB identity (5434 operational vs 5435 knowledge vs Docker n8n). Never refer to "the news table" without DB qualifier.
18. DELETE/TRUNCATE mixing: when FKs exist, use DELETE only. TRUNCATE can cascade wider than intended and bypass child-then-parent ordering.
19. Pre-deletion reconciliation: before any bulk delete, enumerate deletion targets and protected/non-deletion targets from authoritative docs, then cross-check against live `pg_tables`. Counts must match. Any extra undocumented table blocks deletion.
20. Restore-test proof: backup file existence is not proof of recoverability. Always restore to a throwaway database and compare row counts for key tables before production deletion.
21. Live schema ≠ prior schema: when a workflow targets tables that should exist per docs/design but are absent in the live DB, stop and reconcile the target database first. Do not apply conceptual changes against an assumed schema; the missing-table finding itself is evidence that the intended modification path is not live. Verify current owner, schema, and migration status before any data-modifying step.
22. Verify target DB identity before modification: when multiple databases/instances exist, confirm the target table's actual database before any write. A missing table in one instance is not evidence that the data is absent; it is evidence that the target path is wrong.
23. Data-fix without generator fix is temporary: when a DB field shows unexpected values, patch both the data and the code path that writes it. Otherwise the bad state regenerates on the next run. Prefer generator-level fixes plus a one-time data repair, and verify both old and new behavior.
24. Baseline guard as bottleneck: a drift guard must not block legitimate work. For canonical policy/runtime files, implement drift detection as a **warning in preflight** and a **failure only in post-change verification**. Premature blocking kills iteration; post-change verification still catches unintended overwrites without preventing intentional edits.
25. Standalone guard script smell: when drift protection needs its own script/service/hook, it usually becomes a bottleneck. Prefer integrating baseline drift detection into existing verification chains (`preflight_verify.py` + `verify_changed_paths.py`). Canonical baseline path: `runtime/state/canonical_baselines/*.sha256`. Refresh command: `python3 shared/scripts/preflight_verify.py save`.
26. Whole-file rewrite smell: if a change to a canonical file touches more than ~15% of lines or drops similarity below ~85%, stop and confirm intent. That profile almost always means the file was regenerated/replaced instead of surgically edited.
27. Canonical doc rewrite trap: when editing governance/constitution/SSOT markdown, prefer patch/field-level edits over whole-file rewrites. Full rewrites can silently drop clauses, rename concepts, or merge distinct rules. Before any edit, diff against the current text, then check for expected keywords/sections afterward. If the edit area is large, split it into multiple patches and verify each one.
28. Guard-script existence ≠ runtime operation: `verify_changed_paths.py` and similar guard scripts may reference modules or wrappers that no longer exist. Before relying on them, inspect live evidence: does the referenced module path exist, does the wrapper exist, does the guard script itself pass? If the guard references missing components, it becomes a no-op and will not catch overwrite attempts.
29. Content-hash-only dedup on skills: when multiple profiles point to a shared skill store via symlinks, identical content across profile-local paths is NOT evidence of duplicate ownership. Before any bulk skill deletion, verify symlink targets, inode/device identity, and actual ownership. "Same content, different path" must never auto-trigger deletion when shared-store or ownership is unconfirmed. Same body with a different frontmatter `name:` also hashes differently: diff the full SKILL.md, then check `skill_index.json` use_count/last_selected/last_used and the registry/runtime_connection_report entries. Pick the higher-use/more descriptive name as canonical, update the other name's references to it, and archive the other folder; do not delete both or assume the hash-matched copy is the canonical one.
30. State-file bloat overwrites active truth: when session/state files accumulate logs, retro blocks, and history, later sessions may stop reading the active sections and re-derive state from scattered sources. Split history from active state; keep the active state file small and authoritative.
31. Cross-DB migration parity gap: when multiple databases share similar schemas, verify migration metadata exists in **all** instances, not just the primary. Absence of `alembic_version` in one DB is evidence the schema is unmanaged there, and drift will be undetectable until runtime failure.
32. Direct `load_dotenv()` bypass: scripts that bypass the canonical config loader by hardcoding `.env` paths create a second source of truth. Enumerate all callers, then migrate to `get_settings()` or explicit canonical-path imports so `.env` changes do not require per-script edits.
33. Canonical-path replication without sync: identical copies of a canonical file in multiple directories are drift hazards even when their contents currently match. Convert extras to symlinks after verifying no reader/writer bypasses the canonical path; do not leave physical copies as "just in case" backups.
34. Observability sprawl as structural debt: hundreds of logs in multiple formats and directories are not just a cleanup task—they prevent root-cause correlation. Define a single observability contract (path + schema) before adding more monitors; new log locations must feed that contract or be explicitly transient.
35. Quarantine-without-TTL smell: quarantine directories that accumulate indefinitely become canonical by exhaustion. Require an explicit retention policy and automated purge when introducing quarantine; otherwise later operators will mistake old quarantined artifacts for active truth.
36. DB-connectivity contract fragmentation: when one system accesses the same database through multiple paths (`DATABASE_URL`, `db5435.env`, helper functions), any future schema or credential change must touch every path. Consolidate to `get_operational_db()` / `get_knowledge_db()` style entry points and make direct connection strings a lintable violation.
37. Profile YAML secret fields: bot tokens stored in profile YAMLs are loaded by the canonical config loader when flattened; scripts should not reach into `runtime/config/bots/*.env` as a side channel. Keep secrets in one layer and make the loader the only reader.
38. Migration table permission fallback: if the application DB user cannot create `alembic_version` in `public`, create it in a dedicated schema owned by a superuser and point migration tooling there; never skip version tracking because of permission friction.
39. **Import path ≠ function contract**: a module can import successfully but the expected function name may not exist, or the return shape may differ from what callers expect. Before assuming a function works, verify: (1) the imported name actually exists in the module, (2) the return shape matches caller expectations (keys, types), (3) all return paths including error paths return the expected shape. This is distinct from pitfall #7 (Name-as-function: filename does not define function) — here the file and function may both exist but with different names or signatures.
40. **State machine guard in tests**: async services often have state machines (e.g., FAILED_FINAL→RUNNING is invalid). Test fixtures that create pre-existing DB rows can block subsequent test runs. Always check transition rules before inserting test data, or use fresh isolated test DBs per test case.
- 연관 스킬 로드: `skill_view(name='systemd-operational-verification')`
