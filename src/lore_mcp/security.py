"""Security validation, allowlists, and error types for lore-mcp."""

from __future__ import annotations

from typing import Iterable, Sequence


class LoreMcpError(Exception):
    """Base error raised by lore-mcp."""


class LoreSecurityError(LoreMcpError):
    """Raised on unsafe CLI flags, path traversal, or disallowed subcommands."""


class LoreNotInstalledError(LoreMcpError):
    """Raised when lore/loreserver is missing and auto-install is disabled."""


class LoreInstallError(LoreMcpError):
    """Raised when downloading, verifying, or installing lore/loreserver fails."""


class LoreServerError(LoreMcpError):
    """Raised when starting, querying, or stopping local loreserver fails."""


# Secret-bearing or secret-dumping CLI flags that must NEVER appear in process argv.
# Secrets must be supplied via LORE_IDENTITY_TOKEN, LORE_ACCESS_TOKEN, LORE_TOKEN,
# or LORE_CLIENT_SECRET environment variables instead.
FORBIDDEN_SECRET_FLAGS: frozenset[str] = frozenset(
    {
        "--identity-token",
        "--access-token",
        "--token",
        "--client-secret",
        "--with-identity-token",
        "--with-access-token",
        "--with-token",
    }
)

# Global Lore CLI flags that consume a following value argument when not passed with '='.
GLOBAL_VALUE_FLAGS: frozenset[str] = frozenset(
    {
        "--repository",
        "--log-level",
        "--identity",
        "--auth-mode",
        "--max-connections",
        "--file-count-limit",
        "--file-size-limit",
        "--compress-limit",
        "--max-threads",
        "--search-limit",
        "--event-interval",
    }
)

# Allowlisted top-level Lore CLI subcommands for lore_raw_command.
ALLOWLISTED_RAW_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "repository",
        "branch",
        "revision",
        "file",
        "auth",
        "layer",
        "logfile",
        "link",
        "status",
        "clone",
        "stage",
        "dirty",
        "unstage",
        "reset",
        "diff",
        "history",
        "commit",
        "sync",
        "push",
        "lock",
        "scope",
        "service",
        "notification",
        "completions",
        "shared-store",
    }
)

# Official Unreal Engine 5.9+ .loreignore template from
# docs/tutorials/getting-started-with-lore-for-unreal-editor.md
UNREAL_LOREIGNORE_TEMPLATE: str = """# Ignore everything, then include project files.
*
!*/
!/Content/**/*.uasset
!/Content/**/*.umap
!/Config/**/*.ini
!/Source/**
!*.verse
!*.uproject
!.loreignore

# Exclude generated folders.
/Binaries/
/DerivedDataCache/
/Intermediate/
/Saved/
"""


def validate_no_nul(value: str, field_name: str = "argument") -> None:
    """Reject strings containing NUL bytes."""
    if "\x00" in value:
        raise LoreSecurityError(f"NUL byte is not permitted in {field_name}.")


def validate_option_value(value: str, field_name: str) -> str:
    """Validate an option value to ensure no NUL bytes or leading dash injection."""
    validate_no_nul(value, field_name)
    stripped = value.strip()
    if not stripped:
        raise LoreSecurityError(f"{field_name} cannot be empty.")
    if stripped.startswith("-"):
        raise LoreSecurityError(
            f"{field_name} ({value!r}) must not start with '-' (flag injection protection)."
        )
    return stripped


def validate_cli_args(args: Iterable[str]) -> list[str]:
    """Validate CLI arguments against NUL bytes and forbidden secret flags."""
    validated: list[str] = []
    for raw_arg in args:
        arg = str(raw_arg)
        validate_no_nul(arg, "CLI argument")
        flag_name = arg.split("=", 1)[0].strip().lower()
        if flag_name in FORBIDDEN_SECRET_FLAGS:
            raise LoreSecurityError(
                f"Forbidden secret CLI flag {flag_name!r} rejected to prevent process-table "
                "and shell-history leakage. Supply secrets strictly via environment variables: "
                "LORE_IDENTITY_TOKEN, LORE_ACCESS_TOKEN, LORE_TOKEN, or LORE_CLIENT_SECRET."
            )
        validated.append(arg)
    return validated


def validate_raw_command_args(args: Sequence[str]) -> list[str]:
    """Validate arguments passed to lore_raw_command."""
    if not args:
        raise LoreSecurityError("lore_raw_command requires a non-empty list of arguments.")

    cleaned = validate_cli_args(args)

    # Locate top-level subcommand after any global flags.
    subcmd: str | None = None
    subcmd_index = -1
    i = 0
    while i < len(cleaned):
        token = cleaned[i]
        if token == "--":
            raise LoreSecurityError("Top-level Lore subcommand must appear before '--'.")
        if token.startswith("-"):
            flag_base = token.split("=", 1)[0]
            if flag_base in ("-V", "--version", "-h", "--help", "--markdown-help"):
                raise LoreSecurityError(
                    f"Meta flag {flag_base!r} is not allowed in lore_raw_command; "
                    "use lore_installation_status or dedicated tools instead."
                )
            if "=" not in token and flag_base in GLOBAL_VALUE_FLAGS:
                i += 2
                continue
            i += 1
            continue
        subcmd = token
        subcmd_index = i
        break

    if not subcmd:
        raise LoreSecurityError("No top-level Lore subcommand found in args.")

    if subcmd not in ALLOWLISTED_RAW_SUBCOMMANDS:
        allowed = ", ".join(sorted(ALLOWLISTED_RAW_SUBCOMMANDS))
        raise LoreSecurityError(
            f"Top-level subcommand {subcmd!r} is not allowlisted. Allowed subcommands: {allowed}"
        )

    rest = [tok for tok in cleaned[subcmd_index + 1 :] if not tok.startswith("-")]

    # Block interactive or unbounded foreground daemon commands.
    if subcmd == "auth" and rest and rest[0] == "login":
        raise LoreSecurityError(
            "'lore auth login' is blocked in lore_raw_command to avoid interactive browser/token prompts. "
            "Configure LORE_IDENTITY_TOKEN or LORE_ACCESS_TOKEN in the environment instead."
        )
    if subcmd == "service" and rest and rest[0] == "run":
        raise LoreSecurityError(
            "'lore service run' runs indefinitely in the foreground; use 'service start', "
            "'service status', or 'service stop' instead."
        )
    if subcmd == "notification" and rest and rest[0] == "subscribe":
        if len(rest) < 2:
            raise LoreSecurityError(
                "'lore notification subscribe' requires an explicit bounded <seconds> argument (<= 60)."
            )
        try:
            secs = int(rest[1])
        except ValueError as exc:
            raise LoreSecurityError(
                "'lore notification subscribe' <seconds> must be an integer <= 60."
            ) from exc
        if secs < 1 or secs > 60:
            raise LoreSecurityError(
                "'lore notification subscribe' <seconds> must be between 1 and 60."
            )

    return cleaned
