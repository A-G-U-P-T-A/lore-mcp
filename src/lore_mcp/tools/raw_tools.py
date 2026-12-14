"""Allowlisted raw Lore CLI escape-hatch tool (`lore_raw_command`)."""

from __future__ import annotations

from typing import Any

from lore_mcp.runner import run_lore
from lore_mcp.security import validate_raw_command_args


def lore_raw_command(
    args: list[str],
    repo_path: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Execute an allowlisted `lore` CLI command directly with `--json --non-interactive --no-pager` (secret CLI flags strictly forbidden)."""
    cleaned = validate_raw_command_args(args)
    return run_lore(cleaned, repo_path=repo_path, no_block=no_block)


RAW_TOOLS = (lore_raw_command,)
