"""Safe subprocess execution and NDJSON event parser for the EpicGames/lore CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Sequence

from lore_mcp.installer import attach_update_banner, ensure_installed
from lore_mcp.security import (
    LoreSecurityError,
    validate_cli_args,
    validate_no_nul,
    validate_option_value,
)

EXIT_CODE_REPOSITORY_BUSY = 55


def parse_lore_output(stdout: str) -> dict[str, Any]:
    """Parse `lore --json` NDJSON stdout lines with graceful plain-text fallback.

    Notes from upstream `lore-client/src/cli/cli.rs`:
    - Normal commands emit one JSON object per line with `tagName` and `data`,
      ending with `{"tagName": "complete", "data": {"status": 0}}`.
    - Commands such as `lore commit` against an unauthenticated local server may emit
      the main command's `complete` (`status: 0`) followed by an optional auxiliary
      display-name lookup sub-call `complete` (`status: 9`) while exiting with code 0.
    - `lore completions` and `lore logfile info` always emit plain text even with `--json`.
    """
    events: list[dict[str, Any]] = []
    plain_lines: list[str] = []
    complete_statuses: list[int] = []

    for raw_line in stdout.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            if plain_lines:
                plain_lines.append(raw_line)
            continue
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            plain_lines.append(raw_line)
            continue

        if isinstance(parsed, dict) and "tagName" in parsed:
            tag = str(parsed["tagName"])
            data = parsed.get("data")
            events.append({"tagName": tag, "data": data})
            if tag == "complete" and isinstance(data, dict) and "status" in data:
                try:
                    complete_statuses.append(int(data["status"]))
                except (TypeError, ValueError):
                    pass
        else:
            plain_lines.append(raw_line)

    complete_status: int | None = complete_statuses[-1] if complete_statuses else None
    result: dict[str, Any] = {
        "events": events,
        "event_tags": [e["tagName"] for e in events],
        "complete_status": complete_status,
        "complete_statuses": complete_statuses,
    }
    if plain_lines:
        result["plain_output"] = "\n".join(plain_lines)
    return result


def run_lore(
    args: Sequence[str],
    *,
    repo_path: str | None = None,
    no_block: bool = True,
    offline: bool = False,
    remote: bool = False,
    local: bool = False,
    force: bool = False,
    dry_run: bool = False,
    identity: str | None = None,
    cwd: str | Path | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Ensure `lore` is installed and execute a Lore CLI command safely via subprocess.run."""
    validated_subargs = validate_cli_args(args)

    install_info = ensure_installed(include_server=False, require_lore=True)
    lore_bin = install_info["lore_path"]
    if not lore_bin:
        raise RuntimeError("lore binary path missing after ensure_installed().")

    global_flags: list[str] = ["--json", "--non-interactive", "--no-pager"]
    if no_block:
        global_flags.append("--no-block")
    if offline:
        global_flags.append("--offline")
    if remote and local:
        raise LoreSecurityError("Cannot set both remote=True and local=True.")
    if remote:
        global_flags.append("--remote")
    if local:
        global_flags.append("--local")
    if force:
        global_flags.append("--force")
    if dry_run:
        global_flags.append("--dry-run")
    if identity is not None and identity.strip():
        safe_identity = validate_option_value(identity, "identity")
        global_flags.extend(["--identity", safe_identity])

    effective_cwd: str | None = None
    if repo_path is not None and str(repo_path).strip():
        validate_no_nul(str(repo_path), "repo_path")
        resolved_repo = Path(repo_path).expanduser().resolve()
        global_flags.extend(["--repository", str(resolved_repo)])
        if resolved_repo.is_dir():
            effective_cwd = str(resolved_repo)

    if cwd is not None:
        resolved_cwd = Path(cwd).expanduser().resolve()
        if resolved_cwd.is_dir():
            effective_cwd = str(resolved_cwd)

    # Validate global flags too against secret flags/NUL bytes.
    validate_cli_args(global_flags)
    cmd_list = [str(lore_bin), *global_flags, *validated_subargs]

    try:
        completed = subprocess.run(
            cmd_list,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=effective_cwd,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        timeout_resp: dict[str, Any] = {
            "ok": False,
            "exit_code": -1,
            "error_kind": "timeout",
            "error": f"Lore command timed out after {timeout}s.",
            "command": ["lore", *global_flags, *validated_subargs],
            "events": [],
            "stderr": (exc.stderr or "") if isinstance(exc.stderr, str) else "",
        }
        return attach_update_banner(timeout_resp)

    parsed = parse_lore_output(completed.stdout or "")
    complete_statuses: list[int] = parsed.get("complete_statuses", [])
    exit_code = completed.returncode
    ok = (exit_code == 0) and (not complete_statuses or 0 in complete_statuses)
    effective_complete_status: int | None = (
        0
        if (exit_code == 0 and 0 in complete_statuses)
        else parsed.get("complete_status")
    )

    stderr_text = (completed.stderr or "").strip()
    stderr_lines = [ln for ln in stderr_text.splitlines() if ln.strip()]

    response: dict[str, Any] = {
        "ok": ok,
        "exit_code": exit_code,
        "command": ["lore", *global_flags, *validated_subargs],
        "events": parsed["events"],
        "event_tags": parsed["event_tags"],
        "complete_status": effective_complete_status,
        "complete_statuses": complete_statuses,
        "stderr": stderr_text,
        "stderr_lines": stderr_lines,
        "locked_by_another_process": exit_code == EXIT_CODE_REPOSITORY_BUSY,
    }
    if "plain_output" in parsed:
        response["plain_output"] = parsed["plain_output"]
    if install_info.get("auto_installed"):
        response["auto_installed_lore"] = True

    if exit_code == EXIT_CODE_REPOSITORY_BUSY:
        response["error_kind"] = "repository_busy"
        response["error"] = (
            "Exit code 55: Another process (such as Unreal Editor, lore service, or another "
            "CLI invocation) currently holds the Lore repository lock. Retry shortly or pass "
            "no_block=False to wait for the lock."
        )
    elif not ok:
        response["error_kind"] = "command_failed"
        response["error"] = (
            stderr_text
            or f"Lore command exited with code {exit_code} (complete_status={complete_status})."
        )

    return attach_update_banner(response)
