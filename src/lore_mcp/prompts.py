"""MCP Prompts for Epic Games Lore release updates, quickstart, and Unreal Engine 5.9+ setup."""

from __future__ import annotations

from lore_mcp.installer import check_for_updates


def format_release_update_prompt_text(force_refresh: bool = False) -> str:
    """Build an interactive user prompt comparing installed Lore vs latest GitHub release."""
    info = check_for_updates(force_refresh=force_refresh)
    installed = info.get("installed_version")
    server_installed = info.get("installed_server_version")
    latest = info.get("latest_version")
    release_tag = info.get("release_tag") or (f"v{latest}" if latest else "latest")
    release_url = info.get("release_url") or "https://github.com/EpicGames/lore/releases"
    published_at = info.get("published_at") or "unknown date"
    notes = info.get("release_notes_summary") or "No release notes summary available."
    update_available = bool(info.get("update_available"))

    if installed is None:
        return (
            f"EpicGames/lore is not currently installed on this machine.\n"
            f"Latest available release: {release_tag} (published {published_at})\n"
            f"Release URL: {release_url}\n\n"
            f"Release highlights:\n{notes}\n\n"
            f"Ask the user:\n"
            f"\"Lore ({release_tag}) is not yet installed. Would you like me to install "
            f"`lore` and `loreserver` now using `lore_install_or_upgrade`?\""
        )

    if update_available:
        return (
            f"A newer EpicGames/lore release is available!\n"
            f"- Installed `lore` version: v{installed}\n"
            f"- Installed `loreserver` version: {('v' + server_installed) if server_installed else 'not installed'}\n"
            f"- Latest GitHub release: {release_tag} (published {published_at})\n"
            f"- Release URL: {release_url}\n\n"
            f"Release highlights:\n{notes}\n\n"
            f"Instruct the assistant to notify the user and ask for confirmation:\n"
            f"\"A new EpicGames/lore release ({release_tag}) is available (you currently have v{installed}). "
            f"Would you like me to upgrade `lore` (and `loreserver`) now via `lore_install_or_upgrade`?\""
        )

    return (
        f"EpicGames/lore is up to date.\n"
        f"- Installed `lore` version: v{installed}\n"
        f"- Installed `loreserver` version: {('v' + server_installed) if server_installed else 'not installed'}\n"
        f"- Latest GitHub release: {release_tag} ({release_url})\n\n"
        f"Inform the user that their Lore installation matches the latest official release, "
        f"or offer `lore_install_or_upgrade(force=True)` if they want to reinstall."
    )


def register_prompts(mcp) -> None:
    """Register MCP prompts on the FastMCP server."""

    @mcp.prompt()
    def lore_release_update_prompt() -> str:
        """Check latest EpicGames/lore GitHub release vs installed binary and prompt the user to upgrade if available."""
        return format_release_update_prompt_text(force_refresh=False)

    @mcp.prompt()
    def lore_quickstart_prompt(
        repo_path: str = "",
        remote_url: str = "lore://127.0.0.1:41337/my-project",
    ) -> str:
        """Guided quickstart workflow for EpicGames/lore local server and VCS loop."""
        target_dir = repo_path or "<project-directory>"
        return (
            f"Guide the user through an EpicGames/lore workflow in `{target_dir}`:\n\n"
            f"1. Verify installation & updates: call `lore_installation_status()` (if `release_update_prompt` "
            f"is present, share the new release details and ask the user whether to upgrade).\n"
            f"2. Ensure a Lore Server is running: call `lore_server_status()` or `lore_server_start()` "
            f"(default endpoints: gRPC/QUIC `lore://127.0.0.1:41337`, HTTP health `http://127.0.0.1:41339/health_check`).\n"
            f"3. Initialize or clone the repository:\n"
            f"   - New repo: `lore_repo_create(repo_path={target_dir!r}, url={remote_url!r})`\n"
            f"   - Existing remote: `lore_repo_clone(url={remote_url!r}, path={target_dir!r})`\n"
            f"4. Inspect and stage changes: remember Lore uses explicit dirty tracking; `lore_status` and `lore_stage` "
            f"enable `scan=True` by default so external file edits are automatically reconciled.\n"
            f"5. Commit and push: `lore_commit(repo_path={target_dir!r}, message='Initial revision')` "
            f"followed by `lore_push(repo_path={target_dir!r})`.\n"
            f"6. For binary assets (`.uasset`, `.umap`), acquire exclusive locks before editing via "
            f"`lore_lock_acquire` and release via `lore_lock_release`."
        )

    @mcp.prompt()
    def lore_unreal_setup_prompt(
        project_dir: str = "",
        project_name: str = "MyUnrealProject",
        identity: str = "developer",
    ) -> str:
        """Step-by-step setup for EpicGames/lore with Unreal Engine 5.9+ Editor."""
        target_dir = project_dir or "<folder-containing-.uproject>"
        remote_url = f"lore://127.0.0.1:41337/{project_name}"
        return (
            f"Set up Epic Games Lore for Unreal Engine 5.9+ in `{target_dir}`:\n\n"
            f"1. Check Lore binaries & updates with `lore_installation_status()`.\n"
            f"2. Start a persistent local Lore Server OUTSIDE the Unreal project directory using "
            f"`lore_server_start(data_dir='<external-loreserver-dir>')` (configures `trust_unsigned_identity = true` "
            f"bound to `127.0.0.1` and persistent local stores).\n"
            f"3. Create the Lore repository beside `{project_name}.uproject` with official Unreal `.loreignore` rules:\n"
            f"   `lore_repo_create(repo_path={target_dir!r}, url={remote_url!r}, identity={identity!r}, init_unreal_ignore=True)`\n"
            f"   (Tracks `/Content/**/*.uasset`, `/Content/**/*.umap`, `/Config/**/*.ini`, `/Source/**`, `*.verse`, "
            f"`*.uproject`, and `.loreignore` while excluding `/Binaries/`, `/DerivedDataCache/`, `/Intermediate/`, `/Saved/`).\n"
            f"4. Verify `.lore/config.toml` has `identity = {identity!r}` (set automatically when `identity` is passed or add if needed).\n"
            f"5. Stage, review, commit, and push the initial revision:\n"
            f"   - `lore_stage(repo_path={target_dir!r}, paths=['.'], scan=True)`\n"
            f"   - `lore_status(repo_path={target_dir!r}, scan=False)`\n"
            f"   - `lore_commit(repo_path={target_dir!r}, message='Initial project revision', identity={identity!r})`\n"
            f"   - `lore_push(repo_path={target_dir!r}, identity={identity!r})`\n"
            f"6. In Unreal Editor 5.9+: enable the **Lore** plugin under **Edit > Plugins**, open **Revision Control** "
            f"in the bottom-right corner -> **Connect to Revision Control…** -> **Provider: Lore** -> **Accept Settings**.\n"
            f"Note: While Unreal Editor holds the repository open, CLI calls with `no_block=True` may return exit code `55` "
            f"(`locked_by_another_process=True`); retry once the editor finishes its operation."
        )
