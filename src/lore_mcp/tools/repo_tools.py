"""Repository, instance, and Unreal Engine `.loreignore` MCP tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lore_mcp.installer import attach_update_banner, ensure_installed
from lore_mcp.runner import run_lore
from lore_mcp.security import (
    UNREAL_LOREIGNORE_TEMPLATE,
    LoreSecurityError,
    validate_no_nul,
    validate_option_value,
)

_ALLOWED_VFS = frozenset({"none", "default", "swfs", "fuse"})


def _write_unreal_loreignore(
    repo_dir: Path,
    overwrite: bool = False,
    extra_rules: list[str] | None = None,
) -> dict[str, Any]:
    """Write official Unreal Engine 5.9+ `.loreignore` rules into `repo_dir`."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    ignore_path = (repo_dir / ".loreignore").resolve()
    existed = ignore_path.exists()
    if existed and not overwrite:
        return {
            "ok": True,
            "created": False,
            "overwritten": False,
            "path": str(ignore_path),
            "content": ignore_path.read_text(encoding="utf-8", errors="replace"),
            "message": ".loreignore already exists; pass overwrite=True to replace it.",
        }

    content = UNREAL_LOREIGNORE_TEMPLATE
    if extra_rules:
        cleaned_rules: list[str] = []
        for rule in extra_rules:
            validate_no_nul(rule, "extra_rules entry")
            if rule.strip():
                cleaned_rules.append(rule.strip())
        if cleaned_rules:
            content = content.rstrip() + "\n\n# Custom rules\n" + "\n".join(cleaned_rules) + "\n"

    ignore_path.write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "created": not existed,
        "overwritten": existed and overwrite,
        "path": str(ignore_path),
        "content": content,
    }


def lore_unreal_init_ignore(
    repo_path: str,
    overwrite: bool = False,
    extra_rules: list[str] | None = None,
) -> dict[str, Any]:
    """Write official Unreal Engine 5.9+ `.loreignore` rules into `repo_path`."""
    validate_no_nul(repo_path, "repo_path")
    # Every tool execution verifies `lore` installation per requirement 1.
    ensure_installed(include_server=False, require_lore=True)
    target_dir = Path(repo_path).expanduser().resolve()
    result = _write_unreal_loreignore(
        repo_dir=target_dir,
        overwrite=overwrite,
        extra_rules=extra_rules,
    )
    return attach_update_banner(result)


def lore_repo_create(
    repo_path: str,
    url: str | None = None,
    offline_name: str | None = None,
    description: str | None = None,
    vfs: str = "none",
    use_shared_store: bool = False,
    init_unreal_ignore: bool = False,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Create a Lore repository in `repo_path` connected to `url` (e.g. `lore://127.0.0.1:41337/my-repo`) or offline with `offline_name`."""
    validate_no_nul(repo_path, "repo_path")
    if url and offline_name:
        raise LoreSecurityError("Specify either `url` or `offline_name`, not both.")
    vfs_clean = vfs.strip().lower()
    if vfs_clean not in _ALLOWED_VFS:
        raise LoreSecurityError(
            f"Invalid vfs={vfs!r}; must be one of {sorted(_ALLOWED_VFS)}."
        )

    target_dir = Path(repo_path).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    args: list[str] = ["repository", "create"]
    if description is not None and description.strip():
        validate_no_nul(description, "description")
        args.extend(["--description", description])
    if vfs_clean != "none":
        args.extend(["--vfs", vfs_clean])
    if use_shared_store:
        args.append("--use-shared-store")

    offline = url is None
    if url is not None:
        args.append(validate_option_value(url, "url"))
    elif offline_name is not None and offline_name.strip():
        args.append(validate_option_value(offline_name, "offline_name"))

    res = run_lore(
        args,
        repo_path=str(target_dir),
        offline=offline,
        identity=identity,
        no_block=no_block,
    )
    if res.get("ok") and init_unreal_ignore:
        ignore_res = _write_unreal_loreignore(target_dir, overwrite=False)
        res["unreal_ignore"] = ignore_res
    return res


def lore_repo_clone(
    url: str,
    path: str,
    branch: str | None = None,
    revision: str | None = None,
    bare: bool = False,
    vfs: str = "none",
    use_shared_store: bool = False,
    view: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Clone a remote Lore repository `url` into destination directory `path`."""
    safe_url = validate_option_value(url, "url")
    validate_no_nul(path, "path")
    vfs_clean = vfs.strip().lower()
    if vfs_clean not in _ALLOWED_VFS:
        raise LoreSecurityError(
            f"Invalid vfs={vfs!r}; must be one of {sorted(_ALLOWED_VFS)}."
        )

    dest_path = Path(path).expanduser().resolve()
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    args: list[str] = ["repository", "clone"]
    if branch:
        args.extend(["--branch", validate_option_value(branch, "branch")])
    if revision:
        args.extend(["--revision", validate_option_value(revision, "revision")])
    if bare:
        args.append("--bare")
    if vfs_clean != "none":
        args.extend(["--vfs", vfs_clean])
    if use_shared_store:
        args.append("--use-shared-store")
    if view:
        args.extend(["--view", validate_option_value(view, "view")])

    args.extend([safe_url, str(dest_path)])
    return run_lore(
        args,
        repo_path=None,
        cwd=dest_path.parent,
        identity=identity,
        no_block=no_block,
    )


def lore_repo_info(
    repo_path: str | None = None,
    url: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Get metadata and remote details for a Lore repository (`lore repository info [url]`)."""
    args: list[str] = ["repository", "info"]
    if url:
        args.append(validate_option_value(url, "url"))
    return run_lore(args, repo_path=repo_path, identity=identity, no_block=no_block)


def lore_repo_list(
    url: str,
    repo_path: str | None = None,
    identity: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """List repositories hosted on a remote Lore Server (`lore repository list <url>`)."""
    safe_url = validate_option_value(url, "url")
    return run_lore(
        ["repository", "list", safe_url],
        repo_path=repo_path,
        identity=identity,
        no_block=no_block,
    )


def lore_repo_verify(
    repo_path: str,
    path: str | None = None,
    heal: bool = False,
    fragment_hash: str | None = None,
    context: str | None = None,
    no_block: bool = True,
) -> dict[str, Any]:
    """Verify repository state consistency (`verify state`) or a specific fragment (`verify fragment`)."""
    if fragment_hash:
        args: list[str] = ["repository", "verify", "fragment"]
        if context:
            args.extend(["--context", validate_option_value(context, "context")])
        if heal:
            args.append("--heal")
        args.append(validate_option_value(fragment_hash, "fragment_hash"))
    else:
        args = ["repository", "verify", "state"]
        if path:
            args.extend(["--path", validate_option_value(path, "path")])
        if heal:
            args.append("--heal")
    return run_lore(args, repo_path=repo_path, no_block=no_block)


def lore_repo_gc(repo_path: str, no_block: bool = True) -> dict[str, Any]:
    """Run a full garbage collection pass on the local repository store (`lore repository gc`)."""
    return run_lore(["repository", "gc"], repo_path=repo_path, no_block=no_block)


def lore_instance_list(repo_path: str, no_block: bool = True) -> dict[str, Any]:
    """List registered local instances of this repository (`lore repository instance list`)."""
    return run_lore(
        ["repository", "instance", "list"],
        repo_path=repo_path,
        no_block=no_block,
    )


REPO_TOOLS = (
    lore_repo_create,
    lore_repo_clone,
    lore_repo_info,
    lore_repo_list,
    lore_repo_verify,
    lore_repo_gc,
    lore_instance_list,
    lore_unreal_init_ignore,
)
