import copy
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import resource
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "base"))
import seed_db
import muckctl


class SeedTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "seed.yaml"
        self.document = {
            "version": 1, "database": {"format": "foxen5"},
            "objects": {
                "global": {"type": "room", "name": "Global", "dbref": 0, "source_dbref": 0,
                           "owner": {"ref": "admin"}},
                "admin": {"type": "player", "name": "SeedWizard", "dbref": 1,
                          "owner": {"ref": "admin"}, "location": {"ref": "global"},
                          "home": {"ref": "global"}, "flags": ["wizard"]},
                "program": {"type": "program", "name": "Test", "source_dbref": 900,
                            "owner": {"ref": "admin"}, "location": {"ref": "admin"},
                            "source": {"text": ': main "#900" ( #900 ) #900 pop ;'},
                            "registrations": [{"name": "lib/test", "scope": {"ref": "global"}}]},
            },
        }

    def seed(self):
        self.path.write_text(yaml.safe_dump(self.document), encoding="utf-8")
        return seed_db.Seed(self.path)

    def test_remaps_tokens_but_preserves_strings_comments_and_specials(self):
        self.document["macros"] = {
            "calltest": {"owner": {"ref": "admin"}, "definition": "#900 call #-1 pop"}}
        self.document["objects"]["admin"]["properties"] = {
            "/_defs/run": {"type": "string", "value": "#900 call"},
            "/prose": {"type": "string", "value": "See #900"}}
        seed = self.seed()
        self.assertEqual(seed.sources["program"], ': main "#900" ( #900 ) #2 pop ;\n')
        self.assertIn("_defs/run:2:#2 call", seed.property_lines["admin"])
        self.assertIn("prose:2:See #900", seed.property_lines["admin"])
        self.assertEqual(seed.macro_lines, ["calltest", "#2 call #-1 pop", "1"])
        self.assertTrue(any("string is not remapped" in note for note in seed.notes))
        self.assertIn("_reg/lib/test:5:2", seed.property_lines["global"])

    def test_compiler_comment_rules_and_escaped_strings(self):
        self.document["objects"]["program"]["source"]["text"] = (
            '( (nested-looking ) : main "escaped \\" #999" \\#900 #+900 pop ;')
        self.assertIn('"escaped \\" #999" \\#2 #2', self.seed().sources["program"])
        self.document["objects"]["program"]["source"]["text"] = ': main "first\nsecond" ;'
        with self.assertRaisesRegex(seed_db.SeedError, "unterminated MUF string"):
            self.seed()
        self.document["objects"]["program"]["source"]["text"] = (
            '$echo message #999 $lib/missing (\n: main #900 pop ;')
        self.assertIn("$echo message #999 $lib/missing (\n: main #2", self.seed().sources["program"])

    def test_macro_names_preserve_legacy_punctuation(self):
        names = [".null?", "null?", "ok!", "me_wiz?", "tell-me"]
        self.document["macros"] = {
            name: {"owner": {"ref": "admin"}, "definition": "not"} for name in names}
        self.assertEqual(self.seed().macro_lines[::3], sorted(names))
        for invalid in ("two words", "UPPER", "nonascii\u00e9"):
            self.document["macros"] = {invalid: {"owner": {"ref": "admin"}, "definition": "not"}}
            with self.subTest(name=invalid), self.assertRaisesRegex(seed_db.SeedError, "macro names"):
                self.seed()

    def test_unresolved_literals_and_registrations_report_line(self):
        for text, expected in ((": main\n#999 call ;", "line 2.*#999"),
                               ("$include $lib/missing", "line 1.*registration")):
            with self.subTest(text=text):
                self.document["objects"]["program"]["source"]["text"] = text
                with self.assertRaisesRegex(seed_db.SeedError, expected):
                    self.seed()

    def test_scoped_registration_resolution(self):
        self.document["objects"]["program"]["source"]["text"] = "$include $lib/test\n: main ;"
        self.document["objects"]["program"]["registrations"][0]["scope"] = {"ref": "admin"}
        self.assertTrue(any(dep["kind"] == "include" for dep in self.seed().dependencies))

    def test_registration_collision_never_uses_precedence(self):
        self.document["objects"]["global"]["properties"] = {
            "/_reg/lib/test": {"type": "ref", "value": {"ref": "program"}}}
        with self.assertRaisesRegex(seed_db.SeedError, "collides"):
            self.seed()

    def test_strict_yaml_and_yaml12_boolean_names(self):
        self.assertEqual(seed_db.load_yaml("on: yes\ntrue_key: true\n", "test"),
                         {"on": "yes", "true_key": True})
        self.assertEqual(seed_db.load_yaml("dec: 012\nhex: 0x10\noct: 0o10\nplus: +1\nsex: 1:20\n", "test"),
                         {"dec": 12, "hex": 16, "oct": 8, "plus": 1, "sex": "1:20"})
        invalid = ("version: 1\nversion: 1", "x: &x [1]", "x: *x", "x: !!str value",
                   "x: {<<: {a: b}}", "true: value", "x: " + "[" * 65 + "0" + "]" * 65,
                   "x: 1\n---\nx: 2")
        for text in invalid:
            with self.subTest(text=text[:30]), self.assertRaises(seed_db.SeedError):
                seed_db.load_yaml(text, "test")

    def test_rejects_wrong_types_unknown_fields_and_transient_flags(self):
        cases = [
            ("home", {"ref": "program"}, "unknown fields"),
            ("mucker_level", True, "expected integer"),
            ("flags", ["unknown"], "unknown or duplicate"),
            ("flags", ["bound", "builder"], "duplicate"),
            ("flags_extra", 0x200000, "persistent unnamed"),
            ("owner", {"ref": "global"}, "target type"),
            ("properties", {"/bad//path": {"type": "string", "value": "x"}}, "expected /path"),
            ("properties", {"/test": {"type": "integer", "value": 2**31}}, "expected integer"),
            ("properties", {"/test": {"type": "string", "value": "x\n"}}, "single-line"),
            ("properties", {"/test": {"type": "ref", "value": {"ref": "unknown"}}}, "unresolved"),
            ("properties", {"/test": {"type": "integer", "value": 1, "flags": 8}}, "permission"),
        ]
        original = copy.deepcopy(self.document["objects"]["program"])
        for field, value, message in cases:
            with self.subTest(field=field, value=value):
                self.document["objects"]["program"] = {**original, field: value}
                with self.assertRaisesRegex(seed_db.SeedError, message):
                    self.seed()

    def test_topology_lists_cycles_and_reserved_objects(self):
        original = copy.deepcopy(self.document)
        for change, expected in (
            (lambda d: d["objects"]["admin"].update(location={"ref": "admin"}), "inside players"),
            (lambda d: d["objects"]["admin"].update(contents=[]), "exactly the children"),
            (lambda d: d["objects"]["global"].update(location={"ref": "admin"}), "only #0"),
            (lambda d: d["objects"]["admin"].update(flags=[]), "unquelled wizard"),
            (lambda d: d["objects"]["program"].update(dbref=1), "duplicate pinned"),
        ):
            with self.subTest(expected=expected):
                self.document = copy.deepcopy(original)
                change(self.document)
                with self.assertRaisesRegex(seed_db.SeedError, expected):
                    self.seed()
        self.document = original
        self.document["objects"]["room_a"] = {
            "type": "room", "name": "A", "owner": {"ref": "admin"}, "location": {"ref": "room_b"}}
        self.document["objects"]["room_b"] = {
            "type": "room", "name": "B", "owner": {"ref": "admin"}, "location": {"ref": "room_a"}}
        with self.assertRaisesRegex(seed_db.SeedError, "containment cycle"):
            self.seed()

    def test_pins_fill_holes_with_garbage(self):
        self.document["objects"]["program"]["dbref"] = 4
        dump = self.seed().dump({"admin": "!"})
        self.assertIn("\n#3\n<garbage>\n-1\n-1\n-1\n6\n", dump)
        self.assertIn("\n#2\n<garbage>\n-1\n-1\n-1\n6\n", dump)

    def test_locks_normalization_and_roundtrip_safe_values(self):
        obj = self.document["objects"]["program"]
        obj["properties"] = {
            "/lock": {"type": "lock", "value": {"all": [
                {"object": {"ref": "admin"}},
                {"not": {"property": {"path": "/@guest?", "value": "yes"}}}]}},
            "/empty": {"type": "string", "value": ""},
            "/zero": {"type": "integer", "value": 0},
            "/nothing": {"type": "ref", "value": {"special": "nothing"}},
            "/unlocked": {"type": "lock", "value": None},
        }
        seed = self.seed()
        self.assertEqual(seed.property_lines["program"], ["lock:4:(#1&!(@guest?:yes))"])
        self.assertEqual(sum("omitted backend-empty" in note for note in seed.notes), 4)
        for value in ("two words", "a|b", " leading", "a(b)", ""):
            with self.subTest(value=value):
                obj["properties"] = {"/lock": {"type": "lock", "value": {
                    "property": {"path": "/test", "value": value}}}}
                with self.assertRaises(seed_db.SeedError):
                    self.seed()

    def test_source_file_cannot_escape_through_path_or_symlink(self):
        with tempfile.TemporaryDirectory() as external:
            outside = Path(external) / "outside.muf"
            outside.write_text(": main ;")
            (self.root / "link.muf").symlink_to(outside)
            for name in (str(outside), "link.muf", "../" + outside.parent.name + "/outside.muf"):
                with self.subTest(name=name):
                    self.document["objects"]["program"]["source"] = {"file": name}
                    with self.assertRaisesRegex(seed_db.SeedError, "inside the seed"):
                        self.seed()

    def test_backend_buffer_limits_use_utf8_bytes_and_serialized_record_length(self):
        props = self.document["objects"]["program"].setdefault("properties", {})
        for value in ("a" * 4090, "é" * 2048):
            with self.subTest(value_length=len(value)):
                props["/test"] = {"type": "string", "value": value}
                with self.assertRaisesRegex(seed_db.SeedError, "buffer limit"):
                    self.seed()

    def test_utf8_property_and_lock_values(self):
        self.document["objects"]["program"]["properties"] = {
            "/label": {"type": "string", "value": "Café"},
            "/lock": {"type": "lock", "value": {"property": {"path": "/label", "value": "Café"}}},
        }
        seed = self.seed()
        self.assertIn("label:2:Café", seed.property_lines["program"])
        self.assertIn("lock:4:label:Café", seed.property_lines["program"])

    def test_complete_tuning_and_exact_string_encoding(self):
        self.document["tuning"] = {"muckname": {"type": "string", "value": " -Seed"},
                                   "player_start": {"type": "ref", "value": {"ref": "global"}}}
        seed = self.seed()
        self.assertIn("muckname=- -Seed", seed.tuning)
        for name in ("support_rwho", "rwho_passwd", "rwho_server", "rwho_interval"):
            self.assertFalse(any(line.startswith(name + "=") for line in seed.tuning))
        self.assertGreater(len(seed.tuning), 80)
        for name in ("unknown", "support_rwho"):
            with self.subTest(name=name):
                self.document["tuning"][name] = {"type": "integer", "value": 1}
                with self.assertRaisesRegex(seed_db.SeedError, "unknown fields"):
                    self.seed()
                del self.document["tuning"][name]

    def test_credentials_fail_closed_and_private_maps(self):
        seed = self.seed()
        with mock.patch("sys.stdin.isatty", return_value=False):
            with self.assertRaisesRegex(seed_db.SeedError, "missing password"):
                seed_db.credentials(seed, None, False)
        self.assertEqual(seed_db.credentials(seed, None, True), {"admin": "!"})
        private_map = self.root / "password-map.yaml"
        private_map.write_text("version: 1\nplayers:\n  admin: {disabled: true}\n")
        private_map.chmod(0o600)
        self.assertEqual(seed_db.credentials(seed, private_map, False), {"admin": "!"})
        private_map.chmod(0o640)
        with self.assertRaisesRegex(seed_db.SeedError, "private regular"):
            seed_db.password_map(private_map, seed)
        private_map.chmod(0o600)
        link = self.root / "link.yaml"
        link.symlink_to(private_map)
        with self.assertRaises(OSError):
            seed_db.password_map(link, seed)
        (self.root / ".git").mkdir()
        try:
            with self.assertRaisesRegex(seed_db.SeedError, "outside Git working trees"):
                seed_db.password_map(private_map, seed)
        finally:
            (self.root / ".git").rmdir()
        for entry in ("admin: {hash: invalid}", "program: {disabled: true}",
                      "admin: {disabled: false}", "admin: {hash: invalid, disabled: true}"):
            private_map.write_text("version: 1\nplayers:\n  " + entry + "\n")
            with self.subTest(entry=entry), self.assertRaisesRegex(seed_db.SeedError, "values withheld"):
                seed_db.password_map(private_map, seed)

    def test_runtime_hash_map_and_interactive_password(self):
        seed = self.seed()
        password = secrets.token_urlsafe(24)
        hashed = muckctl.hash_password(password).decode()
        private_map = self.root / "credentials.yaml"
        private_map.write_text(yaml.safe_dump({"version": 1, "players": {"admin": {"hash": hashed}}}))
        private_map.chmod(0o600)
        self.assertEqual(seed_db.credentials(seed, private_map, True), {"admin": hashed})
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("getpass.getpass", side_effect=[password, password]):
            actual = seed_db.credentials(seed, None, False)["admin"]
        self.assertTrue(muckctl.canonical_password_hash(actual.encode()))
        with mock.patch("sys.stdin.isatty", return_value=True), \
                mock.patch("getpass.getpass", side_effect=[password, "different"]):
            with self.assertRaisesRegex(seed_db.SeedError, "passwords must match"):
                seed_db.credentials(seed, None, False)

    def test_reproducibility_masks_only_structural_player_password(self):
        seed = self.seed()
        self.document["objects"] = dict(reversed(list(self.document["objects"].items())))
        second = self.seed()
        first_dump = seed.dump({"admin": "!"}).encode()
        hashed = muckctl.hash_password(secrets.token_urlsafe(24)).decode()
        second_dump = second.dump({"admin": hashed}).encode()

        def masked(data):
            begin, end, newline = muckctl.password_field(io.BytesIO(data), "SeedWizard")
            return data[:begin] + b"<password>" + newline + data[end:]

        self.assertEqual(masked(first_dump), masked(second_dump))
        self.assertEqual(seed.report(), second.report())
        self.assertEqual(seed.sources, second.sources)
        self.assertEqual(seed.macro_lines, second.macro_lines)
        first_output, second_output = self.root / "first", self.root / "second"
        seed_db.write_seed(seed, first_output, {"admin": "!"})
        seed_db.write_seed(second, second_output, {"admin": hashed})
        first_files = sorted(path.relative_to(first_output) for path in first_output.rglob("*") if path.is_file())
        second_files = sorted(path.relative_to(second_output) for path in second_output.rglob("*") if path.is_file())
        self.assertEqual(first_files, second_files)
        for path in first_files:
            left, right = (first_output / path).read_bytes(), (second_output / path).read_bytes()
            if path == Path("data/std-db.db"):
                left, right = masked(left), masked(right)
            self.assertEqual(left, right, path.as_posix())

    def test_staged_private_output_never_overwrites(self):
        seed = self.seed()
        output = self.root / "instance"
        seed_db.write_seed(seed, output, {"admin": "!"})
        files = sorted(path for path in output.rglob("*") if path.is_file())
        self.assertFalse((output / "data/wordlist.txt").exists())
        self.assertTrue(all(path.stat().st_mode & 0o077 == 0 for path in files))
        before = {path: path.read_bytes() for path in files}
        with self.assertRaisesRegex(seed_db.SeedError, "already exists"):
            seed_db.write_seed(seed, output, {"admin": "!"})
        self.assertEqual(before, {path: path.read_bytes() for path in files})
        with mock.patch.object(seed, "dump", side_effect=OSError("test write failure")):
            with self.assertRaisesRegex(OSError, "test write failure"):
                seed_db.write_seed(seed, self.root / "failed", {"admin": "!"})
        self.assertFalse((self.root / "failed").exists())
        self.assertFalse(list(self.root.glob(".seed-*")))

    def test_supported_minimal_seed(self):
        seed = seed_db.Seed(ROOT / "base/seed.example.yaml")
        self.assertEqual(len(seed.objects), 17)
        self.assertEqual(len(seed.sources), 10)
        self.assertEqual(seed.numbers["macro_compress"], 15)
        self.assertEqual(seed.numbers["macro_split"], 16)
        for name in ("compress", "split", "tell"):
            self.assertIn(name, seed.macro_lines)

    def test_extended_seed_contains_complete_curated_catalog_and_macros(self):
        seed = seed_db.Seed(ROOT / "base/seed.extended.yaml")
        catalog = seed_db.load_yaml(
            (ROOT / "base/muf_library/library-metadata.yaml").read_text(), "metadata")
        self.assertEqual(len(seed.objects), 41)
        self.assertEqual(len(seed.sources), 33)
        programs = {Path(obj["source"]["file"]).name: (key, obj)
                    for key, obj in seed.objects.items() if obj["type"] == "program"}
        self.assertEqual(programs.keys(), catalog["programs"].keys())
        for filename, metadata in catalog["programs"].items():
            with self.subTest(program=filename):
                key, obj = programs[filename]
                for field in ("name", "flags", "mucker_level", "source_dbref"):
                    self.assertEqual(obj[field], metadata[field])
                self.assertEqual(obj["properties"], metadata.get("properties", {}))
                for name in metadata.get("global_registrations", []):
                    self.assertEqual(seed.properties["global"]["/_reg/" + name],
                                     {"type": "ref", "value": {"ref": key}})
                for name, record in metadata.get("owner_definitions", {}).items():
                    self.assertEqual(seed.properties["admin"][name], record)
        for name, record in catalog["global_definitions"].items():
            self.assertEqual(seed.properties["global"][name], record)

        collected = (ROOT / "base/muf_library/macros").read_text().splitlines()
        expected = {collected[i]: collected[i + 1] for i in range(0, len(collected), 3)}
        actual = seed.document["macros"]
        self.assertEqual(len(actual), 46)
        self.assertEqual({name: record["definition"] for name, record in actual.items()}, expected)
        self.assertTrue(all(record["owner"] == {"ref": "admin"} for record in actual.values()))
        self.assertEqual(set(seed.macro_lines[2::3]), {"1"})
        self.assertIn(f"#{seed.numbers['macro_pmatch']} call",
                      seed.macro_lines[seed.macro_lines.index("pmatch") + 1])
        self.assertEqual(seed.macro_lines[seed.macro_lines.index("sqfuncs") + 1],
                         f"#{seed.numbers['macro_sqfuncs']}")
        self.assertEqual(seed.properties["global"]["/_reg/lib/wfcommand-1.3.0"],
                         seed.properties["global"]["/_reg/lib/wfcommand-test"])

    def test_extended_seed_has_fresh_guild_storage_and_only_starter_exits(self):
        seed = seed_db.Seed(ROOT / "base/seed.extended.yaml")
        store = seed.objects["guild_data"]
        self.assertEqual(store["type"], "thing")
        self.assertEqual(store["source_dbref"], 111113)
        self.assertEqual(store["owner"], {"ref": "admin"})
        self.assertEqual(store["location"], {"ref": "admin"})
        self.assertEqual(store["flags"], ["dark"])
        self.assertFalse(any(name.startswith("/_guild/") for name in seed.properties["guild_data"]))
        self.assertIn(f"$def guild-prop-location #{seed.numbers['guild_data']}\n",
                      seed.sources["cmd_guild"])
        self.assertEqual({key for key, obj in seed.objects.items() if obj["type"] == "exit"},
                         {"exit_out", "exit_lsedit", "exit_register"})
        self.assertEqual([key for key, obj in seed.objects.items() if obj["type"] == "player"], ["admin"])

    def test_cli_check_and_explicit_missing_password_policy(self):
        self.seed()
        command = [sys.executable, str(ROOT / "base/seed_db.py"), str(self.path)]
        result = subprocess.run([*command, "--check"], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["objects"]["program"]["dbref"], 2)
        output = self.root / "cli-instance"
        result = subprocess.run([*command, "--output", str(output)], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing password", result.stderr)
        self.assertFalse(output.exists())
        subprocess.run([*command, "--output", str(output), "--allow-missing-passwords"],
                       capture_output=True, text=True, check=True)
        self.assertEqual((output / "data/std-db.db").read_text(), self.seed().dump({"admin": "!"}))


@unittest.skipUnless(os.environ.get("SEED_SERVER_TESTS") == "1",
                     "set SEED_SERVER_TESTS=1 to build and exercise an isolated actual server")
class SeedServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="muck-seed-tests-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name)
        cls.source = cls.root / "build/src"
        cls.source.mkdir(parents=True)
        shutil.copytree(ROOT / "include", cls.root / "build/include")
        for path in [*(ROOT / "src").glob("*.c"), ROOT / "src/Makefile", ROOT / "src/mkversion.sh"]:
            shutil.copy2(path, cls.source / path.name)
        cls.run_command(["make", "-j2", "netmuck", "resolver"], cls.source)

    @staticmethod
    def run_command(command, cwd, input=None):
        result = subprocess.run(command, cwd=cwd, input=input, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if result.returncode:
            raise AssertionError(f"Command {command[0]} failed ({result.returncode}):\n{result.stdout[-8000:]}")
        return result.stdout

    def check_native_seed(self, filename, programs):
        seed = seed_db.Seed(ROOT / "base" / filename)
        instance = self.root / filename
        seed_db.write_seed(seed, instance, {"admin": "!"})
        server = str(self.source / "netmuck")
        self.run_command([server, "-convert", "data/std-db.db", "data/converted.db"], instance)
        self.assertTrue((instance / "data/converted.db").read_bytes().endswith(b"***END OF DUMP***\n"))
        output = self.run_command([server, "-insanity", "data/std-db.db", "data/sanity.db"],
                                  instance, "s\nq\n")
        self.assertIn("Searching for orphan objects", output)
        self.assertNotIn("appears to be", output)
        self.assertNotIn("WARNING", output)
        self.assertNotIn("VIOLATION", output)
        self.assertNotIn('Object "', output)
        flags = ["-m32", "-std=gnu17", "-DHAVE_CONFIG_H", "-I../include",
                 "-Wno-error=implicit-function-declaration"]
        self.run_command(["gcc", *flags, "-Dmain=seed_server_main", "-c", "interface.c",
                          "-o", "seed_interface.o"], self.source)
        objects = [str(path) for path in sorted(self.source.glob("*.o"))
                   if path.name not in ("interface.o", "resolver.o")]
        harness = self.root / "seed-harness"
        self.run_command(["gcc", *flags, str(ROOT / "tests/seed_database.c"), *objects,
                          "-o", str(harness), "-lm", "-lnsl", "-lssl", "-lcrypt", "-lcrypto"], self.source)
        try:
            output = self.run_command([str(harness), str(programs)], instance)
        except AssertionError as error:
            logs = "\n".join(path.read_text(errors="replace")[-8000:]
                             for path in sorted((instance / "logs").glob("*")))
            raise AssertionError(f"{error}\nServer logs:\n{logs}") from None
        self.assertIn("lsedit passed", output)

    def test_native_loader_sanity_compilation_and_commands(self):
        self.check_native_seed("seed.example.yaml", 10)

    def test_extended_native_loader_sanity_compilation_and_commands(self):
        self.check_native_seed("seed.extended.yaml", 33)

    def test_uncompressed_property_bytes_and_legacy_flags_round_trip(self):
        seed = seed_db.Seed(ROOT / "base/seed.example.yaml")
        instance = self.root / "property-bytes"
        seed_db.write_seed(seed, instance, {"admin": "!"})
        database = instance / "data/std-db.db"
        data = database.read_bytes()
        records = b"raw-byte:2:\xff\x80\nlegacy-flag:10:Caf\xc3\xa9\n"
        database.write_bytes(data.replace(b"*Props*\n", b"*Props*\n" + records, 1))
        server = str(self.source / "netmuck")
        self.run_command([server, "-convert", "data/std-db.db", "data/first.db"], instance)
        self.run_command([server, "-convert", "data/first.db", "data/second.db"], instance)
        for name in ("first.db", "second.db"):
            result = (instance / "data" / name).read_bytes()
            self.assertEqual(int(result.split(b"\n", 4)[2]) & 2, 0)
            self.assertIn(b"raw-byte:2:\xff\x80\n", result)
            self.assertIn(b"legacy-flag:10:Caf\xc3\xa9\n", result)

    def test_rejects_compressed_and_legacy_databases(self):
        seed = seed_db.Seed(ROOT / "base/seed.example.yaml")
        instance = self.root / "unsupported-db"
        seed_db.write_seed(seed, instance, {"admin": "!"})
        original = (instance / "data/std-db.db").read_bytes()
        lines = original.split(b"\n", 3)
        compressed = b"\n".join((lines[0], lines[1], b"3", lines[3]))
        for name, data, message in (
            ("compressed", compressed, "Compressed databases are not supported"),
            ("legacy", b"***Foxen4 TinyMUCK DUMP Format***\n0\n", "Unsupported database format"),
            ("legacy-delta", original + b"***Foxen4 Deltas Dump Extention***\n",
             "Unsupported legacy delta format"),
            ("missing-props", original.replace(b"*Props*\n", b"", 1),
             "Invalid Foxen5 property header"),
            ("legacy-props", original.replace(b"*Props*\n", b"***Property list start ***\n", 1),
             "Invalid Foxen5 property header"),
        ):
            with self.subTest(name=name):
                source = instance / f"data/{name}.db"
                source.write_bytes(data)
                delta = instance / "data/deltas-file"
                delta.write_bytes(b"preserve pending delta")
                result = subprocess.run([str(self.source / "netmuck"), "-convert", str(source),
                                         f"data/{name}-out.db"], cwd=instance,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=180)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stdout)
                self.assertFalse((instance / f"data/{name}-out.db").exists())
                self.assertEqual(delta.read_bytes(), b"preserve pending delta")

    def test_foxen5_delta_and_legacy_antilock_are_preserved(self):
        settings = self.control_instance("foxen5-delta")
        original = settings.db_in.read_bytes()
        lines = original.splitlines(keepends=True)
        parameter_count = int(lines[3])
        lines[2] = b"0\n"
        del lines[3:4 + parameter_count]
        original = b"".join(lines)
        start = original.index(b"\n#2\n") + 1
        end = original.index(b"\n#1\n", start) + 1
        delta = original[start:end].splitlines(keepends=True)
        delta[5] = f"{int(delta[5]) | 8}\n".encode()
        props = delta.index(b"*Props*\n")
        delta.insert(props + 1, b"_/lok:4:key:yes\n")
        delta.insert(props + 2, b"delta-test:2:updated\n")
        settings.db_in.write_bytes(
            original + b"***Foxen5 Deltas Dump Extention***\n" + b"".join(delta) + b"***END OF DUMP***\n")
        self.run_command([str(settings.binary), "-convert", str(settings.db_in),
                          "data/converted.db"], settings.root)
        process = self.native_process(settings)
        muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)
        for path in (settings.root / "data/converted.db", settings.db_out):
            output = path.read_bytes()
            self.assertIn(b"delta-test:2:updated\n", output)
            self.assertRegex(output, rb"_/lok:4:!.*key:yes")

    def test_legacy_rwho_tuning_is_discarded_from_database_and_parameter_file(self):
        names = ("rwho_passwd", "rwho_server", "rwho_interval", "support_rwho")
        seed = seed_db.Seed(ROOT / "base/seed.example.yaml")
        instance = self.root / "legacy-rwho"
        seed_db.write_seed(seed, instance, {"admin": "!"})
        server = str(self.source / "netmuck")
        database = instance / "data/std-db.db"
        lines = database.read_bytes().splitlines(keepends=True)
        self.assertEqual(lines[0], b"***Foxen5 TinyMUCK DUMP Format***\n")
        self.assertTrue(int(lines[2]) & 1)
        legacy = (b"RWHO_PASSWD=-DB_FAKE_SECRET\n", b"RWHO_SERVER=-old.example\n",
                  b"RWHO_INTERVAL=4m\n", b"SUPPORT_RWHO=yes\n")
        lines[3] = f"{int(lines[3]) + len(legacy)}\n".encode()
        lines[4:4] = legacy
        muckname = next(i for i, line in enumerate(lines) if line.startswith(b"muckname="))
        lines[muckname] = b"muckname=-Database marker\n"
        database.write_bytes(b"".join(lines))

        parmfile = instance / "data/parmfile.cfg"
        with parmfile.open("a") as stream:
            stream.write("rwho_passwd=-FILE_FAKE_SECRET\nrwho_server=-old.example\n"
                         "rwho_interval=4m\nsupport_rwho=yes\nmuckname=-File marker\n")

        output = self.run_command([server, "-convert", str(database), "data/converted.db"], instance)
        for name in names:
            self.assertIn(f"Ignoring obsolete tuning parameter {name}.", output)
            self.assertIn(f"Ignoring obsolete tuning parameter {name.upper()}.", output)
        self.assertNotIn("FAKE_SECRET", output)
        for path in (instance / "data/converted.db", parmfile):
            saved = path.read_text()
            self.assertNotIn("FAKE_SECRET", saved)
            for name in names:
                self.assertNotIn(name + "=", saved.lower())
            self.assertIn("muckname=Database marker", saved)
        self.assertTrue((instance / "data/converted.db").read_bytes().endswith(b"***END OF DUMP***\n"))

    def test_additional_object_payloads_locks_and_numbering_holes(self):
        document = {
            "version": 1, "database": {"format": "foxen5", "epoch": 123},
            "tuning": {"player_start": {"type": "ref", "value": {"ref": "start"}},
                       "muckname": {"type": "string", "value": " -Seed"}},
            "objects": {
                "global": {"dbref": 0, "type": "room", "name": "Global", "owner": {"ref": "admin"}},
                "admin": {"dbref": 1, "type": "player", "name": "Admin", "owner": {"ref": "admin"},
                          "location": {"ref": "start"}, "home": {"ref": "start"}, "flags": ["wizard"]},
                "start": {"dbref": 2, "type": "room", "name": "Start", "owner": {"ref": "admin"},
                          "location": {"ref": "global"}},
                "guest": {"dbref": 3, "type": "player", "name": "Tester", "owner": {"ref": "guest"},
                          "location": {"ref": "start"}, "home": {"ref": "start"}, "pennies": 17},
                "exit": {"type": "exit", "name": "test", "owner": {"ref": "admin"},
                         "location": {"ref": "start"}, "destinations": [
                             {"special": "home"}, {"ref": "thing"}]},
                "unused": {"dbref": 8, "type": "garbage", "name": "<unused>"},
                "thing": {"dbref": 10, "type": "thing", "name": "Thing", "owner": {"ref": "admin"},
                          "location": {"ref": "admin"}, "home": {"ref": "admin"}, "value": 42,
                          "flags": ["dark"], "flags_extra": 0x1000,
                          "properties": {
                              "/test/ref": {"type": "ref", "value": {"special": "home"}},
                              "/test/utf8-lock": {"type": "lock", "value": {
                                  "property": {"path": "/test/utf8", "value": "Café"}}},
                              "/test/lock": {"type": "lock", "value": {"any": [
                                  {"object": {"ref": "admin"}}, {"object": {"ref": "start"}}]}}}},
            },
        }
        source = self.root / "payloads.yaml"
        source.write_text(yaml.safe_dump(document))
        seed = seed_db.Seed(source)
        instance = self.root / "payloads"
        seed_db.write_seed(seed, instance, {"admin": "!", "guest": "!"})
        server = str(self.source / "netmuck")
        self.run_command([server, "-convert", "data/std-db.db", "data/converted.db"], instance)
        converted = (instance / "data/converted.db").read_text()
        self.assertIn("\n11\n1\n", converted)
        self.assertIn("\nmuckname= -Seed\n", converted)
        self.assertIn("\nplayer_start=#2\n", converted)
        self.assertIn("test/ref:5:-3", converted)
        self.assertIn("test/utf8-lock:4:test/utf8:Café", converted)
        self.assertRegex(converted, r"test/lock:4:\(?#1\|#2\)?")
        for name in ("Admin", "Tester"):
            muckctl.password_field(io.BytesIO(converted.encode()), name)
        output = self.run_command([server, "-insanity", "data/std-db.db", "data/sanity.db"],
                                  instance, "s\nq\n")
        self.assertIn("Searching for orphan objects", output)
        self.assertNotIn('Object "', output)

    def test_backend_tuning_snapshot_matches_native_table(self):
        helper = self.root / "dump-tuning"
        self.run_command(["gcc", "-m32", "-std=gnu17", "-DHAVE_CONFIG_H", "-Iinclude",
                          "-ffunction-sections", "-fdata-sections", "tests/dump_seed_tuning.c",
                          "-Wl,--gc-sections", "-o", str(helper)], ROOT)
        actual = json.loads(self.run_command([str(helper)], self.root))
        expected = seed_db.load_yaml((ROOT / "base/seed-tuning.yaml").read_text(), "backend")
        self.assertEqual(expected, actual)

    def control_instance(self, name, output="data/std-db.new"):
        instance = self.root / name
        seed_db.write_seed(seed_db.Seed(ROOT / "base/seed.example.yaml"), instance, {"admin": "!"})
        for binary in ("netmuck", "resolver"):
            shutil.copy2(self.source / binary, instance / binary)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        config = instance / "muckctl.ini"
        config.write_text(f"[muck]\nports = {port}\ndb_out = {output}\ntimeout = 10\n")
        return muckctl.settings(muckctl.parser().parse_args(["start", "--config", str(config)]))[0]

    def native_process(self, settings):
        def no_core():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        with (settings.root / "logs/stdouterr.log").open("ab") as log:
            process = subprocess.Popen(
                [str(settings.binary), "--", str(settings.db_in), str(settings.db_out), *settings.ports],
                cwd=settings.root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                preexec_fn=no_core)
        self.addCleanup(self.cleanup_process, process)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail((settings.root / "logs/stdouterr.log").read_text(errors="replace"))
            try:
                muckctl.control_request(settings, "status", timeout=0.2)
                return process
            except muckctl.ControlUnavailable:
                time.sleep(0.05)
        self.fail("Actual server control channel did not become ready")

    @staticmethod
    def cleanup_process(process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)

    def test_native_local_control_graceful_restart_and_stop(self):
        settings = self.control_instance("control-lifecycle")
        original = self.native_process(settings)
        self.assertEqual((settings.root / "run").stat().st_mode & 0o777, 0o700)
        self.assertEqual((settings.root / "run/control.sock").stat().st_mode & 0o777, 0o600)
        spawned = []
        popen = subprocess.Popen
        def spawn(*args, **kwargs):
            process = popen(*args, **kwargs)
            spawned.append(process)
            self.addCleanup(self.cleanup_process, process)
            return process
        with mock.patch.object(muckctl.subprocess, "Popen", side_effect=spawn):
            self.assertEqual(muckctl.main(["restart", "--config", str(settings.root / "muckctl.ini")]), 0)
        self.assertEqual(original.wait(timeout=5), 0)
        self.assertEqual(len(spawned), 1)
        self.assertNotEqual(spawned[0].pid, original.pid)
        muckctl.stop(settings)
        self.assertEqual(spawned[0].wait(timeout=5), 0)
        self.assertFalse(Path(str(settings.db_out) + ".PANIC").exists())
        self.assertFalse((settings.root / "data/deltas-file").exists())
        self.assertFalse((settings.root / "run/control.sock").exists())
        muckctl.require_dump(settings.db_out)
        packet = (settings.root / "run/control.shutdown").read_bytes()
        request_id = packet.split()[2].decode()
        reply = muckctl.shutdown_receipt(settings, request_id)
        self.assertEqual(reply.state, "completed")
        self.assertEqual(muckctl.main(["control-status", request_id, "--config",
                                      str(settings.root / "muckctl.ini")]), 0)

    def test_autostart_compilation_loads_properties_before_delta_creation(self):
        settings = self.control_instance("autostart")
        seed = seed_db.Seed(ROOT / "base/seed.example.yaml")
        program = seed.numbers["cmd_register"]
        lines = settings.db_in.read_text().splitlines()
        flags = lines.index(f"#{program}") + 5
        lines[flags] = str(int(lines[flags]) | 0x20000)
        settings.db_in.write_text("\n".join(lines) + "\n")
        (settings.root / f"muf/{program}.m").write_text(
            '$include $lib/strings\n: main #0 "_test/autostart" "ready" setprop ;\n')
        process = self.native_process(settings)
        time.sleep(0.5)
        muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)
        self.assertIn("_test/autostart:2:ready", settings.db_out.read_text())

    @staticmethod
    def receive_until(connection, marker):
        data = b""
        while marker not in data:
            block = connection.recv(65536)
            if not block:
                raise AssertionError(f"Connection closed before {marker!r}: {data!r}")
            data += block
        return data

    def test_native_backup_freezes_memory_and_sources_with_separate_tune_messages(self):
        settings = self.control_instance("control-backup")
        password = secrets.token_urlsafe(24)
        data = settings.db_in.read_bytes()
        begin, end, newline = muckctl.password_field(io.BytesIO(data), "SeedWizard")
        settings.db_in.write_bytes(data[:begin] + muckctl.hash_password(password) + newline + data[end:])
        exclusions = settings.root / "data/backup-excludes"
        exclusions.write_text("# Old database copies\ndata/std-db.*\n")
        for suffix in ("old", "new.compressed", "new.decompressed", "testing", "testing.PANIC"):
            (settings.root / ("data/std-db." + suffix)).write_bytes(("old " + suffix).encode())
        (settings.root / "data/important.txt").write_text("keep this")
        process = self.native_process(settings)
        with socket.create_connection(("127.0.0.1", int(settings.ports[0])), timeout=5) as player:
            player.sendall(f"connect SeedWizard {password}\n@tune backup_mesg=BACKUP-START\n".encode())
            self.receive_until(player, b"Parameter set.")
            for name, value in (("backupdone_mesg", "BACKUP-READY"), ("backupfail_mesg", "BACKUP-FAILED"),
                                ("dumping_mesg", "ORDINARY-DUMP-START"), ("dumpdone_mesg", "ORDINARY-DUMP-DONE")):
                player.sendall(f"@tune {name}={value}\n".encode())
                self.receive_until(player, b"Parameter set.")
            player.sendall(b"@set #2=backup-check:before\n")
            self.receive_until(player, b"Property set.")
            program = next((settings.root / "muf").glob("*.m"))
            before = program.read_bytes()
            key = settings.root / "data/localhost.pem"
            key.write_bytes(b"test key placeholder")
            (settings.root / "data/ssl_key.pem").symlink_to("localhost.pem")
            (settings.root / "muf/key-alias.pem").symlink_to("../data/ssl_key.pem")
            open_archive = tarfile.open
            def while_archiving(*args, **kwargs):
                if len(args) > 1 and args[1] == "w:bz2":
                    stages = list((settings.root / "run").glob("backup-*"))
                    self.assertEqual(len(stages), 1)
                    staged_data = stages[0] / "files/data"
                    self.assertEqual(sorted(path.name for path in staged_data.glob("std-db.*")), ["std-db.db"])
                    self.assertTrue((stages[0] / "database.db").samefile(staged_data / "std-db.db"))
                    self.assertEqual((staged_data / "important.txt").read_text(), "keep this")
                    messages = self.receive_until(player, b"BACKUP-READY")
                    self.assertIn(b"BACKUP-START", messages)
                    self.assertNotIn(b"ORDINARY-DUMP", messages)
                    program.write_bytes(b"source changed after snapshot\n")
                    key.write_bytes(b"key changed after snapshot")
                    player.sendall(b"@set #2=backup-check:after\n")
                    self.receive_until(player, b"Property set.")
                    self.assertEqual(muckctl.control_request(settings, "status").state, "completed")
                return open_archive(*args, **kwargs)
            with mock.patch.object(muckctl.tarfile, "open", side_effect=while_archiving):
                archive_path = muckctl.backup(settings, "native")
            with tarfile.open(archive_path) as archive:
                saved = archive.extractfile("data/std-db.db").read()
                self.assertNotIn("data/std-db.new", archive.getnames())
                for suffix in ("old", "new.compressed", "new.decompressed", "testing", "testing.PANIC"):
                    self.assertNotIn("data/std-db." + suffix, archive.getnames())
                self.assertEqual(archive.extractfile("data/important.txt").read(), b"keep this")
                self.assertIn(b"data/std-db.*", archive.extractfile("data/backup-excludes").read())
                self.assertEqual(archive.extractfile(program.relative_to(settings.root).as_posix()).read(), before)
                self.assertIn(b"backup_mesg=BACKUP-START", archive.extractfile("data/parmfile.cfg").read())
                self.assertNotIn("data/deltas-file", archive.getnames())
                self.assertTrue(archive.getmember("data/ssl_key.pem").issym())
                self.assertEqual(archive.getmember("data/ssl_key.pem").linkname, "localhost.pem")
                restored = self.root / "restored-backup"
                restored.mkdir()
                archive.extractall(restored, filter="data")
            self.assertFalse(list((settings.root / "run").glob("backup-*")))
            self.assertEqual((settings.root / "data/std-db.old").read_bytes(), b"old old")
            self.assertTrue((restored / "data/ssl_key.pem").is_symlink())
            self.assertEqual((restored / "muf/key-alias.pem").read_bytes(), b"test key placeholder")
            (restored / "logs").mkdir()
            self.run_command([str(settings.binary), "-convert",
                              "data/std-db.db", "data/converted.db"], restored)
            converted = (restored / "data/converted.db").read_bytes()
            values = [line.split(b":", 2)[2] for line in converted.splitlines()
                      if line.startswith(b"backup-check:")]
            self.assertEqual(values, [b"before"])
            output = self.run_command([str(settings.binary), "-insanity",
                                       "data/std-db.db", "data/sanity.db"], restored, "s\nq\n")
            self.assertIn("Searching for orphan objects", output)
            self.assertNotIn("VIOLATION", output)
            self.assertNotIn('Object "', output)
            for name in ("netmuck", "resolver"):
                shutil.copy2(self.source / name, restored / name)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                restored_port = listener.getsockname()[1]
            restored_settings = replace(
                settings, root=restored, binary=restored / "netmuck",
                db_in=restored / "data/std-db.db", db_out=restored / "data/std-db.new",
                db_old=restored / "data/std-db.old", ports=(str(restored_port),))
            restored_process = self.native_process(restored_settings)
            muckctl.stop(restored_settings)
            self.assertEqual(restored_process.wait(timeout=5), 0)
            player.sendall(b"@tune dbdump_warning=no\n")
            self.receive_until(player, b"Parameter set.")
            outside = self.root / "outside-backup-messages"
            outside.write_text("not part of the backup")
            unsafe = settings.root / "muf/unsafe"
            unsafe.symlink_to(os.path.relpath(outside, unsafe.parent))
            reply = muckctl.control_request(settings, "backup")
            self.assertEqual(reply.state, "failed")
            messages = self.receive_until(player, b"BACKUP-FAILED")
            self.assertIn(b"BACKUP-START", messages)
            self.assertNotIn(b"ORDINARY-DUMP", messages)
            self.assertEqual(outside.read_text(), "not part of the backup")
            unsafe.unlink()
            muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_native_backup_copy_failure_is_queryable_and_server_stays_running(self):
        settings = self.control_instance("control-backup-failure")
        process = self.native_process(settings)
        outside = self.root / "not-instance-data"
        outside.write_text("must not be followed")
        unsafe = settings.root / "muf/unsafe"
        unsafe.symlink_to(outside)
        request_id = "e" * 32
        reply = muckctl.control_request(settings, "backup", request_id)
        self.assertEqual((reply.state, reply.detail), ("failed", "snapshot-failed"))
        self.assertEqual(muckctl.control_request(settings, "query", request_id), reply)
        self.assertEqual(muckctl.control_request(settings, "status").state, "completed")
        self.assertIsNone(process.poll())
        self.assertEqual(outside.read_text(), "must not be followed")
        unsafe.unlink()
        for target in ("missing.pem", "unsafe", ".", str(settings.db_in),
                       f"../../{settings.root.name}/data/std-db.db"):
            with self.subTest(target=target):
                unsafe.symlink_to(target)
                self.assertEqual(muckctl.control_request(settings, "backup").state, "failed")
                unsafe.unlink()
        os.mkfifo(unsafe)
        self.assertEqual(muckctl.control_request(settings, "backup").state, "failed")
        self.assertEqual(muckctl.control_request(settings, "status").state, "completed")
        unsafe.unlink()
        muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_native_backup_checkpoint_failure_does_not_confirm_snapshot(self):
        for failure in ("parameters", "delta"):
            with self.subTest(failure=failure):
                settings = self.control_instance("control-backup-checkpoint-failure-" + failure)
                process = self.native_process(settings)
                target = settings.root / ("data/parmfile.cfg" if failure == "parameters" else "data/deltas-file")
                target.unlink()
                target.mkdir()
                before = set(settings.backup_dir.glob("*.tar.bz2"))
                with self.assertRaisesRegex(muckctl.ControlError, "snapshot-failed"):
                    muckctl.backup(settings, "")
                self.assertEqual(set(settings.backup_dir.glob("*.tar.bz2")), before)
                self.assertEqual(muckctl.control_request(settings, "status").state, "completed")
                target.rmdir()
                muckctl.stop(settings)
                self.assertEqual(process.wait(timeout=5), 0)

    def test_native_invalid_backup_exclusions_fail_without_publishing(self):
        settings = self.control_instance("control-backup-invalid-exclusions")
        process = self.native_process(settings)
        path = settings.root / "data/backup-excludes"
        for content in ("../outside\n", "data/../../outside\n", "muf/*\n", "data/abc\0def\n"):
            with self.subTest(content=content):
                path.write_bytes(content.encode())
                reply = muckctl.control_request(settings, "backup-filtered")
                self.assertEqual((reply.state, reply.detail), ("failed", "snapshot-failed"))
                self.assertEqual(muckctl.control_request(settings, "status").state, "completed")
        path.unlink()
        muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_native_resume_archives_ready_snapshot_without_recheckpointing(self):
        settings = self.control_instance("control-backup-resume")
        process = self.native_process(settings)
        request_id = "c" * 32
        reply = muckctl.control_request(settings, "backup-filtered", request_id)
        self.assertEqual((reply.state, reply.detail), ("completed", "snapshot-ready"))
        staged = settings.root / ("run/backup-" + request_id) / "files/data"
        self.assertFalse((staged / "std-db.db").exists())
        self.assertFalse((staged / "std-db.new").exists())
        checkpoint = settings.db_out.stat().st_mtime_ns
        command = ["backup", "--config", str(settings.root / "muckctl.ini"), "--resume", request_id]
        self.assertEqual(muckctl.main(command), 0)
        self.assertEqual(settings.db_out.stat().st_mtime_ns, checkpoint)
        archives = set(settings.backup_dir.glob(settings.root.name + "-*.tar.bz2"))
        self.assertEqual(len(archives), 1)
        self.assertFalse((settings.root / ("run/backup-" + request_id)).exists())
        self.assertEqual(muckctl.main(command), 1)
        self.assertEqual(set(settings.backup_dir.glob(settings.root.name + "-*.tar.bz2")), archives)
        muckctl.stop(settings)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_native_shutdown_save_failure_does_not_restart(self):
        for failure in ("database", "macros", "parameters"):
            with self.subTest(failure=failure):
                output = "data/unwritable/std-db.new" if failure == "database" else "data/std-db.new"
                settings = self.control_instance("control-save-failure-" + failure, output)
                if failure == "database":
                    settings.db_out.parent.mkdir()
                process = self.native_process(settings)
                original = settings.db_in.read_bytes()
                if failure == "database":
                    parent = settings.db_out.parent
                    parent.rmdir()
                    parent.write_bytes(b"not a directory")
                else:
                    path = settings.root / ("muf/macros" if failure == "macros" else "data/parmfile.cfg")
                    path.unlink()
                    path.mkdir()
                with mock.patch.object(muckctl, "start") as start:
                    self.assertEqual(muckctl.main(["restart", "--config", str(settings.root / "muckctl.ini")]), 1)
                    start.assert_not_called()
                self.assertEqual(process.wait(timeout=5), 1)
                self.assertEqual(settings.db_in.read_bytes(), original)
                self.assertTrue((settings.root / "data/deltas-file").exists())
                self.assertIn(b"shutdown failed", (settings.root / "run/control.shutdown").read_bytes())


if __name__ == "__main__":
    unittest.main()
