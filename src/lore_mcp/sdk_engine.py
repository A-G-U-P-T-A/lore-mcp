"""Official EpicGames/lore-python (`lore-vcs`) C-FFI SDK integration engine.

Provides zero-subprocess, in-process execution against `liblore` via the official
`lore-vcs` Python SDK (`https://github.com/EpicGames/lore-python`), including:
- Automatic SDK installation / upgrade via `pip` into the active virtual environment
- PyPI update checking (`https://pypi.org/pypi/lore-vcs/json`)
- Runtime introspection of all 170+ `Lore.*` FFI operations & typed `Lore*Args` schemas
- Safe dataclass coercion, event serialization, and automatic `repository_release`
  cleanup so in-process FFI calls never leave lingering repository locks that block
  Unreal Editor or external `lore` CLI commands.

CRITICAL STDIO RULE:
Never write to sys.stdout. All logs and pip subprocess outputs go strictly to sys.stderr.
"""

from __future__ import annotations

import contextlib
import dataclasses
import enum
import importlib
import importlib.metadata
import inspect
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import httpx

from lore_mcp.installer import (
    USER_AGENT,
    attach_update_banner,
    extract_semver,
    install_file_lock,
    is_auto_install_enabled,
    is_newer_version,
)
from lore_mcp.security import LoreInstallError, LoreNotInstalledError, LoreSecurityError

PYPI_LORE_VCS_URL = "https://pypi.org/pypi/lore-vcs/json"

# Operations excluded from generic MCP tool invocation because they either mutate
# process-global FFI callbacks, block indefinitely, launch interactive browser OAuth,
# or accept raw credential tokens directly in arguments.
BLOCKED_SDK_OPERATIONS: frozenset[str] = frozenset(
    {
        "auth_login_interactive",
        "auth_login_with_token",
        "global_callback",
        "log_configure",
        "notification_subscribe",
        "notification_unsubscribe",
        "shutdown",
    }
)

FORBIDDEN_SDK_ARG_KEYS: frozenset[str] = frozenset(
    {
        "identity_token",
        "access_token",
        "token",
        "client_secret",
        "password",
    }
)

_SDK_INIT_LOCK = threading.Lock()
_SDK_LOG_CONFIGURED = False


def _log(message: str) -> None:
    sys.stderr.write(f"[lore-mcp:sdk] {message}\n")
    sys.stderr.flush()


def get_installed_sdk_version() -> str | None:
    """Return installed `lore-vcs` PyPI package version, or None if not installed."""
    try:
        return importlib.metadata.version("lore-vcs")
    except importlib.metadata.PackageNotFoundError:
        return None


def _locate_bundled_liblore(lore_module: Any) -> str | None:
    """Locate the native `liblore` shared library (`lore.dll` / `liblore.so` / `liblore.dylib`)."""
    mod_file = getattr(lore_module, "__file__", None)
    if not mod_file:
        return None
    lib_dir = Path(mod_file).resolve().parent / "lib"
    if not lib_dir.is_dir():
        return None
    for ext in ("*.dll", "*.so*", "*.dylib"):
        matches = sorted(lib_dir.glob(ext))
        if matches:
            return str(matches[0])
    return None


def fetch_pypi_sdk_latest(timeout: float = 10.0) -> dict[str, Any]:
    """Fetch latest `lore-vcs` release metadata from PyPI."""
    with httpx.Client(
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    ) as client:
        resp = client.get(PYPI_LORE_VCS_URL)
        resp.raise_for_status()
        payload = resp.json()

    info = payload.get("info") or {}
    latest_ver = extract_semver(str(info.get("version") or ""))
    urls = payload.get("urls") or []
    wheels = [u.get("filename") for u in urls if isinstance(u, dict) and u.get("filename")]
    return {
        "package": "lore-vcs",
        "latest_version": latest_ver,
        "summary": info.get("summary"),
        "project_url": info.get("project_url") or "https://pypi.org/project/lore-vcs/",
        "source_repo": "https://github.com/EpicGames/lore-python",
        "wheels": wheels,
    }


def install_or_upgrade_sdk(
    version: str = "latest",
    force: bool = False,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Install or upgrade `lore-vcs` (`EpicGames/lore-python`) in the current Python environment."""
    prev_version = get_installed_sdk_version()
    spec = "lore-vcs"
    if version and version.strip().lower() != "latest":
        clean_ver = extract_semver(version)
        if not clean_ver:
            raise ValueError(f"Invalid lore-vcs version specifier: {version!r}")
        spec = f"lore-vcs=={clean_ver}"

    pip_cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if force or prev_version is not None:
        pip_cmd.append("--upgrade")
    if force:
        pip_cmd.append("--force-reinstall")
    pip_cmd.append(spec)

    with install_file_lock():
        _log(f"Installing official Lore Python SDK via pip ({spec})...")
        completed = subprocess.run(
            pip_cmd,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            err_msg = (completed.stderr or completed.stdout or "").strip()
            raise LoreInstallError(
                f"Failed to install `lore-vcs` Python SDK (exit {completed.returncode}): {err_msg}"
            )
        importlib.invalidate_caches()

    new_version = get_installed_sdk_version()
    return {
        "ok": True,
        "package": "lore-vcs",
        "previous_version": prev_version,
        "version": new_version,
        "action": "upgraded" if (prev_version and prev_version != new_version) else (
            "already_up_to_date" if prev_version == new_version else "installed"
        ),
    }


def _load_lore_sdk(auto_install: bool | None = None) -> tuple[Any, Any]:
    """Import and initialize `(lore_module, Lore_class)` with silent console logging."""
    global _SDK_LOG_CONFIGURED

    try:
        lore_mod = importlib.import_module("lore")
    except ImportError as exc:
        should_auto = is_auto_install_enabled() if auto_install is None else auto_install
        if not should_auto:
            raise LoreNotInstalledError(
                "Official Lore Python SDK (`lore-vcs`) is not installed and "
                "LORE_AUTO_INSTALL is disabled. Run `lore_install_or_upgrade(upgrade_sdk=True)` "
                "or `pip install lore-vcs`."
            ) from exc
        install_or_upgrade_sdk(version="latest")
        lore_mod = importlib.import_module("lore")

    lore_cls = lore_mod.Lore
    with _SDK_INIT_LOCK:
        if not _SDK_LOG_CONFIGURED:
            from lore.types import LoreLogConfig
            from lore.types.enums import LoreLogLevel

            # Silence console output completely so C-FFI never writes to fd 1 (MCP stdout).
            lore_cls.log_configure(LoreLogConfig(file=False, level=LoreLogLevel.NONE))
            _SDK_LOG_CONFIGURED = True

    return lore_mod, lore_cls


def _operation_category(name: str) -> str:
    for prefix in (
        "revision_graph_",
        "revision_tree_",
        "shared_store_",
        "repository_",
        "revision_",
        "storage_",
        "service_",
        "branch_",
        "scope_",
        "layer_",
        "file_",
        "link_",
        "lock_",
        "auth_",
    ):
        if name.startswith(prefix):
            return prefix.rstrip("_")
    return "other"


def get_sdk_status(
    check_pypi: bool = False,
    allow_auto_install: bool = False,
) -> dict[str, Any]:
    """Inspect `lore-vcs` (`EpicGames/lore-python`) installation status, liblore path, and PyPI version."""
    installed_ver = get_installed_sdk_version()
    sdk_available = False
    mod_path: str | None = None
    liblore_path: str | None = None
    total_ops = 0
    categories: dict[str, int] = {}

    if installed_ver is not None or allow_auto_install:
        try:
            lore_mod, lore_cls = _load_lore_sdk(auto_install=allow_auto_install)
            installed_ver = get_installed_sdk_version()
            sdk_available = True
            mod_path = getattr(lore_mod, "__file__", None)
            liblore_path = _locate_bundled_liblore(lore_mod)
            for attr in dir(lore_cls):
                if attr.startswith("_") or attr in BLOCKED_SDK_OPERATIONS:
                    continue
                if callable(getattr(lore_cls, attr, None)):
                    total_ops += 1
                    cat = _operation_category(attr)
                    categories[cat] = categories.get(cat, 0) + 1
        except Exception as exc:  # noqa: BLE001
            _log(f"SDK probe warning: {exc}")

    status: dict[str, Any] = {
        "sdk_package": "lore-vcs",
        "sdk_repo": "EpicGames/lore-python",
        "sdk_installed": sdk_available,
        "sdk_version": installed_ver,
        "sdk_module_path": mod_path,
        "bundled_liblore_path": liblore_path,
        "callable_operations_count": total_ops,
        "categories": dict(sorted(categories.items())),
    }

    if check_pypi:
        try:
            pypi = fetch_pypi_sdk_latest()
            latest_pypi = pypi.get("latest_version")
            sdk_update = (
                is_newer_version(installed_ver, latest_pypi)
                if (installed_ver and latest_pypi)
                else False
            )
            status["pypi"] = {
                **pypi,
                "update_available": sdk_update,
            }
        except Exception as exc:  # noqa: BLE001
            status["pypi_check_error"] = str(exc)

    return status


def _resolve_enum_classes() -> dict[str, type[enum.Enum]]:
    enums_mod = importlib.import_module("lore.types.enums")
    return {
        name: obj
        for name, obj in inspect.getmembers(enums_mod, inspect.isclass)
        if issubclass(obj, enum.Enum)
    }


def _describe_args_class(args_cls: type[Any]) -> list[dict[str, Any]]:
    sig = inspect.signature(args_cls)
    fields_meta: list[dict[str, Any]] = []
    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        default_val: Any = None
        has_default = param.default is not inspect.Parameter.empty
        if has_default:
            if isinstance(param.default, enum.Enum):
                default_val = param.default.name
            elif isinstance(param.default, (str, int, float, bool, list, dict)) or param.default is None:
                default_val = param.default
            else:
                default_val = str(param.default)
        ann = param.annotation
        ann_str = ann if isinstance(ann, str) else getattr(ann, "__name__", str(ann))
        entry: dict[str, Any] = {
            "name": param_name,
            "type": str(ann_str),
            "has_default": has_default,
        }
        if has_default:
            entry["default"] = default_val
        fields_meta.append(entry)
    return fields_meta


def list_sdk_operations(
    category: str | None = None,
    include_schema: bool = False,
) -> dict[str, Any]:
    """List callable `EpicGames/lore-python` (`lore-vcs`) SDK methods and optional argument schemas."""
    _, lore_cls = _load_lore_sdk()
    args_mod = importlib.import_module("lore.types.args")

    cat_filter = category.strip().lower() if category and category.strip() else None
    operations: list[dict[str, Any]] = []

    for name in sorted(dir(lore_cls)):
        if name.startswith("_") or name in BLOCKED_SDK_OPERATIONS:
            continue
        method = getattr(lore_cls, name, None)
        if not callable(method):
            continue
        op_cat = _operation_category(name)
        if cat_filter and op_cat != cat_filter and not name.startswith(cat_filter):
            continue

        sig = inspect.signature(method)
        params = list(sig.parameters.values())
        takes_global = any(p.name == "global_args" for p in params)
        args_param = next((p for p in params if p.name != "global_args"), None)
        args_cls_name: str | None = None
        args_cls: type[Any] | None = None
        if args_param is not None:
            ann = args_param.annotation
            if isinstance(ann, type):
                args_cls = ann
                args_cls_name = ann.__name__
            else:
                short = str(ann).split(".")[-1].strip("'\"")
                args_cls = getattr(args_mod, short, None)
                args_cls_name = short if args_cls is not None else str(ann)

        doc = inspect.getdoc(method) or ""
        summary = doc.splitlines()[0].strip() if doc else ""

        item: dict[str, Any] = {
            "operation": name,
            "category": op_cat,
            "takes_global_args": takes_global,
            "args_type": args_cls_name,
            "summary": summary,
        }
        if include_schema and args_cls is not None:
            item["fields"] = _describe_args_class(args_cls)
        operations.append(item)

    return attach_update_banner(
        {
            "ok": True,
            "sdk_version": get_installed_sdk_version(),
            "count": len(operations),
            "category_filter": cat_filter,
            "operations": operations,
        }
    )


def _coerce_value(value: Any, annotation_str: str, enum_map: dict[str, type[enum.Enum]]) -> Any:
    """Coerce JSON input value into the type expected by a `Lore*Args` constructor."""
    clean_ann = annotation_str.strip("'\" ")
    short_ann = clean_ann.split(".")[-1]

    if short_ann in enum_map:
        enum_cls = enum_map[short_ann]
        if isinstance(value, enum_cls):
            return value
        if isinstance(value, int):
            return enum_cls(value)
        if isinstance(value, str):
            key = value.strip().upper().replace("-", "_")
            if key in enum_cls.__members__:
                return enum_cls[key]
            if value.strip().isdigit():
                return enum_cls(int(value.strip()))
            valid = ", ".join(enum_cls.__members__.keys())
            raise ValueError(f"Invalid {short_ann} value {value!r} (valid: {valid})")

    if short_ann == "bytes" and isinstance(value, str):
        return value.encode("utf-8")
    return value


def _serialize_sdk_value(obj: Any) -> Any:
    """Recursively convert `lore-vcs` event dataclasses, enums, hashes, and byte arrays into JSON."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, enum.Enum):
        return {"name": obj.name, "value": obj.value}
    if isinstance(obj, (bytes, bytearray, memoryview)):
        raw = bytes(obj)
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.hex()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (list, tuple)):
        return [_serialize_sdk_value(item) for item in obj]
    if isinstance(obj, dict):
        return {str(k): _serialize_sdk_value(v) for k, v in obj.items()}
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        out: dict[str, Any] = {}
        # Prefer public annotations / non-private instance attributes on cloned SDK events.
        keys = list(getattr(obj, "__annotations__", {}).keys()) or [
            k for k in vars(obj).keys() if not k.startswith("_")
        ]
        for key in keys:
            if key.startswith("_"):
                continue
            with contextlib.suppress(Exception):
                out[key] = _serialize_sdk_value(getattr(obj, key))
        return out
    if hasattr(obj, "__dict__"):
        return {
            k: _serialize_sdk_value(v)
            for k, v in vars(obj).items()
            if not k.startswith("_")
        }
    return str(obj)


def call_sdk_operation(
    operation: str,
    args: dict[str, Any] | None = None,
    *,
    repo_path: str | None = None,
    offline: bool = False,
    no_block: bool = True,
    dry_run: bool = False,
    force: bool = False,
    local: bool = False,
    remote: bool = False,
    identity: str | None = None,
    include_logs: bool = False,
    release_repo_handle: bool = True,
) -> dict[str, Any]:
    """Execute any allowlisted `EpicGames/lore-python` (`lore-vcs`) SDK operation in-process."""
    op_name = (operation or "").strip()
    if not op_name or op_name.startswith("_"):
        raise LoreSecurityError(f"Invalid SDK operation name: {operation!r}")
    if op_name in BLOCKED_SDK_OPERATIONS:
        raise LoreSecurityError(
            f"SDK operation {op_name!r} is blocked over MCP for stdio/credential safety."
        )
    if local and remote:
        raise LoreSecurityError("Cannot set both local=True and remote=True.")

    provided_args = dict(args or {})
    for key in provided_args:
        norm_key = str(key).strip().lower().replace("-", "_")
        if norm_key in FORBIDDEN_SDK_ARG_KEYS:
            raise LoreSecurityError(
                f"Passing secret field {key!r} in tool arguments is forbidden. "
                "Configure LORE_IDENTITY_TOKEN / LORE_ACCESS_TOKEN via environment variables."
            )

    lore_mod, lore_cls = _load_lore_sdk()
    method = getattr(lore_cls, op_name, None)
    if method is None or not callable(method):
        raise ValueError(
            f"Unknown `EpicGames/lore-python` SDK operation {op_name!r}. "
            "Use `lore_sdk_list_operations` to inspect available methods."
        )

    args_mod = importlib.import_module("lore.types.args")
    LoreGlobalArgs = args_mod.LoreGlobalArgs
    LoreRepositoryReleaseArgs = args_mod.LoreRepositoryReleaseArgs
    LoreError = lore_mod.LoreError
    enum_map = _resolve_enum_classes()

    resolved_repo_str = ""
    working_dir_str = ""
    if repo_path is not None and str(repo_path).strip():
        if "\x00" in str(repo_path):
            raise LoreSecurityError("NUL byte forbidden in repo_path.")
        resolved_repo = Path(repo_path).expanduser().resolve()
        resolved_repo_str = str(resolved_repo)
        if resolved_repo.is_dir():
            working_dir_str = resolved_repo_str

    global_args = LoreGlobalArgs(
        repository_path=resolved_repo_str,
        working_directory=working_dir_str,
        identity=(identity or "").strip(),
        force=bool(force),
        offline=bool(offline),
        local=bool(local),
        remote=bool(remote),
        dry_run=bool(dry_run),
        no_block=bool(no_block),
        identity_token=os.environ.get("LORE_IDENTITY_TOKEN", ""),
        access_token=os.environ.get("LORE_ACCESS_TOKEN", ""),
    )

    sig = inspect.signature(method)
    params = list(sig.parameters.values())
    takes_global = any(p.name == "global_args" for p in params)
    args_param = next((p for p in params if p.name != "global_args"), None)

    call_positional: list[Any] = []
    if takes_global:
        call_positional.append(global_args)

    if args_param is not None:
        ann = args_param.annotation
        if isinstance(ann, type):
            args_cls = ann
        else:
            short = str(ann).split(".")[-1].strip("'\"")
            args_cls = getattr(args_mod, short)

        args_sig = inspect.signature(args_cls)
        valid_params = {
            k: p for k, p in args_sig.parameters.items() if k != "self"
        }
        unknown_keys = set(provided_args.keys()) - set(valid_params.keys())
        if unknown_keys:
            allowed = ", ".join(sorted(valid_params.keys()))
            raise ValueError(
                f"Unknown argument(s) {sorted(unknown_keys)} for {args_cls.__name__}. "
                f"Valid fields: [{allowed}]"
            )

        coerced_kwargs: dict[str, Any] = {}
        for k, v in provided_args.items():
            param_ann = valid_params[k].annotation
            ann_str = (
                param_ann
                if isinstance(param_ann, str)
                else getattr(param_ann, "__name__", str(param_ann))
            )
            coerced_kwargs[k] = _coerce_value(v, str(ann_str), enum_map)

        op_args_instance = args_cls(**coerced_kwargs)
        call_positional.append(op_args_instance)
    elif provided_args:
        raise ValueError(f"Operation {op_name!r} does not accept operation-specific args.")

    try:
        executor = method(*call_positional)
        if hasattr(executor, "collect"):
            raw_events = executor.collect()
        else:
            # Immediate setter functions (e.g., set_thread_limit, set_compression_mode)
            return attach_update_banner(
                {
                    "ok": True,
                    "backend": "lore-vcs-sdk",
                    "sdk_version": get_installed_sdk_version(),
                    "operation": op_name,
                    "result": _serialize_sdk_value(executor),
                }
            )
    except LoreError as exc:
        err_code = getattr(exc, "return_code", -1)
        detail = getattr(exc, "error_detail", None)
        err_payload: dict[str, Any] = {
            "ok": False,
            "backend": "lore-vcs-sdk",
            "sdk_version": get_installed_sdk_version(),
            "operation": op_name,
            "return_code": err_code,
            "error": str(exc),
            "locked_by_another_process": err_code == 55,
        }
        if detail is not None:
            err_payload["error_detail"] = _serialize_sdk_value(detail)
        return attach_update_banner(err_payload)
    finally:
        if (
            release_repo_handle
            and resolved_repo_str
            and op_name != "repository_release"
        ):
            with contextlib.suppress(Exception):
                lore_cls.repository_release(
                    global_args, LoreRepositoryReleaseArgs()
                ).wait()

    serialized_events: list[dict[str, Any]] = []
    complete_status: int | None = None
    for ev in raw_events:
        ev_type = type(ev).__name__
        if ev_type == "LoreEndEventData":
            continue
        if ev_type == "LoreLogEventData" and not include_logs:
            continue
        data = _serialize_sdk_value(ev)
        if ev_type == "LoreCompleteEventData" and isinstance(data, dict):
            with contextlib.suppress(TypeError, ValueError):
                complete_status = int(data.get("status", 0))
        serialized_events.append({"eventType": ev_type, "data": data})

    return attach_update_banner(
        {
            "ok": True,
            "backend": "lore-vcs-sdk",
            "sdk_version": get_installed_sdk_version(),
            "operation": op_name,
            "complete_status": complete_status if complete_status is not None else 0,
            "events": serialized_events,
            "event_types": [e["eventType"] for e in serialized_events],
        }
    )
