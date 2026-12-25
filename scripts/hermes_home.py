from pathlib import Path

import os

HERMES = Path(__file__).resolve().parent.parent

def _resolve():
    env_home = os.environ.get("HERMES_HOME", "").strip()
    if env_home:
        return Path(env_home).resolve()
    canonical = Path("/home/fred9303/.hermes")
    if canonical.exists():
        return canonical
    return (Path.home() / ".hermes").resolve()

HERMES_HOME = _resolve()

def get_hermes_home() -> Path:
    return HERMES_HOME


if __name__ == "__main__":
    print(get_hermes_home())
