---
name: lore-mcp
description: Use the `lore` MCP server (`lore-mcp`) to manage Epic Games Lore (`EpicGames/lore` + `EpicGames/lore-python` `lore-vcs` C-FFI SDK) repositories, Unreal Engine 5.9+ version control, binary file locking, local `loreserver` instances, and automatic installation and release upgrades.
---

# Epic Games Lore MCP (`lore-mcp`) Skill

Use this skill whenever working with **Epic Games Lore** (`lore-vcs` Python C-FFI SDK, `lore` CLI, `loreserver`, `.lore` repositories, `.loreignore`, or Unreal Engine 5.9+ Lore Revision Control).

## 1. Hybrid Official Python SDK (`lore-vcs`) + CLI/Server Architecture

- **Official `EpicGames/lore-python` (`lore-vcs`) In-Process C-FFI SDK**:
  - Use `lore_sdk_status()`, `lore_sdk_list_operations(category=..., include_schema=True)`, and `lore_sdk_call(operation=..., args=..., repo_path=...)` for zero-subprocess, in-process C-FFI execution against `liblore`—including SDK-exclusive `revision_tree_*`, `revision_graph_*`, and `storage_*` APIs not exposed by the CLI.
  - `lore_sdk_call` automatically invokes `Lore.repository_release()` after each call so Unreal Editor and external `lore` CLI invocations are never blocked.
- **Automatic Provisioning & Mandatory Upgrade Prompting**:
  - `lore-mcp` automatically detects and installs `lore`, `loreserver` (from `https://github.com/EpicGames/lore/releases`), and `lore-vcs` (from PyPI) when `LORE_AUTO_INSTALL=1` (default).
  - Every tool response checks cached GitHub release metadata (`LORE_UPDATE_CHECK_TTL=3600` seconds).
  - Whenever a tool response includes `release_update_prompt` (or `update_available: true`), **you MUST notify the user** with the new version tag, release highlights, and URL, and **ask for confirmation** before calling `lore_install_or_upgrade(version="latest", include_server=True, upgrade_sdk=True)`.

## 2. Important Lore VCS Mental Model Differences from Git

1. **Explicit Dirty Tracking (`--scan`)**:
   - Unlike Git, raw `lore status` and directory-scoped `lore stage .` only inspect files already marked dirty unless `--scan` is passed.
   - `lore_status` and `lore_stage` in `lore-mcp` set `scan=True` by default so external file edits made by agents or IDEs are always reconciled.
2. **Non-Blocking Repository Lock (`exit_code == 55`)**:
   - `lore-mcp` passes `--no-block` (`no_block=True`) by default so commands never hang indefinitely if Unreal Editor or another `lore` process holds the repository lock.
3. **Exclusive Binary Asset Locking**:
   - Before modifying unmergeable Unreal binary assets (`.uasset`, `.umap`), check `lore_lock_status`, acquire locks with `lore_lock_acquire`, and release after pushing with `lore_lock_release`.
4. **Secret Handling**:
   - Never pass tokens via tool args or CLI flags (`--identity-token`, `--access-token`, `--token`, `--client-secret` are blocked). Configure `LORE_IDENTITY_TOKEN`, `LORE_ACCESS_TOKEN`, `LORE_TOKEN`, or `LORE_CLIENT_SECRET` via environment variables.

## 3. Standard Workflows

### Local Demo / Development Loop
1. `lore_server_start()` (or `lore_server_start(data_dir=...)` for persistent storage outside your project tree).
2. `lore_repo_create(repo_path=..., url="lore://127.0.0.1:41337/my-project", init_unreal_ignore=True)` (for Unreal Engine 5.9+ projects).
3. `lore_status(repo_path=...)` -> `lore_stage(repo_path=..., paths=["."])` -> `lore_commit(repo_path=..., message="...")` -> `lore_push(repo_path=...)`.
4. Branching: `lore_branch_create`, `lore_branch_switch`, `lore_branch_diff`, `lore_branch_merge`.
5. Teardown (for ephemeral test servers): `lore_server_stop()`.
