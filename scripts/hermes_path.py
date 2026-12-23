#!/usr/bin/env python3
"""hermes_path.py v1.0

Hermes 경로 해결 중앙화 모듈.
모든 자산 경로 변환을 이 모듈을 통해 처리한다.
"""
from pathlib import Path

HOME = Path.home()
HERMES = HOME / '.hermes'
ROOT = HERMES


def resolve(rel_or_abs: str) -> str | None:
    """상대경로 또는 절대경로를 받아 실제 절대경로를 반환한다.
    존재하지 않으면 None을 반환한다."""
    if not rel_or_abs:
        return None
    p = Path(rel_or_abs)
    if p.is_absolute():
        return str(p) if p.exists() else None
    # 상대경로: HERMES를 기준으로 해석
    candidates = [
        HERMES / rel_or_abs,
        HOME / rel_or_abs,
    ]
    for c in candidates:
        if c.exists():
            return str(c)
    # 존재하지 않으면 HERMES 기준으로 반환 (미래 생성 예정 경로)
    return str(HERMES / rel_or_abs)


def systemd_unit(name: str) -> str | None:
    """systemd user unit 경로를 반환한다."""
    p = HOME / '.config/systemd/user' / name
    return str(p) if p.exists() else None


def profile_local(rel: str) -> str:
    """profile-local 경로를 반환한다."""
    return str(HERMES / 'profiles/jiwoo_hermes_bot' / rel)


def backups(rel: str) -> str:
    """backups 경로를 반환한다."""
    return str(HERMES / 'backups' / rel)


def archive(rel: str) -> str:
    """archive 경로를 반환한다."""
    return str(HERMES / 'archive' / rel)


def governance(rel: str) -> str:
    """governance 경로를 반환한다."""
    return str(HERMES / 'governance' / rel)


def skills(rel: str = '') -> str:
    """skills 경로를 반환한다."""
    return str(HERMES / 'skills' / rel) if rel else str(HERMES / 'skills')


# 자산 id -> 경로 정규화 매핑
ASSET_PATH_MAP = {
    # systemd user services
    'hermes-gateway.service': lambda: systemd_unit('hermes-gateway.service'),
    'hermes-telegram-dispatcher.service': lambda: systemd_unit('hermes-telegram-dispatcher.service'),
    'hermes-llm-proxy.service': lambda: systemd_unit('hermes-llm-proxy.service'),
    'hermes-executor-poller.service': lambda: systemd_unit('hermes-executor-poller.service'),
    'hermes-postgres.service': lambda: systemd_unit('hermes-postgres.service'),
    'hermes-watcher.service': lambda: None,
    'telegram-youtube-db-watcher.service': lambda: None,
    'hermes-dailybrief-worker.service': lambda: systemd_unit('hermes-dailybrief-worker.service'),
    'hermes-dashboard-web.service': lambda: systemd_unit('hermes-dashboard-web.service'),
    'hermes-gate-watch.service': lambda: systemd_unit('hermes-gate-watch.service'),
    'hermes-state-verify.service': lambda: systemd_unit('hermes-state-verify.service'),
    'knowledge-index-refresh.service': lambda: systemd_unit('knowledge-index-refresh.service'),
    'meta-loop-weekly.service': lambda: systemd_unit('meta-loop-weekly.service'),
    'service-ttl-archive.service': lambda: systemd_unit('service-ttl-archive.service'),
    'state-db-retention.service': lambda: systemd_unit('state-db-retention.service'),
    'state-db-wal-checkpoint.service': lambda: systemd_unit('state-db-wal-checkpoint.service'),
    'scripts-symlink-verify.service': lambda: systemd_unit('scripts-symlink-verify.service'),
    # systemd user timers
    'backup-integrity-check.timer': lambda: systemd_unit('backup-integrity-check.timer'),
    'backup-retention-cleanup.timer': lambda: systemd_unit('backup-retention-cleanup.timer'),
    'broken-symlink-sweep.timer': lambda: systemd_unit('broken-symlink-sweep.timer'),
    'quarantine-policy-organizer.timer': lambda: systemd_unit('quarantine-policy-organizer.timer'),
    'restore-smoke-test.timer': lambda: systemd_unit('restore-smoke-test.timer'),
    'verify-restore.timer': lambda: systemd_unit('verify-restore.timer'),
    'dead-unit-probe.timer': lambda: systemd_unit('dead-unit-probe.timer'),
    'silent-death-probe.timer': lambda: systemd_unit('silent-death-probe.timer'),
    'phase8-verification-gate.timer': lambda: systemd_unit('phase8-verification-gate.timer'),
    # backups
    'backup_legacy': lambda: backups('backup_legacy'),
    'dead_units_20260803_123811': lambda: backups('dead_units_20260803_123811'),
    'dead_units_20260803_1245': lambda: backups('dead_units_20260803_1245'),
    'dead_units_20260803_123813': lambda: backups('dead_units_20260803_123813'),
    'symlink_backups': lambda: backups('symlink_backups'),
    'symlink_repairs_20260803': lambda: backups('symlink_repairs_20260803'),
    'write_file_guard': lambda: backups('write_file_guard'),
    'orphaned_cleanup': lambda: backups('orphaned_cleanup'),
    'pre-multiplex-20260804': lambda: backups('pre-multiplex-20260804'),
    'skills_pre_020_20260804_212040': lambda: backups('skills_pre_020_20260804_212040'),
    'skills_full_20260804_224238': lambda: backups('skills_full_20260804_224238'),
    # archive
    'archive_governance_20260805': lambda: archive('governance/2026-08-05'),
    'archive_sessions': lambda: archive('sessions'),
    'archive_profile_local_governance_backup_20260805': lambda: archive('profile-local-governance-backup-20260805'),
    'archive_scratch_archive_root_20260805': lambda: archive('scratch_archive_root_20260805'),
    'archive_state_db_archive': lambda: archive('state_db_archive'),
    'archive_knowledge_registry_backups': lambda: archive('knowledge_registry_backups'),
    # profile-local
    'governance_archive': lambda: profile_local('archive/governance'),
    'session_close_reports': lambda: profile_local('governance/session/close_reports'),
    'session_snapshots': lambda: profile_local('governance/.snapshot'),
    'PROMOTION_QUEUE': lambda: profile_local('governance/PROMOTION_QUEUE'),
    # skills
    'SKILL.md.bak': lambda: skills(),
    # None/process assets
    'redis-server': lambda: None,
    'postgres_hermes_idle_connection': lambda: None,
    'archive-health-gate.service': lambda: None,
    'skill-usage-tracker.service': lambda: None,
    'phantom_service_alert_template': lambda: None,
    'hermes-failure-notify_template': lambda: None,
    'runtime_inventory_yaml_symlink': lambda: None,
}


def resolve_asset_path(asset_id: str) -> str | None:
    """자산 id에 대한 경로를 반환한다. 존재하지 않으면 None."""
    mapper = ASSET_PATH_MAP.get(asset_id)
    if mapper:
        return mapper()
    # 기본: HERMES 아래에 asset_id와 같은 이름의 파일/디렉토리 탐색
    return resolve(asset_id)
