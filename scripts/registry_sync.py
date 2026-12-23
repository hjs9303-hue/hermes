#!/usr/bin/env python3
"""registry_sync — services.yaml 정본에서 registry.yaml 파생본을 생성한다."""
from pathlib import Path
import yaml

HERMES_HOME = Path('/home/fred9303/.hermes')
SERVICES_YAML = HERMES_HOME / 'registry' / 'services' / 'services.yaml'
REGISTRY_YAML = HERMES_HOME / 'cron' / 'registry.yaml'

services = yaml.safe_load(SERVICES_YAML.read_text()) or {}

# Build registry from services
registry = {
    'version': '1.0',
    'profiles': services.get('profiles', []),
    'jobs': {},
}

for name, svc in services.get('services', {}).items():
    registry_job = svc.get('registry_job')
    if registry_job is None:
        continue
    registry['jobs'][registry_job] = {
        'name': name,
        'systemd_timer': svc.get('unit_name') if svc.get('schedule_source') == 'systemd' else None,
        'systemd_service': svc.get('unit_name') if svc.get('schedule_source') == 'systemd' else None,
        'display_name': svc.get('description', name),
        'responsibility': svc.get('description', name),
        'layer': {
            'type': 'execution_asset',
            'domain': 'act' if svc.get('type') in ('worker', 'service', 'batch') else 'observe',
        },
        'execution': {
            'type': 'Act' if svc.get('type') in ('worker', 'service', 'batch') else 'Observe',
            'autonomy': 'A1',
            'schedule': {
                'source': svc.get('schedule_source', 'manual'),
                'expression': svc.get('schedule', ''),
            },
        },
        'lifecycle': {
            'status': svc.get('desired_state', 'unknown'),
            'created': '2026-08-27',
            'last_verified': '2026-09-02',
            'owner': svc.get('owner', 'runtime'),
        },
        'implementation': {
            'script': svc.get('command', ''),
            'interpreter': svc.get('type', ''),
            'working_directory': svc.get('working_dir', ''),
        },
        'deployment': {
            'profiles': svc.get('profiles') or [svc.get('profile', 'jiwoo_hermes_bot')],
            'shared_eligible': False,
        },
        'dependency': {
            'requires': svc.get('depends_on', []),
            'database': [],
            'external_services': [],
        },
        'graph': {
            'consumes': [],
            'produces': [],
        },
        'execution_contract': {
            'singleton': True,
            'lock_required': False,
            'rollback_required': False,
            'evidence_required': True,
            'approval_required': False,
            'max_retry': svc.get('max_retry', 1),
            'timeout_seconds': svc.get('timeout_seconds', 300),
        },
        'on_failure': svc.get('on_failure', ['log']),
        'notes': f'derived from services.yaml: {name}',
    }

REGISTRY_YAML.write_text(yaml.dump(registry, default_flow_style=False, allow_unicode=True, sort_keys=False))
print(f'Generated {REGISTRY_YAML} from {SERVICES_YAML}')
