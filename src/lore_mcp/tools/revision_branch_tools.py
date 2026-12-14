"""Revision, commit, history, sync, push, and branch MCP tools."""

from __future__ import annotations

from typing import Any

from lore_mcp.runner import run_lore
from lore_mcp.security import LoreSecurityError, validate_no_nul, validate_option_value


def lore_commit(
    repo_path: str,
    message: str,
    link: str | None = None,
    layer: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Commit staged changes as a new revision (`lore commit`)."""
    validate_no_nul(message, "message")
    if not message.strip():
        raise LoreSecurityError("Commit `message` cannot be empty.")

    args: list[str] = ["commit"]
    if link:
        args.extend(["--link", validate_option_value(link, "link")])
    if layer:
        args.extend(["--layer", validate_option_value(layer, "layer")])
    if message.startswith("-"):
        args.extend(["--", message])
    else:
        args.append(message)
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_amend(
    repo_path: str,
    message: str,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Amend the latest commit's message (`lore revision amend <message>`)."""
    validate_no_nul(message, "message")
    if not message.strip():
        raise LoreSecurityError("Amend `message` cannot be empty.")

    args: list[str] = ["revision", "amend"]
    if message.startswith("-"):
        args.extend(["--", message])
    else:
        args.append(message)
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_history(
    repo_path: str,
    length: int | None = None,
    branch: str | None = None,
    revision: str | None = None,
    only_branch: bool = False,
    oneline: bool = False,
    remote: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """List revision history of the repository (`lore history`)."""
    args: list[str] = ["history"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    if only_branch:
        args.append("--only-branch")
    if oneline:
        args.append("--oneline")
    if length is not None:
        if int(length) < 1:
            raise LoreSecurityError("length must be >= 1.")
        args.append(str(int(length)))
    return run_lore(args, repo_path=repo_path, remote=remote, no_block=no_block)


def lore_revision_info(
    repo_path: str,
    revision: str | None = None,
    delta: bool = False,
    metadata: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Get detailed information about a revision (`lore revision info`)."""
    args: list[str] = ["revision", "info"]
    if delta:
        args.append("--delta")
    if metadata:
        args.append("--metadata")
    if revision:
        args.append(validate_option_value(revision, "revision"))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_sync(
    repo_path: str,
    revision: str | None = None,
    forward_changes: bool = False,
    reset: bool = False,
    view: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Synchronize working tree to a revision (`lore sync`)."""
    args: list[str] = ["sync"]
    if forward_changes:
        args.append("--forward-changes")
    if reset:
        args.append("--reset")
    if view:
        args.extend(["--view", validate_option_value(view, "view")])
    if revision:
        args.append(validate_option_value(revision, "revision"))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_push(
    repo_path: str,
    branch: str | None = None,
    fast_forward_merge: bool = False,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Push committed revisions to the remote Lore Server (`lore push`)."""
    args: list[str] = ["push"]
    if fast_forward_merge:
        args.append("--fast-forward-merge")
    if branch:
        args.append(validate_option_value(branch, "branch"))
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_branch_list(
    repo_path: str,
    remote: bool = False,
    archived: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """List local branches, or remote branches when `remote=True` (`lore branch list`)."""
    args: list[str] = ["branch", "list"]
    if archived:
        args.append("--archived")
    return run_lore(args, repo_path=repo_path, remote=remote, no_block=no_block)


def lore_branch_create(
    repo_path: str,
    branch: str,
    scope: str | None = None,
    branch_id: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Create a new branch (`lore branch create <branch>`)."""
    safe_branch = validate_option_value(branch, "branch")
    args: list[str] = ["branch", "create"]
    if scope:
        args.extend(["--scope", validate_option_value(scope, "scope")])
    if branch_id:
        args.extend(["--id", validate_option_value(branch_id, "branch_id")])
    args.append(safe_branch)
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_branch_switch(
    repo_path: str,
    branch: str,
    revision: str | None = None,
    dry_run: bool = False,
    local: bool = False,
    reset: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Switch to a different branch (`lore branch switch`)."""
    safe_branch = validate_option_value(branch, "branch")
    args: list[str] = ["branch", "switch"]
    if dry_run:
        args.append("--dry-run")
    if local:
        args.append("--local")
    if reset:
        args.append("--reset")
    args.append(safe_branch)
    if revision:
        args.append(validate_option_value(revision, "revision"))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_branch_merge(
    repo_path: str,
    source_branch: str,
    message: str | None = None,
    dry_run: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Merge `source_branch` into the current branch (`lore branch merge`)."""
    safe_source = validate_option_value(source_branch, "source_branch")
    args: list[str] = ["branch", "merge"]
    if message is not None and message.strip():
        validate_no_nul(message, "message")
        args.extend(["--message", message])
    args.append(safe_source)
    return run_lore(args, repo_path=repo_path, dry_run=dry_run, no_block=no_block)


def lore_branch_diff(
    repo_path: str,
    target: str,
    source: str | None = None,
    file_diff: bool = False,
    context_lines: int | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Diff two branches using their common ancestor (`lore branch diff <target>`)."""
    safe_target = validate_option_value(target, "target")
    args: list[str] = ["branch", "diff"]
    if source:
        args.extend(["--source", validate_option_value(source, "source")])
    if file_diff:
        args.append("--file-diff")
        if context_lines is not None:
            if int(context_lines) < 0:
                raise LoreSecurityError("context_lines must be >= 0.")
            args.extend(["--context", str(int(context_lines))])
    args.append(safe_target)
    return run_lore(args, repo_path=repo_path, no_block=no_block)


REVISION_BRANCH_TOOLS = (
    lore_commit,
    lore_amend,
    lore_history,
    lore_revision_info,
    lore_sync,
    lore_push,
    lore_branch_list,
    lore_branch_create,
    lore_branch_switch,
    lore_branch_merge,
    lore_branch_diff,
)
