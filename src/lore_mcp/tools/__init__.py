"""MCP tool registry and direct Python exports for `lore-mcp`."""

from __future__ import annotations

from lore_mcp.tools.install_tools import (
    INSTALL_TOOLS,
    lore_check_updates,
    lore_install_or_upgrade,
    lore_installation_status,
)
from lore_mcp.tools.lock_scope_tools import (
    LOCK_SCOPE_TOOLS,
    lore_layer_list,
    lore_link_add,
    lore_link_list,
    lore_lock_acquire,
    lore_lock_query,
    lore_lock_release,
    lore_lock_status,
    lore_scope_create,
    lore_scope_info,
    lore_shared_store_info,
    lore_shared_store_list,
)
from lore_mcp.tools.raw_tools import RAW_TOOLS, lore_raw_command
from lore_mcp.tools.sdk_tools import (
    SDK_TOOLS,
    lore_sdk_call,
    lore_sdk_list_operations,
    lore_sdk_status,
)
from lore_mcp.tools.repo_tools import (
    REPO_TOOLS,
    lore_instance_list,
    lore_repo_clone,
    lore_repo_create,
    lore_repo_gc,
    lore_repo_info,
    lore_repo_list,
    lore_repo_verify,
    lore_unreal_init_ignore,
)
from lore_mcp.tools.revision_branch_tools import (
    REVISION_BRANCH_TOOLS,
    lore_amend,
    lore_branch_create,
    lore_branch_diff,
    lore_branch_list,
    lore_branch_merge,
    lore_branch_switch,
    lore_commit,
    lore_history,
    lore_push,
    lore_revision_info,
    lore_sync,
)
from lore_mcp.tools.server_tools import (
    SERVER_TOOLS,
    lore_server_start,
    lore_server_status,
    lore_server_stop,
)
from lore_mcp.tools.working_tree_tools import (
    WORKING_TREE_TOOLS,
    lore_diff,
    lore_dirty,
    lore_file_audit,
    lore_file_history,
    lore_file_info,
    lore_file_unmergeable,
    lore_reset,
    lore_stage,
    lore_stage_move,
    lore_status,
    lore_unstage,
)

ALL_TOOLS = (
    *INSTALL_TOOLS,
    *SDK_TOOLS,
    *SERVER_TOOLS,
    *REPO_TOOLS,
    *WORKING_TREE_TOOLS,
    *REVISION_BRANCH_TOOLS,
    *LOCK_SCOPE_TOOLS,
    *RAW_TOOLS,
)


def register_tools(mcp) -> None:
    """Register all EpicGames/lore MCP tools on the MCPServer instance."""
    for tool_fn in ALL_TOOLS:
        mcp.tool()(tool_fn)


__all__ = [
    "ALL_TOOLS",
    "register_tools",
    "lore_installation_status",
    "lore_check_updates",
    "lore_install_or_upgrade",
    "lore_sdk_status",
    "lore_sdk_list_operations",
    "lore_sdk_call",
    "lore_server_status",
    "lore_server_start",
    "lore_server_stop",
    "lore_repo_create",
    "lore_repo_clone",
    "lore_repo_info",
    "lore_repo_list",
    "lore_repo_verify",
    "lore_repo_gc",
    "lore_instance_list",
    "lore_unreal_init_ignore",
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
    "lore_raw_command",
]
