import contextlib
from dataclasses import replace
import importlib.util
import io
from pathlib import Path
import socket
import shutil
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
import socket
import sys
import os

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
output.write_bytes(b"checkpoint\\n***END OF DUMP***\\n")
Path("netmuck.pid").write_text(str(os.getpid()))
while True:
    for listener in select.select(listeners, [], [], 0.1)[0]:
        connection, _ = listener.accept()
        connection.close()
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
        (self.root / "muf/123.m").write_text("program")
        archive_path = ctl.backup(self.settings, "before-upgrade")
        with tarfile.open(archive_path) as archive:
            self.assertTrue({"data/std-db.db", "data/std-db.new", "muf/macros", "muf/123.m", "muckctl.ini"} <= set(archive.getnames()))
        self.assertEqual(self.settings.db_in.read_bytes(), DUMP)
        with self.assertRaises(ctl.ControlError):
            ctl.backup(self.settings, "../escape")
        with self.assertRaises(ctl.ControlError):
            ctl.backup(replace(self.settings, backup_dir=self.root / "data/backups"), "")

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
            self.assertTrue((test_root / "data/std-db.test.PANIC").exists())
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
