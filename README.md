# `lore-mcp` — Epic Games Lore MCP Server

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-Model%20Context%20Protocol-10b981.svg)](https://modelcontextprotocol.io/)
[![Lore VCS](https://img.shields.io/badge/Epic%20Games-Lore%20VCS-orange.svg)](https://github.com/EpicGames/lore)

Production-grade **Model Context Protocol (MCP)** server for [**Epic Games Lore**](https://github.com/EpicGames/lore) — Epic's open-source version control system optimized for **Unreal Engine**, game development, and large binary + source repositories.

`lore-mcp` combines **both** the official [**`EpicGames/lore-python` (`lore-vcs`) C-FFI Python SDK**](https://github.com/EpicGames/lore-python) (in-process `liblore` execution with zero subprocess overhead across 170+ APIs) **and** automatic provisioning & management of the official **`lore` CLI** and **`loreserver`** binaries from [`EpicGames/lore` Releases](https://github.com/EpicGames/lore/releases).

---

## Architecture: Hybrid Official Python SDK + Auto-Provisioned Binaries

| Layer | Upstream Source | What `lore-mcp` Uses It For |
| --- | --- | --- |
| **Official Python SDK (`lore-vcs`)** | [`EpicGames/lore-python`](https://github.com/EpicGames/lore-python) ([PyPI `lore-vcs`](https://pypi.org/project/lore-vcs/)) | Zero-subprocess, in-process C-FFI bindings directly into `liblore` (`lore_sdk_status`, `lore_sdk_list_operations`, `lore_sdk_call`), unlocking 170+ native APIs—including SDK-exclusive `revision_tree_*`, `revision_graph_*`, and `storage_*` operations—with automatic `repository_release` cleanup so Unreal Editor is never locked out. |
| **Core CLI (`lore`)** | [`EpicGames/lore/releases`](https://github.com/EpicGames/lore/releases) | 45+ ergonomic workflow tools (`--json` NDJSON event stream, `--no-block` exit-code-55 lock detection, `--scan` external edit reconciliation, Unreal `.loreignore` bootstrap) plus fallback support on OS/glibc targets without prebuilt PyPI wheels. |
| **Local Server (`loreserver`)** | [`EpicGames/lore/releases`](https://github.com/EpicGames/lore/releases) | Zero-config ephemeral demo server and persistent `local.toml` local server lifecycle (`lore_server_start`, `lore_server_status`, `lore_server_stop`) with `/health_check` readiness polling. |

---

## Key Features

### 1. Automatic Installation Check & Zero-Touch Provisioning
- Checks whether `lore`, `loreserver`, and `lore-vcs` are installed on the host (`LORE_BIN` / `LORESERVER_BIN`, `LORE_INSTALL_DIR` defaulting to `~/bin` on Windows and `~/.local/bin` on Linux/macOS, `PATH`, and active Python environment).
- When missing and `LORE_AUTO_INSTALL=1` (default), automatically downloads the matching platform archive from [`EpicGames/lore` Releases](https://github.com/EpicGames/lore/releases), validates archive members against zip-slip/tar-slip/symlink traversal, atomically installs the binary, sets executable permissions, and verifies `<bin> --version` (plus auto-installs `lore-vcs` via `pip` on demand).
- Uses cross-process file locking (`~/.lore-mcp/install.lock`) and strict `stderr`-only logging so MCP JSON-RPC `stdout` framing is never polluted.

### 2. New Release Detection & User Upgrade Prompting
- Compares installed `lore --version`, `loreserver --version`, and `lore-vcs` SDK version against [`EpicGames/lore/releases/latest`](https://github.com/EpicGames/lore/releases) and PyPI (`lore-vcs`) using SemVer 2.0.0 ordering with TTL caching (`~/.lore-mcp/release_cache.json`, default `3600s`).
- Whenever a newer release drops, injects `release_update_prompt` into tool responses and exposes `lore_release_update_prompt`, `lore_check_updates`, and `lore_install_or_upgrade` so your AI agent notifies you with release highlights and asks before upgrading.

### 3. Complete 51-Tool MCP Surface (+ Prompts & Resources)
- **Installation & Updates (`3`)**: `lore_installation_status`, `lore_check_updates`, `lore_install_or_upgrade`
- **Official `EpicGames/lore-python` (`lore-vcs`) C-FFI SDK (`3`)**: `lore_sdk_status`, `lore_sdk_list_operations` (with typed `Lore*Args` schema introspection), `lore_sdk_call` (executes any of 169 allowlisted `liblore` C-FFI methods in-process)
- **Local Server (`loreserver`) (`3`)**: `lore_server_status`, `lore_server_start`, `lore_server_stop`
- **Repositories & Unreal Engine (`8`)**: `lore_repo_create` (with optional Unreal Engine `.loreignore` bootstrap), `lore_repo_clone`, `lore_repo_info`, `lore_repo_list`, `lore_repo_verify`, `lore_repo_gc`, `lore_instance_list`, `lore_unreal_init_ignore`
- **Working Tree & Files (`11`)**: `lore_status` (`--scan` default), `lore_stage` (`--scan` default), `lore_stage_move`, `lore_dirty`, `lore_unstage`, `lore_reset`, `lore_diff`, `lore_file_info`, `lore_file_history`, `lore_file_audit`, `lore_file_unmergeable`
- **Revisions, Sync & Branches (`11`)**: `lore_commit`, `lore_amend`, `lore_history`, `lore_revision_info`, `lore_sync`, `lore_push`, `lore_branch_list`, `lore_branch_create`, `lore_branch_switch`, `lore_branch_merge`, `lore_branch_diff`
- **Binary File Locks, Scopes, Links, Layers & Shared Store (`11`)**: `lore_lock_acquire` (essential for Unreal `.uasset` / `.umap` exclusive checkout), `lore_lock_release`, `lore_lock_status`, `lore_lock_query`, `lore_scope_create`, `lore_scope_info`, `lore_link_list`, `lore_link_add`, `lore_layer_list`, `lore_shared_store_list`, `lore_shared_store_info`
- **Safe CLI Escape Hatch (`1`)**: `lore_raw_command` (allowlisted subcommands, secret CLI flags blocked)
- **MCP Prompts (`3`)**: `lore_release_update_prompt`, `lore_quickstart_prompt`, `lore_unreal_setup_prompt`
- **MCP Resources (`2`)**: `lore://installation/status`, `lore://releases/latest`

---

## Quick Start

### 1. Clone & Install in a Virtual Environment

```bash
git clone https://github.com/A-G-U-P-T-A/lore-mcp.git
cd lore-mcp
python -m venv .venv
```

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

**Linux / macOS:**
```bash
./.venv/bin/pip install -e ".[dev]"
```

### 2. Register with Your AI Coding Client (1 Command)

`lore-mcp` includes a non-destructive config merger for **Antigravity**, **Cursor**, **Claude Desktop**, and **VS Code**:

```bash
# Preview the generated MCP JSON config
python -m lore_mcp setup --client print

# Automatically merge into your client's MCP configuration
python -m lore_mcp setup --client antigravity --write
python -m lore_mcp setup --client cursor --write
python -m lore_mcp setup --client claude-desktop --write
python -m lore_mcp setup --client vscode --write
```

Or add manually to your `mcp_config.json` / `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "lore": {
      "command": "/path/to/lore-mcp/.venv/bin/python",
      "args": ["-m", "lore_mcp"],
      "env": {
        "LORE_AUTO_INSTALL": "1"
      }
    }
  }
}
```

### 3. CLI Utilities

```bash
# Check installed binaries, Python SDK status, and upstream release updates
python -m lore_mcp preflight

# Explicitly install or upgrade lore + loreserver from EpicGames/lore Releases
python -m lore_mcp install --server --version latest

# Force-check GitHub Releases for updates
python -m lore_mcp check-updates
```

---

## Configuration & Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `LORE_AUTO_INSTALL` | `1` | Automatically download and install `lore`, `loreserver`, and `lore-vcs` if missing (`1`/`true` or `0`/`false`). |
| `LORE_INSTALL_DIR` | `~/bin` (Windows) / `~/.local/bin` (Unix) | Target directory for installed `lore` and `loreserver` binaries. |
| `LORE_BIN` / `LORESERVER_BIN` | *(auto)* | Explicit executable path overrides. |
| `LORE_REPO` | `EpicGames/lore` | GitHub `owner/repo` used for release checks and binary downloads. |
| `LORE_UPDATE_CHECK_TTL` | `3600` | Seconds to cache latest release metadata in `~/.lore-mcp/release_cache.json`. |
| `GITHUB_TOKEN` | *(optional)* | GitHub token for higher API rate limits (falls back to `gh auth token --hostname github.com`). Never forwarded across S3/CDN download redirects. |
| `LORE_IDENTITY_TOKEN` / `LORE_ACCESS_TOKEN` / `LORE_TOKEN` / `LORE_CLIENT_SECRET` | *(optional)* | Secret authentication variables passed exclusively via environment / in-process memory (never via CLI flags). |

---

## Security & Reliability Guarantees

- **Zero CLI Secret Leakage**: `--identity-token`, `--access-token`, `--token`, and `--client-secret` are rejected on all CLI and SDK tool arguments so credentials never appear in OS process tables or MCP transcripts.
- **No Shell Injection**: Every subprocess invocation runs with `shell=False`.
- **S3/CDN Redirect Token Stripping**: `GITHUB_TOKEN` headers are never forwarded across cross-origin redirects to `objects.githubusercontent.com`.
- **Archive Traversal Protection**: Downloaded `.zip` and `.tar.gz` archives are validated against zip-slip, absolute paths, Windows drive prefixes, and symlinks prior to extraction.
- **Unreal Editor Lock Coexistence**: CLI calls default to `--no-block` (detecting exit code `55` immediately), and in-process `lore-vcs` SDK calls automatically invoke `Lore.repository_release()` in `finally:` so `liblore` never holds lingering repository locks.

---

## Running Tests

```bash
# Full unit, SDK C-FFI, stdio JSON-RPC, and live loreserver E2E suite
pytest -v
```

## License

Released under the [MIT License](LICENSE). Epic Games Lore (`EpicGames/lore` and `EpicGames/lore-python`) is Copyright (c) Epic Games, Inc., MIT Licensed.
