"""MCP tools for managing a local `loreserver` instance."""

from __future__ import annotations

from typing import Any

from lore_mcp.local_server import (
    get_local_server_status,
    start_local_server,
    stop_local_server,
)


def lore_server_status(http_url: str = "http://127.0.0.1:41339") -> dict[str, Any]:
    """Check local `loreserver` HTTP `/health_check` endpoint and managed PID state."""
    return get_local_server_status(http_url=http_url)


def lore_server_start(
    data_dir: str | None = None,
    grpc_port: int = 41337,
    http_port: int = 41339,
) -> dict[str, Any]:
    """Start a local `loreserver` (auto-installing `loreserver` if missing) in zero-config ephemeral mode or persistent `data_dir` mode."""
    return start_local_server(
        data_dir=data_dir,
        grpc_port=grpc_port,
        http_port=http_port,
    )


def lore_server_stop() -> dict[str, Any]:
    """Cleanly stop the `loreserver` instance managed by `lore-mcp`."""
    return stop_local_server()


SERVER_TOOLS = (
    lore_server_status,
    lore_server_start,
    lore_server_stop,
)
