"""MCP client configuration builder and safe JSON merger for Antigravity, Cursor, Claude Desktop, and VS Code."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

SUPPORTED_CLIENTS = ("antigravity", "cursor", "claude-desktop", "vscode", "print")


def get_project_root() -> Path:
    """Resolve the root directory of the lore-mcp project."""
    return Path(__file__).resolve().parents[2]


def build_lore_server_entry(
    python_executable: str | None = None,
    project_root: Path | None = None,
    for_vscode: bool = False,
) -> dict[str, Any]:
    """Construct the stdio MCP server configuration dictionary for `lore`."""
    py_exe = str(Path(python_executable or sys.executable).resolve())
    root = (project_root or get_project_root()).resolve()
    entry: dict[str, Any] = {
        "command": py_exe,
        "args": ["-m", "lore_mcp"],
        "cwd": str(root),
        "env": {
            "LORE_AUTO_INSTALL": "1",
        },
    }
    if for_vscode:
        entry = {"type": "stdio", **entry}
    return entry


def _claude_desktop_path() -> Path:
    home = Path.home()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "Claude" / "claude_desktop_config.json"
        return home / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    return home / ".config" / "Claude" / "claude_desktop_config.json"


def resolve_client_paths(
    client: str,
    custom_path: str | None = None,
    start_dir: Path | None = None,
) -> list[Path]:
    """Resolve target MCP JSON file path(s) for a named client."""
    client_id = client.strip().lower()
    if client_id not in SUPPORTED_CLIENTS:
        raise ValueError(
            f"Unsupported client {client!r}. Choose from: {', '.join(SUPPORTED_CLIENTS)}"
        )

    if custom_path:
        return [Path(custom_path).expanduser().resolve()]

    home = Path.home()
    cwd = (start_dir or Path.cwd()).resolve()

    if client_id == "print":
        return []
    if client_id == "antigravity":
        candidates = [
            (home / ".gemini" / "antigravity" / "mcp_config.json").resolve(),
            (home / ".gemini" / "config" / "mcp_config.json").resolve(),
        ]
        return list(dict.fromkeys(candidates))
    if client_id == "cursor":
        if (cwd / ".cursor").is_dir():
            return [(cwd / ".cursor" / "mcp.json").resolve()]
        if (cwd.parent / ".cursor").is_dir():
            return [(cwd.parent / ".cursor" / "mcp.json").resolve()]
        return [(home / ".cursor" / "mcp.json").resolve()]
    if client_id == "claude-desktop":
        return [_claude_desktop_path().resolve()]
    if client_id == "vscode":
        return [(cwd / ".vscode" / "mcp.json").resolve()]
    return []


def merge_server_into_config_file(
    config_path: Path,
    server_name: str = "lore",
    for_vscode: bool = False,
    python_executable: str | None = None,
    project_root: Path | None = None,
) -> dict[str, Any]:
    """Non-destructively merge `lore` into an existing MCP JSON config file."""
    top_key = "servers" if for_vscode else "mcpServers"
    existing: dict[str, Any] = {}
    if config_path.is_file():
        raw = config_path.read_text(encoding="utf-8").strip()
        if raw:
            loaded = json.loads(raw)
            if not isinstance(loaded, dict):
                raise ValueError(f"Expected JSON object in {config_path}")
            existing = loaded

    # Respect existing top-level key if file already uses mcpServers or servers.
    if "mcpServers" in existing and not for_vscode:
        top_key = "mcpServers"
    elif "servers" in existing and for_vscode:
        top_key = "servers"

    container = existing.get(top_key)
    if not isinstance(container, dict):
        container = {}
        existing[top_key] = container

    container[server_name] = build_lore_server_entry(
        python_executable=python_executable,
        project_root=project_root,
        for_vscode=(top_key == "servers"),
    )

    config_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = config_path.with_suffix(f".{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, config_path)
    return existing


def setup_client(
    client: str,
    write: bool = False,
    custom_path: str | None = None,
    server_name: str = "lore",
) -> dict[str, Any]:
    """Generate or write MCP configuration for the requested client."""
    client_id = client.strip().lower()
    for_vscode = client_id == "vscode"
    top_key = "servers" if for_vscode else "mcpServers"
    snippet = {
        top_key: {
            server_name: build_lore_server_entry(for_vscode=for_vscode),
        }
    }

    target_paths = resolve_client_paths(client_id, custom_path=custom_path)
    written_paths: list[str] = []

    if write and client_id != "print":
        for path in target_paths:
            merge_server_into_config_file(
                config_path=path,
                server_name=server_name,
                for_vscode=for_vscode,
            )
            written_paths.append(str(path))

    return {
        "client": client_id,
        "wrote": bool(written_paths),
        "target_paths": [str(p) for p in target_paths],
        "written_paths": written_paths,
        "config_snippet": snippet,
    }
