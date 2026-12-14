"""Working tree, staging, diff, and file inspection MCP tools."""

from __future__ import annotations

from typing import Any

from lore_mcp.runner import run_lore
from lore_mcp.security import LoreSecurityError, validate_option_value

_ALLOWED_CASE = frozenset({"error", "keep", "rename"})
_ALLOWED_UNMERGEABLE_ACTIONS = frozenset({"show", "set", "clear", "auto"})


def _clean_paths(paths: list[str] | None, default_dot: bool = False) -> list[str]:
    if not paths:
        return ["."] if default_dot else []
    return [validate_option_value(p, "path") for p in paths]


def lore_status(
    repo_path: str,
    paths: list[str] | None = None,
    scan: bool = True,
    check_dirty: bool = False,
    reset: bool = False,
    revision_only: bool = False,
    count: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show repository status (`scan=True` by default so external IDE/agent file changes are reconciled)."""
    args: list[str] = ["status"]
    if scan:
        args.append("--scan")
    elif check_dirty:
        args.append("--check-dirty")
    if reset:
        args.append("--reset")
    if revision_only:
        args.append("--revision-only")
    if count:
        args.append("--count")
    args.extend(_clean_paths(paths, default_dot=False))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_stage(
    repo_path: str,
    paths: list[str] | None = None,
    scan: bool = True,
    case: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Stage modified, added, or deleted files (`scan=True` and `paths=['.']` by default)."""
    args: list[str] = ["stage"]
    if scan:
        args.append("--scan")
    if case is not None:
        case_clean = case.strip().lower()
        if case_clean not in _ALLOWED_CASE:
            raise LoreSecurityError(
                f"Invalid case={case!r}; must be one of {sorted(_ALLOWED_CASE)}."
            )
        args.extend(["--case", case_clean])
    args.extend(_clean_paths(paths, default_dot=True))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_stage_move(
    repo_path: str,
    from_path: str,
    to_path: str,
    no_block: bool = True,
) -> dict[str, Any]:
    """Stage a file or directory move/rename (`lore stage move <from> <to>`)."""
    src = validate_option_value(from_path, "from_path")
    dst = validate_option_value(to_path, "to_path")
    return run_lore(["stage", "move", src, dst], repo_path=repo_path, no_block=no_block)


def lore_dirty(
    repo_path: str,
    paths: list[str],
    check_dirty: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Mark specific paths dirty without staging content (`lore dirty`)."""
    if not paths:
        raise LoreSecurityError("`paths` must contain at least one file or directory path.")
    args: list[str] = ["dirty"]
    if check_dirty:
        args.append("--check-dirty")
    args.extend(_clean_paths(paths))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_unstage(
    repo_path: str,
    paths: list[str],
    no_block: bool = True,
) -> dict[str, Any]:
    """Unstage changes to one or more files or directories (`lore unstage`)."""
    if not paths:
        raise LoreSecurityError("`paths` must contain at least one path to unstage.")
    args: list[str] = ["unstage", *_clean_paths(paths)]
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_reset(
    repo_path: str,
    paths: list[str] | None = None,
    revision: str | None = None,
    purge: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Reset changes in files/directories to the current or specified revision (`lore reset`)."""
    args: list[str] = ["reset"]
    if purge:
        args.append("--purge")
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    args.extend(_clean_paths(paths, default_dot=True))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_diff(
    repo_path: str,
    paths: list[str] | None = None,
    source: str | None = None,
    target: str | None = None,
    diff3: bool = False,
    context_lines: int | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show differences between revisions or working tree (`lore diff`)."""
    args: list[str] = ["diff"]
    if source:
        args.extend(["--source", validate_option_value(source, "source")])
    if target:
        args.extend(["--target", validate_option_value(target, "target")])
    if diff3:
        args.append("--diff3")
    if context_lines is not None:
        if int(context_lines) < 0:
            raise LoreSecurityError("context_lines must be >= 0.")
        args.extend(["--context", str(int(context_lines))])
    args.extend(_clean_paths(paths, default_dot=False))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_file_info(
    repo_path: str,
    paths: list[str],
    revision: str | None = None,
    local: bool = False,
    filtered: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Inspect Lore metadata, hashes, and sizes for files or directories (`lore file info`)."""
    if not paths:
        raise LoreSecurityError("`paths` must contain at least one path.")
    args: list[str] = ["file", "info"]
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    if local:
        args.append("--local")
    if filtered:
        args.append("--filtered")
    args.extend(_clean_paths(paths))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_file_history(
    repo_path: str,
    path: str,
    length: int | None = None,
    revision: str | None = None,
    branch: str | None = None,
    oneline: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """List revisions affecting a specific file (`lore file history`)."""
    safe_path = validate_option_value(path, "path")
    args: list[str] = ["file", "history"]
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if oneline:
        args.append("--oneline")
    args.append(safe_path)
    if length is not None:
        if int(length) < 1:
            raise LoreSecurityError("length must be >= 1.")
        args.append(str(int(length)))
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_file_audit(
    repo_path: str,
    path: str,
    revision: str | None = None,
    max_revisions: int | None = None,
    ignore_space_change: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Attribute each line of a file to the revision that last changed it (`lore file audit`)."""
    safe_path = validate_option_value(path, "path")
    args: list[str] = ["file", "audit"]
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    if max_revisions is not None:
        if int(max_revisions) < 0:
            raise LoreSecurityError("max_revisions must be >= 0.")
        args.extend(["--max-revisions", str(int(max_revisions))])
    if ignore_space_change:
        args.append("--ignore-space-change")
    args.append(safe_path)
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_file_unmergeable(
    repo_path: str,
    action: str = "show",
    paths: list[str] | None = None,
    force: bool = False,
    no_block: bool = True,
) -> dict[str, Any]:
    """Show or configure binary/unmergeable file handling (`lore file unmergeable show|set|clear|auto`)."""
    act = action.strip().lower()
    if act not in _ALLOWED_UNMERGEABLE_ACTIONS:
        raise LoreSecurityError(
            f"Invalid action={action!r}; must be one of {sorted(_ALLOWED_UNMERGEABLE_ACTIONS)}."
        )
    args: list[str] = ["file", "unmergeable", act, *_clean_paths(paths, default_dot=True)]
    return run_lore(args, repo_path=repo_path, force=force, no_block=no_block)


WORKING_TREE_TOOLS = (
    lore_status,
    lore_stage,
    lore_stage_move,
    lore_dirty,
    lore_unstage,
    lore_reset,
    lore_diff,
    lore_file_info,
    lore_file_history,
    lore_file_audit,
    lore_file_unmergeable,
)
