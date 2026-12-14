"""Unit tests for Lore CLI runner, NDJSON parsing, exit code 55 detection, and secret flag rejection."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from lore_mcp import runner
from lore_mcp.security import LoreSecurityError, validate_cli_args, validate_raw_command_args
from lore_mcp.tools import lore_raw_command, lore_status


@pytest.mark.parametrize(
    "forbidden_arg",
    [
        "--identity-token",
        "--identity-token=eyJ...",
        "--access-token",
        "--access-token=secret",
        "--token",
        "--token=my-pat",
        "--client-secret",
        "--client-secret=topsecret",
        "--with-identity-token",
        "--with-access-token",
        "--with-token",
    ],
)
def test_forbidden_secret_flags_rejected(forbidden_arg: str) -> None:
    with pytest.raises(LoreSecurityError, match="Forbidden secret CLI flag"):
        validate_cli_args(["status", forbidden_arg])

    with pytest.raises(LoreSecurityError, match="Forbidden secret CLI flag"):
        lore_raw_command([forbidden_arg, "status"])


@pytest.mark.parametrize(
    "bad_raw_args",
    [
        [],
        ["unknown-subcommand"],
        ["login"],
        ["auth", "login"],
        ["service", "run"],
        ["notification", "subscribe"],
        ["notification", "subscribe", "999"],
        ["status\x00evil"],
    ],
)
def test_raw_command_allowlist_and_daemon_protection(bad_raw_args: list[str]) -> None:
    with pytest.raises(LoreSecurityError):
        validate_raw_command_args(bad_raw_args)


def test_ndjson_event_parsing_and_plain_text_fallback() -> None:
    ndjson = (
        '{"tagName":"statusEntry","data":{"path":"Source/Main.cpp","state":"modified"}}\n'
        '{"tagName":"complete","data":{"status":0}}\n'
    )
    parsed = runner.parse_lore_output(ndjson)
    assert parsed["complete_status"] == 0
    assert parsed["event_tags"] == ["statusEntry", "complete"]
    assert "plain_output" not in parsed

    # Plain-text fallback for `lore logfile info` / `lore completions`
    plain = "Log file: C:\\Users\\test\\AppData\\Local\\Lore\\logs\\lore.log\n"
    parsed_plain = runner.parse_lore_output(plain)
    assert parsed_plain["events"] == []
    assert parsed_plain["complete_status"] is None
    assert "lore.log" in parsed_plain["plain_output"]

    # Multi-subcall output (e.g. `lore commit` succeeded with status 0, followed by
    # auxiliary unauthenticated user-display lookup sub-call status 9)
    multi = (
        '{"tagName":"revisionCommitRevision","data":{"revisionNumber":1}}\n'
        '{"tagName":"complete","data":{"status":0}}\n'
        '{"tagName":"complete","data":{"status":9}}\n'
    )
    parsed_multi = runner.parse_lore_output(multi)
    assert parsed_multi["complete_statuses"] == [0, 9]


def test_exit_code_55_repository_lock_and_update_banner_injection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        runner,
        "ensure_installed",
        lambda include_server=False, require_lore=True: {
            "lore_installed": True,
            "lore_path": str(tmp_path / "lore.exe"),
            "auto_installed": False,
        },
    )

    def _fake_attach(payload: dict[str, Any], force_refresh: bool = False) -> dict[str, Any]:
        payload["release_update_prompt"] = "New release v0.15.0 available!"
        return payload

    monkeypatch.setattr(runner, "attach_update_banner", _fake_attach)

    def _fake_subprocess_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("shell") is False
        assert "--json" in cmd
        assert "--non-interactive" in cmd
        assert "--no-pager" in cmd
        assert "--no-block" in cmd
        assert "--scan" in cmd
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=55,
            stdout="",
            stderr="instance is currently locked by another process",
        )

    monkeypatch.setattr(subprocess, "run", _fake_subprocess_run)

    res = lore_status(repo_path=str(tmp_path))
    assert res["ok"] is False
    assert res["exit_code"] == 55
    assert res["locked_by_another_process"] is True
    assert res["error_kind"] == "repository_busy"
    assert "Exit code 55" in res["error"]
    assert res["release_update_prompt"] == "New release v0.15.0 available!"
    assert capsys.readouterr().out == ""
