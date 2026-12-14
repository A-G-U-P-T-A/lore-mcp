"""MCP Server entrypoint for Epic Games Lore (`EpicGames/lore`).

CRITICAL STDIO RULE:
Never write to sys.stdout before or outside MCP JSON-RPC framing, and never exit on startup
if `lore` is not yet installed (tools auto-provision `lore` / `loreserver` on demand).
"""

from __future__ import annotations

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:  # pragma: no cover - mcp 1.x fallback
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]

from lore_mcp.prompts import register_prompts
from lore_mcp.resources import register_resources
from lore_mcp.tools import register_tools

SERVER_INSTRUCTIONS = (
    "Epic Games Lore VCS MCP server (`EpicGames/lore` + `EpicGames/lore-python` `lore-vcs` C-FFI SDK). "
    "Supports both zero-subprocess in-process C-FFI execution via the official `lore-vcs` Python SDK "
    "(`lore_sdk_status`, `lore_sdk_list_operations`, `lore_sdk_call` covering 170+ `liblore` APIs including "
    "`revision_tree_*`, `revision_graph_*`, and `storage_*`) AND full `lore` CLI + local `loreserver` "
    "workflow tools. Missing binaries (`lore`, `loreserver`) and the `lore-vcs` SDK are checked and "
    "auto-installed on demand when `LORE_AUTO_INSTALL=1` (default). "
    "IMPORTANT: Whenever any tool result contains `release_update_prompt` (or `update_available=True`), "
    "you MUST inform the user that a new EpicGames/lore release is available, share the release "
    "tag/highlights/URL, and ask for their confirmation before calling `lore_install_or_upgrade`."
)

mcp = MCPServer(
    "lore",
    instructions=SERVER_INSTRUCTIONS,
)

register_resources(mcp)
register_prompts(mcp)
register_tools(mcp)


def run_stdio_server() -> None:
    """Run the `lore-mcp` server over stdio transport."""
    mcp.run()
