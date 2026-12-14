"""Unit tests for SemVer comparison, TTL release caching, and user upgrade prompt injection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lore_mcp import installer
from lore_mcp.prompts import format_release_update_prompt_text
from lore_mcp.tools import lore_check_updates, lore_installation_status


def test_semver_comparison_and_prereleases() -> None:
    assert installer.is_newer_version("0.14.0", "v0.15.0") is True
    assert installer.is_newer_version("v0.14.9", "0.15.0") is True
    assert installer.is_newer_version("0.15.0", "v0.15.0") is False
    assert installer.is_newer_version("0.16.0", "v0.15.0") is False

    # Pre-release precedence rules (SemVer 2.0.0)
    assert installer.is_newer_version("0.15.0-rc.1", "v0.15.0") is True
    assert installer.is_newer_version("0.15.0", "v0.15.0-rc.1") is False
    assert installer.is_newer_version("0.15.0-alpha.2", "0.15.0-alpha.10") is True
    assert installer.is_newer_version("0.15.0-alpha.10", "0.15.0-beta.1") is True
    assert installer.is_newer_version("0.16.0-nightly+1281", "v0.15.0") is False


def test_update_detection_caching_and_prompt_banner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_dir = tmp_path / "state"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    fake_lore = bin_dir / installer.binary_exe_name("lore")
    fake_lore.write_bytes(b"FAKE")

    monkeypatch.setenv("LORE_MCP_STATE_DIR", str(state_dir))
    monkeypatch.setenv("LORE_INSTALL_DIR", str(bin_dir))
    monkeypatch.setenv("LORE_IGNORE_SYSTEM_PATH", "1")
    monkeypatch.setenv("LORE_UPDATE_CHECK_TTL", "3600")
    monkeypatch.delenv("LORE_DISABLE_UPDATE_CHECK", raising=False)

    installed_ver = {"lore": "0.14.0"}

    def _fake_bin_version(bin_path: Path | None) -> tuple[str | None, str | None]:
        if bin_path and bin_path.name.startswith("lore.") or (bin_path and bin_path.name == "lore"):
            v = installed_ver["lore"]
            return (v, f"lore {v}")
        return (None, None)

    monkeypatch.setattr(installer, "get_binary_version", _fake_bin_version)

    api_calls = {"count": 0}

    def _fake_fetch_release(
        version: str = "latest",
        repo: str | None = None,
        token: str | None = None,
    ) -> dict[str, Any]:
        api_calls["count"] += 1
        return {
            "tag_name": "v0.15.0",
            "name": "Lore v0.15.0",
            "html_url": "https://github.com/EpicGames/lore/releases/tag/v0.15.0",
            "published_at": "2026-04-10T12:00:00Z",
            "body": "### Highlights\n- Faster QUIC fragment streaming\n- Unreal Engine 5.9 Preview support",
        }

    monkeypatch.setattr(installer, "fetch_github_release", _fake_fetch_release)

    # 1. First check hits GitHub API and detects 0.14.0 < v0.15.0
    upd = lore_check_updates(force_refresh=True)
    assert api_calls["count"] == 1
    assert upd["installed_version"] == "0.14.0"
    assert upd["latest_version"] == "0.15.0"
    assert upd["update_available"] is True
    assert upd["release_tag"] == "v0.15.0"
    assert "lore_install_or_upgrade" in upd["action_required_prompt"]
    assert "release_update_prompt" in upd

    # 2. Cached check does NOT hit GitHub API again within TTL
    status = lore_installation_status(check_remote_updates=True, force_refresh=False)
    assert api_calls["count"] == 1
    assert status["update_check"]["cached"] is True
    assert "release_update_prompt" in status
    assert "v0.15.0" in status["release_update_prompt"]
    assert "v0.14.0" in status["release_update_prompt"]

    # 3. MCP prompt text instructs assistant to ask the user to upgrade
    prompt_text = format_release_update_prompt_text(force_refresh=False)
    assert "v0.15.0" in prompt_text
    assert "v0.14.0" in prompt_text
    assert "lore_install_or_upgrade" in prompt_text

    # 4. attach_update_banner injects release_update_prompt into arbitrary tool payloads
    sample_payload = installer.attach_update_banner({"ok": True, "events": []})
    assert "release_update_prompt" in sample_payload
    assert sample_payload["available_update"]["latest_version"] == "0.15.0"

    # 5. Once upgraded to 0.15.0, update_available becomes False and banner disappears
    installed_ver["lore"] = "0.15.0"
    up_to_date = installer.check_for_updates(force_refresh=False)
    assert up_to_date["update_available"] is False
    assert up_to_date["action_required_prompt"] is None
    clean_payload = installer.attach_update_banner({"ok": True, "events": []})
    assert "release_update_prompt" not in clean_payload

    # Zero stdout pollution
    assert capsys.readouterr().out == ""
