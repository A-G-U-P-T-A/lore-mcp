"""CLI entrypoint for `lore-mcp` (`python -m lore_mcp` / `lore-mcp`).

Default mode (no arguments or `run`): launches the stdio MCP server without writing
anything to stdout outside MCP JSON-RPC framing and without exiting if `lore` is absent.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from lore_mcp.clients import SUPPORTED_CLIENTS, setup_client
from lore_mcp.installer import (
    check_for_updates,
    get_installation_status,
    install_or_upgrade,
)
from lore_mcp.server import run_stdio_server


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lore-mcp",
        description="Epic Games Lore (`EpicGames/lore`) MCP server and provisioning CLI.",
    )
    subparsers = parser.add_subparsers(dest="subcommand")

    subparsers.add_parser("run", help="Run the stdio MCP server (default when omitted).")

    pre_p = subparsers.add_parser(
        "preflight",
        help="Check Lore installation (auto-installing if enabled) and check for new releases.",
    )
    pre_p.add_argument(
        "--server",
        action="store_true",
        help="Also verify/auto-install `loreserver`.",
    )
    pre_p.add_argument(
        "--no-auto-install",
        action="store_true",
        help="Inspect current status without auto-installing missing binaries.",
    )
    pre_p.add_argument(
        "--force-refresh",
        action="store_true",
        help="Bypass TTL cache when checking GitHub Releases.",
    )

    inst_p = subparsers.add_parser(
        "install",
        help="Download and install or upgrade `lore` (and optionally `loreserver`).",
    )
    inst_p.add_argument(
        "--server",
        action="store_true",
        help="Also install or upgrade `loreserver`.",
    )
    inst_p.add_argument(
        "--version",
        default="latest",
        help="Release tag to install (default: latest).",
    )
    inst_p.add_argument(
        "--force",
        action="store_true",
        help="Reinstall even if the requested version is already installed.",
    )

    upd_p = subparsers.add_parser(
        "check-updates",
        help="Check GitHub Releases for newer EpicGames/lore versions.",
    )
    upd_p.add_argument(
        "--cached",
        action="store_true",
        help="Allow cached release check within LORE_UPDATE_CHECK_TTL instead of forcing refresh.",
    )

    setup_p = subparsers.add_parser(
        "setup",
        help="Print or write MCP client configuration for Antigravity, Cursor, Claude Desktop, or VS Code.",
    )
    setup_p.add_argument(
        "--client",
        choices=SUPPORTED_CLIENTS,
        default="print",
        help="Target MCP client.",
    )
    setup_p.add_argument(
        "--write",
        action="store_true",
        help="Merge `lore` into the client's MCP configuration file(s).",
    )
    setup_p.add_argument(
        "--path",
        default=None,
        help="Optional explicit config file path override.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args_list = list(sys.argv[1:] if argv is None else argv)

    # Fast path: default `python -m lore_mcp` (no args) starts stdio MCP server immediately.
    if not args_list:
        run_stdio_server()
        return

    parser = _build_parser()
    parsed = parser.parse_args(args_list)

    if parsed.subcommand in (None, "run"):
        run_stdio_server()
        return

    if parsed.subcommand == "preflight":
        report = get_installation_status(
            check_remote_updates=True,
            force_refresh=bool(parsed.force_refresh),
            include_server=bool(parsed.server),
            allow_auto_install=not bool(parsed.no_auto_install),
        )
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
        raise SystemExit(0 if report.get("lore_installed") else 1)

    if parsed.subcommand == "install":
        report = install_or_upgrade(
            version=parsed.version,
            include_server=bool(parsed.server),
            include_client=True,
            force=bool(parsed.force),
        )
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
        raise SystemExit(0 if report.get("ok") else 1)

    if parsed.subcommand == "check-updates":
        report = check_for_updates(force_refresh=not bool(parsed.cached))
        sys.stdout.write(json.dumps(report, indent=2) + "\n")
        raise SystemExit(0)

    if parsed.subcommand == "setup":
        report = setup_client(
            client=parsed.client,
            write=bool(parsed.write),
            custom_path=parsed.path,
        )
        if parsed.client == "print" and not parsed.write:
            sys.stdout.write(json.dumps(report["config_snippet"], indent=2) + "\n")
        else:
            sys.stdout.write(json.dumps(report, indent=2) + "\n")
        raise SystemExit(0)


if __name__ == "__main__":
    main()
