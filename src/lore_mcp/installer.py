"""Automatic EpicGames/lore installation, platform asset verification, and release update checks.

CRITICAL STDIO RULE:
Never write a single byte to sys.stdout in this module. All diagnostic logs MUST go to sys.stderr.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import httpx

from lore_mcp.security import (
    LoreInstallError,
    LoreNotInstalledError,
    LoreSecurityError,
)

DEFAULT_LORE_REPO = "EpicGames/lore"
DEFAULT_UPDATE_CHECK_TTL = 3600
USER_AGENT = "lore-mcp/0.1.0"

SUPPORTED_TRIPLES: frozenset[str] = frozenset(
    {
        "x86_64-pc-windows-msvc",
        "aarch64-pc-windows-msvc",
        "x86_64-unknown-linux-gnu",
        "aarch64-unknown-linux-gnu",
        "aarch64-apple-darwin",
    }
)

_TRUTHY = frozenset({"1", "true", "yes", "on", "enabled"})
_FALSY = frozenset({"0", "false", "no", "off", "disabled"})
_THREAD_LOCK = threading.RLock()
_LOCK_DEPTH = 0

_SEMVER_EXTRACT_RE = re.compile(
    r"(?<![0-9A-Za-z])v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?)"
)
_SEMVER_PARSE_RE = re.compile(
    r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?$"
)


def _log(message: str) -> None:
    """Write diagnostic message strictly to sys.stderr (never stdout)."""
    sys.stderr.write(f"[lore-mcp] {message}\n")
    sys.stderr.flush()


def get_state_dir() -> Path:
    """Return the persistent state directory (~/.lore-mcp or LORE_MCP_STATE_DIR)."""
    override = os.environ.get("LORE_MCP_STATE_DIR", "").strip()
    path = Path(override).expanduser() if override else (Path.home() / ".lore-mcp")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_lore_repo() -> str:
    """Return configured GitHub owner/repo (default EpicGames/lore)."""
    repo = os.environ.get("LORE_REPO", "").strip()
    return repo or DEFAULT_LORE_REPO


def get_install_dir() -> Path:
    """Return target installation directory matching official install.ps1 / install.sh."""
    override = os.environ.get("LORE_INSTALL_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        return (Path.home() / "bin").resolve()
    return (Path.home() / ".local" / "bin").resolve()


def is_auto_install_enabled() -> bool:
    """Return True when LORE_AUTO_INSTALL is truthy (default: True / '1')."""
    raw = os.environ.get("LORE_AUTO_INSTALL")
    if raw is None or not raw.strip():
        return True
    lowered = raw.strip().lower()
    if lowered in _FALSY:
        return False
    if lowered in _TRUTHY:
        return True
    return True


def get_update_check_ttl() -> int:
    """Return TTL in seconds for release_cache.json (default 3600)."""
    raw = os.environ.get("LORE_UPDATE_CHECK_TTL", "").strip()
    if not raw:
        return DEFAULT_UPDATE_CHECK_TTL
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_UPDATE_CHECK_TTL


def binary_exe_name(binary_name: str, is_windows: bool | None = None) -> str:
    """Return platform executable filename for 'lore' or 'loreserver'."""
    if binary_name not in ("lore", "loreserver"):
        raise ValueError(f"Unsupported binary_name: {binary_name!r}")
    win = (os.name == "nt") if is_windows is None else is_windows
    return f"{binary_name}.exe" if win else binary_name


def prepend_install_dir_to_path(install_dir: Path | None = None) -> Path:
    """Ensure install_dir is prepended to os.environ['PATH'] without duplication."""
    target = (install_dir or get_install_dir()).resolve()
    target_str = str(target)
    sep = os.pathsep
    existing = [p for p in os.environ.get("PATH", "").split(sep) if p]

    def _norm(p: str) -> str:
        cleaned = p.rstrip("\\/")
        return cleaned.lower() if os.name == "nt" else cleaned

    target_norm = _norm(target_str)
    if existing and _norm(existing[0]) == target_norm:
        return target
    filtered = [p for p in existing if _norm(p) != target_norm]
    os.environ["PATH"] = sep.join([target_str, *filtered]) if filtered else target_str
    return target


@contextlib.contextmanager
def install_file_lock(timeout_seconds: float = 180.0) -> Iterator[Path]:
    """Acquire re-entrant thread lock and cross-process file lock (~/.lore-mcp/install.lock)."""
    global _LOCK_DEPTH
    lock_path = get_state_dir() / "install.lock"
    with _THREAD_LOCK:
        if _LOCK_DEPTH > 0:
            _LOCK_DEPTH += 1
            try:
                yield lock_path
            finally:
                _LOCK_DEPTH -= 1
            return

        fh = open(lock_path, "a+b")
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"0")
                fh.flush()
            fh.seek(0)

            deadline = time.monotonic() + timeout_seconds
            if os.name == "nt":
                import msvcrt

                while True:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if time.monotonic() >= deadline:
                            raise LoreInstallError(
                                f"Timed out waiting for install lock {lock_path}"
                            ) from exc
                        time.sleep(0.1)
                _LOCK_DEPTH += 1
                try:
                    yield lock_path
                finally:
                    _LOCK_DEPTH -= 1
                    with contextlib.suppress(OSError):
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                while True:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError as exc:
                        if time.monotonic() >= deadline:
                            raise LoreInstallError(
                                f"Timed out waiting for install lock {lock_path}"
                            ) from exc
                        time.sleep(0.1)
                _LOCK_DEPTH += 1
                try:
                    yield lock_path
                finally:
                    _LOCK_DEPTH -= 1
                    with contextlib.suppress(OSError):
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def get_platform_triple(
    system: str | None = None,
    machine: str | None = None,
) -> tuple[str, bool]:
    """Return (target_triple, is_windows) for EpicGames/lore release assets."""
    sys_name = (system or platform.system()).strip().lower()
    raw_arch = (machine or platform.machine()).strip().lower()

    if sys_name == "windows" and not machine:
        proc_arch = os.environ.get("PROCESSOR_ARCHITECTURE", "").strip().lower()
        if proc_arch:
            raw_arch = proc_arch

    if raw_arch in ("amd64", "x86_64", "x64"):
        arch = "x86_64"
    elif raw_arch in ("arm64", "aarch64"):
        arch = "aarch64"
    else:
        raise LoreInstallError(f"Unsupported CPU architecture for Lore: {raw_arch!r}")

    if sys_name in ("windows", "win32", "nt"):
        triple = f"{arch}-pc-windows-msvc"
        is_win = True
    elif sys_name == "linux":
        triple = f"{arch}-unknown-linux-gnu"
        is_win = False
    elif sys_name == "darwin":
        triple = f"{arch}-apple-darwin"
        is_win = False
    else:
        raise LoreInstallError(f"Unsupported operating system for Lore: {sys_name!r}")

    if triple not in SUPPORTED_TRIPLES:
        supported = ", ".join(sorted(SUPPORTED_TRIPLES))
        raise LoreInstallError(
            f"Platform triple {triple!r} does not have official EpicGames/lore binaries "
            f"(supported: {supported})."
        )
    return triple, is_win


def resolve_binary(binary_name: str = "lore") -> Path | None:
    """Locate 'lore' or 'loreserver' in LORE_BIN/LORESERVER_BIN, LORE_INSTALL_DIR, or PATH."""
    if binary_name not in ("lore", "loreserver"):
        raise ValueError(f"Unsupported binary_name: {binary_name!r}")

    env_key = "LORE_BIN" if binary_name == "lore" else "LORESERVER_BIN"
    explicit = os.environ.get(env_key, "").strip()
    if explicit:
        explicit_path = Path(explicit).expanduser()
        if explicit_path.is_file():
            return explicit_path.resolve()
        # When explicitly set in env to a non-existent file, respect override and treat as missing
        # if LORE_STRICT_BIN_OVERRIDE=1; otherwise check install_dir and PATH as fallback.
        if os.environ.get("LORE_STRICT_BIN_OVERRIDE", "").strip().lower() in _TRUTHY:
            return None

    install_dir = get_install_dir()
    candidate = install_dir / binary_exe_name(binary_name)
    if candidate.is_file():
        prepend_install_dir_to_path(install_dir)
        return candidate.resolve()

    if os.environ.get("LORE_IGNORE_SYSTEM_PATH", "").strip().lower() in _TRUTHY:
        return None

    found = shutil.which(binary_exe_name(binary_name)) or shutil.which(binary_name)
    if found:
        return Path(found).resolve()
    return None


def extract_semver(text: str | None) -> str | None:
    """Extract normalized SemVer string (without leading 'v') from CLI output or git tag."""
    if not text:
        return None
    match = _SEMVER_EXTRACT_RE.search(text.strip())
    if not match:
        return None
    return match.group(1)


def parse_semver(version: str) -> tuple[int, int, int, tuple[tuple[int, int | str], ...]]:
    """Parse SemVer 2.0.0 string into a comparable key context.

    Normal releases sort AFTER pre-releases with the same major.minor.patch.
    """
    cleaned = version.strip()
    match = _SEMVER_PARSE_RE.match(cleaned)
    if not match:
        extracted = extract_semver(cleaned)
        if not extracted or not (match := _SEMVER_PARSE_RE.match(extracted)):
            raise ValueError(f"Invalid semantic version: {version!r}")

    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    prerelease = match.group(4)
    if not prerelease:
        # Empty tuple means normal release (higher precedence than any pre-release).
        return (major, minor, patch, ())

    parts: list[tuple[int, int | str]] = []
    for ident in prerelease.split("."):
        if ident.isdigit():
            # Numeric identifiers have lower precedence (0) than alphanumeric identifiers (1).
            parts.append((0, int(ident)))
        else:
            parts.append((1, ident))
    return (major, minor, patch, tuple(parts))


def compare_semver(v1: str, v2: str) -> int:
    """Compare two SemVer 2.0.0 strings. Returns -1 if v1 < v2, 0 if equal, 1 if v1 > v2."""
    maj1, min1, pat1, pre1 = parse_semver(v1)
    maj2, min2, pat2, pre2 = parse_semver(v2)

    if (maj1, min1, pat1) != (maj2, min2, pat2):
        return -1 if (maj1, min1, pat1) < (maj2, min2, pat2) else 1

    # Both normal releases
    if not pre1 and not pre2:
        return 0
    # A normal release has higher precedence than a pre-release
    if not pre1 and pre2:
        return 1
    if pre1 and not pre2:
        return -1

    for id1, id2 in zip(pre1, pre2):
        if id1 == id2:
            continue
        if id1[0] != id2[0]:
            return -1 if id1[0] < id2[0] else 1
        return -1 if id1[1] < id2[1] else 1  # type: ignore[operator]

    if len(pre1) == len(pre2):
        return 0
    return -1 if len(pre1) < len(pre2) else 1


def is_newer_version(installed: str | None, latest: str | None) -> bool:
    """Return True if latest is strictly newer than installed per SemVer 2.0.0."""
    if not latest:
        return False
    if not installed:
        return True
    try:
        return compare_semver(installed, latest) < 0
    except ValueError:
        return installed.lstrip("vV") != latest.lstrip("vV")


def get_binary_version(bin_path: Path | None) -> tuple[str | None, str | None]:
    """Run '<bin> --version' safely and return (semver, raw_output)."""
    if bin_path is None or not bin_path.is_file():
        return None, None
    try:
        proc = subprocess.run(
            [str(bin_path), "--version"],
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except OSError as exc:
        _log(f"Failed executing {bin_path} --version: {exc}")
        return None, None

    combined = (proc.stdout or proc.stderr or "").strip()
    if proc.returncode != 0:
        _log(f"{bin_path} --version exited with {proc.returncode}: {combined}")
        return None, combined or None
    return extract_semver(combined), combined


def get_github_token() -> str | None:
    """Return GITHUB_TOKEN or fallback to 'gh auth token --hostname github.com'."""
    env_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if env_token:
        return env_token

    if os.environ.get("LORE_DISABLE_GH_CLI", "").strip().lower() in _TRUTHY:
        return None

    gh_bin = shutil.which("gh")
    if not gh_bin:
        return None

    try:
        proc = subprocess.run(
            [gh_bin, "auth", "token", "--hostname", "github.com"],
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def fetch_github_release(
    version: str = "latest",
    repo: str | None = None,
    token: str | None = None,
) -> dict[str, Any]:
    """Fetch release metadata JSON from GitHub Releases API."""
    target_repo = repo or get_lore_repo()
    resolved_token = get_github_token() if token is None else (token.strip() or None)
    ver = (version or "latest").strip()

    base_url = f"https://api.github.com/repos/{target_repo}/releases"
    if ver.lower() == "latest":
        candidate_urls = [f"{base_url}/latest"]
    else:
        alt_tag = ver[1:] if ver.startswith(("v", "V")) else f"v{ver}"
        candidate_urls = [f"{base_url}/tags/{ver}", f"{base_url}/tags/{alt_tag}"]

    base_headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    }

    last_error: str = ""
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        for url in candidate_urls:
            headers = dict(base_headers)
            if resolved_token:
                headers["Authorization"] = f"Bearer {resolved_token}"
            resp = client.get(url, headers=headers)
            if resp.status_code == 401 and resolved_token:
                # Stale token on a public repository — retry unauthenticated.
                resp = client.get(url, headers=base_headers)
            if resp.status_code == 200:
                data = resp.json()
                if not isinstance(data, dict):
                    raise LoreInstallError(f"Unexpected GitHub release payload from {url}")
                return data
            if resp.status_code == 404:
                last_error = f"404 Not Found ({url})"
                continue
            raise LoreInstallError(
                f"GitHub API request failed ({resp.status_code}) for {url}: {resp.text[:300]}"
            )

    raise LoreInstallError(
        f"Release {ver!r} not found in {target_repo} ({last_error}). "
        "For private forks, set GITHUB_TOKEN or authenticate with 'gh auth login'."
    )


def select_release_asset(
    release_data: dict[str, Any],
    binary_name: str,
    triple: str | None = None,
    is_windows: bool | None = None,
) -> dict[str, Any]:
    """Select exact platform archive asset matching official EpicGames/lore naming rules."""
    if binary_name not in ("lore", "loreserver"):
        raise ValueError(f"Unsupported binary_name: {binary_name!r}")

    if triple is None or is_windows is None:
        detected_triple, detected_win = get_platform_triple()
        triple = triple or detected_triple
        is_windows = detected_win if is_windows is None else is_windows

    assets = release_data.get("assets")
    if not isinstance(assets, list):
        raise LoreInstallError("Release metadata contains no 'assets' list.")

    # Official regex rules:
    # Windows: ^(lore|loreserver)-v?\d.*-<triple>\.zip$ (skip -debug.zip and .msi)
    # Unix:    ^(lore|loreserver)-v?[0-9][^-]*-<triple>\.tar\.gz$ (skip -debug and -neoverse-512tvb)
    if is_windows:
        patterns = [
            re.compile(rf"^(?:lore|loreserver)-v?\d.*-{re.escape(triple)}\.zip$"),
        ]
    else:
        patterns = [
            re.compile(
                rf"^(?:lore|loreserver)-v?[0-9][^-]*-{re.escape(triple)}\.tar\.gz$"
            ),
            re.compile(
                rf"^(?:lore|loreserver)-v?[0-9].*-{re.escape(triple)}\.tar\.gz$"
            ),
        ]

    for pattern in patterns:
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name", ""))
            lower_name = name.lower()
            if not name.startswith(f"{binary_name}-"):
                continue
            # Explicitly exclude debug archives, Windows MSI installers, and Graviton/Neoverse variants.
            if (
                "-debug" in lower_name
                or lower_name.endswith(".msi")
                or "neoverse" in lower_name
            ):
                continue
            if pattern.match(name):
                return asset

    available = [str(a.get("name", "")) for a in assets if isinstance(a, dict)]
    raise LoreInstallError(
        f"No matching {binary_name!r} release asset for triple {triple!r}. "
        f"Available assets: {available}"
    )


def download_release_asset(
    asset: dict[str, Any],
    dest_file: Path,
    token: str | None = None,
) -> None:
    """Download a GitHub release asset without leaking Authorization headers to S3/CDN redirects."""
    resolved_token = get_github_token() if token is None else (token.strip() or None)
    browser_url = str(asset.get("browser_download_url", "")).strip()
    api_url = str(asset.get("url", "")).strip()

    if not browser_url and not api_url:
        raise LoreInstallError(f"Asset {asset.get('name')!r} has no download URL.")

    unauth_headers = {"User-Agent": USER_AGENT}

    def _stream_unauthenticated(download_url: str) -> bool:
        with httpx.Client(follow_redirects=True, timeout=180.0) as unauth_client:
            with unauth_client.stream("GET", download_url, headers=unauth_headers) as resp:
                if resp.status_code == 200:
                    with open(dest_file, "wb") as out_fh:
                        for chunk in resp.iter_bytes(chunk_size=65536):
                            out_fh.write(chunk)
                    return True
                if resp.status_code in (401, 403, 404) and resolved_token and api_url:
                    return False
                raise LoreInstallError(
                    f"Failed downloading {download_url} (HTTP {resp.status_code})"
                )

    # 1. Prefer unauthenticated download of browser_download_url for public releases.
    #    This guarantees no Authorization header is ever sent to objects.githubusercontent.com.
    if browser_url:
        if _stream_unauthenticated(browser_url):
            return

    # 2. Private-repo fallback via GitHub API asset URL with manual single-hop redirect
    #    so Authorization is sent ONLY to api.github.com and stripped for S3/CDN Location.
    target_api_url = api_url or browser_url
    api_headers = {
        "Accept": "application/octet-stream",
        "User-Agent": USER_AGENT,
    }
    if resolved_token:
        api_headers["Authorization"] = f"Bearer {resolved_token}"

    with httpx.Client(follow_redirects=False, timeout=60.0) as api_client:
        resp = api_client.get(target_api_url, headers=api_headers)
        if resp.status_code in (301, 302, 303, 307, 308):
            cdn_location = resp.headers.get("location", "").strip()
            if not cdn_location:
                raise LoreInstallError("GitHub asset redirect missing Location header.")
            if not _stream_unauthenticated(cdn_location):
                raise LoreInstallError(
                    f"Failed downloading redirected asset from CDN: {cdn_location}"
                )
            return
        if resp.status_code == 200:
            dest_file.write_bytes(resp.content)
            return
        raise LoreInstallError(
            f"Failed downloading asset from {target_api_url} (HTTP {resp.status_code})"
        )


def _validate_archive_member_path(member_name: str, dest_real: Path) -> Path:
    """Validate an archive member path against zip-slip / tar-slip traversal."""
    if not member_name or "\x00" in member_name:
        raise LoreSecurityError(f"Unsafe archive member name: {member_name!r}")

    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise LoreSecurityError(
            f"Unsafe absolute or drive-prefixed archive path detected: {member_name!r}"
        )

    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise LoreSecurityError(
            f"Unsafe parent path traversal ('..') in archive member: {member_name!r}"
        )

    target = (dest_real / Path(*parts)).resolve() if parts else dest_real
    try:
        target.relative_to(dest_real)
    except ValueError as exc:
        raise LoreSecurityError(
            f"Archive member {member_name!r} escapes extraction root {dest_real}"
        ) from exc
    return target


def safe_extract_archive(archive_path: Path, dest_dir: Path) -> None:
    """Validate all archive entries for traversal/symlinks before extracting."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_real = dest_dir.resolve()
    lower_name = archive_path.name.lower()

    if lower_name.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            for info in infos:
                _validate_archive_member_path(info.filename, dest_real)
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode == stat.S_IFLNK:
                    raise LoreSecurityError(
                        f"Symlink entry {info.filename!r} is not permitted in release zip."
                    )
            for info in infos:
                target = _validate_archive_member_path(info.filename, dest_real)
                if info.is_dir() or info.filename.endswith(("/", "\\")):
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_fh, open(target, "wb") as dst_fh:
                        shutil.copyfileobj(src_fh, dst_fh)
        return

    if lower_name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            members = tf.getmembers()
            for member in members:
                _validate_archive_member_path(member.name, dest_real)
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise LoreSecurityError(
                        f"Non-regular tar entry {member.name!r} (link/device) is not permitted."
                    )
            for member in members:
                target = _validate_archive_member_path(member.name, dest_real)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    extracted_fh = tf.extractfile(member)
                    if extracted_fh is None:
                        continue
                    with extracted_fh, open(target, "wb") as dst_fh:
                        shutil.copyfileobj(extracted_fh, dst_fh)
        return

    raise LoreInstallError(f"Unsupported archive format: {archive_path.name}")


def _find_extracted_binary(extract_dir: Path, exe_name: str) -> Path:
    """Locate lore(.exe) or loreserver(.exe) recursively in extracted folder."""
    direct = extract_dir / exe_name
    if direct.is_file():
        return direct
    for candidate in extract_dir.rglob(exe_name):
        if candidate.is_file():
            return candidate
    raise LoreInstallError(
        f"Extracted archive did not contain expected binary {exe_name!r}."
    )


def _atomic_install_binary(src_binary: Path, install_dir: Path, exe_name: str) -> Path:
    """Atomically place binary in install_dir, set 0o755 on Unix, prepend PATH, verify --version."""
    install_dir.mkdir(parents=True, exist_ok=True)
    final_path = (install_dir / exe_name).resolve()
    temp_path = install_dir / f".{exe_name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    try:
        shutil.copy2(src_binary, temp_path)
        if os.name != "nt":
            os.chmod(temp_path, 0o755)
        try:
            os.replace(temp_path, final_path)
        except PermissionError as exc:
            raise LoreInstallError(
                f"Cannot overwrite {final_path} (file is currently in use — if loreserver is running, "
                "stop it first with lore_server_stop)."
            ) from exc
        if os.name != "nt":
            os.chmod(final_path, 0o755)
    finally:
        if temp_path.exists():
            with contextlib.suppress(OSError):
                temp_path.unlink()

    prepend_install_dir_to_path(install_dir)
    semver, raw_ver = get_binary_version(final_path)
    if raw_ver is None:
        raise LoreInstallError(
            f"Installed {final_path}, but '{final_path} --version' verification failed."
        )
    _log(f"Installed {raw_ver} -> {final_path} (semver={semver})")
    return final_path


def _summarize_release_notes(body: str | None, max_chars: int = 600) -> str:
    """Build a concise summary of GitHub release notes."""
    if not body or not body.strip():
        return "No release notes provided."
    lines = [ln.strip() for ln in body.strip().splitlines() if ln.strip()]
    cleaned = "\n".join(lines[:10])
    if len(cleaned) > max_chars:
        return cleaned[: max_chars - 3].rstrip() + "..."
    return cleaned


def _write_release_cache(release_data: dict[str, Any], repo: str) -> None:
    """Persist latest release metadata to ~/.lore-mcp/release_cache.json."""
    cache_file = get_state_dir() / "release_cache.json"
    payload = {
        "fetched_at": time.time(),
        "repo": repo,
        "release": {
            "tag_name": release_data.get("tag_name"),
            "name": release_data.get("name"),
            "html_url": release_data.get("html_url"),
            "published_at": release_data.get("published_at"),
            "body": release_data.get("body"),
        },
    }
    tmp = cache_file.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, cache_file)
    except OSError as exc:
        _log(f"Warning: could not write release cache {cache_file}: {exc}")
        with contextlib.suppress(OSError):
            tmp.unlink()


def _read_release_cache(repo: str, allow_stale: bool = False) -> tuple[dict[str, Any] | None, bool]:
    """Read ~/.lore-mcp/release_cache.json if within TTL (or stale when allow_stale=True)."""
    cache_file = get_state_dir() / "release_cache.json"
    if not cache_file.is_file():
        return None, False
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("repo") != repo:
            return None, False
        fetched_at = float(data.get("fetched_at", 0))
        ttl = get_update_check_ttl()
        age = time.time() - fetched_at
        release = data.get("release")
        if not isinstance(release, dict):
            return None, False
        if allow_stale or (ttl > 0 and age <= ttl):
            return release, True
    except (OSError, ValueError, TypeError):
        return None, False
    return None, False


def build_release_update_prompt(
    installed_version: str | None,
    latest_version: str,
    release_tag: str,
    release_url: str,
    release_notes_summary: str,
    repo: str | None = None,
) -> str:
    """Format prominent user notification prompt when a newer Lore release is available."""
    target_repo = repo or get_lore_repo()
    current_label = f"v{installed_version}" if installed_version else "not installed"
    return (
        f"A new {target_repo} release ({release_tag}, version {latest_version}) is available "
        f"(currently installed: {current_label}). Please inform the user, share the release "
        f"highlights and URL ({release_url}), and ask if they want to upgrade using "
        f"`lore_install_or_upgrade`.\nRelease highlights:\n{release_notes_summary}"
    )


def check_for_updates(force_refresh: bool = False) -> dict[str, Any]:
    """Compare installed lore (and loreserver) version against latest GitHub release."""
    repo = get_lore_repo()
    lore_path = resolve_binary("lore")
    server_path = resolve_binary("loreserver")

    installed_ver, installed_raw = get_binary_version(lore_path)
    server_ver, server_raw = get_binary_version(server_path)

    release_meta: dict[str, Any] | None = None
    from_cache = False
    check_error: str | None = None

    if not force_refresh:
        release_meta, from_cache = _read_release_cache(repo, allow_stale=False)

    if release_meta is None:
        try:
            full_release = fetch_github_release(version="latest", repo=repo)
            _write_release_cache(full_release, repo)
            release_meta = {
                "tag_name": full_release.get("tag_name"),
                "name": full_release.get("name"),
                "html_url": full_release.get("html_url"),
                "published_at": full_release.get("published_at"),
                "body": full_release.get("body"),
            }
            from_cache = False
        except Exception as exc:  # noqa: BLE001
            check_error = str(exc)
            _log(f"Update check warning: {check_error}")
            release_meta, from_cache = _read_release_cache(repo, allow_stale=True)

    release_tag = str(release_meta.get("tag_name") or "") if release_meta else None
    latest_ver = extract_semver(release_tag) if release_tag else None
    release_url = (
        str(
            release_meta.get("html_url")
            or f"https://github.com/{repo}/releases"
        )
        if release_meta
        else f"https://github.com/{repo}/releases"
    )
    published_at = (
        str(release_meta.get("published_at"))
        if (release_meta and release_meta.get("published_at"))
        else None
    )
    notes_summary = _summarize_release_notes(
        str(release_meta.get("body") or "") if release_meta else None
    )

    client_outdated = (
        is_newer_version(installed_ver, latest_ver)
        if (installed_ver and latest_ver)
        else False
    )
    server_outdated = (
        is_newer_version(server_ver, latest_ver)
        if (server_ver and latest_ver)
        else False
    )
    update_available = bool(client_outdated or server_outdated)

    effective_installed = installed_ver
    if not client_outdated and server_outdated:
        effective_installed = server_ver

    action_prompt: str | None = None
    if update_available and latest_ver and release_tag:
        action_prompt = build_release_update_prompt(
            installed_version=effective_installed,
            latest_version=latest_ver,
            release_tag=release_tag,
            release_url=release_url,
            release_notes_summary=notes_summary,
            repo=repo,
        )

    result: dict[str, Any] = {
        "repo": repo,
        "installed_version": installed_ver,
        "installed_raw": installed_raw,
        "installed_server_version": server_ver,
        "installed_server_raw": server_raw,
        "latest_version": latest_ver,
        "update_available": update_available,
        "release_tag": release_tag,
        "release_url": release_url,
        "published_at": published_at,
        "release_notes_summary": notes_summary,
        "action_required_prompt": action_prompt,
        "cached": from_cache,
    }
    if check_error:
        result["check_error"] = check_error
    return result


def attach_update_banner(
    payload: dict[str, Any],
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Attach release_update_prompt to an MCP tool response whenever an update is available."""
    if os.environ.get("LORE_DISABLE_UPDATE_CHECK", "").strip().lower() in _TRUTHY:
        return payload
    try:
        info = check_for_updates(force_refresh=force_refresh)
    except Exception as exc:  # noqa: BLE001
        _log(f"Non-fatal update check error: {exc}")
        return payload

    if info.get("update_available") and info.get("action_required_prompt"):
        payload["release_update_prompt"] = info["action_required_prompt"]
        payload["available_update"] = {
            "installed_version": info.get("installed_version"),
            "latest_version": info.get("latest_version"),
            "release_tag": info.get("release_tag"),
            "release_url": info.get("release_url"),
            "published_at": info.get("published_at"),
        }
    return payload


def install_or_upgrade(
    version: str = "latest",
    include_server: bool = True,
    include_client: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Download, verify, and atomically install lore and/or loreserver from GitHub Releases."""
    if not include_client and not include_server:
        raise ValueError("At least one of include_client or include_server must be True.")

    triple, is_win = get_platform_triple()
    install_dir = get_install_dir()
    repo = get_lore_repo()
    token = get_github_token()

    with install_file_lock():
        release_data = fetch_github_release(version=version, repo=repo, token=token)
        if (version or "latest").strip().lower() == "latest":
            _write_release_cache(release_data, repo)

        release_tag = str(release_data.get("tag_name") or version)
        target_semver = extract_semver(release_tag)

        targets: list[str] = []
        if include_client:
            targets.append("lore")
        if include_server:
            targets.append("loreserver")

        installed_binaries: dict[str, Any] = {}
        with tempfile.TemporaryDirectory(prefix="lore-mcp-install-") as tmp_root_str:
            tmp_root = Path(tmp_root_str)
            for bin_name in targets:
                existing_path = resolve_binary(bin_name)
                existing_ver, existing_raw = get_binary_version(existing_path)

                if (
                    not force
                    and existing_path is not None
                    and existing_ver is not None
                    and target_semver is not None
                    and compare_semver(existing_ver, target_semver) == 0
                ):
                    installed_binaries[bin_name] = {
                        "action": "already_up_to_date",
                        "path": str(existing_path),
                        "version": existing_ver,
                        "raw_version": existing_raw,
                    }
                    continue

                asset = select_release_asset(
                    release_data,
                    binary_name=bin_name,
                    triple=triple,
                    is_windows=is_win,
                )
                asset_name = str(asset["name"])
                archive_file = tmp_root / asset_name
                _log(f"Downloading {asset_name} ({release_tag}) from {repo}...")
                download_release_asset(asset, archive_file, token=token)

                extract_dir = tmp_root / f"{bin_name}-extracted"
                safe_extract_archive(archive_file, extract_dir)

                exe_name = binary_exe_name(bin_name, is_windows=is_win)
                extracted_bin = _find_extracted_binary(extract_dir, exe_name)
                final_path = _atomic_install_binary(extracted_bin, install_dir, exe_name)
                new_ver, new_raw = get_binary_version(final_path)

                installed_binaries[bin_name] = {
                    "action": "upgraded" if existing_ver else "installed",
                    "previous_version": existing_ver,
                    "version": new_ver,
                    "raw_version": new_raw,
                    "path": str(final_path),
                    "asset_name": asset_name,
                }

    return {
        "ok": True,
        "repo": repo,
        "release_tag": release_tag,
        "target_version": target_semver,
        "platform_triple": triple,
        "install_dir": str(install_dir),
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "binaries": installed_binaries,
    }


def ensure_installed(
    include_server: bool = False,
    require_lore: bool = True,
    auto_install: bool | None = None,
) -> dict[str, Any]:
    """Verify required binaries exist; auto-provision from GitHub Releases if missing and enabled."""
    lore_path = resolve_binary("lore") if require_lore else resolve_binary("lore")
    server_path = resolve_binary("loreserver")

    missing_lore = require_lore and (lore_path is None)
    missing_server = include_server and (server_path is None)

    auto_installed = False
    install_report: dict[str, Any] | None = None

    if missing_lore or missing_server:
        should_auto = is_auto_install_enabled() if auto_install is None else auto_install
        if not should_auto:
            missing_names = [
                name
                for name, missing in (("lore", missing_lore), ("loreserver", missing_server))
                if missing
            ]
            raise LoreNotInstalledError(
                f"Required binary {', '.join(missing_names)} is not installed and "
                "LORE_AUTO_INSTALL is disabled. Call `lore_install_or_upgrade` or set "
                "LORE_AUTO_INSTALL=1."
            )

        with install_file_lock():
            # Re-check after acquiring lock in case another concurrent tool call just installed it.
            lore_path = resolve_binary("lore")
            server_path = resolve_binary("loreserver")
            still_missing_lore = require_lore and (lore_path is None)
            still_missing_server = include_server and (server_path is None)

            if still_missing_lore or still_missing_server:
                requested_version = os.environ.get("LORE_VERSION", "latest").strip() or "latest"
                install_report = install_or_upgrade(
                    version=requested_version,
                    include_client=still_missing_lore,
                    include_server=still_missing_server,
                    force=False,
                )
                auto_installed = True
                lore_path = resolve_binary("lore")
                server_path = resolve_binary("loreserver")

    if require_lore and lore_path is None:
        raise LoreInstallError("Failed to locate 'lore' binary after auto-install attempt.")
    if include_server and server_path is None:
        raise LoreInstallError(
            "Failed to locate 'loreserver' binary after auto-install attempt."
        )

    lore_ver, lore_raw = get_binary_version(lore_path)
    server_ver, server_raw = get_binary_version(server_path)

    status: dict[str, Any] = {
        "lore_installed": lore_path is not None,
        "lore_path": str(lore_path) if lore_path else None,
        "lore_version": lore_ver,
        "lore_raw_version": lore_raw,
        "loreserver_installed": server_path is not None,
        "loreserver_path": str(server_path) if server_path else None,
        "loreserver_version": server_ver,
        "loreserver_raw_version": server_raw,
        "install_dir": str(get_install_dir()),
        "auto_install_enabled": is_auto_install_enabled(),
        "auto_installed": auto_installed,
    }
    with contextlib.suppress(LoreInstallError):
        triple, _ = get_platform_triple()
        status["platform_triple"] = triple
    if install_report is not None:
        status["install_report"] = install_report
    return status


def get_installation_status(
    check_remote_updates: bool = True,
    force_refresh: bool = False,
    include_server: bool = False,
    allow_auto_install: bool = True,
) -> dict[str, Any]:
    """Inspect installation state (auto-installing if missing and LORE_AUTO_INSTALL=1) and check updates."""
    if allow_auto_install and is_auto_install_enabled():
        status = ensure_installed(include_server=include_server, require_lore=True)
    else:
        lore_path = resolve_binary("lore")
        server_path = resolve_binary("loreserver")
        lore_ver, lore_raw = get_binary_version(lore_path)
        server_ver, server_raw = get_binary_version(server_path)
        status = {
            "lore_installed": lore_path is not None,
            "lore_path": str(lore_path) if lore_path else None,
            "lore_version": lore_ver,
            "lore_raw_version": lore_raw,
            "loreserver_installed": server_path is not None,
            "loreserver_path": str(server_path) if server_path else None,
            "loreserver_version": server_ver,
            "loreserver_raw_version": server_raw,
            "install_dir": str(get_install_dir()),
            "auto_install_enabled": is_auto_install_enabled(),
            "auto_installed": False,
        }
        with contextlib.suppress(LoreInstallError):
            triple, _ = get_platform_triple()
            status["platform_triple"] = triple

    if check_remote_updates:
        update_info = check_for_updates(force_refresh=force_refresh)
        status["update_check"] = update_info
        if update_info.get("update_available") and update_info.get("action_required_prompt"):
            status["release_update_prompt"] = update_info["action_required_prompt"]
    return status
