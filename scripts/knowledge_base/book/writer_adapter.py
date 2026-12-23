"""Replaceable model adapter for the canonical Book writer lane."""
from __future__ import annotations

import os
from pathlib import Path


WORKSPACE = Path(__file__).parents[3]
DEFAULT_WRITER_HOME = WORKSPACE / "runtime" / "book_codex_home"


def writer_model() -> str:
    # Priority: explicit env > NVIDIA (via proxy) > OpenAI > Codex fallback
    if os.environ.get("BOOK_REPORT_MODEL"):
        return os.environ["BOOK_REPORT_MODEL"]
    # Check if NVIDIA API key available via proxy
    if os.environ.get("NVIDIA_API_KEY") or os.environ.get("NVIDIA_API_KEY"):
        return "nvidia/nemotron-3-ultra-550b-a55b"
    # Check if OpenAI available
    if os.environ.get("OPENAI_API_KEY"):
        return "gpt-4o"
    # Fallback to Codex
    return "gpt-5.6-sol"


def writer_model_provider() -> str:
    """Return the provider for the current model."""
    model = writer_model()
    if model.startswith("nvidia/"):
        return "nvidia"
    elif model.startswith("gpt-"):
        return "openai"
    return "codex"


def writer_reasoning() -> str:
    value = os.environ.get("BOOK_REPORT_REASONING", "medium").strip().lower()
    return value if value in {"low", "medium", "high", "xhigh", "max", "ultra"} else "medium"


def writer_environment(
    writer_home: Path | None = None,
    source_home: Path | None = None,
) -> dict[str, str]:
    """Isolate Codex state/locks while sharing only operator authentication.

    Book runs as a child of an already active Codex session. Reusing the
    parent's ``~/.codex`` can block before a model request is created. The
    writer therefore owns a separate state home; auth and static config remain
    symlinked to the operator's canonical files.
    """
    target = writer_home or Path(os.environ.get("BOOK_CODEX_HOME", str(DEFAULT_WRITER_HOME)))
    canonical = source_home or Path(os.environ.get("BOOK_CODEX_SOURCE_HOME", str(Path.home() / ".codex")))
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.chmod(0o700)
    for name in ("auth.json", "config.toml"):
        source = canonical / name
        destination = target / name
        if not source.is_file():
            continue
        if destination.is_symlink() and destination.resolve() == source.resolve():
            continue
        if destination.exists() or destination.is_symlink():
            destination.unlink()
        destination.symlink_to(source)
    environment = os.environ.copy()
    environment["CODEX_HOME"] = str(target)
    return environment


def codex_command(
    prompt: str, output_path: str, workdir: str, schema: Path | None = None,
    reasoning: str | None = None,
) -> list[str]:
    selected_reasoning = (reasoning or writer_reasoning()).strip().lower()
    if selected_reasoning not in {"low", "medium", "high", "xhigh", "max", "ultra"}:
        selected_reasoning = writer_reasoning()
    command = [
        os.environ.get("CODEX_BIN", "/home/fred9303/.local/lib/node/bin/codex"),
        "exec", prompt, "-m", writer_model(), "-c", f'model_reasoning_effort="{selected_reasoning}"',
        "-C", workdir, "--skip-git-repo-check",
    ]
    if schema:
        command.extend(["--output-schema", str(schema)])
    command.extend(["--dangerously-bypass-approvals-and-sandbox", "-o", output_path])
    return command
