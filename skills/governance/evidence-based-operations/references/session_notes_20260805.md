# Evidence-Based Operations — Session Notes 2026-08-05

## This Session's Work

### Phase 1: Runtime Stabilization
- Confirmed 7 profiles, 6 Telegram bots operational
- No actual rule 드리프트: all core rule files are symlinks to global SSOT with identical hashes
- Created `reality_gate.py` — 5-domain real-world measurement (filesystem/process/service/network/config)
- Replaced `systemctl` calls with `/proc/<pid>/cgroup` + `pgrep` to avoid SIGTERM propagation inside gateway

### Phase 2: Evidence Authority + Decision Policy
- `evidence_authority.py` — freshness 정책 per domain, Coverage → Action (green/yellow/red)
- Evidence stored in `거버넌스/증거/{런타임,service,process,network,filesystem,config}/`
- Authority output JSON has trailing text; parse with `rfind('}') + 1`
- `change_gate.py` — freshness + impact 리스크 integrated; `유령 크론`-only failure downgraded to `알려진 문제`

### Phase 3: Finding Lifecycle + Baseline
- `finding.py` — OPEN → ACKNOWLEDGED → FIXING → VERIFIED → CLOSED
- `거버넌스/기준선/known_issues.yaml` — pre-existing problem 레지스트리
- `session_start_verify.py` — thin orchestrator; auto-creates Findings on FAIL (with duplicate prevention)
- Cleanup Queue structure: `거버넌스/cleanup_queue/queue.yaml`

### Phase 4: Dashboard + Alert + Integrity
- `health_dashboard.py` — Evidence, Coverage, Stale, Change Gate, Correction, Findings, Dependency, Health Score; `--json`/`--text`
- `telegram_alert.py` — NORMAL/WARNING/CRITICAL tiered alerts; NORMAL silent, WARNING/CRITICAL immediate
- `snapshot_integrity.py` — sha256_prefix 레지스트리 in `런타임/레지스트리/snapshot_hashes.jsonl`

### Phase 5: Dependency Impact Analyzer v1
- `dependency_graph.py` — scans `scripts/*.py` + `거버넌스/**/*.py`; only actual existing files become edges
- `impact_analyzer.py` — BFS reverse lookup, 리스크 score, recommendation
- Change Gate reads impact_score/impact_nodes/impact_recommendation

### Key Metrics (verified end-of-session)
- Evidence Coverage: 95.0% (green)
- Dependency Graph: 299 nodes, 35 edges (post-stdlib filtering)
- Impact Score (reality_gate.py): 70 → require_warning
- Findings: OPEN 3, CLOSED 1
- Baseline: KI-001 (유령 크론)
- Health Score: HEALTHY
- Telegram cron: Health Dashboard every 1h, Alert Checker every 15m

### Pitfalls Encountered
- `systemctl` inside gateway → SIGTERM kill; use `pgrep` + `/proc/<pid>/cgroup`
- Authority stdout has text after JSON; must extract first JSON block
- Impact Analyzer exits 1 on 리스크≥70 but JSON is in stdout; same extraction pattern
- `dependency_graph.py` stdlib filtering was missing → noisy graph with non-existent modules; fixed by checking actual file existence
- `유령 크론` failure blocked ALL core file changes → added `알려진 문제` classification in `check_verify_status`
- `session_start_verify.py` status variable was lost after FAIL block → must assign after report write
- `finding.py` argparse subcommand needs `sys.argv` shift before sub-parser sees args
- Profile-local script copies re-introduce 드리프트; 표준 is `~/.hermes/scripts/` via `profiles/shared/scripts` symlink
