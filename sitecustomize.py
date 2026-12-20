import os, sys
# Ensure project root is on PYTHONPATH for any imports (e.g., pytest, scripts)
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)
