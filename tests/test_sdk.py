"""Tests for the official EpicGames/lore-python (`lore-vcs`) in-process C-FFI SDK integration."""

from __future__ import annotations

from pathlib import Path

import pytest

from lore_mcp.runner import run_lore
from lore_mcp.security import LoreSecurityError
from lore_mcp.tools.sdk_tools import (
    lore_sdk_call,
    lore_sdk_list_operations,
    lore_sdk_status,
)


def test_sdk_status_and_operation_introspection(capsys: pytest.CaptureFixture[str]) -> None:
    status = lore_sdk_status(check_pypi=False)
    assert status["sdk_package"] == "lore-vcs"
    assert status["sdk_installed"] is True
    assert status["sdk_version"] is not None
    assert status["callable_operations_count"] >= 150
    assert status["bundled_liblore_path"] is not None
    assert Path(status["bundled_liblore_path"]).is_file()

    ops = lore_sdk_list_operations(category="revision_tree", include_schema=True)
    assert ops["ok"] is True
    assert ops["count"] >= 8
    op_names = {item["operation"] for item in ops["operations"]}
    assert "revision_tree_load" in op_names
    assert any("fields" in item for item in ops["operations"])

    # Stdout must remain 100% empty for MCP JSON-RPC framing.
    captured = capsys.readouterr()
    assert captured.out == ""


def test_sdk_blocks_interactive_and_secret_arguments() -> None:
    with pytest.raises(LoreSecurityError):
        lore_sdk_call("auth_login_interactive")

    with pytest.raises(LoreSecurityError):
        lore_sdk_call("auth_login_with_token", args={"identity_token": "secret"})

    with pytest.raises(LoreSecurityError):
        lore_sdk_call("repository_status", args={"access_token": "secret"})


def test_sdk_in_process_workflow_and_cli_lock_coexistence(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Create a repo, stage, commit, and query history via in-process `lore-vcs` C-FFI SDK,
    and verify `repository_release` frees the lock so `lore` CLI succeeds immediately without exit 55.
    """
    repo_dir = tmp_path / "sdk_repo"
    repo_dir.mkdir(parents=True)

    # 1. Create offline repo in-process via liblore C-FFI
    create_res = lore_sdk_call(
        "repository_create",
        args={"repository_url": "sdk-unit-repo", "vfs": "NONE"},
        repo_path=str(repo_dir),
        offline=True,
    )
    assert create_res["ok"] is True, create_res
    assert create_res["backend"] == "lore-vcs-sdk"
    assert "LoreRepositoryCreateEventData" in create_res["event_types"]

    # 2. Write a file and stage + commit via in-process C-FFI
    sample_file = repo_dir / "Actor.cpp"
    sample_file.write_text("// Unreal Actor\nint main() { return 0; }\n", encoding="utf-8")

    stage_res = lore_sdk_call(
        "file_stage",
        args={"paths": [str(sample_file)], "scan": True},
        repo_path=str(repo_dir),
        offline=True,
    )
    assert stage_res["ok"] is True, stage_res

    commit_res = lore_sdk_call(
        "revision_commit",
        args={"message": "Commit via official EpicGames/lore-python C-FFI SDK"},
        repo_path=str(repo_dir),
        offline=True,
    )
    assert commit_res["ok"] is True, commit_res

    history_res = lore_sdk_call(
        "revision_history",
        args={"length": 5},
        repo_path=str(repo_dir),
        offline=True,
    )
    assert history_res["ok"] is True, history_res
    assert "LoreRevisionHistoryEntryEventData" in history_res["event_types"]

    # 3. Verify `repository_release` freed the repository lock so external `lore` CLI works immediately!
    cli_status = run_lore(["status", "--scan"], repo_path=str(repo_dir), no_block=True)
    assert cli_status["ok"] is True, cli_status
    assert cli_status["locked_by_another_process"] is False

    # Zero stdout bytes emitted across C-FFI + CLI calls
    captured = capsys.readouterr()
    assert captured.out == ""
