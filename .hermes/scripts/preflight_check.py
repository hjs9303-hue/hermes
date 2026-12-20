# Owner: DevOps
"""Preflight check script – runs quick import sanity checks before daemon start.
Ensures modules import without Unicode errors and that the DB engine can be obtained.
Exits with code 0 on success, non-zero on failure.
"""
import sys
import os
import traceback

project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

def run_checks():
    try:
        # Attempt to import core DB and get engine (does not connect)
        from libs.core.database import get_engine
        _ = get_engine()
    except Exception as e:
        print('DB engine import failed:', e, file=sys.stderr)
        return 1
    # List of critical modules to import
    modules = [
        'libs.services.article_service',
        'libs.workflow.daily_briefing',
        'libs.scheduler.engine',
    ]
    for m in modules:
        try:
            __import__(m)
        except Exception as e:
            print(f'Module import failed: {m} -> {e}', file=sys.stderr)
            traceback.print_exc()
            return 1
    return 0

if __name__ == '__main__':
    sys.exit(run_checks())