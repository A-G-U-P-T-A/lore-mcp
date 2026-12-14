"""Installation check, update detection, and binary + Python SDK upgrade MCP tools."""

from __future__ import annotations

from typing import Any

from lore_mcp.installer import (
    attach_update_banner,
    check_for_updates,
    get_installation_status,
    install_or_upgrade,
)
from lore_mcp.sdk_engine import get_sdk_status, install_or_upgrade_sdk


def lore_installation_status(
    check_remote_updates: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Check `lore`, `loreserver`, and official `EpicGames/lore-python` (`lore-vcs`) SDK installation status (auto-installing `lore` if missing and LORE_AUTO_INSTALL=1) and check for new releases."""
    status = get_installation_status(
        check_remote_updates=check_remote_updates,
        force_refresh=force_refresh,
        include_server=False,
        allow_auto_install=True,
    )
    status["python_sdk"] = get_sdk_status(
        check_pypi=check_remote_updates and force_refresh,
        allow_auto_install=False,
    )
    return status


def lore_check_updates(force_refresh: bool = True) -> dict[str, Any]:
    """Check EpicGames/lore GitHub Releases and PyPI `lore-vcs` (`EpicGames/lore-python`) for newer versions and generate a user upgrade prompt if available."""
    info = check_for_updates(force_refresh=force_refresh)
    sdk_info = get_sdk_status(check_pypi=True, allow_auto_install=False)
    info["python_sdk"] = sdk_info

    pypi_meta = sdk_info.get("pypi") or {}
    if pypi_meta.get("update_available") and not info.get("update_available"):
        latest_sdk = pypi_meta.get("latest_version")
        curr_sdk = sdk_info.get("sdk_version") or "not installed"
        prompt = (
            f"A new official Lore Python SDK (`lore-vcs` v{latest_sdk}) is available on PyPI "
            f"(currently installed: {curr_sdk}). Inform the user and ask if they want to "
            "upgrade using `lore_install_or_upgrade(upgrade_sdk=True)`."
        )
        info["update_available"] = True
        info["action_required_prompt"] = prompt

    if info.get("update_available") and info.get("action_required_prompt"):
        info["release_update_prompt"] = info["action_required_prompt"]
    return info


def lore_install_or_upgrade(
    version: str = "latest",
    include_server: bool = True,
    upgrade_sdk: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Install or upgrade `lore` (and optionally `loreserver`) from official EpicGames/lore GitHub Releases, plus optionally `lore-vcs` (`EpicGames/lore-python` SDK) from PyPI."""
    result = install_or_upgrade(
        version=version,
        include_server=include_server,
        include_client=True,
        force=force,
    )
    if upgrade_sdk:
        result["python_sdk"] = install_or_upgrade_sdk(version=version, force=force)
    return attach_update_banner(result, force_refresh=False)


INSTALL_TOOLS = (
    lore_installation_status,
    lore_check_updates,
    lore_install_or_upgrade,
)
