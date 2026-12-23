import os
import sys

from pathlib import Path

def _resolve_hermes_home() -> Path:
    env_home = os.environ.get("HERMES_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    canonical = Path("/home/fred9303/.hermes")
    if canonical.exists():
        return canonical
    return (Path.home() / ".hermes").expanduser().resolve()

HERMES_HOME = _resolve_hermes_home()
PROFILE = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")
