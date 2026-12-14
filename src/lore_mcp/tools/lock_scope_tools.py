"""File locking, scopes, links, layers, and shared-store MCP tools."""

from __future__ import annotations

from typing import Any

from lore_mcp.runner import run_lore
from lore_mcp.security import LoreSecurityError, validate_option_value


def lore_lock_acquire(
    repo_path: str,
    paths: list[str] | None = None,
    branch: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Acquire exclusive file lock(s) on the remote Lore Server (`lore lock acquire`)."""
    if not paths and not branch:
        raise LoreSecurityError("Provide `paths` and/or `branch` for lore_lock_acquire.")
    args: list[str] = ["lock", "acquire"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if paths:
        args.extend([validate_option_value(p, "path") for p in paths])
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_lock_release(
    repo_path: str,
    paths: list[str] | None = None,
    branch: str | None = None,
    owner: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Release lock(s) on file(s) (`lore lock release`)."""
    args: list[str] = ["lock", "release"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if owner:
        args.extend(["--owner", validate_option_value(owner, "owner")])
    if paths:
        args.extend([validate_option_value(p, "path") for p in paths])
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_lock_status(
    repo_path: str,
    paths: list[str] | None = None,
    branch: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Inspect lock status on file(s) (`lore lock status`)."""
    args: list[str] = ["lock", "status"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if paths:
        args.extend([validate_option_value(p, "path") for p in paths])
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_lock_query(
    repo_path: str,
    branch: str | None = None,
    owner: str | None = None,
    path: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Query active locks filtered by branch, owner, or path (`lore lock query`)."""
    args: list[str] = ["lock", "query"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if owner:
        args.extend(["--owner", validate_option_value(owner, "owner")])
    if path:
        args.extend(["--path", validate_option_value(path, "path")])
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_scope_create(
    repo_path: str,
    name: str,
    scope_id: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Create a repository scope (`lore scope create <name>`)."""
    safe_name = validate_option_value(name, "name")
    args: list[str] = ["scope", "create"]
    if scope_id:
        args.extend(["--id", validate_option_value(scope_id, "scope_id")])
    args.append(safe_name)
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_scope_info(
    repo_path: str,
    scope: str,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show information about a scope by ID or live name (`lore scope info <id|name>`)."""
    safe_scope = validate_option_value(scope, "scope")
    return run_lore(["scope", "info", safe_scope], repo_path=repo_path, no_block=no_block)


def lore_link_list(
    repo_path: str,
    staged: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """List all linked repositories mounted inside this repository (`lore link list`)."""
    args: list[str] = ["link", "list"]
    if staged:
        args.append("--staged")
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_link_add(
    repo_path: str,
    link_path: str,
    repository: str,
    source_path: str = "/",
    pin: str | None = None,
    disable_branching: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Mount another Lore repository as a link (`lore link add <link_path> <repository> <source_path>`)."""
    safe_link_path = validate_option_value(link_path, "link_path")
    safe_repo = validate_option_value(repository, "repository")
    safe_source = validate_option_value(source_path, "source_path")
    args: list[str] = ["link", "add"]
    if pin:
        args.extend(["--pin", validate_option_value(pin, "pin")])
    if disable_branching:
        args.append("--disable-branching")
    args.extend([safe_link_path, safe_repo, safe_source])
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_layer_list(
    repo_path: str,
    no_block: bool = True,
) -> dict[str, Any]:
    """List repository layers (`lore layer list`)."""
    return run_lore(["layer", "list"], repo_path=repo_path, no_block=no_block)


def lore_shared_store_list(
    repo_path: str | None = None,
    include_instances: bool | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show shared store registry entries (`lore shared-store list`)."""
    args: list[str] = ["shared-store", "list"]
    if include_instances is not None:
        args.extend(["--include-instances", "true" if include_instances else "false"])
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_shared_store_info(
    repo_path: str,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show shared store details used by `repo_path` (`lore shared-store info`)."""
    return run_lore(["shared-store", "info"], repo_path=repo_path, no_block=no_block)


LOCK_SCOPE_TOOLS = (
    lore_lock_acquire,
    lore_lock_release,
    lore_lock_status,
    lore_lock_query,
    lore_scope_create,
    lore_scope_info,
    lore_link_list,
    lore_link_add,
    lore_layer_list,
    lore_shared_store_list,
    lore_shared_store_info,
)
