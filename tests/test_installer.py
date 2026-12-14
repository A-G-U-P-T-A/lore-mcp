"""Unit tests for automatic installation, platform matching, redirect auth safety, and zip-slip protection."""

from __future__ import annotations

import io
import os
import stat
import subprocess
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from lore_mcp import installer
from lore_mcp.security import LoreNotInstalledError, LoreSecurityError


def _make_zip_bytes(entries: dict[str, bytes], symlink_entry: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink_entry:
            info = zipfile.ZipInfo(symlink_entry)
            info.create_system = 3  # Unix
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, b"/etc/passwd")
    return buf.getvalue()


def _make_targz_bytes(entries: dict[str, bytes], symlink_entry: str | None = None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in entries.items():
            ti = tarfile.TarInfo(name=name)
            ti.size = len(data)
            ti.mode = 0o755
            tf.addfile(ti, io.BytesIO(data))
        if symlink_entry:
            ti = tarfile.TarInfo(name=symlink_entry)
            ti.type = tarfile.SYMTYPE
            ti.linkname = "/etc/passwd"
            tf.addfile(ti)
    return buf.getvalue()


def test_platform_triples_and_asset_regex() -> None:
    assert installer.get_platform_triple("Windows", "AMD64") == (
        "x86_64-pc-windows-msvc",
        True,
    )
    assert installer.get_platform_triple("Windows", "ARM64") == (
        "aarch64-pc-windows-msvc",
        True,
    )
    assert installer.get_platform_triple("Linux", "x86_64") == (
        "x86_64-unknown-linux-gnu",
        False,
    )
    assert installer.get_platform_triple("Linux", "aarch64") == (
        "aarch64-unknown-linux-gnu",
        False,
    )
    assert installer.get_platform_triple("Darwin", "arm64") == (
        "aarch64-apple-darwin",
        False,
    )

    sample_release = {
        "tag_name": "v0.15.0",
        "assets": [
            {"name": "lore-v0.15.0-x86_64-pc-windows-msvc-debug.zip", "url": "u1"},
            {"name": "lore-v0.15.0-x86_64-pc-windows-msvc.msi", "url": "u2"},
            {"name": "loreserver-v0.15.0-x86_64-pc-windows-msvc.zip", "url": "u_srv_win"},
            {"name": "lore-v0.15.0-x86_64-pc-windows-msvc.zip", "url": "u_cli_win"},
            {
                "name": "loreserver-v0.15.0-aarch64-unknown-linux-gnu.neoverse-512tvb.tar.gz",
                "url": "u_neoverse",
            },
            {
                "name": "loreserver-v0.15.0-aarch64-unknown-linux-gnu-debug.tar.gz",
                "url": "u_dbg_lin",
            },
            {
                "name": "loreserver-v0.15.0-aarch64-unknown-linux-gnu.tar.gz",
                "url": "u_srv_lin",
            },
            {
                "name": "lore-v0.15.0-aarch64-unknown-linux-gnu.tar.gz",
                "url": "u_cli_lin",
            },
        ],
    }

    win_cli = installer.select_release_asset(
        sample_release, "lore", "x86_64-pc-windows-msvc", is_windows=True
    )
    assert win_cli["url"] == "u_cli_win"

    win_srv = installer.select_release_asset(
        sample_release, "loreserver", "x86_64-pc-windows-msvc", is_windows=True
    )
    assert win_srv["url"] == "u_srv_win"

    lin_srv = installer.select_release_asset(
        sample_release, "loreserver", "aarch64-unknown-linux-gnu", is_windows=False
    )
    assert lin_srv["url"] == "u_srv_lin"


@pytest.mark.parametrize(
    "bad_name",
    [
        "../outside.exe",
        "nested/../../outside.exe",
        "/abs/path/lore.exe",
        "C:/Windows/Temp/lore.exe",
    ],
)
def test_zip_slip_and_tar_slip_rejected(tmp_path: Path, bad_name: str) -> None:
    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_bytes(_make_zip_bytes({bad_name: b"malicious"}))
    with pytest.raises(LoreSecurityError):
        installer.safe_extract_archive(bad_zip, tmp_path / "out_zip")

    bad_tar = tmp_path / "bad.tar.gz"
    bad_tar.write_bytes(_make_targz_bytes({bad_name: b"malicious"}))
    with pytest.raises(LoreSecurityError):
        installer.safe_extract_archive(bad_tar, tmp_path / "out_tar")


def test_archive_symlinks_rejected(tmp_path: Path) -> None:
    sym_zip = tmp_path / "sym.zip"
    sym_zip.write_bytes(_make_zip_bytes({"ok.txt": b"hi"}, symlink_entry="evil_link"))
    with pytest.raises(LoreSecurityError):
        installer.safe_extract_archive(sym_zip, tmp_path / "out_sym_zip")

    sym_tar = tmp_path / "sym.tar.gz"
    sym_tar.write_bytes(_make_targz_bytes({"ok.txt": b"hi"}, symlink_entry="evil_link"))
    with pytest.raises(LoreSecurityError):
        installer.safe_extract_archive(sym_tar, tmp_path / "out_sym_tar")


def test_missing_binary_triggers_auto_install_and_zero_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_dir = tmp_path / "bin"
    state_dir = tmp_path / "state"
    monkeypatch.setenv("LORE_INSTALL_DIR", str(install_dir))
    monkeypatch.setenv("LORE_MCP_STATE_DIR", str(state_dir))
    monkeypatch.setenv("LORE_IGNORE_SYSTEM_PATH", "1")
    monkeypatch.setenv("LORE_AUTO_INSTALL", "1")
    monkeypatch.delenv("LORE_BIN", raising=False)

    triple, is_win = installer.get_platform_triple()
    exe_name = installer.binary_exe_name("lore", is_win)
    asset_name = (
        f"lore-v0.15.0-{triple}.zip"
        if is_win
        else f"lore-v0.15.0-{triple}.tar.gz"
    )
    archive_bytes = (
        _make_zip_bytes({f"lore-v0.15.0-{triple}/{exe_name}": b"FAKE_LORE_BINARY"})
        if is_win
        else _make_targz_bytes({f"lore-v0.15.0-{triple}/{exe_name}": b"FAKE_LORE_BINARY"})
    )

    fake_release = {
        "tag_name": "v0.15.0",
        "html_url": "https://github.com/EpicGames/lore/releases/tag/v0.15.0",
        "published_at": "2026-04-01T00:00:00Z",
        "body": "- Initial open release",
        "assets": [
            {
                "name": asset_name,
                "url": "https://api.github.com/repos/EpicGames/lore/releases/assets/123",
                "browser_download_url": f"https://github.com/EpicGames/lore/releases/download/v0.15.0/{asset_name}",
            }
        ],
    }

    monkeypatch.setattr(
        installer,
        "fetch_github_release",
        lambda version="latest", repo=None, token=None: fake_release,
    )

    def _fake_download(asset: dict[str, Any], dest_file: Path, token: str | None = None) -> None:
        assert asset["name"] == asset_name
        dest_file.write_bytes(archive_bytes)

    monkeypatch.setattr(installer, "download_release_asset", _fake_download)

    def _fake_get_version(bin_path: Path | None) -> tuple[str | None, str | None]:
        if bin_path and bin_path.is_file():
            return ("0.15.0", "lore 0.15.0")
        return (None, None)

    monkeypatch.setattr(installer, "get_binary_version", _fake_get_version)

    status = installer.ensure_installed(include_server=False, require_lore=True)
    captured = capsys.readouterr()

    # CRITICAL STDIO RULE: zero bytes written to stdout!
    assert captured.out == ""
    assert status["auto_installed"] is True
    assert status["lore_installed"] is True
    expected_bin = (install_dir / exe_name).resolve()
    assert Path(status["lore_path"]) == expected_bin
    assert expected_bin.read_bytes() == b"FAKE_LORE_BINARY"
    assert os.environ["PATH"].split(os.pathsep)[0].lower() == str(install_dir.resolve()).lower()


def test_missing_binary_raises_when_auto_install_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LORE_INSTALL_DIR", str(tmp_path / "empty_bin"))
    monkeypatch.setenv("LORE_MCP_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("LORE_IGNORE_SYSTEM_PATH", "1")
    monkeypatch.setenv("LORE_AUTO_INSTALL", "0")
    monkeypatch.delenv("LORE_BIN", raising=False)

    with pytest.raises(LoreNotInstalledError):
        installer.ensure_installed(include_server=False, require_lore=True)


def test_download_never_leaks_auth_header_across_cdn_redirect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_requests: list[tuple[str, dict[str, str]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        headers_lower = {k.lower(): v for k, v in request.headers.items()}
        recorded_requests.append((str(request.url), headers_lower))
        if request.url.host == "api.github.com":
            assert headers_lower.get("authorization") == "Bearer test_dummy_github_token"
            return httpx.Response(
                302,
                headers={
                    "Location": "https://objects.githubusercontent.com/github-production-release-asset/lore.zip?sig=1"
                },
            )
        if request.url.host == "objects.githubusercontent.com":
            # S3/CDN rejects requests carrying a GitHub Authorization header!
            assert "authorization" not in headers_lower
            return httpx.Response(200, content=b"ZIP_PAYLOAD")
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    orig_client = httpx.Client

    def _mock_client(*args: Any, **kwargs: Any) -> httpx.Client:
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", _mock_client)

    dest = tmp_path / "lore.zip"
    installer.download_release_asset(
        {
            "name": "lore.zip",
            "url": "https://api.github.com/repos/PrivateOrg/lore/releases/assets/99",
        },
        dest,
        token="test_dummy_github_token",
    )
    assert dest.read_bytes() == b"ZIP_PAYLOAD"
    assert len(recorded_requests) == 2
