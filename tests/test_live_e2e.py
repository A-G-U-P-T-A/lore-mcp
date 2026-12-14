"""LIVE end-to-end integration test against real EpicGames/lore binaries and a real local `loreserver`."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lore_mcp.clients import get_project_root
from lore_mcp.tools import (
    lore_branch_create,
    lore_check_updates,
    lore_commit,
    lore_history,
    lore_installation_status,
    lore_lock_acquire,
    lore_lock_release,
    lore_lock_status,
    lore_push,
    lore_repo_create,
    lore_server_start,
    lore_server_status,
    lore_server_stop,
    lore_stage,
    lore_status,
)


@pytest.mark.live
def test_live_auto_install_loreserver_and_full_vcs_workflow(tmp_path: Path) -> None:
    """Auto-download real `lore` and `loreserver` from EpicGames/lore GitHub Releases,
    start a local `loreserver`, and execute a complete Unreal-style VCS + binary locking workflow.
    """
    # 1. Trigger auto-installation of `lore` into default install dir (~/bin on Windows)
    status = lore_installation_status(check_remote_updates=True, force_refresh=True)
    assert status["lore_installed"] is True
    assert status["lore_path"] and Path(status["lore_path"]).is_file()
    assert status["lore_version"] is not None

    # 2. Verify live GitHub update check against the newly installed latest release
    upd = lore_check_updates(force_refresh=True)
    assert upd["installed_version"] == status["lore_version"]
    assert upd["latest_version"] is not None
    assert upd["update_available"] is False

    # 3. Start local `loreserver` (auto-installs `loreserver` if not yet installed!)
    server_data_dir = tmp_path / "loreserver_data"
    grpc_port = 41337
    http_port = 41339

    try:
        srv = lore_server_start(
            data_dir=str(server_data_dir),
            grpc_port=grpc_port,
            http_port=http_port,
        )
        assert srv["ok"] is True
        assert srv["healthy"] is True

        health = lore_server_status(http_url=f"http://127.0.0.1:{http_port}")
        assert health["healthy"] is True
        assert health["http_status_code"] == 200

        # Verify `loreserver` is now reported as installed too
        full_status = lore_installation_status(check_remote_updates=False)
        assert full_status["loreserver_installed"] is True
        assert full_status["loreserver_version"] is not None

        # 4. Create repository against local loreserver with official Unreal .loreignore
        repo_dir = tmp_path / "UnrealE2EProject"
        remote_url = f"lore://127.0.0.1:{grpc_port}/mcp-e2e-test"

        create_res = lore_repo_create(
            repo_path=str(repo_dir),
            url=remote_url,
            description="Live MCP E2E test repository",
            init_unreal_ignore=True,
            identity="mcp-e2e-agent",
        )
        assert create_res["ok"] is True, f"repo_create failed: {create_res}"
        assert (repo_dir / ".loreignore").is_file()

        # 5. Write Unreal project descriptor, C++ source file, binary .uasset, and an ignored Saved/ log
        (repo_dir / "UnrealE2EProject.uproject").write_text(
            '{"FileVersion": 3, "EngineAssociation": "5.9"}\n',
            encoding="utf-8",
        )
        src_dir = repo_dir / "Source" / "UnrealE2EProject"
        src_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "GameMode.cpp").write_text(
            "// Initial Unreal C++ source\nint InitGame() { return 0; }\n",
            encoding="utf-8",
        )
        content_dir = repo_dir / "Content" / "Materials"
        content_dir.mkdir(parents=True, exist_ok=True)
        uasset_rel = "Content/Materials/M_LoreTest.uasset"
        (repo_dir / uasset_rel).write_bytes(
            b"\xc1\x83\x2a\x9e\x00\x00\x00\x00DUMMY_UNREAL_UASSET_PAYLOAD_V1"
        )
        saved_dir = repo_dir / "Saved" / "Logs"
        saved_dir.mkdir(parents=True, exist_ok=True)
        (saved_dir / "Editor.log").write_text("should be ignored\n", encoding="utf-8")

        # 6. Scan status, stage, commit, and push
        st1 = lore_status(repo_path=str(repo_dir), scan=True)
        assert st1["ok"] is True, f"status failed: {st1}"

        stg = lore_stage(repo_path=str(repo_dir), paths=["."], scan=True)
        assert stg["ok"] is True, f"stage failed: {stg}"

        cmt = lore_commit(
            repo_path=str(repo_dir),
            message="Initial Unreal project revision",
            identity="mcp-e2e-agent",
        )
        assert cmt["ok"] is True, f"commit failed: {cmt}"

        psh = lore_push(repo_path=str(repo_dir), identity="mcp-e2e-agent")
        assert psh["ok"] is True, f"push failed: {psh}"

        # 7. Create branch and inspect revision history
        br = lore_branch_create(repo_path=str(repo_dir), branch="feature/test-material")
        assert br["ok"] is True, f"branch_create failed: {br}"

        hist = lore_history(repo_path=str(repo_dir), length=5)
        assert hist["ok"] is True, f"history failed: {hist}"
        assert len(hist["events"]) >= 2  # at least 1 revision event + complete

        # 8. Acquire, check, and release binary .uasset lock
        lck_acq = lore_lock_acquire(
            repo_path=str(repo_dir),
            paths=[uasset_rel],
            identity="mcp-e2e-agent",
        )
        assert lck_acq["ok"] is True, f"lock_acquire failed: {lck_acq}"

        lck_st = lore_lock_status(
            repo_path=str(repo_dir),
            paths=[uasset_rel],
            identity="mcp-e2e-agent",
        )
        assert lck_st["ok"] is True, f"lock_status failed: {lck_st}"

        lck_rel = lore_lock_release(
            repo_path=str(repo_dir),
            paths=[uasset_rel],
            identity="mcp-e2e-agent",
        )
        assert lck_rel["ok"] is True, f"lock_release failed: {lck_rel}"
    finally:
        stop_res = lore_server_stop()
        assert stop_res["stopped"] is True


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_stdio_jsonrpc_with_installed_binaries() -> None:
    """Verify real JSON-RPC stdio MCP client session against installed `lore` & `loreserver`."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "lore_mcp"],
        cwd=str(get_project_root()),
        env=dict(os.environ),
    )

    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            call_res = await session.call_tool(
                "lore_installation_status",
                {"check_remote_updates": True, "force_refresh": False},
            )
            assert not getattr(call_res, "is_error", getattr(call_res, "isError", False))
            text_blocks = [
                c.text for c in call_res.content if hasattr(c, "text") and c.text
            ]
            payload = json.loads(text_blocks[0])
            assert payload["lore_installed"] is True
            assert payload["loreserver_installed"] is True
            assert payload["update_check"]["update_available"] is False
