#!/usr/bin/env python3
"""Operational checks and controlled actions for the local nanobot deployment."""

from __future__ import annotations

import argparse
import datetime as dt
import filecmp
import getpass
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCRIPT_ROOT = Path(__file__).resolve().parent
DEFAULT_ROOT = SCRIPT_ROOT.parent
DEFAULT_TUNNEL_CONFIG = Path.home() / ".cloudflared" / "nanobot.yml"
DEFAULT_TUNNEL_LABEL = "local.cloudflare.nanobot"
DEFAULT_ZULIP_PORT = 18767
DEFAULT_GATEWAY_PORT = 18766


@dataclass(frozen=True)
class Check:
    ok: bool
    label: str
    detail: str


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request: Request, *_: Any) -> None:
        return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect and operate the local nanobot deployment without printing secrets."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="nanobot deployment root, default is derived from this script",
    )
    parser.add_argument("--config", type=Path, help="nanobot config.json override")
    parser.add_argument(
        "--tunnel-config",
        type=Path,
        default=DEFAULT_TUNNEL_CONFIG,
        help="cloudflared config path",
    )
    parser.add_argument(
        "--tunnel-label",
        default=DEFAULT_TUNNEL_LABEL,
        help="LaunchAgent label for cloudflared",
    )

    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="check local and Zulip gateway status")
    commands.add_parser("debug", help="run deployment, gateway, Zulip, and tunnel checks")

    config_command = commands.add_parser("config", help="show redacted gateway settings")
    config_command.set_defaults(action="config")

    gateway = commands.add_parser("gateway", help="inspect or control the local gateway")
    gateway.add_argument(
        "action",
        choices=("status", "config", "start", "stop", "restart"),
    )

    tunnel = commands.add_parser("tunnel-check", help="check the Cloudflare Tunnel and public endpoint")
    tunnel.set_defaults(action="tunnel-check")

    password = commands.add_parser(
        "change-password",
        help="rotate the local WebUI password with a backup and atomic write",
    )
    password.add_argument(
        "--restart",
        action="store_true",
        help="restart the gateway, or start it when it is not running",
    )
    return parser.parse_args()


def resolved_paths(args: argparse.Namespace) -> dict[str, Path]:
    root = args.root.expanduser().resolve()
    state = root / "state"
    config = (args.config or state / "config.json").expanduser().resolve()
    return {
        "root": root,
        "state": state,
        "config": config,
        "workspace": state / "workspace",
        "zulip_config": state / "zulip" / "config.json",
        "run_state": state / "run" / "gateway.json",
        "zulip_run_state": state / "zulip" / "run" / "gateway.json",
        "cli": root / "current" / ".venv" / "bin" / "nanobot",
    }


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise TypeError(f"expected an object in {path}")
    return value


def websocket_config(config: dict[str, Any]) -> dict[str, Any]:
    channels = config.get("channels")
    if not isinstance(channels, dict):
        return {}
    websocket = channels.get("websocket")
    return websocket if isinstance(websocket, dict) else {}


def public_hostname(config: dict[str, Any]) -> str:
    trusted_proxy = websocket_config(config).get("trustedProxyAuth")
    if not isinstance(trusted_proxy, dict):
        return ""
    access = trusted_proxy.get("cloudflareAccess")
    if not isinstance(access, dict):
        return ""
    hostname = access.get("hostname")
    return hostname.strip() if isinstance(hostname, str) else ""


def gateway_health_port(paths: dict[str, Path]) -> int:
    try:
        state = load_json(paths["run_state"])
        port = state.get("port")
        if isinstance(port, int) and 1 <= port <= 65535:
            return port
    except (OSError, ValueError, TypeError):
        pass
    return DEFAULT_GATEWAY_PORT


def zulip_health_port(paths: dict[str, Path]) -> int:
    try:
        state = load_json(paths["zulip_run_state"])
        port = state.get("port")
        if isinstance(port, int) and 1 <= port <= 65535:
            return port
    except (OSError, ValueError, TypeError):
        pass
    return DEFAULT_ZULIP_PORT


def owner_mode(path: Path) -> str:
    return format(stat.S_IMODE(path.stat().st_mode), "04o")


def file_check(path: Path, label: str) -> Check:
    if not path.is_file():
        return Check(False, label, "missing")
    try:
        mode = owner_mode(path)
    except OSError:
        return Check(False, label, "cannot read permissions")
    if int(mode, 8) & 0o077:
        return Check(False, label, f"permissions {mode}, owner-only permissions required")
    return Check(True, label, f"present, permissions {mode}")


def directory_check(path: Path, label: str) -> Check:
    if not path.is_dir():
        return Check(False, label, "missing")
    return Check(True, label, "present")


def service_processes(fragment: str) -> list[int]:
    try:
        completed = subprocess.run(
            ["ps", "-axo", "pid=,command="],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    current_pid = os.getpid()
    processes: list[int] = []
    for line in completed.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue
        if pid == current_pid:
            continue
        if fragment in parts[1]:
            processes.append(pid)
    return processes


def gateway_process_check(paths: dict[str, Path]) -> Check:
    run_state = paths["run_state"]
    try:
        state = load_json(run_state)
    except (OSError, ValueError) as exc:
        return Check(False, "local gateway process", f"cannot read run state: {exc}")

    configured_path = state.get("config_path")
    expected_path = paths["config"].resolve()
    if (
        not isinstance(configured_path, str)
        or Path(configured_path).expanduser().resolve() != expected_path
    ):
        return Check(False, "local gateway process", "run state belongs to a different config")

    pid = state.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return Check(False, "local gateway process", "run state has no valid pid")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return Check(False, "local gateway process", f"pid {pid} is not running")
    except PermissionError:
        return Check(True, "local gateway process", f"pid {pid} is alive")
    except OSError as exc:
        return Check(False, "local gateway process", f"pid {pid} check failed: {exc}")
    return Check(True, "local gateway process", f"pid {pid} is alive")


def launchctl_loaded(label: str) -> bool:
    try:
        completed = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{label}"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return completed.returncode == 0


def http_status(url: str, timeout: float = 5) -> int | None:
    opener = build_opener(NoRedirectHandler())
    try:
        with opener.open(Request(url, method="GET"), timeout=timeout) as response:
            return response.status
    except HTTPError as exc:
        return exc.code
    except (URLError, OSError, TimeoutError):
        return None


def print_checks(checks: list[Check]) -> bool:
    all_ok = True
    for check in checks:
        marker = "PASS" if check.ok else "FAIL"
        print(f"[{marker}] {check.label}: {check.detail}")
        all_ok = all_ok and check.ok
    return all_ok


def config_summary(paths: dict[str, Path]) -> tuple[dict[str, Any], list[Check]]:
    path = paths["config"]
    config = load_json(path)
    websocket = websocket_config(config)
    trusted_proxy = websocket.get("trustedProxyAuth")
    if not isinstance(trusted_proxy, dict):
        trusted_proxy = {}
    access = trusted_proxy.get("cloudflareAccess")
    if not isinstance(access, dict):
        access = {}

    runtime: dict[str, Any] = {}
    run_state = paths.get("run_state")
    if run_state is not None:
        runtime = {
            "state": str(run_state),
            "health_port": gateway_health_port(paths),
        }
        try:
            loaded_runtime = load_json(run_state)
            runtime.update(
                {
                    key: loaded_runtime[key]
                    for key in ("pid", "started_at", "port", "workspace", "launch_mode")
                    if key in loaded_runtime
                }
            )
        except (OSError, ValueError):
            pass

    summary = {
        "config": str(path),
        "config_permissions": owner_mode(path),
        "gateway_runtime": runtime,
        "websocket": {
            "enabled": bool(websocket.get("enabled")),
            "host": websocket.get("host", ""),
            "port": websocket.get("port", ""),
            "websocket_requires_token": bool(websocket.get("websocketRequiresToken")),
            "static_token_configured": bool(str(websocket.get("token") or "").strip()),
            "token_issue_secret_configured": bool(
                str(websocket.get("tokenIssueSecret") or "").strip()
            ),
            "trusted_proxy_configured": bool(trusted_proxy),
            "cloudflare_hostname": access.get("hostname", ""),
        },
    }
    checks = [file_check(path, "local config")]
    if not websocket:
        checks.append(Check(False, "websocket config", "channels.websocket is missing"))
    elif not websocket.get("enabled"):
        checks.append(Check(False, "websocket config", "channels.websocket.enabled is false"))
    else:
        checks.append(Check(True, "websocket config", "enabled"))
    return summary, checks


def print_config(paths: dict[str, Path]) -> int:
    try:
        summary, checks = config_summary(paths)
    except (OSError, ValueError, KeyError) as exc:
        print(f"[FAIL] local config: {exc}")
        return 1
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if print_checks(checks) else 1


def local_gateway_checks(paths: dict[str, Path]) -> list[Check]:
    checks: list[Check] = []
    try:
        config, config_checks = config_summary(paths)
        checks.extend(config_checks)
        websocket = config["websocket"]
        webui_port = websocket.get("port") or 18765
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [Check(False, "local gateway config", str(exc))]

    checks.append(gateway_process_check(paths))
    health_port = gateway_health_port(paths)
    health = http_status(f"http://127.0.0.1:{health_port}/health")
    checks.append(
        Check(
            health == 200,
            "local gateway health",
            f"HTTP {health}" if health is not None else "unreachable",
        )
    )
    webui = http_status(f"http://127.0.0.1:{int(webui_port)}/")
    checks.append(
        Check(
            webui == 200,
            "local WebUI",
            f"HTTP {webui}" if webui is not None else "unreachable",
        )
    )
    return checks


def zulip_checks(paths: dict[str, Path]) -> list[Check]:
    checks = [file_check(paths["zulip_config"], "Zulip config")]
    try:
        config = load_json(paths["zulip_config"])
        enabled = bool(config.get("channels", {}).get("zulip", {}).get("enabled"))
        checks.append(Check(enabled, "Zulip channel", "enabled" if enabled else "disabled"))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        checks.append(Check(False, "Zulip config", str(exc)))
        return checks

    health = http_status(f"http://127.0.0.1:{zulip_health_port(paths)}/health")
    checks.append(
        Check(
            health == 200,
            "Zulip gateway health",
            f"HTTP {health}" if health is not None else "unreachable",
        )
    )
    return checks


def tunnel_checks(paths: dict[str, Path], tunnel_config: Path, tunnel_label: str) -> list[Check]:
    checks = [file_check(tunnel_config, "Cloudflare Tunnel config")]
    try:
        config = load_json(paths["config"])
        hostname = public_hostname(config)
    except (OSError, ValueError, TypeError):
        hostname = ""

    if tunnel_config.is_file():
        try:
            content = tunnel_config.read_text(encoding="utf-8")
        except OSError:
            content = ""
        declared_hosts = re.findall(r"(?m)^\s*-\s*hostname:\s*([^\s#]+)", content)
        if hostname and hostname not in declared_hosts:
            checks.append(Check(False, "Tunnel hostname", "nanobot hostname is absent from tunnel config"))
        else:
            checks.append(Check(True, "Tunnel hostname", "configuration is consistent"))
    else:
        checks.append(Check(False, "Tunnel hostname", "Tunnel config is unavailable"))

    loaded = launchctl_loaded(tunnel_label)
    checks.append(Check(loaded, "Cloudflare LaunchAgent", "loaded" if loaded else "not loaded"))
    cloudflared = service_processes(str(tunnel_config))
    checks.append(
        Check(
            bool(cloudflared),
            "cloudflared process",
            f"running pids {cloudflared}" if cloudflared else "not found",
        )
    )

    if hostname:
        status = http_status(f"https://{hostname}/")
        reachable = status in {200, 301, 302, 307, 308, 401, 403}
        checks.append(
            Check(
                reachable,
                "Cloudflare public endpoint",
                f"HTTP {status}" if status is not None else "unreachable",
            )
        )
    else:
        checks.append(Check(False, "Cloudflare public endpoint", "hostname is not configured"))
    return checks


def run_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=30)


def mise_executable() -> str | None:
    found = shutil.which("mise")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "mise"
    return str(fallback) if fallback.is_file() else None


def gateway_command(paths: dict[str, Path], action: str) -> int:
    cli = paths["cli"]
    mise = mise_executable()
    if not cli.is_file():
        print(f"[FAIL] gateway command: nanobot CLI missing at {cli}")
        return 1
    if not mise:
        print("[FAIL] gateway command: mise executable not found")
        return 1

    base = [
        mise,
        "exec",
        "--",
        str(cli),
        "--home",
        str(paths["state"]),
        "gateway",
    ]
    if action == "start":
        command = base + [
            "--background",
            "--port",
            str(gateway_health_port(paths)),
            "--workspace",
            str(paths["workspace"]),
            "--config",
            str(paths["config"]),
        ]
    else:
        command = base + [
            action,
            "--config",
            str(paths["config"]),
            "--workspace",
            str(paths["workspace"]),
        ]

    completed = run_command(command)
    if completed.returncode:
        print(f"[FAIL] gateway {action}: command exited {completed.returncode}")
        return completed.returncode
    print(f"[PASS] gateway {action}: completed")
    return 0


def gateway_restart_or_start(paths: dict[str, Path]) -> int:
    if any(check.ok for check in local_gateway_checks(paths) if check.label == "local gateway health"):
        return gateway_command(paths, "restart")
    return gateway_command(paths, "start")


def write_new_password(path: Path, password: str) -> Path:
    config = load_json(path)
    channels = config.get("channels")
    if not isinstance(channels, dict):
        raise TypeError("channels must be an object")
    websocket = channels.get("websocket")
    if not isinstance(websocket, dict):
        raise TypeError("channels.websocket must be an object")
    websocket["tokenIssueSecret"] = password

    timestamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.before-password.{timestamp}")
    shutil.copy2(path, backup)
    if not filecmp.cmp(path, backup, shallow=False):
        raise OSError(f"backup verification failed: {backup}")

    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return backup


def change_password(paths: dict[str, Path], restart: bool) -> int:
    path = paths["config"]
    try:
        first = getpass.getpass("New local WebUI password: ")
        second = getpass.getpass("Confirm password: ")
        if not first:
            raise ValueError("password cannot be empty")
        if first != second:
            raise ValueError("passwords do not match")
        backup = write_new_password(path, first)
        os.chmod(path, 0o600)
    except (OSError, ValueError, EOFError, KeyboardInterrupt) as exc:
        print(f"[FAIL] change-password: {exc}")
        return 1

    print(f"[PASS] change-password: updated {path}")
    print(f"[PASS] backup: {backup}")
    if restart:
        return gateway_restart_or_start(paths)
    print("[WARN] gateway: restart or start it before testing the new password")
    return 0


def command_status(args: argparse.Namespace, paths: dict[str, Path]) -> int:
    checks = local_gateway_checks(paths) + zulip_checks(paths)
    return 0 if print_checks(checks) else 1


def command_debug(args: argparse.Namespace, paths: dict[str, Path]) -> int:
    checks = [
        file_check(paths["config"], "local config"),
        directory_check(paths["workspace"], "workspace"),
    ]
    checks.extend(local_gateway_checks(paths))
    checks.extend(zulip_checks(paths))
    checks.extend(tunnel_checks(paths, args.tunnel_config.expanduser(), args.tunnel_label))
    return 0 if print_checks(checks) else 1


def main() -> int:
    args = parse_args()
    paths = resolved_paths(args)

    if args.command == "config":
        return print_config(paths)
    if args.command == "status":
        return command_status(args, paths)
    if args.command == "debug":
        return command_debug(args, paths)
    if args.command == "tunnel-check":
        try:
            checks = tunnel_checks(paths, args.tunnel_config.expanduser(), args.tunnel_label)
            return 0 if print_checks(checks) else 1
        except (OSError, ValueError, KeyError) as exc:
            print(f"[FAIL] tunnel-check: {exc}")
            return 1
    if args.command == "change-password":
        return change_password(paths, args.restart)
    if args.command == "gateway":
        if args.action == "config":
            return print_config(paths)
        if args.action == "status":
            return 0 if print_checks(local_gateway_checks(paths)) else 1
        return gateway_command(paths, args.action)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
