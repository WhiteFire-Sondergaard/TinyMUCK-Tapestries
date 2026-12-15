import contextlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gzip
import importlib.util
import io
import os
from pathlib import Path
import socket
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "base/muckctl.py"
SPEC = importlib.util.spec_from_file_location("muckctl", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
ctl = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ctl
SPEC.loader.exec_module(ctl)

DUMP = b"database\n***END OF DUMP***\n"
DELTA = b"delta\n***END OF DUMP***\n"
FAKE_SERVER = """#!/usr/bin/env python3
from pathlib import Path
import select
import signal
import shutil
import socket
import sys
import os
import time

args = sys.argv[sys.argv.index("--") + 1:]
output = Path(args[1])
listeners = []
for port in args[2:]:
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", int(port.removeprefix("s"))))
    listener.listen()
    listeners.append(listener)
def stop(signum, frame):
    Path(str(output) + ".PANIC").write_bytes(b"saved\\n***END OF DUMP***\\n")
    Path("muf/macros.PANIC").write_text("saved macros")
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
Path("run").mkdir(mode=0o700, exist_ok=True)
control = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
Path("run/control.sock").unlink(missing_ok=True)
control.bind("run/control.sock")
Path("run/control.sock").chmod(0o600)
control.listen()
history = {}
def answer(connection, request, verb, state, detail="ok"):
    packet = f"MUCKCTL 1 {request} {verb} {state} pid={os.getpid()} {detail}\\n"
    if verb in ("backup", "backup-filtered") and state in ("completed", "failed"):
        history[request] = (verb, state, detail)
    try:
        connection.send(packet.encode())
    except (BrokenPipeError, ConnectionResetError):
        print(f"control reply delivery failed for {request}", file=sys.stderr)
    return packet
output.write_bytes(b"checkpoint\\n***END OF DUMP***\\n")
Path("netmuck.pid").write_text(str(os.getpid()))
while True:
    for listener in select.select([*listeners, control], [], [], 0.1)[0]:
        connection, _ = listener.accept()
        with connection:
            if listener is not control:
                continue
            magic, version, request, verb = connection.recv(256).decode().split()
            if verb == "status":
                answer(connection, request, verb, "completed", "ready capabilities=status,shutdown,backup,query")
            elif verb in ("backup", "backup-filtered"):
                answer(connection, request, verb, "accepted")
                answer(connection, request, verb, "running")
                if Path("backup-delay").exists():
                    time.sleep(float(Path("backup-delay").read_text()))
                stage = Path("run/backup-" + request)
                stage.mkdir(mode=0o700)
                (stage / "files").mkdir(mode=0o700)
                for name in ("data", "muf"):
                    shutil.copytree(name, stage / "files" / name, symlinks=True)
                (stage / "files/data/parmfile.cfg").write_text("backup_warning=yes\\n")
                shutil.copyfile(output, stage / "database.db")
                answer(connection, request, verb, "completed", "snapshot-ready")
            elif verb == "query" and request in history:
                answer(connection, request, *history[request])
            elif verb == "shutdown":
                answer(connection, request, verb, "accepted")
                output.write_bytes(b"saved\\n***END OF DUMP***\\n")
                Path("muf/macros").write_text("saved macros")
                Path("data/deltas-file").unlink(missing_ok=True)
                packet = f"MUCKCTL 1 {request} shutdown completed pid={os.getpid()} ok\\n"
                Path("run/control.shutdown").write_text(packet)
                Path("run/control.shutdown").chmod(0o600)
                connection.send(packet.encode())
                Path("run/control.sock").unlink()
                sys.exit(0)
            else:
                answer(connection, request, verb, "failed", "unknown-request")
"""


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return str(listener.getsockname()[1])


def foxen_dump(compressed=False):
    lines = [b"***Foxen5 TinyMUCK DUMP Format***", b"6",
             b"3" if compressed else b"1", b"1", b"player_start=#0"]
    if compressed:
        lines.extend([b"#1"] * 4096)
    for ref, kind, name in ((5, 6, b"Garbage"), (4, 4, b"#1"), (3, 2, b"Exit"),
                            (2, 1, b"Thing"), (1, 3, b"SeedWizard"), (0, 0, b"Room")):
        lines.extend([f"#{ref}".encode(), name, b"-1", b"-1", b"-1", str(kind).encode(),
                      b"0", b"0", b"0", b"0", b"*Props*", b"note:2:opaque\x80#1", b"*End*"])
        lines.extend({0: [b"-1", b"-1", b"1"], 1: [b"0", b"-1", b"1", b"0"],
                      2: [b"2", b"0", b"1", b"1"], 3: [b"0", b"-1", b"0", b"!"],
                      4: [b"1"], 6: []}[kind])
    return b"\n".join([*lines, ctl.END]) + b"\n"


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "game"
        (self.root / "data").mkdir(parents=True)
        (self.root / "muf").mkdir()
        (self.root / "data/std-db.db").write_bytes(DUMP)
        (self.root / "muf/macros").write_text("original macros")
        self.binary = self.root / "netmuck"
        self.binary.write_text(FAKE_SERVER)
        self.binary.chmod(0o700)
        self.config = self.root / "muckctl.ini"
        self.config.write_text("[muck]\nports = 4201\n")
        self.settings = ctl.settings(ctl.parser().parse_args(["start", "--config", str(self.config)]))[0]

    def command(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return ctl.main([*args, "--config", str(self.config)])

    def configure_rotation(self, sections):
        (self.root / "logs").mkdir(exist_ok=True)
        self.config.write_text("[muck]\nports = 4201\n" + sections)
        return ctl.settings(ctl.parser().parse_args(["rotate-logs", "--config", str(self.config)]))[0]

    def archive(self, name, basename, when, content=b"old archive"):
        directory = self.root / "logs/archive" / name
        directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        stamp = when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = directory / f"{basename}.{stamp}.test.log"
        path.write_bytes(content)
        return path

    def launch(self, settings):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "start", "--config", str(self.config),
             "--ports", *settings.ports, "--timeout", str(settings.timeout)],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_calendar_rotation_tracks_period_not_live_file_mtime(self):
        settings = self.configure_rotation(
            "[log:commands]\npath = logs/commands\ninterval = daily\nretention = 3months\n")
        log = self.root / "logs/commands"
        log.write_bytes(b"first day")
        first = datetime(2026, 12, 15, 12).astimezone()
        yesterday = first - timedelta(days=1)
        os.utime(log, (yesterday.timestamp(), yesterday.timestamp()))
        ctl.rotate_logs(settings, now=first)
        archives = ctl.log_archives(settings, settings.logs[0])
        self.assertEqual(len(archives), 1)
        self.assertEqual(archives[0][1].read_bytes(), b"first day")
        self.assertEqual(log.read_bytes(), b"")
        log.write_bytes(b"second day")
        tomorrow = first + timedelta(days=1)
        os.utime(log, (tomorrow.timestamp(), tomorrow.timestamp()))
        ctl.rotate_logs(settings, now=first)
        self.assertEqual(len(ctl.log_archives(settings, settings.logs[0])), 1)
        ctl.rotate_logs(settings, now=tomorrow)
        self.assertEqual(len(ctl.log_archives(settings, settings.logs[0])), 2)

    def test_quarterly_status_retains_archives_forever(self):
        settings = self.configure_rotation(
            "[log:status]\npath = logs/status\ninterval = quarterly\nretention = forever\n")
        old = self.archive("status", "status", datetime(2001, 1, 1).astimezone())
        log = self.root / "logs/status"
        log.write_text("status")
        march = datetime(2026, 3, 31, 12).astimezone()
        os.utime(log, (march.timestamp(), march.timestamp()))
        ctl.rotate_logs(settings, now=datetime(2026, 4, 1, 12).astimezone())
        log.write_text("more status")
        ctl.rotate_logs(settings, now=datetime(2026, 6, 30, 12).astimezone())
        self.assertEqual(len(ctl.log_archives(settings, settings.logs[0])), 2)
        ctl.rotate_logs(settings, now=datetime(2026, 7, 1, 12).astimezone())
        self.assertEqual(len(ctl.log_archives(settings, settings.logs[0])), 3)
        self.assertTrue(old.exists())

    def test_calendar_month_retention_and_leap_year_clamping(self):
        now = datetime(2026, 12, 31, 12).astimezone()
        cutoff = ctl.retention_cutoff(now, "3months")
        self.assertEqual((cutoff.year, cutoff.month, cutoff.day), (2026, 9, 30))
        leap = ctl.retention_cutoff(datetime(2024, 2, 29, 12).astimezone(), "1year")
        self.assertEqual((leap.year, leap.month, leap.day), (2023, 2, 28))
        settings = self.configure_rotation(
            "[log:commands]\npath = logs/commands\ninterval = daily\nretention = 3months\n")
        expired = self.archive("commands", "commands", cutoff - timedelta(seconds=1))
        retained = self.archive("commands", "commands", cutoff)
        foreign = retained.parent / "unrelated.log"
        foreign.write_bytes(b"not managed")
        ctl.rotate_logs(settings, now=now)
        self.assertFalse(expired.exists())
        self.assertTrue(retained.exists())
        self.assertTrue(foreign.exists())

    def test_size_trigger_count_retention_and_compression_are_per_file(self):
        settings = self.configure_rotation(
            "[log:commands]\npath = logs/commands\ninterval = none\nmax_size = 4 B\n"
            "retention = forever\nkeep = 2\ncompress = true\n"
            "[log:status]\npath = logs/status\ninterval = quarterly\nretention = forever\n")
        now = datetime.now().astimezone()
        old = self.archive("commands", "commands", now - timedelta(days=2))
        recent = self.archive("commands", "commands", now - timedelta(days=1))
        log = self.root / "logs/commands"
        log.write_bytes(b"1234")
        (self.root / "logs/status").write_bytes(b"status untouched")
        ctl.rotate_logs(settings, now=now)
        self.assertFalse(old.exists())
        self.assertTrue(Path(str(recent) + ".gz").exists())
        archives = ctl.log_archives(settings, settings.logs[0])
        self.assertEqual(len(archives), 2)
        self.assertEqual(gzip.decompress(archives[0][1].read_bytes()), b"1234")
        self.assertEqual((self.root / "logs/status").read_bytes(), b"status untouched")

    def test_rotation_dry_run_and_disabled_policies_do_not_change_files(self):
        settings = self.configure_rotation(
            "[log:commands]\npath = logs/commands\ninterval = daily\nretention = forever\nkeep = 1\ncompress = true\n")
        (self.root / "logs/commands").write_bytes(b"commands")
        old = self.archive("commands", "commands", datetime(2001, 1, 1).astimezone())
        before = {path: path.read_bytes() for path in (self.root / "logs").rglob("*") if path.is_file()}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            ctl.rotate_logs(settings, force=True, dry_run=True)
        self.assertIn("Would rotate commands", output.getvalue())
        self.assertIn("Would remove", output.getvalue())
        self.assertEqual(before, {path: path.read_bytes() for path in (self.root / "logs").rglob("*") if path.is_file()})
        disabled = replace(settings, logs=(replace(settings.logs[0], enabled=False),))
        ctl.rotate_logs(disabled, force=True)
        self.assertTrue(old.exists())
        self.assertFalse((self.root / "logs/.muckctl-rotation.json").exists())

    def test_invalid_rotation_settings_fail_before_touching_logs(self):
        for option in ("path = ../outside", "path = logs/archive/status",
                       "path = logs/.muckctl-rotation.json", "interval = hourly",
                       "retention = 0months", "keep = -1", "max_size = -10MiB",
                       "compress = maybe", "typo = true", "mode = truncate"):
            with self.subTest(option=option):
                path = "" if option.startswith("path") else "path = logs/status\n"
                self.config.write_text("[muck]\n[log:status]\n" + path + option + "\n")
                self.assertEqual(self.command("rotate-logs", "--dry-run"), 1)
        self.config.write_text("[muck]\n[log:stderr]\npath = logs/stdouterr.log\nmode = reopen\n")
        self.assertEqual(self.command("rotate-logs", "--force"), 1)
        self.config.write_text("[muck]\n[log:a]\npath = logs/status\n[log:b]\npath = logs/status\n")
        self.assertEqual(self.command("rotate-logs"), 1)
        self.config.write_text("[muck]\n")
        self.assertEqual(self.command("start", "--force"), 1)
        self.assertEqual(self.command("rotate-logs", "--log", "unknown"), 1)

    def test_rotation_refuses_symlinks_and_corrupt_state(self):
        settings = self.configure_rotation("[log:status]\npath = logs/status\n")
        log = self.root / "logs/status"
        log.symlink_to(self.settings.db_in)
        self.assertEqual(self.command("rotate-logs", "--force"), 1)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)
        log.unlink()
        log.write_bytes(b"status")
        state = self.root / "logs/.muckctl-rotation.json"
        state.write_text("broken state")
        self.assertEqual(self.command("rotate-logs", "--force"), 1)
        self.assertEqual(log.read_bytes(), b"status")
        self.assertEqual(state.read_text(), "broken state")
        state.unlink()
        directory = self.root / "logs/archive/status"
        directory.mkdir(parents=True, mode=0o700)
        target = directory / "status.20010101T000000000000Z.test.log"
        target.symlink_to(self.settings.db_in)
        with self.assertRaisesRegex(ctl.ControlError, "Unsafe log archive"):
            ctl.rotate_logs(settings, force=True)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)

    def test_online_rotation_keeps_inflight_writes_and_defers_compression(self):
        settings = self.configure_rotation(
            "[log:status]\npath = logs/status\ninterval = none\nmax_size = 1\nretention = forever\ncompress = true\n")
        log = self.root / "logs/status"
        log.write_bytes(b"head")
        code = ("import sys; f=open('logs/status','ab'); print('ready',flush=True); "
                "sys.stdin.read(1); f.write(b'tail'); f.close()")
        with subprocess.Popen([sys.executable, "-c", code], cwd=self.root, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                self.assertEqual(process.stdout.readline().strip(), "ready")
                ctl.rotate_logs(settings)
                archive = ctl.log_archives(settings, settings.logs[0])[0][1]
                self.assertEqual(archive.suffix, ".log")
                self.assertEqual(log.read_bytes(), b"")
                process.communicate("x", timeout=5)
                self.assertEqual(process.returncode, 0)
                self.assertEqual(archive.read_bytes(), b"headtail")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)
        ctl.rotate_logs(settings)
        self.assertFalse(archive.exists())
        self.assertEqual(gzip.decompress(Path(str(archive) + ".gz").read_bytes()), b"headtail")

    def test_open_archives_are_not_pruned_until_closed(self):
        settings = self.configure_rotation(
            "[log:status]\npath = logs/status\ninterval = none\nretention = 1year\n")
        archive = self.archive("status", "status", datetime(2001, 1, 1).astimezone())
        with archive.open("ab") as held:
            ctl.rotate_logs(settings)
            self.assertTrue(archive.exists())
            held.write(b"late write")
        ctl.rotate_logs(settings)
        self.assertFalse(archive.exists())

    def test_log_recreated_by_server_during_rotation_is_not_overwritten(self):
        settings = self.configure_rotation("[log:status]\npath = logs/status\n")
        log = self.root / "logs/status"
        log.write_bytes(b"old status")
        link = os.link
        def reopen(source, destination):
            if destination == log:
                log.write_bytes(b"new status")
            return link(source, destination)
        with patch.object(ctl.os, "link", side_effect=reopen):
            ctl.rotate_logs(settings, force=True)
        self.assertEqual(log.read_bytes(), b"new status")
        self.assertEqual(ctl.log_archives(settings, settings.logs[0])[0][1].read_bytes(), b"old status")

    def test_rotation_preparation_failure_leaves_original_and_no_empty_archive(self):
        settings = self.configure_rotation("[log:status]\npath = logs/status\n")
        log = self.root / "logs/status"
        log.write_bytes(b"status")
        with patch.object(ctl.tempfile, "NamedTemporaryFile", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                ctl.rotate_logs(settings, force=True)
        self.assertEqual(log.read_bytes(), b"status")
        self.assertFalse(ctl.log_archives(settings, settings.logs[0]))
        self.assertFalse((self.root / "logs/.muckctl-rotation.json").exists())

    def test_archive_modified_during_compression_is_preserved(self):
        archive = self.archive("status", "status", datetime(2001, 1, 1).astimezone())
        copy = shutil.copyfileobj
        def append_during_copy(source, destination):
            copy(source, destination)
            with archive.open("ab") as stream:
                stream.write(b"late")
        with patch.object(ctl.shutil, "copyfileobj", side_effect=append_during_copy):
            with self.assertRaisesRegex(ctl.ControlError, "Archive changed during compression"):
                ctl.compress_log(archive)
        self.assertEqual(archive.read_bytes(), b"old archivelate")
        self.assertEqual(list(archive.parent.iterdir()), [archive])

    def test_held_stderr_waits_for_explicit_restart_even_without_pid_file(self):
        settings = self.configure_rotation(
            "[log:stderr]\npath = logs/stdouterr.log\ninterval = none\ncompress = true\n")
        settings = replace(settings, ports=(free_port(),), timeout=5)
        self.launch(settings)
        pid = ctl.running_pid(settings)
        log = self.root / "logs/stdouterr.log"
        log.write_bytes(b"stderr preserved")
        try:
            (self.root / "netmuck.pid").unlink()
            ctl.rotate_logs(settings, force=True, dry_run=True)
            self.assertFalse((self.root / "logs/.muckctl-rotation.json").exists())
            ctl.rotate_logs(settings, force=True)
            self.assertEqual(log.read_bytes(), b"stderr preserved")
            self.assertFalse(ctl.log_archives(settings, settings.logs[0]))
        finally:
            (self.root / "netmuck.pid").write_text(str(pid))
            ctl.stop(settings)
        self.launch(settings)
        try:
            archives = ctl.log_archives(settings, settings.logs[0])
            self.assertEqual(len(archives), 1)
            self.assertEqual(gzip.decompress(archives[0][1].read_bytes()), b"stderr preserved")
        finally:
            ctl.stop(settings)

    def test_snapshot_preserves_policies_and_rotation_only_changes_test_logs(self):
        settings = self.configure_rotation(
            "[log:commands]\npath = logs/commands\ninterval = daily\nretention = 3months\ncompress = true\n")
        (self.root / "logs/commands").write_bytes(b"live")
        destination = self.root.with_name("game.test")
        ctl.snapshot(settings, destination)
        (destination / "logs/commands").write_bytes(b"test")
        self.assertEqual(self.command("rotate-logs", "--test", "--log", "commands", "--force"), 0)
        test = ctl.settings(ctl.parser().parse_args(
            ["rotate-logs", "--config", str(destination / "muckctl.ini")]))[0]
        self.assertEqual(test.logs, settings.logs)
        archive = ctl.log_archives(test, test.logs[0])[0][1]
        self.assertEqual(gzip.decompress(archive.read_bytes()), b"test")
        self.assertEqual((self.root / "logs/commands").read_bytes(), b"live")
        self.assertFalse((self.root / "logs/archive").exists())

    def test_startup_policy_rotates_output_before_every_launch(self):
        settings = self.configure_rotation(
            "[log:stderr]\npath = logs/stdouterr.log\ninterval = startup\nretention = 1year\ncompress = true\n")
        settings = replace(settings, ports=(free_port(),), timeout=5)
        log = self.root / "logs/stdouterr.log"
        log.write_bytes(b"before first launch")
        self.launch(settings)
        try:
            archives = ctl.log_archives(settings, settings.logs[0])
            self.assertEqual(len(archives), 1)
            self.assertEqual(gzip.decompress(archives[0][1].read_bytes()), b"before first launch")
            log.write_bytes(b"first launch output")
            ctl.rotate_logs(settings)
            self.assertEqual(len(ctl.log_archives(settings, settings.logs[0])), 1)
            self.assertEqual(log.read_bytes(), b"first launch output")
        finally:
            ctl.stop(settings)
        self.launch(settings)
        try:
            archives = ctl.log_archives(settings, settings.logs[0])
            self.assertEqual(len(archives), 2)
            self.assertEqual(gzip.decompress(archives[0][1].read_bytes()), b"first launch output")
            self.assertEqual(log.read_bytes(), b"")
        finally:
            ctl.stop(settings)

    def test_config_overrides_and_test_ports_required(self):
        self.config.write_text("[muck]\nports = 4201\nserver_args = -wizonly\n")
        args = ctl.parser().parse_args(["start", "--config", str(self.config), "--ports", "5001", "s5002"])
        settings, _ = ctl.settings(args)
        self.assertEqual(settings.ports, ("5001", "s5002"))
        self.assertEqual(settings.server_args, ("-wizonly",))
        self.assertEqual(self.command("start", "--test", "--dry-run"), 1)
        self.assertEqual(self.command("start", "--test", "--ports", "5003", "--dry-run"), 0)
        self.assertFalse(self.root.with_name("game.test").exists())

    def test_invalid_config_and_runtime_paths_fail(self):
        for extra in ("typo = yes", "db_in = ../outside", "db_out = data/std-db.db",
                      "ports = 70000", "ports = 5001 s5001", "timeout = nan"):
            with self.subTest(extra=extra):
                self.config.write_text("[muck]\n" + ("" if extra.startswith("ports") else "ports = 4201\n") + extra + "\n")
                self.assertEqual(self.command("start", "--dry-run"), 1)

    def test_backup_wait_overrides_are_independent_of_other_command_timeouts(self):
        self.config.write_text("[muck]\nports = 4201\ntimeout = 7\nbackup_timeout = 120\n")
        for extra, expected in (([], (7, 120)), (["--timeout", "9"], (9, 9)),
                                (["--backup-timeout", "180"], (7, 180)),
                                (["--timeout", "9", "--backup-timeout", "150"], (9, 150))):
            with self.subTest(extra=extra):
                args = ctl.parser().parse_args(["backup", "--config", str(self.config), *extra])
                actual, _ = ctl.settings(args)
                self.assertEqual((actual.timeout, actual.backup_timeout), expected)
        args = ctl.parser().parse_args(["start", "--config", str(self.config), "--timeout", "9"])
        self.assertEqual(ctl.settings(args)[0].backup_timeout, 120)
        for value in ("0", "nan", "inf", "3601"):
            with self.subTest(value=value):
                self.assertEqual(self.command("backup", "--backup-timeout", value, "--dry-run"), 1)

    def test_backup_timeout_is_copied_and_test_cli_override_is_preserved(self):
        destination = self.root.with_name("game.test")
        copied = ctl.snapshot(replace(self.settings, backup_timeout=123), destination)
        args = ctl.parser().parse_args(["backup", "--config", str(copied.root / "muckctl.ini")])
        self.assertEqual(ctl.settings(args)[0].backup_timeout, 123)
        with patch.object(ctl, "backup") as archive:
            self.assertEqual(self.command("backup", "--test", "--backup-timeout", "321",
                                          "--resume", "a" * 32), 0)
        current = archive.call_args.args[0]
        self.assertEqual(current.root, destination)
        self.assertEqual(current.backup_timeout, 321)
        self.assertEqual(archive.call_args.kwargs["resume"], "a" * 32)

    def test_partial_delta_is_preserved_and_only_complete_part_applied(self):
        delta = self.root / "data/deltas-file"
        delta.write_bytes(DELTA + b"unfinished")
        ctl.recover(self.settings)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP + DELTA)
        self.assertEqual(self.settings.db_old.read_bytes(), DUMP)
        self.assertEqual(Path(str(delta) + ".incomplete").read_bytes(), DELTA + b"unfinished")
        self.assertFalse(delta.exists())

    def test_incomplete_output_does_not_rotate_valid_input(self):
        self.settings.db_out.write_bytes(b"broken")
        with self.assertRaises(ctl.ControlError):
            ctl.recover(self.settings)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)
        self.assertEqual(self.settings.db_out.read_bytes(), b"broken")
        self.assertFalse(self.settings.db_old.exists())

    def test_unchanged_input_does_not_overwrite_previous_archive(self):
        self.settings.db_old.write_bytes(b"previous\n" + DUMP)
        ctl.recover(self.settings)
        self.assertEqual(self.settings.db_old.read_bytes(), b"previous\n" + DUMP)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)

    def test_incomplete_delta_does_not_change_input(self):
        delta = self.root / "data/deltas-file"
        delta.write_bytes(b"unfinished")
        with self.assertRaises(ctl.ControlError):
            ctl.recover(self.settings)
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)
        self.assertEqual(delta.read_bytes(), b"unfinished")

    def test_panic_wins_over_output_and_restores_macros(self):
        panic = Path(str(self.settings.db_out) + ".PANIC")
        panic.write_bytes(b"panic\n" + DUMP)
        self.settings.db_out.write_bytes(DUMP)
        (self.root / "data/deltas-file").write_bytes(DELTA)
        (self.root / "muf/macros.PANIC").write_text("panic macros")
        ctl.recover(self.settings)
        self.assertEqual(self.settings.db_in.read_bytes(), b"panic\n" + DUMP)
        self.assertEqual((self.root / "muf/macros").read_text(), "panic macros")
        self.assertFalse(panic.exists())
        self.assertFalse(self.settings.db_out.exists())
        self.assertFalse((self.root / "data/deltas-file").exists())

    def test_snapshot_dereferences_runtime_symlinks_and_leaves_live_files(self):
        external = self.root.parent / "external"
        external.write_text("external")
        (self.root / "data/shared").symlink_to(external)
        self.settings.db_out.write_bytes(b"new\n" + DUMP)
        (self.root / "data/deltas-file").write_bytes(DELTA)
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        destination = self.root.with_name("game.test")
        test = ctl.snapshot(self.settings, destination)
        self.assertEqual(test.db_out, destination / "data/std-db.test")
        self.assertEqual(test.db_in.read_bytes(), b"new\n" + DUMP + DELTA)
        self.assertFalse((destination / "data/shared").is_symlink())
        (destination / "data/shared").write_text("test changes")
        self.assertEqual(external.read_text(), "external")
        for path, contents in before.items():
            self.assertEqual(path.read_bytes(), contents, str(path))
        with self.assertRaises(ctl.ControlError):
            ctl.snapshot(self.settings, destination)

    def test_pid_of_unrelated_process_is_not_signalled(self):
        import os
        (self.root / "netmuck.pid").write_text(str(os.getpid()))
        with self.assertRaises(ctl.ControlError):
            ctl.stop(self.settings)
        self.assertEqual(self.command("start"), 1)
        self.assertFalse(self.settings.db_old.exists())

    def test_snapshot_includes_custom_database_paths(self):
        (self.root / "databases").mkdir()
        custom = replace(self.settings, db_in=self.root / "databases/input",
                         db_out=self.root / "databases/output", db_old=self.root / "databases/old")
        custom.db_in.write_bytes(DUMP)
        custom.db_out.write_bytes(b"new\n" + DUMP)
        destination = self.root.with_name("custom.test")
        result = ctl.snapshot(custom, destination)
        self.assertEqual(result.db_in.read_bytes(), b"new\n" + DUMP)
        self.assertEqual(result.db_old.read_bytes(), DUMP)
        self.assertEqual(result.db_out, destination / "data/std-db.test")
        self.assertEqual(custom.db_in.read_bytes(), DUMP)
        self.assertEqual(custom.db_out.read_bytes(), b"new\n" + DUMP)

    def test_backup_contains_data_muf_and_control_files(self):
        (self.root / "data/std-db.new").write_bytes(DUMP)
        (self.root / "data/std-db.testing.PANIC").write_bytes(DUMP)
        (self.root / "data/std-db.old").write_bytes(DUMP)
        (self.root / "data/std-db.new.PANIC").write_bytes(DUMP)
        (self.root / "data/deltas-file").write_bytes(DELTA)
        (self.root / "muf/macros.PANIC").write_text("recovery macros")
        (self.root / "data/backup-excludes").write_text("data/std-db.*\n")
        (self.root / "muf/123.m").write_text("program")
        archive_path = ctl.backup(self.settings, "before-upgrade")
        with tarfile.open(archive_path) as archive:
            self.assertTrue({"data/std-db.db", "data/std-db.new", "data/std-db.old",
                             "data/std-db.new.PANIC", "data/deltas-file", "muf/macros.PANIC",
                             "muf/macros", "muf/123.m", "muckctl.ini"} <= set(archive.getnames()))
            self.assertNotIn("data/std-db.testing.PANIC", archive.getnames())
            for name in ("restored-panic", "restored-delta"):
                destination = self.root.parent / name
                destination.mkdir()
                archive.extractall(destination, filter="data")
                if name == "restored-delta":
                    (destination / "data/std-db.new.PANIC").unlink()
                restored = replace(self.settings, root=destination,
                                   db_in=destination / "data/std-db.db",
                                   db_out=destination / "data/std-db.new",
                                   db_old=destination / "data/std-db.old")
                ctl.recover(restored)
                self.assertEqual(restored.db_in.read_bytes(), DUMP if name == "restored-panic" else DUMP + DELTA)
                if name == "restored-panic":
                    self.assertEqual((destination / "muf/macros").read_text(), "recovery macros")
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)
        with self.assertRaises(ctl.ControlError):
            ctl.backup(self.settings, "../escape")
        with self.assertRaises(ctl.ControlError):
            ctl.backup(replace(self.settings, backup_dir=self.root / "data/backups"), "")

    def test_offline_backup_exclusions_fail_closed_and_preserve_custom_recovery_paths(self):
        data = self.root / "data"
        custom = replace(self.settings, db_in=data / "custom.db",
                         db_out=data / "custom.new", db_old=data / "custom.old")
        for path in (custom.db_in, custom.db_out, custom.db_old, Path(str(custom.db_out) + ".PANIC")):
            path.write_bytes(DUMP)
        (data / "deltas-file").write_bytes(DELTA)
        (data / "other.db").write_bytes(DUMP)
        (data / "nested").mkdir()
        (data / "nested/other.db").write_bytes(DUMP)
        (data / "parmfile.cfg").write_text("parameters")
        exclusions = data / "backup-excludes"
        exclusions.write_text("data/*\n")
        with tarfile.open(ctl.backup(custom, "")) as archive:
            names = set(archive.getnames())
            self.assertTrue({"data/custom.db", "data/custom.new", "data/custom.old",
                             "data/custom.new.PANIC", "data/deltas-file",
                             "data/parmfile.cfg", "data/backup-excludes",
                             "data/nested/other.db"} <= names)
            self.assertNotIn("data/other.db", names)
        self.assertEqual((data / "other.db").read_bytes(), DUMP)
        before = set(custom.backup_dir.iterdir())
        for bad in (b"../outside\n", b"data/../../outside\n", b"muf/*\n", b"data/a\x00b\n", b"data/a\n" * 257):
            with self.subTest(bad=bad[:25]):
                exclusions.write_bytes(bad)
                with self.assertRaises(ctl.ControlError):
                    ctl.backup(custom, "")
                self.assertEqual(set(custom.backup_dir.iterdir()), before)

    def test_offline_backup_rejects_excluded_link_targets_and_symlinked_rules(self):
        data = self.root / "data"
        target = data / "retired.pem"
        target.write_bytes(b"old key")
        (data / "active.pem").symlink_to("retired.pem")
        exclusions = data / "backup-excludes"
        exclusions.write_text("data/retired.pem\n")
        with self.assertRaisesRegex(ctl.ControlError, "target not included"):
            ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))
        exclusions.unlink()
        exclusions.symlink_to(target)
        with self.assertRaisesRegex(ctl.ControlError, "Cannot open backup exclusions"):
            ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))
        self.assertEqual(target.read_bytes(), b"old key")

    def test_live_backup_uses_frozen_sources_and_normalizes_recovery_files(self):
        settings = replace(self.settings, ports=(free_port(),), timeout=5)
        program = self.root / "muf/123.m"
        program.write_bytes(b"before snapshot")
        self.launch(settings)
        Path(str(settings.db_out) + ".PANIC").write_bytes(b"stale panic")
        (self.root / "muf/macros.PANIC").write_bytes(b"stale macros")
        (self.root / "data/deltas-file").write_bytes(DELTA)
        open_archive = tarfile.open
        def while_archiving(*args, **kwargs):
            if len(args) > 1 and args[1] == "w:bz2":
                program.write_bytes(b"changed while compressing")
                self.assertEqual(ctl.control_request(settings, "status").state, "completed")
            return open_archive(*args, **kwargs)
        try:
            with patch.object(ctl.tarfile, "open", side_effect=while_archiving):
                result = ctl.backup(settings, "live")
            with tarfile.open(result) as archive:
                self.assertEqual(archive.extractfile("muf/123.m").read(), b"before snapshot")
                self.assertEqual(archive.extractfile("data/std-db.db").read(), b"checkpoint\n***END OF DUMP***\n")
                self.assertNotIn("data/std-db.new", archive.getnames())
                self.assertNotIn("data/deltas-file", archive.getnames())
                self.assertFalse(any("PANIC" in name or name.startswith("run/") for name in archive.getnames()))
            self.assertEqual(result.stat().st_mode & 0o777, 0o600)
            self.assertFalse(list((self.root / "run").glob("backup-*")))
            self.assertEqual((self.root / "data/deltas-file").read_bytes(), DELTA)
        finally:
            ctl.stop(settings)

    def test_live_backup_failures_never_fall_back_to_copying_live_files(self):
        for result in (ctl.ControlUnavailable("unavailable"), ctl.ControlTimeout("unconfirmed"),
                       ctl.ControlReply("a" * 32, "backup", "failed", 123, "snapshot-failed")):
            with self.subTest(result=result), patch.object(ctl, "running_pid", return_value=123), \
                    patch.object(ctl, "control_request") as request, patch.object(ctl.os, "kill") as send_signal:
                if isinstance(result, Exception):
                    request.side_effect = result
                else:
                    request.return_value = result
                with self.assertRaises(ctl.ControlError):
                    ctl.backup(self.settings, "")
                self.assertFalse(list(self.settings.backup_dir.glob("*.tar.bz2")))
                send_signal.assert_not_called()
        with patch.object(ctl, "running_pid", return_value=None), \
                patch.object(ctl, "log_users", return_value=(True, set())), \
                patch.object(ctl, "control_request", side_effect=ctl.ControlUnavailable("unavailable")):
            with self.assertRaises(ctl.ControlUnavailable):
                ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.glob("*.tar.bz2")))

    def test_backup_rejects_older_server_without_unfiltered_fallback(self):
        reply = ctl.ControlReply("a" * 32, "backup-filtered", "failed", 123, "unsupported-command")
        with patch.object(ctl, "control_request", return_value=reply) as request:
            with self.assertRaisesRegex(ctl.ControlError, "upgrade the server"):
                ctl.backup(self.settings, "")
            self.assertEqual(request.call_count, 1)
            self.assertEqual(request.call_args.args[1], "backup-filtered")
        self.assertFalse(list(self.settings.backup_dir.glob("*.tar.bz2")))

    def test_delayed_snapshot_can_be_resumed_without_another_checkpoint(self):
        settings = replace(self.settings, ports=(free_port(),), timeout=5, backup_timeout=0.025)
        self.launch(settings)
        (self.root / "backup-delay").write_text("0.2")
        request_id = "a" * 32
        try:
            with patch.object(ctl.uuid, "uuid4") as generate, \
                    patch.object(ctl, "control_request", wraps=ctl.control_request) as request:
                generate.return_value.hex = request_id
                with self.assertRaisesRegex(ctl.ControlTimeout, "backup --resume " + request_id):
                    ctl.backup(settings, "")
                self.assertFalse(list(settings.backup_dir.glob("*.tar.bz2")))
                resumed = replace(settings, backup_timeout=5)
                archive_path = ctl.backup(resumed, "resumed", resume=request_id)
                self.assertEqual([call.args[1] for call in request.call_args_list], ["backup-filtered", "query"])
                self.assertEqual(request.call_args_list[0].kwargs["timeout"], 0.025)
                self.assertEqual(request.call_args_list[1].kwargs["timeout"], 5)
            self.assertTrue(archive_path.is_file())
            self.assertFalse((self.root / ("run/backup-" + request_id)).exists())
        finally:
            ctl.stop(settings)

    def test_resume_requires_confirmed_backup_completion_and_existing_stage(self):
        request_id = "b" * 32
        replies = (ctl.ControlUnavailable("unavailable"),
                   ctl.ControlReply(request_id, "query", "failed", 123, "unknown-request"),
                   ctl.ControlReply(request_id, "backup", "running", 123, "ok"),
                   ctl.ControlReply(request_id, "backup", "failed", 123, "snapshot-failed"),
                   ctl.ControlReply(request_id, "shutdown", "completed", 123, "snapshot-ready"))
        for result in replies:
            with self.subTest(result=result), patch.object(ctl, "control_request") as request, \
                    patch.object(ctl, "log_users") as discover, patch.object(ctl.os, "kill") as send_signal:
                if isinstance(result, Exception):
                    request.side_effect = result
                else:
                    request.return_value = result
                with self.assertRaises(ctl.ControlError):
                    ctl.backup(self.settings, "", resume=request_id)
                request.assert_called_once_with(self.settings, "query", request_id,
                                                timeout=self.settings.backup_timeout)
                discover.assert_not_called()
                send_signal.assert_not_called()
                self.assertFalse(list(self.settings.backup_dir.glob("*.tar.bz2")))
        (self.root / "run").mkdir(mode=0o700)
        with patch.object(ctl, "control_request") as request:
            request.return_value = ctl.ControlReply(request_id, "backup", "completed", 123, "snapshot-ready")
            with self.assertRaisesRegex(ctl.ControlError, "already archived or removed"):
                ctl.backup(self.settings, "", resume=request_id)
            self.assertEqual(request.call_args.args[1], "query")

    def test_resume_cli_rejects_bad_ids_and_other_commands_without_requesting(self):
        with patch.object(ctl, "control_request") as request:
            for args in (("status", "--resume", "a" * 32), ("backup", "--resume", "../escape"),
                         ("backup", "--resume", "a" * 31, "--dry-run")):
                with self.subTest(args=args):
                    self.assertEqual(self.command(*args), 1)
            request.assert_not_called()

    def test_failed_archive_keeps_previous_backup_and_staged_snapshot(self):
        settings = replace(self.settings, ports=(free_port(),), timeout=5)
        settings.backup_dir.mkdir()
        previous = settings.backup_dir / "previous.tar.bz2"
        previous.write_bytes(b"previous backup")
        self.launch(settings)
        try:
            with patch.object(ctl, "verify_backup", side_effect=ctl.ControlError("checksum mismatch")):
                with self.assertRaisesRegex(ctl.ControlError, "checksum mismatch"):
                    ctl.backup(settings, "")
            self.assertEqual(list(settings.backup_dir.iterdir()), [previous])
            self.assertEqual(previous.read_bytes(), b"previous backup")
            stages = list((self.root / "run").glob("backup-*"))
            self.assertEqual(len(stages), 1)
            self.assertTrue((stages[0] / "database.db").is_file())
            self.assertEqual(ctl.control_request(settings, "status").state, "completed")
            request_id = stages[0].name.removeprefix("backup-")
            with patch.object(ctl, "control_request", wraps=ctl.control_request) as request:
                result = ctl.backup(settings, "retry-archive", resume=request_id)
                request.assert_called_once_with(settings, "query", request_id, timeout=settings.backup_timeout)
            self.assertTrue(result.is_file())
            self.assertFalse(stages[0].exists())
            self.assertEqual(previous.read_bytes(), b"previous backup")
        finally:
            ctl.stop(settings)

    def test_backup_rejects_incomplete_completed_snapshot_without_live_copy_fallback(self):
        stage = self.root / ("run/backup-" + "a" * 32)
        stage.mkdir(parents=True, mode=0o700)
        stage.parent.chmod(0o700)
        (stage / "files/data").mkdir(parents=True)
        (stage / "database.db").write_bytes(DUMP)
        (stage / "files/data/parmfile.cfg").write_bytes(b"")
        with patch.object(ctl.uuid, "uuid4") as generate, patch.object(ctl, "control_request") as request:
            generate.return_value.hex = "a" * 32
            request.return_value = ctl.ControlReply("a" * 32, "backup", "completed", 123, "snapshot-ready")
            with self.assertRaisesRegex(ctl.ControlError, "Incomplete backup snapshot"):
                ctl.backup(self.settings, "")
        self.assertTrue(stage.is_dir())
        self.assertFalse(list(self.settings.backup_dir.iterdir()))

    def test_backup_preserves_internal_file_links_and_restores_them(self):
        target = self.root / "data/localhost.pem"
        target.write_bytes(b"test key placeholder")
        (self.root / "data/ssl_key.pem").symlink_to("localhost.pem")
        (self.root / "data/key-chain.pem").symlink_to("ssl_key.pem")
        os.link(target, self.root / "data/hard-linked.pem")
        result = ctl.backup(self.settings, "")
        restored = self.root.parent / "restored"
        restored.mkdir(mode=0o700)
        with tarfile.open(result) as archive:
            for name, link in (("ssl_key.pem", "localhost.pem"), ("key-chain.pem", "ssl_key.pem")):
                member = archive.getmember("data/" + name)
                self.assertTrue(member.issym())
                self.assertEqual(member.linkname, link)
            self.assertTrue(archive.getmember("data/hard-linked.pem").isfile())
            archive.extractall(restored, filter="data")
        self.assertTrue((restored / "data/ssl_key.pem").is_symlink())
        self.assertEqual((restored / "data/key-chain.pem").read_bytes(), b"test key placeholder")

    def test_backup_rejects_unsafe_or_unrestorable_links(self):
        target = self.root / "data/localhost.pem"
        target.write_bytes(b"test key placeholder")
        outside = self.root.parent / "outside"
        outside.write_bytes(b"not backup data")
        link = self.root / "data/ssl_key.pem"
        for value in (str(target), "../../outside", "missing.pem", "ssl_key.pem", ".",
                      f"../../{self.root.name}/data/localhost.pem"):
            with self.subTest(target=value):
                link.symlink_to(value)
                with self.assertRaisesRegex(ctl.ControlError, "Backup refuses"):
                    ctl.backup(self.settings, "")
                link.unlink()
                self.assertFalse(list(self.settings.backup_dir.iterdir()))
        (self.root / "not-in-backup").write_bytes(b"not selected")
        link.symlink_to("../not-in-backup")
        with self.assertRaisesRegex(ctl.ControlError, "not included"):
            ctl.backup(self.settings, "")

    def test_backup_verification_detects_changed_symlink_target(self):
        for name in ("first.pem", "second.pem"):
            (self.root / "data" / name).write_bytes(b"test key placeholder")
        link = self.root / "data/ssl_key.pem"
        link.symlink_to("first.pem")
        open_archive = tarfile.open
        def change_link(*args, **kwargs):
            if len(args) > 1 and args[1] == "w:bz2":
                link.unlink()
                link.symlink_to("second.pem")
            return open_archive(*args, **kwargs)
        with patch.object(ctl.tarfile, "open", side_effect=change_link):
            with self.assertRaisesRegex(ctl.ControlError, "Backup symlink mismatch"):
                ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))

    def test_backup_detects_changes_during_archive_and_refuses_unsafe_symlinks(self):
        program = self.root / "muf/123.m"
        program.write_bytes(b"original")
        open_archive = tarfile.open
        def change_source(*args, **kwargs):
            if len(args) > 1 and args[1] == "w:bz2":
                program.write_bytes(b"modified")
            return open_archive(*args, **kwargs)
        with patch.object(ctl.tarfile, "open", side_effect=change_source):
            with self.assertRaisesRegex(ctl.ControlError, "checksum mismatch"):
                ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))
        outside = self.root.parent / "outside"
        outside.write_bytes(b"not backup data")
        (self.root / "muf/unsafe").symlink_to(outside)
        with self.assertRaisesRegex(ctl.ControlError, "refuses.*symlink"):
            ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))

    def test_backup_directory_sync_failure_removes_unconfirmed_archive(self):
        fsync = os.fsync
        def fail_directory(fd):
            if ctl.stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("directory sync failed")
            return fsync(fd)
        with patch.object(ctl.os, "fsync", side_effect=fail_directory):
            with self.assertRaisesRegex(OSError, "directory sync failed"):
                ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))

    def test_backup_rejects_truncated_compressed_archive_before_publishing(self):
        verify = ctl.verify_backup
        def truncate_archive(path, expected):
            data = path.read_bytes()
            path.write_bytes(data[:-8])
            verify(path, expected)
        with patch.object(ctl, "verify_backup", side_effect=truncate_archive):
            with self.assertRaisesRegex(ctl.ControlError, "Backup verification failed"):
                ctl.backup(self.settings, "")
        self.assertFalse(list(self.settings.backup_dir.iterdir()))

    def test_missing_channel_and_failed_save_never_signal_or_restart(self):
        for result in (ctl.ControlUnavailable("unavailable"),
                       ctl.ControlReply("a" * 32, "shutdown", "failed", 123, "save-failed")):
            with self.subTest(result=result), patch.object(ctl, "running_pid", return_value=123), \
                    patch.object(ctl, "control_request") as request, \
                    patch.object(ctl.os, "kill") as signal_process, patch.object(ctl, "start") as start:
                if isinstance(result, Exception):
                    request.side_effect = result
                else:
                    request.return_value = result
                self.assertEqual(self.command("restart"), 1)
                signal_process.assert_not_called()
                start.assert_not_called()

    def test_pid_exiting_during_identity_check_is_rechecked_not_assumed_stopped(self):
        for state in ("Z", "S"):
            with self.subTest(state=state), \
                    patch.object(Path, "read_text", side_effect=["123 (netmuck) R", f"123 (netmuck) {state}"]), \
                    patch.object(Path, "resolve", side_effect=FileNotFoundError):
                if state == "Z":
                    self.assertIsNone(ctl.verified_pid(self.settings, 123))
                else:
                    with self.assertRaisesRegex(ctl.ControlError, "Cannot verify live PID"):
                        ctl.verified_pid(self.settings, 123)

    def test_wait_for_authenticated_pid_does_not_require_exiting_process_executable(self):
        with patch.object(Path, "read_text", side_effect=["123 (netmuck) R", "123 (netmuck) Z"]), \
                patch.object(ctl, "verified_pid", side_effect=AssertionError("identity may disappear during exit")), \
                patch.object(ctl.time, "sleep"):
            ctl.wait_stopped(self.settings, 123, ctl.time.monotonic() + 1)

    def test_explicit_emergency_stop_uses_sigterm_and_leaves_panic_dump(self):
        settings = replace(self.settings, ports=(free_port(),), timeout=5)
        self.launch(settings)
        pid = ctl.running_pid(settings)
        try:
            (self.root / "netmuck.pid").unlink()
            with patch.object(ctl.os, "kill", wraps=os.kill) as signal_process:
                ctl.emergency_stop(settings)
            signal_process.assert_called_once_with(pid, ctl.signal.SIGTERM)
            self.assertTrue(Path(str(settings.db_out) + ".PANIC").exists())
            self.assertFalse((self.root / "run/control.shutdown").exists())
        finally:
            (self.root / "netmuck.pid").write_text(str(pid))
            if ctl.running_pid(settings) is not None:
                ctl.emergency_stop(settings)

    def test_graceful_stop_without_pid_file_records_queryable_completion(self):
        settings = replace(self.settings, ports=(free_port(),), timeout=5)
        self.launch(settings)
        pid = ctl.running_pid(settings)
        try:
            (self.root / "netmuck.pid").unlink()
            with patch.object(ctl.uuid, "uuid4") as generate:
                generate.return_value.hex = "a" * 32
                ctl.stop(settings)
            reply = ctl.shutdown_receipt(settings, "a" * 32, pid)
            self.assertEqual(reply.state, "completed")
            self.assertEqual(self.command("control-status", "a" * 32), 0)
            self.assertFalse(Path(str(settings.db_out) + ".PANIC").exists())
        finally:
            (self.root / "netmuck.pid").write_text(str(pid))
            if ctl.running_pid(settings) is not None:
                ctl.emergency_stop(settings)

    def test_control_client_rejects_foreign_uid_and_unconfirmed_completion(self):
        runtime = self.root / "run"
        runtime.mkdir(mode=0o700)
        request_id = "a" * 32
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(str(runtime / "control.sock"))
            (runtime / "control.sock").chmod(0o600)
            for uid, response in ((os.geteuid() + 1, None), (os.geteuid(), TimeoutError("timed out")),
                                  (os.geteuid(), (b"", [], 0, None))):
                with self.subTest(uid=uid, response=response), patch.object(ctl.socket, "socket") as create, \
                        patch.object(ctl, "verified_pid", return_value=123), patch.object(ctl.os, "kill") as signal_process:
                    channel = create.return_value.__enter__.return_value
                    channel.getsockopt.return_value = struct.pack("3i", 123, uid, os.getegid())
                    if isinstance(response, Exception):
                        channel.recvmsg.side_effect = response
                    else:
                        channel.recvmsg.return_value = response
                    with self.assertRaisesRegex(ctl.ControlError, "control-status " + request_id):
                        ctl.control_request(self.settings, "shutdown", request_id)
                    if uid != os.geteuid():
                        channel.sendall.assert_not_called()
                    signal_process.assert_not_called()

    def test_control_receipt_is_validated_even_when_its_request_id_differs(self):
        runtime = self.root / "run"
        runtime.mkdir(mode=0o700)
        path = runtime / "control.shutdown"
        for content in (b"partial receipt", b"garbage version another-id",
                        b"MUCKCTL 1 " + b"b" * 32 + b" status completed pid=123 ok\n"):
            with self.subTest(content=content):
                path.write_bytes(content)
                path.chmod(0o600)
                with self.assertRaises(ctl.ControlError):
                    ctl.shutdown_receipt(self.settings, "a" * 32)
        path.write_bytes(b"MUCKCTL 1 " + b"b" * 32 + b" shutdown completed pid=123 ok\n")
        self.assertIsNone(ctl.shutdown_receipt(self.settings, "a" * 32))
        with self.assertRaisesRegex(ctl.ControlError, "authenticated server PID"):
            ctl.shutdown_receipt(self.settings, "b" * 32, 456)

    def test_compatibility_restart_accepts_inherited_server_pid(self):
        port = free_port()
        self.config.write_text(f"[muck]\nports = {port}\ntimeout = 5\n")
        for name in ("muckctl.py", "restart"):
            shutil.copy2(SCRIPT.with_name(name), self.root / name)
        code = (
            "import os; from pathlib import Path; "
            'Path("netmuck.pid").write_text(str(os.getpid())); '
            f'os.execv("./restart", ["restart", "{port}"])'
        )
        current = replace(self.settings, ports=(port,), timeout=5)
        try:
            result = subprocess.run([sys.executable, "-c", code], cwd=self.root,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIsNotNone(ctl.running_pid(current))
        finally:
            ctl.stop(current)

    def test_live_and_test_can_run_concurrently_and_restart_test(self):
        live_port = free_port()
        test_port = free_port()
        while test_port == live_port:
            test_port = free_port()
        self.config.write_text(f"[muck]\nports = {live_port}\ntimeout = 5\n")
        live, _ = ctl.settings(ctl.parser().parse_args(["start", "--config", str(self.config)]))
        test_root = self.root.with_name("game.test")
        test = replace(live, root=test_root, binary=test_root / "netmuck")
        try:
            self.assertEqual(self.command("start"), 0)
            before = {path: path.read_bytes() for path in (live.db_in, live.db_out, self.root / "muf/macros", self.root / "netmuck.pid")}
            self.assertEqual(self.command("start", "--test", "--ports", test_port), 0)
            self.assertEqual((test_root / "data/std-db.test").read_bytes(), b"checkpoint\n" + ctl.END + b"\n")
            self.assertIsNotNone(ctl.running_pid(live))
            self.assertIsNotNone(ctl.running_pid(test))
            self.assertNotEqual(ctl.running_pid(live), ctl.running_pid(test))
            self.assertEqual(self.command("status", "--test"), 0)
            self.assertEqual(self.command("restart", "--test"), 0)
            self.assertEqual(self.command("stop", "--test"), 0)
            self.assertEqual((test_root / "data/std-db.test").read_bytes(), b"saved\n" + ctl.END + b"\n")
            self.assertFalse((test_root / "data/std-db.test.PANIC").exists())
            self.assertFalse((test_root / "data/std-db.new").exists())
            self.assertEqual(self.command("status", "--test"), 1)
            for path, contents in before.items():
                self.assertEqual(path.read_bytes(), contents, str(path))
        finally:
            for current in (test, live):
                if current.root.exists():
                    ctl.stop(current)

    def test_password_reset_changes_only_god_password_and_keeps_private_backup(self):
        for compressed in (False, True):
            with self.subTest(compressed=compressed):
                original = foxen_dump(compressed)
                self.settings.db_in.write_bytes(original)
                output = io.StringIO()
                with patch.object(ctl.getpass, "getpass", side_effect=["test-password", "test-password"]), \
                        contextlib.redirect_stdout(output):
                    self.assertEqual(ctl.main(["password-reset", "seedwizard", "--config", str(self.config)]), 0)
                updated = self.settings.db_in.read_bytes()
                with self.settings.db_in.open("rb") as stream:
                    begin, end, _ = ctl.password_field(stream, "SeedWizard")
                hashed = updated[begin:end].rstrip(b"\n")
                self.assertRegex(hashed, rb"^\$2b\$12\$")
                self.assertEqual(len(hashed), 60)
                self.assertEqual(updated[:begin] + b"!\n" + updated[end:], original)
                self.assertNotIn("test-password", output.getvalue())
                self.assertNotIn(hashed.decode(), output.getvalue())
                self.assertEqual(self.settings.db_in.stat().st_mode & 0o777, 0o600)
                backups = list(self.settings.db_in.parent.glob("*.password-reset-*.bak"))
                self.assertTrue(any(path.read_bytes() == original for path in backups))
                self.assertTrue(all(path.stat().st_mode & 0o777 == 0o600 for path in backups))
                library = ctl.ctypes.CDLL(ctl.ctypes.util.find_library("crypt"))
                library.crypt.argtypes = [ctl.ctypes.c_char_p, ctl.ctypes.c_char_p]
                library.crypt.restype = ctl.ctypes.c_char_p
                self.assertEqual(library.crypt(b"test-password", hashed), hashed)

    def test_password_reset_rejects_pending_files_before_prompting(self):
        original = foxen_dump()
        self.settings.db_in.write_bytes(original)
        for path in (self.settings.db_out, Path(str(self.settings.db_out) + ".PANIC"), self.root / "data/deltas-file"):
            with self.subTest(path=path), patch.object(ctl.getpass, "getpass") as prompt:
                path.write_bytes(b"")
                try:
                    self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
                    prompt.assert_not_called()
                    self.assertEqual(self.settings.db_in.read_bytes(), original)
                    self.assertTrue(path.exists())
                finally:
                    path.unlink()

    def test_password_reset_rejects_bad_dumps_and_nonplayers(self):
        for dump, name in ((foxen_dump() + DELTA, "SeedWizard"),
                           (foxen_dump()[:-20], "SeedWizard"), (DUMP, "SeedWizard"),
                           (foxen_dump(), "missing"), (foxen_dump(), "#1")):
            with self.subTest(name=name, size=len(dump)), patch.object(ctl.getpass, "getpass") as prompt:
                self.settings.db_in.write_bytes(dump)
                self.assertEqual(self.command("password-reset", name), 1)
                self.assertEqual(self.settings.db_in.read_bytes(), dump)
                prompt.assert_not_called()

    def test_password_reset_rejects_bad_entry_without_writing(self):
        original = foxen_dump()
        self.settings.db_in.write_bytes(original)
        for passwords in (["first", "second"], ["", ""], ["with space", "with space"],
                          ["x" * 73, "x" * 73], ["non-ascii-\u00e9"] * 2):
            with self.subTest(passwords=passwords), patch.object(ctl.getpass, "getpass", side_effect=passwords):
                self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
                self.assertEqual(self.settings.db_in.read_bytes(), original)
                self.assertFalse(list(self.root.glob("data/*.password-reset-*.bak")))
        with patch.object(ctl.getpass, "getpass", side_effect=ctl.getpass.GetPassWarning("no terminal")):
            self.assertEqual(self.command("password-reset", "SeedWizard"), 1)

    def test_password_reset_dry_run_validates_without_prompt_or_backup(self):
        original = foxen_dump()
        self.settings.db_in.write_bytes(original)
        with patch.object(ctl.getpass, "getpass") as prompt:
            self.assertEqual(self.command("password-reset", "SeedWizard", "--dry-run"), 0)
            prompt.assert_not_called()
        self.assertEqual(self.settings.db_in.read_bytes(), original)
        self.assertFalse(list(self.root.glob("data/*.password-reset-*.bak")))

    def test_password_reset_rechecks_pending_files_after_prompt(self):
        original = foxen_dump()
        self.settings.db_in.write_bytes(original)

        def entry(_):
            self.settings.db_out.write_bytes(DUMP)
            return "test-password"

        with patch.object(ctl.getpass, "getpass", side_effect=entry):
            self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
        self.assertEqual(self.settings.db_in.read_bytes(), original)

    def test_password_reset_refuses_database_changed_during_prompt(self):
        original = foxen_dump()
        changed = original.replace(b"SeedWizard", b"NewWizardX")
        self.settings.db_in.write_bytes(original)

        def entry(_):
            self.settings.db_in.write_bytes(changed)
            return "test-password"

        with patch.object(ctl.getpass, "getpass", side_effect=entry):
            self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
        self.assertEqual(self.settings.db_in.read_bytes(), changed)
        self.assertFalse(list(self.root.glob("data/*.password-reset-*.bak")))

    def test_password_reset_failed_replace_keeps_original_and_backup(self):
        original = foxen_dump()
        self.settings.db_in.write_bytes(original)
        with patch.object(ctl.getpass, "getpass", side_effect=["test-password"] * 2), \
                patch.object(ctl.os, "replace", side_effect=OSError("replacement failed")):
            self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
        self.assertEqual(self.settings.db_in.read_bytes(), original)
        backups = list(self.root.glob("data/*.password-reset-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), original)
        self.assertFalse(list(self.root.glob("data/.muckctl-password-*")))

    def test_password_reset_preserves_crlf_records(self):
        original = foxen_dump().replace(b"\n", b"\r\n")
        self.settings.db_in.write_bytes(original)
        with patch.object(ctl.getpass, "getpass", side_effect=["test-password"] * 2):
            self.assertEqual(self.command("password-reset", "SeedWizard"), 0)
        updated = self.settings.db_in.read_bytes()
        with self.settings.db_in.open("rb") as stream:
            begin, end, newline = ctl.password_field(stream, "SeedWizard")
        self.assertEqual(newline, b"\r\n")
        self.assertEqual(updated[:begin] + b"!\r\n" + updated[end:], original)

    def test_password_reset_detects_live_server_without_pid_file(self):
        current = replace(self.settings, ports=(free_port(),), timeout=5)
        pidfile = self.root / "netmuck.pid"
        try:
            self.assertEqual(self.command("start", "--ports", *current.ports), 0)
            saved = pidfile.read_bytes()
            with patch.object(ctl.getpass, "getpass") as prompt:
                self.assertEqual(self.command("password-reset", "SeedWizard"), 1)
                pidfile.unlink()
                try:
                    with self.assertRaisesRegex(ctl.ControlError, "found server process"):
                        ctl.reset_safe(current)
                finally:
                    pidfile.write_bytes(saved)
                prompt.assert_not_called()
        finally:
            ctl.stop(current)


if __name__ == "__main__":
    unittest.main()
