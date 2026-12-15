#!/usr/bin/env python3
"""Control a TinyMUCK instance using local INI defaults and CLI overrides."""

import argparse
import configparser
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
import fcntl
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Iterator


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
}


class ControlError(Exception):
    """An actionable control-command failure."""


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


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("command", choices=("start", "restart", "stop", "status", "backup"))
    result.add_argument("--config", type=Path, default=Path(__file__).resolve().with_name("muckctl.ini"))
    for name in ("game-dir", "binary", "db-in", "db-out", "db-old", "backup-dir", "test-dir"):
        result.add_argument("--" + name)
    result.add_argument("--ports", nargs="+", help="listener ports, e.g. 4201 s4202")
    result.add_argument("--server-arg", action="append", help="use --server-arg=-wizonly")
    result.add_argument("--timeout", type=float)
    result.add_argument("--test", action="store_true", help="operate in an isolated test directory")
    result.add_argument("--dry-run", action="store_true", help="print the plan without writing or launching")
    result.add_argument("--label", default="", help="optional backup filename label")
    return result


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
    if config.sections() != ["muck"]:
        raise ControlError("Configuration must contain exactly one [muck] section")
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
    if any(arg not in ("-wizonly", "-nosanity", "-sanfix", "-decompress") for arg in server_args):
        raise ControlError("Allowed server arguments: -wizonly, -nosanity, -sanfix, -decompress")
    timeout = float(values["timeout"])
    if not 0 < timeout <= 3600:
        raise ControlError("Timeout must be greater than zero and at most 3600 seconds")
    paths = [local_path(root, values[key]) for key in ("db_in", "db_out", "db_old")]
    if len(set(paths)) != 3:
        raise ControlError("Input, output and old database paths must be distinct")
    if any(path == root / "data/deltas-file" for path in paths):
        raise ControlError("Database paths cannot use data/deltas-file")
    if args.test and args.db_out is not None:
        raise ControlError("Test output is fixed at data/std-db.test; do not supply --db-out")
    result = Settings(root, (root / values["binary"]).resolve(), *paths, ports, server_args,
                      (root / values["backup_dir"]).resolve(), timeout, args.test)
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
    proc = Path("/proc") / str(pid)
    try:
        if (proc / "stat").read_text().split(") ", 1)[1].split()[0] == "Z":
            return None
        cwd = (proc / "cwd").resolve(strict=True)
        executable = (proc / "exe").resolve(strict=True)
        command = (proc / "cmdline").read_bytes().split(b"\0")
    except FileNotFoundError:
        if proc.exists():
            raise ControlError(f"Cannot verify live PID {pid}; refusing to treat it as stopped")
        return None
    # In-game @restart execs the wrapper without changing the saved server PID.
    if pid == os.getpid() and cwd == settings.root and os.fsencode(Path(__file__).resolve()) in command and b"restart" in command:
        return None
    if cwd != settings.root or (executable != settings.binary and os.fsencode(settings.binary) not in command):
        raise ControlError(f"PID {pid} does not belong to this MUCK; refusing to signal or overwrite it")
    return pid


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
    }
    with (destination / "muckctl.ini").open("w") as stream:
        config.write(stream)
    return result


def stop(settings: Settings) -> None:
    pid = running_pid(settings)
    if pid is None:
        print("MUCK is stopped")
        return
    print(f"Sending SIGTERM to {pid}; this server writes a PANIC dump (use in-game @shutdown for graceful shutdown)")
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + settings.timeout
    while time.monotonic() < deadline:
        if running_pid(settings) is None:
            print("MUCK stopped")
            return
        time.sleep(0.1)
    raise ControlError(f"PID {pid} did not stop within {settings.timeout:g}s; no forced kill performed")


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
                with (settings.root / "logs/restarts").open("a") as log:
                    log.write(f"{datetime.now().astimezone().isoformat()} PID {pid}\n")
                print(f"MUCK running: PID {pid}, directory {settings.root}")
                return
        if status is not None and status != 0:
            raise ControlError(f"Server exited ({status}); inspect {settings.root / 'logs'}")
        time.sleep(0.1)
    raise ControlError(f"Startup unconfirmed after {settings.timeout:g}s; inspect {settings.root / 'logs'} and run status before retrying")


def backup(settings: Settings, label: str) -> Path:
    if label and not re.fullmatch(r"[A-Za-z0-9_-]+", label):
        raise ControlError("Backup label may contain only letters, digits, underscores and hyphens")
    if running_pid(settings) is not None:
        print("Warning: live backup is not an atomic snapshot; use in-game @dump first or stop the server", file=sys.stderr)
    require_dump(settings.db_in)
    if any(settings.backup_dir.is_relative_to(settings.root / name) for name in ("data", "muf")):
        raise ControlError("Backup directory cannot be inside data or muf")
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y_%m_%d-%H%M%S-%f")
    target = settings.backup_dir / f"{settings.root.name}-{stamp}{'-' + label if label else ''}.tar.bz2"
    paths = {settings.db_in, settings.db_out, settings.db_old, Path(str(settings.db_out) + ".PANIC")}
    paths.update(settings.root / name for name in ("data", "muf", "muckctl.py", "muckctl.ini", "restart", "backup"))
    with tempfile.NamedTemporaryFile(dir=settings.backup_dir, prefix=".muckctl-backup-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with tarfile.open(temporary, "w:bz2", dereference=True) as archive:
            for path in sorted(paths):
                if path.exists() and not any(parent in paths for parent in path.parents):
                    archive.add(path, arcname=str(path.relative_to(settings.root)))
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Backup complete: {target}")
    return target


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        os.umask(0o077)
        live, test_root = settings(args)
        current = live
        if args.test and args.command != "start":
            test_args = parser().parse_args([args.command, "--config", str(test_root / "muckctl.ini")])
            current, _ = settings(test_args)
            current = replace(current, timeout=live.timeout, backup_dir=live.backup_dir)
            if args.ports is not None:
                current = replace(current, ports=live.ports)
            if args.server_arg is not None:
                current = replace(current, server_args=live.server_args)
        if args.dry_run:
            plan_root = test_root if args.test else current.root
            plan_input = plan_root / current.db_in.relative_to(current.root)
            plan_output = plan_root / "data/std-db.test" if args.test else current.db_out
            print(f"{args.command}: directory={test_root if args.test else current.root}, "
                  f"input={plan_input}, output={plan_output}, "
                  f"ports={' '.join(current.ports)}")
            return 0
        if args.test and args.command == "start":
            with locked(live.root):
                current = snapshot(live, test_root)
        with locked(current.root):
            if args.command == "status":
                pid = running_pid(current)
                print(f"MUCK running: PID {pid}" if pid else "MUCK is stopped")
                return 0 if pid else 1
            if args.command in ("stop", "restart"):
                stop(current)
            if args.command in ("start", "restart"):
                start(current)
            if args.command == "backup":
                backup(current, args.label)
        return 0
    except (ControlError, OSError, ValueError, configparser.Error, tarfile.TarError) as error:
        print(f"muckctl: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
