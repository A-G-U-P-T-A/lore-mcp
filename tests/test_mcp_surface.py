"""MCP surface verification, non-destructive client config merge, and real JSON-RPC stdio smoke tests."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lore_mcp.clients import get_project_root, merge_server_into_config_file
from lore_mcp.server import mcp

EXPECTED_TOOLS = {
    # Installation & updates
    "lore_installation_status",
    "lore_check_updates",
    "lore_install_or_upgrade",
    # Official EpicGames/lore-python (lore-vcs) C-FFI SDK
    "lore_sdk_status",
    "lore_sdk_list_operations",
    "lore_sdk_call",
    # Local loreserver
    "lore_server_status",
    "lore_server_start",
    "lore_server_stop",
    # Repo & Unreal
    "lore_repo_create",
    "lore_repo_clone",
    "lore_repo_info",
    "lore_repo_list",
    "lore_repo_verify",
    "lore_repo_gc",
    "lore_instance_list",
    "lore_unreal_init_ignore",
    # Working tree & files
    "lore_status",
    "lore_stage",
    "lore_stage_move",
    "lore_dirty",
    "lore_unstage",
    "lore_reset",
    "lore_diff",
    "lore_file_info",
    "lore_file_history",
    "lore_file_audit",
    "lore_file_unmergeable",
    # Revisions, sync & branches
    "lore_commit",
    "lore_amend",
    "lore_history",
    "lore_revision_info",
    "lore_sync",
    "lore_push",
    "lore_branch_list",
    "lore_branch_create",
    "lore_branch_switch",
    "lore_branch_merge",
    "lore_branch_diff",
    # Locks, scopes, composition & shared store
    "lore_lock_acquire",
    "lore_lock_release",
    "lore_lock_status",
    "lore_lock_query",
    "lore_scope_create",
    "lore_scope_info",
    "lore_link_list",
    "lore_link_add",
    "lore_layer_list",
    "lore_shared_store_list",
    "lore_shared_store_info",
    # Safe escape hatch
    "lore_raw_command",
}


def test_client_config_merge_preserves_existing_servers(tmp_path: Path) -> None:
    cfg_path = tmp_path / "mcp.json"
    initial = {
        "mcpServers": {
            "wireshark-pyshark": {"command": "python", "args": ["-m", "wireshark_mcp"]},
            "kismet": {"command": "python", "args": ["-m", "kismet_mcp"]},
        }
    }
    cfg_path.write_text(json.dumps(initial, indent=2), encoding="utf-8")

    merged = merge_server_into_config_file(cfg_path, server_name="lore")
    assert "wireshark-pyshark" in merged["mcpServers"]
    assert "kismet" in merged["mcpServers"]
    assert "lore" in merged["mcpServers"]
    assert merged["mcpServers"]["lore"]["args"] == ["-m", "lore_mcp"]


@pytest.mark.asyncio
async def test_in_memory_mcp_registry_completeness() -> None:
    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    missing = EXPECTED_TOOLS - tool_names
    assert not missing, f"Missing expected MCP tools: {missing}"

    prompts = await mcp.list_prompts()
    prompt_names = {p.name for p in prompts}
    assert {
        "lore_release_update_prompt",
        "lore_quickstart_prompt",
        "lore_unreal_setup_prompt",
    } <= prompt_names

    resources = await mcp.list_resources()
    resource_uris = {str(r.uri) for r in resources}
    assert {
        "lore://installation/status",
        "lore://releases/latest",
    } <= resource_uris


@pytest.mark.asyncio
async def test_stdio_jsonrpc_server_never_exits_when_lore_absent(tmp_path: Path) -> None:
    """Spawn `python -m lore_mcp` over real stdio when `lore` is absent (LORE_AUTO_INSTALL=0)
    and verify list_tools, list_prompts, list_resources, and lore_installation_status succeed cleanly.
    """
    env = dict(os.environ)
    env["LORE_INSTALL_DIR"] = str(tmp_path / "empty_bin")
    env["LORE_MCP_STATE_DIR"] = str(tmp_path / "state")
    env["LORE_IGNORE_SYSTEM_PATH"] = "1"
    env["LORE_AUTO_INSTALL"] = "0"
    env["LORE_DISABLE_UPDATE_CHECK"] = "1"
    env.pop("LORE_BIN", None)
    env.pop("LORESERVER_BIN", None)

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "lore_mcp"],
        cwd=str(get_project_root()),
        env=env,
    )

    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            tools_res = await session.list_tools()
            names = {t.name for t in tools_res.tools}
            assert EXPECTED_TOOLS <= names

            prompts_res = await session.list_prompts()
            p_names = {p.name for p in prompts_res.prompts}
            assert "lore_release_update_prompt" in p_names

            resources_res = await session.list_resources()
            r_uris = {str(r.uri) for r in resources_res.resources}
            assert "lore://installation/status" in r_uris

            call_res = await session.call_tool(
                "lore_installation_status",
                {"check_remote_updates": False},
            )
            assert not getattr(call_res, "is_error", getattr(call_res, "isError", False))
            text_blocks = [
                c.text for c in call_res.content if hasattr(c, "text") and c.text
            ]
            assert text_blocks
            payload = json.loads(text_blocks[0])
            assert payload["lore_installed"] is False
            assert payload["auto_install_enabled"] is False
