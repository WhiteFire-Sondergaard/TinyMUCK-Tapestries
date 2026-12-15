#!/usr/bin/env python3
"""Control a TinyMUCK instance using local INI defaults and CLI overrides."""

import argparse
import bz2
import calendar
import configparser
import ctypes
import ctypes.util
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import fcntl
import getpass
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from typing import BinaryIO, Iterator
import warnings


END = b"***END OF DUMP***"
DEFAULTS = {
    "game_dir": ".",
    "binary": "netmuck",
    "db_in": "data/std-db.db",
    "db_out": "data/std-db.new",
    "db_old": "data/std-db.old",
    "ports": "",
    "test_ports": "",
    "test_dir": "",
    "server_args": "",
    "backup_dir": "../backups",
    "timeout": "30",
    "backup_timeout": "300",
}


class ControlError(Exception):
    """An actionable control-command failure."""


class ControlUnavailable(ControlError):
    """No server is listening on the local control channel."""


class ControlTimeout(ControlError):
    """The control request did not complete within its deadline."""


@dataclass(frozen=True)
class ControlReply:
    request_id: str
    verb: str
    state: str
    pid: int
    detail: str


@dataclass(frozen=True)
class LogPolicy:
    name: str
    path: str
    interval: str
    retention: str
    max_size: int
    keep: int
    compress: bool
    mode: str
    enabled: bool


@dataclass(frozen=True)
class Settings:
    root: Path
    binary: Path
    db_in: Path
    db_out: Path
    db_old: Path
    ports: tuple[str, ...]
    server_args: tuple[str, ...]
    backup_dir: Path
    timeout: float
    test: bool
    logs: tuple[LogPolicy, ...] = ()
    backup_timeout: float = 300.0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("command", choices=("start", "restart", "stop", "emergency-stop", "status", "control-status", "backup", "password-reset", "rotate-logs"))
    result.add_argument("argument", nargs="?", help="player name for password-reset, or request ID for control-status")
    result.add_argument("--config", type=Path, default=Path(__file__).resolve().with_name("muckctl.ini"))
    for name in ("game-dir", "binary", "db-in", "db-out", "db-old", "backup-dir", "test-dir"):
        result.add_argument("--" + name)
    result.add_argument("--ports", nargs="+", help="listener ports, e.g. 4201 s4202")
    result.add_argument("--server-arg", action="append", help="use --server-arg=-wizonly")
    result.add_argument("--timeout", type=float,
                        help="wait limit in seconds; for backup, overridden by --backup-timeout")
    result.add_argument("--backup-timeout", type=float, help="backup snapshot/resume wait limit in seconds")
    result.add_argument("--test", action="store_true", help="operate in an isolated test directory")
    result.add_argument("--dry-run", action="store_true", help="check/print the plan without database changes or launching")
    result.add_argument("--label", default="", help="optional backup filename label")
    result.add_argument("--resume", metavar="REQUEST_ID",
                        help="archive a confirmed ready backup snapshot without another checkpoint")
    result.add_argument("--log", action="append", dest="logs", help="select a configured log name for rotate-logs (repeatable)")
    result.add_argument("--force", action="store_true", help="rotate enabled selected logs even if not due; never bypass offline safety")
    return result


def retention_age(value: str) -> tuple[int, str]:
    if value == "forever":
        return 0, "months"
    match = re.fullmatch(r"([1-9][0-9]*)(day|month|year)s?", value)
    if not match:
        raise ControlError("Log retention must be forever or a positive number of days, months, or years (e.g. 3months)")
    count, unit = int(match[1]), match[2]
    if count > 10000:
        raise ControlError("Log retention is limited to 10000 units")
    return (count * 12 if unit == "year" else count), ("days" if unit == "day" else "months")


def log_policies(config: configparser.ConfigParser) -> tuple[LogPolicy, ...]:
    result = []
    paths = set()
    defaults = {"enabled": "true", "interval": "monthly", "retention": "1year",
                "max_size": "0", "keep": "0", "compress": "false", "mode": "reopen"}
    for section in config.sections():
        if section == "muck":
            continue
        name = section.removeprefix("log:")
        if not section.startswith("log:") or not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
            raise ControlError(f"Unknown configuration section: {section}")
        values = {**defaults, **config[section]}
        if set(values) - (set(defaults) | {"path"}) or "path" not in values:
            raise ControlError(f"[{section}] requires path and only supports enabled, interval, retention, max_size, keep, compress, mode")
        path = Path(values["path"])
        if (any(ord(char) < 32 for char in values["path"]) or path.is_absolute()
                or len(path.parts) < 2 or path.parts[0] != "logs"
                or ".." in path.parts or path.parts[1] in ("archive", ".muckctl-rotation.json")):
            raise ControlError(f"[{section}] path must be a file under logs/, outside logs/archive and the rotation state")
        if str(path) in paths:
            raise ControlError(f"Duplicate log path: {path}")
        paths.add(str(path))
        interval = values["interval"].lower()
        if interval not in ("none", "startup", "daily", "weekly", "monthly", "quarterly", "yearly"):
            raise ControlError(f"[{section}] interval must be none, startup, daily, weekly, monthly, quarterly, or yearly")
        retention = values["retention"].lower().replace(" ", "")
        retention_age(retention)
        size = re.fullmatch(r"([0-9]+)\s*(B|KiB|MiB|GiB)?", values["max_size"], re.IGNORECASE)
        if not size:
            raise ControlError(f"[{section}] max_size must be bytes or use KiB/MiB/GiB; 0 disables the size limit")
        max_size = int(size[1]) * {"b": 1, "kib": 1024, "mib": 1024**2, "gib": 1024**3}[(size[2] or "B").lower()]
        if not re.fullmatch(r"[0-9]+", values["keep"]):
            raise ControlError(f"[{section}] keep must be a nonnegative archive count; 0 is unlimited")
        mode = values["mode"].lower()
        if str(path) in ("logs/stdouterr.log", "logs/netmuck", "logs/netmuck.err"):
            if "mode" in config[section] and mode != "offline":
                raise ControlError(f"[{section}] held-open stdout/stderr logs require mode = offline")
            mode = "offline"
        if mode not in ("reopen", "offline"):
            raise ControlError(f"[{section}] mode must be reopen or offline")
        booleans = {}
        for field in ("enabled", "compress"):
            value = values[field].lower()
            if value not in configparser.ConfigParser.BOOLEAN_STATES:
                raise ControlError(f"[{section}] {field} must be a boolean")
            booleans[field] = configparser.ConfigParser.BOOLEAN_STATES[value]
        result.append(LogPolicy(name, str(path), interval, retention, max_size, int(values["keep"]),
                                booleans["compress"], mode, booleans["enabled"]))
    return tuple(result)


def local_path(root: Path, value: str) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ControlError(f"Runtime file must be inside {root}: {value}")
    return path


def settings(args: argparse.Namespace) -> tuple[Settings, Path]:
    config = configparser.ConfigParser(interpolation=None)
    if not args.config.is_file():
        raise ControlError(f"Configuration file not found: {args.config}")
    with args.config.open() as stream:
        config.read_file(stream)
    if "muck" not in config:
        raise ControlError("Configuration must contain a [muck] section")
    logs = log_policies(config)
    values = dict(DEFAULTS)
    for key, value in config["muck"].items():
        if key not in values:
            raise ControlError(f"Unknown configuration option: {key}")
        values[key] = value
    for key in values:
        override = getattr(args, key, None)
        if override is not None and key not in ("ports", "server_args"):
            values[key] = str(override)
    root = (args.config.resolve().parent / values["game_dir"]).resolve()
    test_root = (root / values["test_dir"]).resolve() if values["test_dir"] else root.with_name(root.name + ".test")
    if args.test and (test_root.is_relative_to(root) or root.is_relative_to(test_root)):
        raise ControlError("Test directory must be separate from, and not contain, the live directory")
    ports = tuple(args.ports if args.ports is not None else shlex.split(values["test_ports" if args.test else "ports"]))
    numbers = [port.removeprefix("s") for port in ports]
    needs_ports = args.command == "start" or (args.command == "restart" and not args.test)
    if (needs_ports and not ports) or len(ports) > 16 or any(not re.fullmatch(r"\d+", number) or not 1 <= int(number) <= 65535 for number in numbers):
        raise ControlError("Configure 1 to 16 valid ports (1-65535); test mode requires explicit test ports")
    if len(set(map(int, numbers))) != len(numbers):
        raise ControlError("Listener ports must be distinct")
    server_args = tuple(args.server_arg if args.server_arg is not None else shlex.split(values["server_args"]))
    if any(arg not in ("-wizonly", "-nosanity", "-sanfix") for arg in server_args):
        raise ControlError("Allowed server arguments: -wizonly, -nosanity, -sanfix")
    timeout = float(values["timeout"])
    if not 0 < timeout <= 3600:
        raise ControlError("Timeout must be greater than zero and at most 3600 seconds")
    backup_timeout = float(values["backup_timeout"])
    if args.command == "backup" and args.timeout is not None and args.backup_timeout is None:
        backup_timeout = timeout
    if not 0 < backup_timeout <= 3600:
        raise ControlError("Backup timeout must be greater than zero and at most 3600 seconds")
    paths = [local_path(root, values[key]) for key in ("db_in", "db_out", "db_old")]
    if len(set(paths)) != 3:
        raise ControlError("Input, output and old database paths must be distinct")
    if any(path == root / "data/deltas-file" for path in paths):
        raise ControlError("Database paths cannot use data/deltas-file")
    if args.test and args.db_out is not None:
        raise ControlError("Test output is fixed at data/std-db.test; do not supply --db-out")
    result = Settings(root, (root / values["binary"]).resolve(), *paths, ports, server_args,
                      (root / values["backup_dir"]).resolve(), timeout, args.test, logs,
                      backup_timeout=backup_timeout)
    return result, test_root


@contextmanager
def locked(root: Path) -> Iterator[None]:
    if not root.is_dir():
        raise ControlError(f"Game directory not found: {root}")
    with (root / ".muckctl.lock").open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ControlError(f"Another control command is operating in {root}") from error
        yield


def running_pid(settings: Settings) -> int | None:
    pidfile = settings.root / "netmuck.pid"
    if not pidfile.exists():
        return None
    try:
        pid = int(pidfile.read_text().strip())
    except ValueError as error:
        raise ControlError(f"Invalid PID file: {pidfile}") from error
    if pid <= 1:
        raise ControlError(f"Unsafe PID in {pidfile}")
    return verified_pid(settings, pid)


def verified_pid(settings: Settings, pid: int) -> int | None:
    proc = Path("/proc") / str(pid)
    try:
        if (proc / "stat").read_text().rsplit(") ", 1)[1].split()[0] == "Z":
            return None
        cwd = (proc / "cwd").resolve(strict=True)
        executable = (proc / "exe").resolve(strict=True)
        command = (proc / "cmdline").read_bytes().split(b"\0")
    except FileNotFoundError:
        try:
            state = (proc / "stat").read_text().rsplit(") ", 1)[1].split()[0]
        except FileNotFoundError:
            return None
        if state == "Z":
            return None
        raise ControlError(f"Cannot verify live PID {pid}; refusing to treat it as stopped")
    # In-game @restart execs the wrapper without changing the saved server PID.
    if pid == os.getpid() and cwd == settings.root and os.fsencode(Path(__file__).resolve()) in command and b"restart" in command:
        return None
    if cwd != settings.root or (executable != settings.binary and os.fsencode(settings.binary) not in command):
        raise ControlError(f"PID {pid} does not belong to this MUCK; refusing to signal or overwrite it")
    return pid


def control_runtime(settings: Settings) -> Path:
    path = settings.root / "run"
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ControlError(f"Control runtime directory must be owned by this user and private (0700): {path}")
    return path


def control_reply(packet: bytes, request_id: str, pid: int | None = None) -> ControlReply:
    if (len(packet) > 512 or not packet.endswith(b"\n")
            or any(byte < 32 or byte > 126 for byte in packet[:-1])):
        raise ControlError("Invalid local control response framing")
    fields = packet[:-1].decode("ascii").split(" ", 6)
    if (len(fields) != 7 or fields[:3] != ["MUCKCTL", "1", request_id]
            or fields[3] not in ("status", "shutdown", "backup", "backup-filtered", "query", "error")
            or fields[4] not in ("accepted", "running", "completed", "failed")
            or not re.fullmatch(r"pid=[1-9][0-9]*", fields[5])):
        raise ControlError("Invalid or mismatched local control response")
    server_pid = int(fields[5][4:])
    if server_pid <= 1 or (pid is not None and server_pid != pid):
        raise ControlError("Control response does not match the authenticated server PID")
    return ControlReply(request_id, fields[3], fields[4], server_pid, fields[6])


def shutdown_receipt(settings: Settings, request_id: str, pid: int | None = None) -> ControlReply | None:
    try:
        path = control_runtime(settings) / "control.shutdown"
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ControlError(f"Unsafe shutdown receipt: {path}")
        packet = stream.read(513)
    fields = packet.split()
    if len(fields) < 3 or not re.fullmatch(rb"[0-9a-f]{32}", fields[2]):
        raise ControlError(f"Invalid shutdown receipt: {path}")
    reply = control_reply(packet, fields[2].decode("ascii"))
    if reply.verb != "shutdown" or reply.state not in ("completed", "failed"):
        raise ControlError(f"Invalid shutdown receipt: {path}")
    if reply.request_id != request_id:
        return None
    if pid is not None and reply.pid != pid:
        raise ControlError(f"Shutdown receipt does not match the authenticated server PID: {path}")
    return reply


@contextmanager
def control_connection(settings: Settings, timeout: float) -> Iterator[tuple[socket.socket, int]]:
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as channel:
        try:
            path = control_runtime(settings) / "control.sock"
            info = path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ControlError(f"Unsafe control socket: {path}")
            channel.settimeout(timeout)
            channel.connect(str(path))
            peer_pid, peer_uid, _ = struct.unpack("3i", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if peer_uid != os.geteuid() or verified_pid(settings, peer_pid) is None:
                raise ControlError("Control server is not a live instance owned by this user")
            expected = running_pid(settings)
            if expected is not None and expected != peer_pid:
                raise ControlError("Control server PID does not match the instance PID file")
        except (FileNotFoundError, ConnectionRefusedError) as error:
            raise ControlUnavailable("Local control channel unavailable; no signal sent. "
                                     "Use emergency-stop explicitly only if a PANIC stop is intended.") from error
        yield channel, peer_pid


def control_request(settings: Settings, verb: str, request_id: str | None = None,
                    timeout: float | None = None) -> ControlReply:
    request_id = request_id or uuid.uuid4().hex
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ControlError("Control request ID must be 32 lowercase hexadecimal characters")
    if verb not in ("status", "shutdown", "backup", "backup-filtered", "query"):
        raise ControlError(f"Unsupported local control command: {verb}")
    deadline = time.monotonic() + (settings.timeout if timeout is None else timeout)
    try:
        with control_connection(settings, max(0.001, deadline - time.monotonic())) as (channel, peer_pid):
            channel.sendall(f"MUCKCTL 1 {request_id} {verb}\n".encode("ascii"))
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Control request timed out; completion is unconfirmed")
                channel.settimeout(remaining)
                packet, _, flags, _ = channel.recvmsg(512)
                if flags & socket.MSG_TRUNC:
                    raise ControlError("Oversized local control response")
                if not packet:
                    if verb == "shutdown":
                        receipt = shutdown_receipt(settings, request_id, peer_pid)
                        if receipt is not None:
                            return receipt
                    raise ControlError("Control connection closed without confirmed completion")
                reply = control_reply(packet, request_id, peer_pid)
                if verb != "query" and reply.verb != verb:
                    raise ControlError("Control response command mismatch")
                if verb not in ("shutdown", "backup", "backup-filtered") or reply.state in ("completed", "failed"):
                    return reply
    except ControlUnavailable:
        raise
    except TimeoutError as error:
        raise ControlTimeout(f"Control request timed out; completion is unconfirmed; request {request_id}. "
                             f"Check control-status {request_id} before retrying.") from error
    except (OSError, ControlError) as error:
        raise ControlError(f"{error}; request {request_id}. Check control-status {request_id} before retrying.") from error


def log_file(root: Path, relative: str) -> Path:
    path = root
    parts = Path(relative).parts
    for index, part in enumerate(parts):
        path /= part
        if path.is_symlink():
            raise ControlError(f"Log rotation refuses symlinks: {path}")
        if index < len(parts) - 1 and path.exists() and not path.is_dir():
            raise ControlError(f"Log rotation requires a directory: {path}")
    if path.exists() and not path.is_file():
        raise ControlError(f"Log rotation requires a regular file: {path}")
    return path


def log_users(settings: Settings) -> tuple[bool, set[tuple[int, int]]]:
    """Inspect instance processes and their children, including inherited descriptors."""
    server_pid = running_pid(settings)
    running = server_pid is not None
    selected = {os.getpid()}
    if server_pid is not None:
        selected.add(server_pid)
    processes = {}
    opened = set()
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        pid = int(proc.name)
        try:
            if os.geteuid() != 0 and proc.stat().st_uid != os.geteuid():
                continue
            parent = int((proc / "stat").read_text().rsplit(") ", 1)[1].split()[1])
            command = (proc / "cmdline").read_bytes().split(b"\0")
            server_command = bool(command[0]) and (
                os.fsencode(settings.binary) in command
                or Path(os.fsdecode(command[0])).name == settings.binary.name)
            try:
                cwd = (proc / "cwd").resolve(strict=True)
            except PermissionError as error:
                if server_command and pid != os.getpid():
                    raise ControlError(f"Cannot verify possible MUCK process {pid}; log rotation refused") from error
                cwd = None
            if cwd == settings.root:
                selected.add(pid)
            if pid != os.getpid() and server_command and cwd == settings.root:
                running = True
            processes[pid] = proc, parent
        except (FileNotFoundError, ProcessLookupError):
            continue
    while True:
        children = {pid for pid, (_, parent) in processes.items() if parent in selected}
        if children <= selected:
            break
        selected.update(children)
    for pid in selected & processes.keys():
        proc, _ = processes[pid]
        try:
            for descriptor in (proc / "fd").iterdir():
                try:
                    info = descriptor.stat()
                except FileNotFoundError:
                    continue
                opened.add((info.st_dev, info.st_ino))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return running, opened


def log_period(value: datetime, interval: str) -> tuple[int, ...]:
    local = value.astimezone()
    if interval == "daily":
        return local.year, local.month, local.day
    if interval == "weekly":
        return tuple(local.isocalendar()[:2])
    if interval == "monthly":
        return local.year, local.month
    if interval == "quarterly":
        return local.year, (local.month - 1) // 3
    return (local.year,)


def retention_cutoff(now: datetime, retention: str) -> datetime | None:
    count, unit = retention_age(retention)
    if not count:
        return None
    local = now.astimezone().replace(tzinfo=None)
    if unit == "days":
        return (local - timedelta(days=count)).astimezone()
    year, month = divmod(local.year * 12 + local.month - 1 - count, 12)
    if year < 1:
        return datetime.min.replace(tzinfo=timezone.utc)
    return local.replace(year=year, month=month + 1,
                         day=min(local.day, calendar.monthrange(year, month + 1)[1])).astimezone()


def log_archives(settings: Settings, policy: LogPolicy) -> list[tuple[datetime, Path]]:
    directory = settings.root / "logs/archive" / policy.name
    for parent in (settings.root / "logs", directory.parent, directory):
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ControlError(f"Unsafe log archive directory: {parent}")
    result = []
    if directory.exists():
        if directory.stat().st_mode & 0o077:
            raise ControlError(f"Log archive directory must be private (mode 0700): {directory}")
        pattern = re.compile(re.escape(Path(policy.path).name)
                             + r"\.(\d{8}T\d{12}Z)\.[A-Za-z0-9_-]+\.log(?:\.gz)?")
        for path in directory.iterdir():
            match = pattern.fullmatch(path.name)
            if match:
                if path.is_symlink() or not path.is_file():
                    raise ControlError(f"Unsafe log archive: {path}")
                stamp = datetime.strptime(match[1], "%Y%m%dT%H%M%S%fZ").replace(tzinfo=timezone.utc)
                result.append((stamp, path))
    return sorted(result, reverse=True)


def rotation_state(settings: Settings) -> dict:
    path = log_file(settings.root, "logs/.muckctl-rotation.json")
    if not path.exists():
        return {"version": 1, "files": {}}
    try:
        state = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise ControlError(f"Invalid log rotation state {path}: {error.msg}") from error
    if (not isinstance(state, dict) or set(state) != {"version", "files"}
            or type(state["version"]) is not int or state["version"] != 1
            or not isinstance(state["files"], dict)):
        raise ControlError(f"Invalid log rotation state: {path}")
    for record in state["files"].values():
        if (not isinstance(record, dict) or set(record) != {"path", "since", "pending"}
                or not isinstance(record["path"], str) or not isinstance(record["since"], str)
                or type(record["pending"]) is not bool):
            raise ControlError(f"Invalid log rotation state entry: {path}")
        if datetime.fromisoformat(record["since"]).tzinfo is None:
            raise ControlError(f"Log rotation state timestamps must include a timezone: {path}")
    return state


def save_rotation_state(settings: Settings, state: dict) -> None:
    target = log_file(settings.root, "logs/.muckctl-rotation.json")
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".rotation-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write((json.dumps(state, indent=2, sort_keys=True) + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def rotate_log(settings: Settings, policy: LogPolicy, path: Path, now: datetime) -> None:
    before = path.stat()
    directory = settings.root / "logs/archive" / policy.name
    prefix = path.name + "." + now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "."
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".rotation-log-", delete=False) as stream:
        replacement = Path(stream.name)
        archive = None
        moved = False
        try:
            if os.geteuid() == 0:
                os.fchown(stream.fileno(), before.st_uid, before.st_gid)
            os.fchmod(stream.fileno(), stat.S_IMODE(before.st_mode) & 0o777)
            current = log_file(settings.root, policy.path).stat()
            if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
                raise ControlError(f"Log changed identity during rotation: {path}")
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            fd, filename = tempfile.mkstemp(dir=directory, prefix=prefix, suffix=".log")
            archive = Path(filename)
            os.close(fd)
            print(f"Rotating {policy.name}: {path} -> {archive}")
            path.replace(archive)
            moved = True
            try:
                os.link(replacement, path)
            except FileExistsError:
                log_file(settings.root, policy.path).stat()
                print(f"{policy.name}: server recreated the log during rotation; preserving that replacement")
        finally:
            replacement.unlink(missing_ok=True)
            if archive is not None and not moved:
                archive.unlink(missing_ok=True)


def compress_log(path: Path) -> None:
    before = path.stat()
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".rotation-gzip-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with path.open("rb") as source, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
                shutil.copyfileobj(source, compressed)
            stream.flush()
            os.fsync(stream.fileno())
            after = path.stat()
            if ((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                raise ControlError(f"Archive changed during compression; original preserved: {path}")
            os.link(temporary, Path(str(path) + ".gz"))
            path.unlink()
        finally:
            temporary.unlink(missing_ok=True)


def rotate_logs(settings: Settings, names: list[str] | None = None, force: bool = False,
                dry_run: bool = False, automatic: bool = False, now: datetime | None = None) -> None:
    known = {policy.name for policy in settings.logs}
    if names and set(names) - known:
        raise ControlError("Unknown log policies: " + ", ".join(sorted(set(names) - known)))
    policies = [policy for policy in settings.logs if (names is None or policy.name in names) and policy.enabled]
    if not policies:
        if not automatic:
            print("No selected log rotation policies are enabled; configure [log:...] sections")
        return
    now = now or datetime.now().astimezone()
    state = rotation_state(settings)
    plans = []
    for policy in policies:
        path = log_file(settings.root, policy.path)
        archives = log_archives(settings, policy)
        record = state["files"].get(policy.name)
        if record and record["path"] != policy.path:
            raise ControlError(f"Log policy {policy.name} changed path; use a new policy name to keep archive histories separate")
        plans.append((policy, path, archives, record))
    running, opened = log_users(settings)
    planned_rotations = set()
    for policy, path, archives, record in plans:
        if not path.exists():
            print(f"{policy.name}: log is not present; checking existing archives only")
            continue
        info = path.stat()
        baseline = (datetime.fromisoformat(record["since"]) if record else
                    datetime.fromtimestamp(info.st_mtime, timezone.utc))
        if archives:
            baseline = max(baseline, archives[0][0])
        due = force or bool(record and record["pending"]) or (policy.max_size > 0 and info.st_size >= policy.max_size)
        due |= policy.interval == "startup" and automatic
        due |= policy.interval not in ("none", "startup") and log_period(now, policy.interval) > log_period(baseline, policy.interval)
        pending = False
        if info.st_size and due:
            if policy.mode == "offline" and (running or (info.st_dev, info.st_ino) in opened):
                print(f"{policy.name}: rotation deferred until offline; held-open log will not be renamed")
                pending = True
            elif dry_run:
                print(f"Would rotate {policy.name}: {path}")
                planned_rotations.add(policy.name)
                continue
            else:
                rotate_log(settings, policy, path, now)
                baseline = now
        elif not automatic:
            print(f"{policy.name}: {'empty' if not info.st_size else 'not due'}")
        state["files"][policy.name] = {"path": policy.path, "since": baseline.astimezone(timezone.utc).isoformat(),
                                      "pending": pending}
        if not dry_run:
            save_rotation_state(settings, state)
    _, opened = log_users(settings)
    for policy in policies:
        cutoff = retention_cutoff(now, policy.retention)
        for index, (stamp, archive) in enumerate(log_archives(settings, policy)):
            info = archive.stat()
            position = index + (policy.name in planned_rotations)
            expired = (cutoff is not None and stamp < cutoff) or (policy.keep > 0 and position >= policy.keep)
            if (info.st_dev, info.st_ino) in opened:
                if expired or (policy.compress and archive.suffix != ".gz"):
                    print(f"{policy.name}: archive maintenance deferred while open: {archive}")
                continue
            if expired:
                print(f"{'Would remove' if dry_run else 'Removing'} expired {policy.name} archive: {archive}")
                if not dry_run:
                    archive.unlink()
            elif policy.compress and archive.suffix != ".gz":
                print(f"{'Would compress' if dry_run else 'Compressing'} {policy.name} archive: {archive}")
                if not dry_run:
                    compress_log(archive)


def complete_length(path: Path) -> tuple[int, int]:
    """Return the last complete dump boundary and the total file size."""
    boundary = 0
    with path.open("rb") as stream:
        for line in stream:
            if line.rstrip(b"\r\n") == END:
                boundary = stream.tell()
        return boundary, stream.tell()


def require_dump(path: Path) -> None:
    boundary, size = complete_length(path)
    if not boundary or boundary != size:
        raise ControlError(f"Database is incomplete: {path}")


def recover(settings: Settings) -> None:
    panic = Path(str(settings.db_out) + ".PANIC")
    deltas = settings.root / "data/deltas-file"
    candidate = panic if panic.exists() else settings.db_out if settings.db_out.exists() else settings.db_in
    require_dump(candidate)
    delta_length = 0
    if deltas.exists() and candidate != panic:
        delta_length, size = complete_length(deltas)
        if size and not delta_length:
            raise ControlError(f"No complete delta dump in {deltas}; leaving all files untouched")
        if delta_length != size:
            print(f"Warning: preserving incomplete delta tail in {deltas}.incomplete", file=sys.stderr)
            shutil.copyfile(deltas, Path(str(deltas) + ".incomplete"))
    if candidate == settings.db_in and not delta_length:
        deltas.unlink(missing_ok=True)
        return
    settings.db_in.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.db_in.parent, prefix=".muckctl-db-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with candidate.open("rb") as original:
                shutil.copyfileobj(original, stream)
            if delta_length:
                with deltas.open("rb") as delta:
                    remaining = delta_length
                    while remaining:
                        block = delta.read(min(1024 * 1024, remaining))
                        if not block:
                            raise ControlError("Delta file changed during recovery")
                        stream.write(block)
                        remaining -= len(block)
            stream.flush()
            os.fsync(stream.fileno())
            if settings.db_in.exists():
                settings.db_old.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(settings.db_in, settings.db_old)
            os.replace(temporary, settings.db_in)
        finally:
            temporary.unlink(missing_ok=True)
    if candidate != settings.db_in:
        candidate.unlink()
    if candidate == panic:
        settings.db_out.unlink(missing_ok=True)
        macro_panic = settings.root / "muf/macros.PANIC"
        if macro_panic.exists():
            os.replace(macro_panic, settings.root / "muf/macros")
    deltas.unlink(missing_ok=True)


def snapshot(settings: Settings, destination: Path) -> Settings:
    if destination.exists():
        raise ControlError(f"Test directory already exists: {destination}; use restart or choose a new --test-dir")
    destination.mkdir(parents=True, mode=0o700)
    def fingerprint() -> dict[Path, tuple[int, int]]:
        paths = [settings.db_in, settings.db_out, Path(str(settings.db_out) + ".PANIC"),
                 settings.root / "data/deltas-file", settings.root / "muf/macros"]
        return {path: (stat.st_size, stat.st_mtime_ns) for path in paths
                if path.exists() for stat in [path.stat()]}

    before = fingerprint()
    for name in ("data", "muf"):
        shutil.copytree(settings.root / name, destination / name)
    for path in (settings.db_in, settings.db_out, settings.db_old, Path(str(settings.db_out) + ".PANIC")):
        relative = path.relative_to(settings.root)
        if path.exists() and relative.parts[0] not in ("data", "muf"):
            copied = destination / relative
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copied)
    if fingerprint() != before:
        raise ControlError(f"Live database or macros changed during copying; choose a new --test-dir and retry after @dump: {destination}")
    (destination / "logs").mkdir()
    for name in ("resolver", "localhost.crt", "localhost.key", "localhost.pem"):
        path = settings.root / name
        if path.exists():
            shutil.copyfile(path, destination / name)
            shutil.copymode(path, destination / name)
    # Copy the server too: a test must survive a later live binary replacement.
    shutil.copy2(settings.binary, destination / "netmuck")
    for name in ("muckctl.py", "restart", "backup"):
        shutil.copy2(Path(__file__).resolve().with_name(name), destination / name)
    result = replace(settings, root=destination, binary=destination / "netmuck",
                     db_in=destination / settings.db_in.relative_to(settings.root),
                     db_out=destination / "data/std-db.test",
                     db_old=destination / settings.db_old.relative_to(settings.root))
    if len({result.db_in, result.db_out, result.db_old}) != 3:
        raise ControlError("Test input and archive paths must differ from data/std-db.test")
    # Recovery happens only on the copied files, including the live .new/PANIC.
    recover(replace(result, db_out=destination / settings.db_out.relative_to(settings.root)))
    config = configparser.ConfigParser(interpolation=None)
    config["muck"] = {
        "game_dir": ".", "binary": "netmuck",
        "db_in": str(result.db_in.relative_to(destination)),
        "db_out": "data/std-db.test", "db_old": str(result.db_old.relative_to(destination)),
        "ports": " ".join(result.ports), "server_args": shlex.join(result.server_args),
        "backup_dir": str(result.backup_dir), "timeout": str(result.timeout),
        "backup_timeout": str(result.backup_timeout),
    }
    for policy in result.logs:
        config["log:" + policy.name] = {
            "path": policy.path, "enabled": str(policy.enabled).lower(),
            "interval": policy.interval, "retention": policy.retention,
            "max_size": str(policy.max_size), "keep": str(policy.keep),
            "compress": str(policy.compress).lower(), "mode": policy.mode,
        }
    with (destination / "muckctl.ini").open("w") as stream:
        config.write(stream)
    return result


def stop(settings: Settings) -> None:
    pid = running_pid(settings)
    request_id = uuid.uuid4().hex
    deadline = time.monotonic() + settings.timeout
    print(f"Requesting graceful shutdown: {request_id}")
    try:
        reply = control_request(settings, "shutdown", request_id)
    except ControlUnavailable:
        if pid is not None or log_users(settings)[0]:
            raise
        print("MUCK is stopped")
        return
    if reply.state != "completed":
        raise ControlError(f"Shutdown failed: {reply.detail}; request {request_id}. No restart or signal attempted.")
    wait_stopped(settings, reply.pid, deadline)
    require_dump(settings.db_out)
    if (settings.root / "data/deltas-file").exists():
        raise ControlError("Shutdown left pending deltas; no restart attempted")
    print("MUCK stopped cleanly")


def wait_stopped(settings: Settings, pid: int, deadline: float) -> None:
    while time.monotonic() < deadline:
        try:
            state = (Path("/proc") / str(pid) / "stat").read_text().rsplit(") ", 1)[1].split()[0]
        except FileNotFoundError:
            return
        if state == "Z":
            return
        time.sleep(0.1)
    raise ControlError(f"PID {pid} did not stop within {settings.timeout:g}s; no forced kill performed")


def emergency_stop(settings: Settings) -> None:
    pid = running_pid(settings)
    if pid is None:
        try:
            with control_connection(settings, settings.timeout) as (_, pid):
                pass
        except ControlUnavailable:
            running, _ = log_users(settings)
            if running:
                raise ControlError("Found a server without a verifiable PID file or control channel; no signal sent")
            print("MUCK is stopped")
            return
    print(f"Sending SIGTERM to {pid}; this server writes a PANIC dump (use in-game @shutdown for graceful shutdown)")
    os.kill(pid, signal.SIGTERM)
    wait_stopped(settings, pid, time.monotonic() + settings.timeout)
    print("MUCK stopped by emergency SIGTERM; inspect PANIC recovery files")


def start(settings: Settings) -> None:
    if running_pid(settings) is not None:
        raise ControlError("MUCK is already running")
    if not settings.binary.is_file() or not os.access(settings.binary, os.X_OK):
        raise ControlError(f"Server binary is not executable: {settings.binary}")
    sockets = []
    try:
        for port in settings.ports:
            listener = socket.socket()
            sockets.append(listener)
            listener.bind(("0.0.0.0", int(port.removeprefix("s"))))
    finally:
        for listener in sockets:
            listener.close()
    recover(settings)
    (settings.root / "logs").mkdir(exist_ok=True)
    rotate_logs(settings, automatic=True)
    (settings.root / "netmuck.pid").unlink(missing_ok=True)
    command = [str(settings.binary), *settings.server_args, "--", str(settings.db_in), str(settings.db_out), *settings.ports]
    print("Launching:", shlex.join(command))
    with (settings.root / "logs/stdouterr.log").open("ab") as log:
        child = subprocess.Popen(command, cwd=settings.root, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=log, start_new_session=True)
    deadline = time.monotonic() + settings.timeout
    while time.monotonic() < deadline:
        status = child.poll()
        pid = running_pid(settings)
        if pid is not None:
            ready = True
            for port in settings.ports:
                try:
                    with socket.create_connection(("127.0.0.1", int(port.removeprefix("s"))), timeout=0.2):
                        pass
                except OSError:
                    ready = False
                    break
            if ready:
                try:
                    reply = control_request(settings, "status", timeout=min(0.2, max(0.001, deadline - time.monotonic())))
                except (ControlUnavailable, ControlTimeout):
                    time.sleep(0.1)
                    continue
                if reply.state != "completed":
                    raise ControlError(f"Server control channel is not ready: {reply.detail}")
                with (settings.root / "logs/restarts").open("a") as log:
                    log.write(f"{datetime.now().astimezone().isoformat()} PID {pid}\n")
                print(f"MUCK running: PID {pid}, directory {settings.root}")
                return
        if status is not None and status != 0:
            raise ControlError(f"Server exited ({status}); inspect {settings.root / 'logs'}")
        time.sleep(0.1)
    raise ControlError(f"Startup unconfirmed after {settings.timeout:g}s; inspect {settings.root / 'logs'} and run status before retrying")


def backup_digest(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        digest.update(block)
    return digest.hexdigest()


def backup_exclusions(root: Path) -> tuple[bytes, ...]:
    path = root / "data/backup-excludes"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return ()
    except OSError as error:
        raise ControlError(f"Cannot open backup exclusions {path}: {error}") from error
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise ControlError(f"Backup exclusions must be a regular file of at most 64 KiB: {path}")
        data = stream.read(65537)
    if len(data) > 65536:
        raise ControlError(f"Backup exclusions exceed 64 KiB: {path}")
    patterns = []
    path_max = os.pathconf(root, "PC_PATH_MAX")
    for line in data.split(b"\n"):
        line = line.removesuffix(b"\r")
        if not line or line.startswith(b"#"):
            continue
        if (len(line) >= path_max or b"\0" in line or not line.startswith(b"data/")
                or b".." in line or len(patterns) == 256):
            raise ControlError(f"Invalid backup exclusion in {path}")
        patterns.append(line)
    return tuple(patterns)


def backup_members(root: Path, paths: set[Path], patterns: tuple[bytes, ...] = (),
                   protected: frozenset[Path] = frozenset()) -> dict[str, Path]:
    members = {}
    fnmatch = None
    if patterns:
        fnmatch = ctypes.CDLL(None).fnmatch
        fnmatch.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        fnmatch.restype = ctypes.c_int
    def collect(path: Path) -> None:
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        if not stat.S_ISDIR(info.st_mode) and path not in protected and fnmatch is not None:
            for pattern in patterns:
                matched = fnmatch(pattern, os.fsencode(name), 1)  # FNM_PATHNAME on Linux
                if matched == 0:
                    return
                if matched != 1:  # FNM_NOMATCH
                    raise ControlError(f"Cannot match backup exclusion against {path}: {matched}")
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            raise ControlError(f"Backup refuses special files: {path}")
        if name in members:
            return
        members[name] = path
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(path.iterdir()):
                collect(child)
    for path in sorted(paths):
        if path.exists() or path.is_symlink():
            collect(path)
    regular = {path for path in members.values() if stat.S_ISREG(path.lstat().st_mode)}
    for path in members.values():
        if not path.is_symlink():
            continue
        link = os.readlink(path)
        if Path(link).is_absolute():
            raise ControlError(f"Backup refuses absolute symlink: {path} -> {link}")
        depth = len(path.parent.relative_to(root).parts)
        for part in Path(link).parts:
            depth += -1 if part == ".." else 1
            if depth < 0:
                raise ControlError(f"Backup refuses escaping symlink: {path} -> {link}")
        try:
            resolved = path.resolve(strict=True)
        except (OSError, RuntimeError) as error:
            raise ControlError(f"Backup refuses broken or cyclic symlink: {path}: {error}") from error
        if resolved not in regular:
            raise ControlError(f"Backup refuses symlink target not included as a regular file: {path} -> {link}")
    return members


def verify_backup(path: Path, expected: dict[str, tuple[str, int, str]]) -> None:
    seen = set()
    with bz2.open(path, "rb") as compressed, tarfile.open(fileobj=compressed, mode="r|") as archive:
        for member in archive:
            if member.name in seen or member.name not in expected:
                raise ControlError(f"Unexpected or duplicate backup member: {member.name}")
            seen.add(member.name)
            kind, size, value = expected[member.name]
            if kind == "directory":
                if not member.isdir():
                    raise ControlError(f"Backup directory mismatch: {member.name}")
            elif kind == "symlink":
                if not member.issym() or member.linkname != value:
                    raise ControlError(f"Backup symlink mismatch: {member.name}")
            else:
                if not member.isfile() or member.size != size:
                    raise ControlError(f"Backup file mismatch: {member.name}")
                stream = archive.extractfile(member)
                if stream is None:
                    raise ControlError(f"Unreadable backup member: {member.name}")
                with stream:
                    if backup_digest(stream) != value:
                        raise ControlError(f"Backup checksum mismatch: {member.name}")
        while compressed.read(1024 * 1024):
            pass
    if seen != expected.keys():
        raise ControlError("Backup is missing expected members")


def backup(settings: Settings, label: str, resume: str | None = None) -> Path:
    if label and not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise ControlError("Backup label may contain only letters, digits, underscores and hyphens")
    if resume is not None and not re.fullmatch(r"[0-9a-f]{32}", resume):
        raise ControlError("Backup request ID must be 32 lowercase hexadecimal characters")
    if any(settings.backup_dir.is_relative_to(settings.root / name) for name in ("data", "muf", "run")):
        raise ControlError("Backup directory cannot be inside data, muf or run")
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    request_id = resume if resume is not None else uuid.uuid4().hex
    stage = None
    source = settings.root
    offline_patterns: tuple[bytes, ...] = ()
    protected: frozenset[Path] = frozenset()
    if resume is not None:
        print(f"Resuming backup archive from snapshot: {request_id}")
    else:
        print(f"Requesting backup snapshot: {request_id}")
    try:
        reply = control_request(settings, "query" if resume is not None else "backup-filtered",
                                request_id, timeout=settings.backup_timeout)
    except ControlTimeout as error:
        raise ControlTimeout(
            f"{error} Once status confirms snapshot-ready, use backup --resume {request_id}; "
            "no new checkpoint is needed.") from error
    except ControlUnavailable as error:
        if resume is not None:
            raise ControlError(f"Cannot confirm backup snapshot {request_id}: control channel unavailable; "
                               "no archive or new checkpoint requested") from error
        if running_pid(settings) is not None or log_users(settings)[0]:
            raise
        require_dump(settings.db_in)
        offline_patterns = backup_exclusions(settings.root)
        protected = frozenset((settings.db_in, settings.db_out, settings.db_old,
                               Path(str(settings.db_out) + ".PANIC"),
                               settings.root / "data/deltas-file", settings.root / "data/parmfile.cfg",
                               settings.root / "data/backup-excludes"))
    else:
        if resume is None and reply.state == "failed" and reply.detail == "unsupported-command":
            raise ControlError("Server does not support filtered backup snapshots; "
                               "upgrade the server before requesting a live backup")
        if reply.verb not in ("backup", "backup-filtered") or reply.state != "completed" or reply.detail != "snapshot-ready":
            raise ControlError(f"Backup snapshot is not confirmed ready: "
                               f"{reply.verb} {reply.state} {reply.detail}; request {request_id}. "
                               f"Inspect run/backup-{request_id} and server logs")
        stage = control_runtime(settings) / ("backup-" + request_id)
        try:
            info = stage.lstat()
        except FileNotFoundError as error:
            raise ControlError(f"Backup snapshot is missing (already archived or removed): {stage}; "
                               "no new checkpoint requested") from error
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ControlError(f"Unsafe backup staging directory: {stage}")
        source = stage / "files"
        staged = backup_members(stage, {source, stage / "database.db"})
        required = ("database.db", "files", "files/data", "files/muf",
                    "files/data/parmfile.cfg", "files/muf/macros")
        if any(name not in staged for name in required) or not all(
                staged[name].is_dir() for name in ("files", "files/data", "files/muf")) or not all(
                staged[name].is_file() for name in ("database.db", "files/data/parmfile.cfg", "files/muf/macros")):
            raise ControlError(f"Incomplete backup snapshot: {stage}")
        require_dump(stage / "database.db")
        for database in (settings.db_in, settings.db_out, settings.db_old):
            copied = source / database.relative_to(settings.root)
            copied.unlink(missing_ok=True)
        copied = source / settings.db_in.relative_to(settings.root)
        copied.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.link(stage / "database.db", copied, follow_symlinks=False)
        for relative in (Path(str(settings.db_out.relative_to(settings.root)) + ".PANIC"),
                         Path("data/deltas-file"), Path("data/deltas-file.incomplete"), Path("muf/macros.PANIC")):
            (source / relative).unlink(missing_ok=True)
        for name in ("muckctl.py", "muckctl.ini", "restart", "backup"):
            original = settings.root / name
            if original.exists() or original.is_symlink():
                backup_members(settings.root, {original})
                shutil.copyfile(original, source / name)
        print(f"Snapshot ready: {stage}; compressing with the MUCK running")
    stamp = datetime.now().strftime("%Y_%m_%d-%H%M%S-%f")
    target = settings.backup_dir / f"{settings.root.name}-{stamp}{'-' + label if label else ''}.tar.bz2"
    paths = {source / path.relative_to(settings.root) for path in
             (settings.db_in, settings.db_out, settings.db_old, Path(str(settings.db_out) + ".PANIC"))}
    paths.update(source / name for name in ("data", "muf", "muckctl.py", "muckctl.ini", "restart", "backup"))
    members = backup_members(source, paths, offline_patterns, protected)
    expected = {}
    for name, path in members.items():
        if path.is_symlink():
            expected[name] = ("symlink", 0, os.readlink(path))
        elif path.is_dir():
            expected[name] = ("directory", 0, "")
        else:
            with path.open("rb") as stream:
                expected[name] = ("file", os.fstat(stream.fileno()).st_size, backup_digest(stream))
    with tempfile.NamedTemporaryFile(dir=settings.backup_dir, prefix=".muckctl-backup-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with tarfile.open(temporary, "w:bz2", dereference=True) as archive:
            for name, path in sorted(members.items()):
                # Preserve symbolic links, but keep regular hard-linked files independent.
                archive.dereference = not path.is_symlink()
                archive.add(path, arcname=name, recursive=False)
        try:
            verify_backup(temporary, expected)
        except (EOFError, OSError, tarfile.TarError) as error:
            raise ControlError(f"Backup verification failed for {temporary}: {error}") from error
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(temporary, target)
        try:
            directory = os.open(settings.backup_dir, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            target.unlink()
            raise
    except (OSError, ControlError, tarfile.TarError):
        if stage is not None:
            print(f"Backup failed; snapshot retained for inspection: {stage}", file=sys.stderr)
        raise
    finally:
        temporary.unlink(missing_ok=True)
    if stage is not None:
        try:
            shutil.rmtree(stage)
        except OSError as error:
            raise ControlError(f"Backup published at {target}, but staging cleanup failed: {stage}: {error}") from error
    print(f"Backup complete: {target}")
    return target


def password_field(stream: BinaryIO, username: str) -> tuple[int, int, bytes]:
    """Validate a full Foxen5 dump and locate one player's password record."""
    def line() -> bytes:
        value = stream.readline()
        if not value.endswith(b"\n"):
            raise ControlError("Incomplete Foxen5 database record")
        return value[:-1].removesuffix(b"\r")

    def integer() -> int:
        value = line()
        if not re.fullmatch(rb"-?\d+", value):
            raise ControlError("Invalid integer in Foxen5 database")
        return int(value)

    if line() != b"***Foxen5 TinyMUCK DUMP Format***":
        raise ControlError("Password reset supports full Foxen5 dumps only")
    count, flags = integer(), integer()
    if count < 0 or flags not in (0, 1, 2, 3):
        raise ControlError("Invalid Foxen5 header")
    if flags & 1:
        parameters = integer()
        if parameters < 0:
            raise ControlError("Invalid Foxen5 parameter count")
        for _ in range(parameters):
            line()
    if flags & 2:
        for _ in range(4096):
            line()
    seen = set()
    matches = []
    target = username.encode("utf-8").lower()
    while True:
        marker = line()
        if marker == END:
            break
        if not re.fullmatch(rb"#\d+", marker):
            raise ControlError("Invalid Foxen5 object record or appended delta section")
        ref = int(marker[1:])
        if ref >= count or ref in seen:
            raise ControlError("Invalid or duplicate Foxen5 object dbref")
        seen.add(ref)
        name = line()
        for _ in range(3):
            integer()
        kind = integer() & 7
        for _ in range(4):
            integer()
        if line() != b"*Props*":
            raise ControlError("Unsupported Foxen5 property section")
        while line() != b"*End*":
            pass
        if kind == 3:
            for _ in range(3):
                integer()
            begin = stream.tell()
            password = stream.readline()
            if not password.endswith(b"\n"):
                raise ControlError("Incomplete player password record")
            if name.lower() == target:
                matches.append((begin, stream.tell(), b"\r\n" if password.endswith(b"\r\n") else b"\n"))
        elif kind in (0, 1, 4, 6):
            for _ in range({0: 3, 1: 4, 4: 1, 6: 0}[kind]):
                integer()
        elif kind == 2:
            destinations = integer()
            if destinations < 0:
                raise ControlError("Invalid exit destination count")
            for _ in range(destinations + 1):
                integer()
        else:
            raise ControlError("Unsupported Foxen5 object type")
    if len(seen) != count or stream.read(1):
        raise ControlError("Database has missing objects or appended data/deltas")
    if len(matches) != 1:
        raise ControlError("Player name not found or not unique in database")
    return matches[0]


def canonical_password_hash(hashed: bytes) -> bool:
    return bool(re.fullmatch(rb"\$2[aby]\$1[0-2]\$[./A-Za-z0-9]{53}", hashed)
                and hashed[28] in b".Oeu" and hashed[59] in b".CGKOSWaeimquy26")


def hash_password(password: str) -> bytes:
    library_name = ctypes.util.find_library("crypt")
    if library_name is None:
        raise ControlError("libcrypt is required for bcrypt password hashing")
    library = ctypes.CDLL(library_name)
    try:
        gensalt, crypt = library.crypt_gensalt, library.crypt
    except AttributeError as error:
        raise ControlError("libcrypt lacks the required bcrypt functions") from error
    gensalt.argtypes = [ctypes.c_char_p, ctypes.c_ulong, ctypes.c_char_p, ctypes.c_int]
    gensalt.restype = ctypes.c_char_p
    crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    crypt.restype = ctypes.c_char_p
    salt = gensalt(b"$2b$", 12, os.urandom(16), 16)
    if not salt:
        raise ControlError("libcrypt could not generate a bcrypt salt")
    hashed = crypt(password.encode("ascii"), salt)
    if not hashed or not canonical_password_hash(hashed):
        raise ControlError("libcrypt could not generate a canonical bcrypt hash")
    return hashed


def reset_safe(settings: Settings) -> None:
    if running_pid(settings) is not None:
        raise ControlError("Password reset requires an offline MUCK")
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if os.geteuid() != 0 and proc.stat().st_uid != os.geteuid():
                continue
            command = (proc / "cmdline").read_bytes().split(b"\0")
            if (not command[0] or (os.fsencode(settings.binary) not in command
                                  and Path(os.fsdecode(command[0])).name != settings.binary.name)):
                continue
            if (proc / "cwd").resolve(strict=True) == settings.root:
                raise ControlError(f"Password reset requires an offline MUCK; found server process {proc.name}")
        except FileNotFoundError:
            continue
    for path in (settings.root / "data/deltas-file", settings.db_out, Path(str(settings.db_out) + ".PANIC")):
        if path.exists():
            raise ControlError(f"Password reset refuses pending dumps/deltas, even empty files: {path}")


def password_reset(settings: Settings, username: str, dry_run: bool = False) -> None:
    if not username or any(ord(char) < 32 or ord(char) == 127 for char in username):
        raise ControlError("Supply a nonempty player name without control characters")
    reset_safe(settings)
    with settings.db_in.open("rb") as original:
        before = os.fstat(original.fileno())
        if os.geteuid() != 0 and before.st_uid != os.geteuid():
            raise ControlError("Run password reset as the database owner or root")
        begin, end, newline = password_field(original, username)
        if dry_run:
            print(f"Password reset preflight passed: {username}, database {settings.db_in}")
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("New password: ")
                confirmation = getpass.getpass("Confirm password: ")
        except (getpass.GetPassWarning, EOFError, KeyboardInterrupt) as error:
            raise ControlError("Password entry canceled or a hidden-input terminal is unavailable") from error
        if password != confirmation:
            raise ControlError("Passwords do not match; database unchanged")
        if not re.fullmatch(r"[!-~]{1,72}", password):
            raise ControlError("Password must be 1-72 printable ASCII characters without spaces")
        hashed = hash_password(password)
        del password, confirmation
        reset_safe(settings)

        def unchanged() -> None:
            def identity(stat: os.stat_result) -> tuple[int, int, int, int, int]:
                return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
            if identity(os.fstat(original.fileno())) != identity(before) or identity(settings.db_in.stat()) != identity(before):
                raise ControlError("Database changed during password reset; refusing replacement")

        unchanged()
        with tempfile.NamedTemporaryFile(dir=settings.db_in.parent, prefix=".muckctl-password-backup-", delete=False) as backup_stream:
            backup_temporary = Path(backup_stream.name)
            backup_path = settings.db_in.with_name(settings.db_in.name + ".password-reset-" + backup_temporary.name.removeprefix(".muckctl-password-backup-") + ".bak")
            try:
                if os.geteuid() == 0:
                    os.fchown(backup_stream.fileno(), before.st_uid, before.st_gid)
                original.seek(0)
                shutil.copyfileobj(original, backup_stream)
                backup_stream.flush()
                os.fsync(backup_stream.fileno())
                unchanged()
                os.link(backup_temporary, backup_path)
            finally:
                backup_temporary.unlink(missing_ok=True)
        with tempfile.NamedTemporaryFile(dir=settings.db_in.parent, prefix=".muckctl-password-", delete=False) as output:
            temporary = Path(output.name)
            try:
                if os.geteuid() == 0:
                    os.fchown(output.fileno(), before.st_uid, before.st_gid)
                original.seek(0)
                remaining = begin
                while remaining:
                    block = original.read(min(1024 * 1024, remaining))
                    if not block:
                        raise ControlError("Database changed during password reset")
                    output.write(block)
                    remaining -= len(block)
                output.write(hashed + newline)
                original.seek(end)
                shutil.copyfileobj(original, output)
                output.flush()
                os.fsync(output.fileno())
                unchanged()
                reset_safe(settings)
                os.replace(temporary, settings.db_in)
            finally:
                temporary.unlink(missing_ok=True)
    print(f"Password reset for {username}; private backup: {backup_path}")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if (args.command in ("password-reset", "control-status")) != (args.argument is not None):
            raise ControlError("Supply a player name for password-reset or a request ID for control-status only")
        if args.command != "rotate-logs" and (args.logs is not None or args.force):
            raise ControlError("--log and --force are only supported by rotate-logs")
        if args.resume is not None:
            if args.command != "backup":
                raise ControlError("--resume is only supported by backup")
            if not re.fullmatch(r"[0-9a-f]{32}", args.resume):
                raise ControlError("Backup request ID must be 32 lowercase hexadecimal characters")
        os.umask(0o077)
        live, test_root = settings(args)
        current = live
        if args.test and args.command != "start":
            test_args = parser().parse_args([args.command, "--config", str(test_root / "muckctl.ini")])
            current, _ = settings(test_args)
            current = replace(current, timeout=live.timeout, backup_timeout=live.backup_timeout,
                              backup_dir=live.backup_dir)
            if args.ports is not None:
                current = replace(current, ports=live.ports)
            if args.server_arg is not None:
                current = replace(current, server_args=live.server_args)
        if args.dry_run and args.command not in ("password-reset", "rotate-logs"):
            plan_root = test_root if args.test else current.root
            plan_input = plan_root / current.db_in.relative_to(current.root)
            plan_output = plan_root / "data/std-db.test" if args.test else current.db_out
            print(f"{args.command}: directory={test_root if args.test else current.root}, "
                  f"input={plan_input}, output={plan_output}, "
                  f"ports={' '.join(current.ports)}")
            if args.command == "backup":
                print(f"snapshot wait={current.backup_timeout:g}s, resume={args.resume or 'new snapshot'}")
            return 0
        if args.test and args.command == "start":
            with locked(live.root):
                current = snapshot(live, test_root)
        with locked(current.root):
            if args.command == "rotate-logs":
                rotate_logs(current, args.logs, args.force, args.dry_run)
                return 0
            if args.command == "password-reset":
                password_reset(current, args.argument, args.dry_run)
                return 0
            if args.command == "control-status":
                reply = shutdown_receipt(current, args.argument) or control_request(current, "query", args.argument)
                print(f"{reply.request_id}: {reply.verb} {reply.state}, PID {reply.pid}, {reply.detail}")
                return 1 if reply.state == "failed" else 0
            if args.command == "status":
                pid = running_pid(current)
                try:
                    reply = control_request(current, "status")
                except ControlUnavailable:
                    if pid is not None or log_users(current)[0]:
                        raise
                    print("MUCK is stopped")
                    return 1
                if reply.state != "completed":
                    raise ControlError(f"Server status failed: {reply.detail}")
                print(f"MUCK running: PID {reply.pid}, {reply.detail}")
                return 0
            if args.command == "emergency-stop":
                emergency_stop(current)
            if args.command in ("stop", "restart"):
                stop(current)
            if args.command in ("start", "restart"):
                start(current)
            if args.command == "backup":
                backup(current, args.label, resume=args.resume)
        return 0
    except (ControlError, OSError, ValueError, configparser.Error, tarfile.TarError) as error:
        print(f"muckctl: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
