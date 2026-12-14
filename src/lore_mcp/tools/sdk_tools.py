"""MCP tools exposing the official EpicGames/lore-python (`lore-vcs`) C-FFI SDK."""

from __future__ import annotations

from typing import Any

from lore_mcp.installer import attach_update_banner
from lore_mcp.sdk_engine import (
    call_sdk_operation,
    get_sdk_status,
    list_sdk_operations,
)


def lore_sdk_status(check_pypi: bool = False) -> dict[str, Any]:
    """Inspect the official `EpicGames/lore-python` (`lore-vcs`) C-FFI Python SDK installation, bundled `liblore` shared library path, and PyPI version."""
    status = get_sdk_status(check_pypi=check_pypi, allow_auto_install=False)
    return attach_update_banner(status)


def lore_sdk_list_operations(
    category: str | None = None,
    include_schema: bool = False,
) -> dict[str, Any]:
    """List available in-process C-FFI operations from the official `EpicGames/lore-python` (`lore-vcs`) SDK (including SDK-exclusive `revision_tree_*`, `revision_graph_*`, and `storage_*` APIs) with optional typed argument schemas."""
    return list_sdk_operations(category=category, include_schema=include_schema)


def lore_sdk_call(
    operation: str,
    args: dict[str, Any] | None = None,
    repo_path: str | None = None,
    offline: bool = False,
    no_block: bool = True,
    dry_run: bool = False,
    force: bool = False,
    local: bool = False,
    remote: bool = False,
    identity: str | None = None,
    include_logs: bool = False,
    release_repo_handle: bool = True,
) -> dict[str, Any]:
    """Execute an official `EpicGames/lore-python` (`lore-vcs`) SDK operation directly in-process via `liblore` C-FFI (zero subprocess overhead) and release the repository handle cleanly afterwards."""
    return call_sdk_operation(
        operation=operation,
        args=args,
        repo_path=repo_path,
        offline=offline,
        no_block=no_block,
        dry_run=dry_run,
        force=force,
        local=local,
        remote=remote,
        identity=identity,
        include_logs=include_logs,
        release_repo_handle=release_repo_handle,
    )


SDK_TOOLS = (
    lore_sdk_status,
    lore_sdk_list_operations,
    lore_sdk_call,
)
