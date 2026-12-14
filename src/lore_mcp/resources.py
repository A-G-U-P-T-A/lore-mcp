"""MCP Resources exposing Lore installation state and latest GitHub release metadata."""

from __future__ import annotations

import json

from lore_mcp.installer import check_for_updates, get_installation_status


def register_resources(mcp) -> None:
    """Register MCP resources on the FastMCP server."""

    @mcp.resource("lore://installation/status")
    def resource_installation_status() -> str:
        """Current `lore` and `loreserver` binary paths, versions, and update status."""
        status = get_installation_status(
            check_remote_updates=True,
            force_refresh=False,
            include_server=False,
            allow_auto_install=False,
        )
        return json.dumps(status, indent=2)

    @mcp.resource("lore://releases/latest")
    def resource_latest_release() -> str:
        """Latest EpicGames/lore GitHub release metadata and SemVer comparison with installed binaries."""
        info = check_for_updates(force_refresh=False)
        return json.dumps(info, indent=2)
