#!/usr/bin/env python3
"""Build a fresh Foxen5 database from a credential-free seed description."""

import argparse
import copy
import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import warnings

import yaml

from muckctl import ControlError, canonical_password_hash, hash_password


class SeedError(ValueError):
    pass


class SeedLoader(yaml.SafeLoader):
    yaml_implicit_resolvers = copy.deepcopy(yaml.SafeLoader.yaml_implicit_resolvers)

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent) or self.peek_event().anchor is not None:
            raise SeedError("YAML aliases and anchors are not supported")
        if self.peek_event().tag is not None:
            raise SeedError("Explicit YAML tags are not supported")
        depth = getattr(self, "seed_depth", 0)
        if depth >= 64:
            raise SeedError("YAML nesting exceeds 64 levels")
        self.seed_depth = depth + 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.seed_depth = depth

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key == "<<":
                raise SeedError("YAML mapping keys must be strings; merge keys are not supported")
            if key in result:
                raise SeedError(f"Duplicate YAML key at line {key_node.start_mark.line + 1}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


for first, resolvers in SeedLoader.yaml_implicit_resolvers.items():
    SeedLoader.yaml_implicit_resolvers[first] = [
        (tag, pattern) for tag, pattern in resolvers
        if tag not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:int", "tag:yaml.org,2002:float",
                       "tag:yaml.org,2002:timestamp")
    ]
SeedLoader.add_implicit_resolver("tag:yaml.org,2002:bool",
                                re.compile(r"^(?:true|false)$"), list("tf"))
SeedLoader.add_implicit_resolver("tag:yaml.org,2002:int",
                                re.compile(r"^[-+]?(?:[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$"),
                                list("-+0123456789"))
SeedLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
               r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"),
    list("-+0123456789."))


def yaml_integer(loader, node):
    value = loader.construct_scalar(node)
    if len(value) > 1024:
        raise SeedError("YAML integer exceeds backend numeric limits")
    return int(value, 0 if value.lstrip("+-").startswith(("0o", "0x")) else 10)


SeedLoader.add_constructor("tag:yaml.org,2002:int", yaml_integer)

TYPES = {"room": 0, "thing": 1, "exit": 2, "player": 3, "program": 4, "garbage": 6}
FLAGS = {
    "wizard": 0x10, "link_ok": 0x20, "dark": 0x40, "sticky": 0x100,
    "builder": 0x200, "chown_ok": 0x400, "jump_ok": 0x800, "kill_ok": 0x4000,
    "haven": 0x10000, "abode": 0x20000, "quell": 0x80000,
    "vehicle": 0x1000000, "zombie": 0x2000000, "xforcible": 0x8000000,
}
ALIASES = {"setuid": ("program", "sticky"), "bound": ("program", "builder"),
           "harduid": ("program", "haven"), "autostart": ("program", "abode"),
           "zone": ("room", "zombie")}
SPECIALS = {"nothing": -1, "ambiguous": -2, "home": -3}
COMMON = {"type", "name", "owner", "dbref", "source_dbref", "location", "flags",
          "flags_extra", "mucker_level", "timestamps", "properties", "registrations",
          "contents", "exits"}
SPECIFIC = {"room": {"dropto"}, "thing": {"home", "value"},
            "player": {"home", "pennies"}, "exit": {"destinations"},
            "program": {"source"}, "garbage": set()}
CONTAINERS = {"room", "player", "thing"}
PROP_TYPES = {"string": 2, "integer": 3, "lock": 4, "ref": 5}
NOTHING = {"special": "nothing"}
RUNTIME_TEXT = ("edit-help.txt", "help.txt", "man.txt", "motd.txt", "mssp.txt",
                "news.txt", "welcome.txt", "wordlist.txt")


def fail(path: str, message: str):
    raise SeedError(f"{path}: {message}")


def mapping(value, path: str, allowed=None, required=()):
    if not isinstance(value, dict):
        fail(path, "expected a mapping")
    if allowed is not None and value.keys() - set(allowed):
        fail(path, "unknown fields: " + ", ".join(sorted(value.keys() - set(allowed))))
    if set(required) - value.keys():
        fail(path, "missing fields: " + ", ".join(sorted(set(required) - value.keys())))
    return value


def sequence(value, path: str):
    if not isinstance(value, list):
        fail(path, "expected a sequence")
    return value


def integer(value, path: str, minimum=-(2**31), maximum=2**31 - 1) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        fail(path, f"expected integer in {minimum}..{maximum}")
    return value


def line(value, path: str, nonempty=False) -> str:
    if not isinstance(value, str) or any(c in value for c in "\x00\r\n"):
        fail(path, "expected single-line text without NUL/CR/LF")
    if nonempty and not value.strip():
        fail(path, "text must not be empty")
    if len(value.encode("utf-8")) > 4094:
        fail(path, "line exceeds the Foxen5 buffer limit")
    return value


def property_path(value, path: str) -> str:
    value = line(value, path, True)
    if not value.startswith("/") or ":" in value or any(not part for part in value[1:].split("/")):
        fail(path, "expected /path with no empty components, trailing slash, or colon")
    return value


def load_yaml(stream, label: str):
    try:
        return yaml.load(stream, Loader=SeedLoader)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        suffix = f" at line {mark.line + 1}" if mark is not None else ""
        raise SeedError(f"{label}: invalid or unsupported YAML{suffix}") from None


def muf_tokens(text: str, path: str):
    """Yield source spans using this compiler's non-nested comment/string rules."""
    i = 0
    while i < len(text):
        if text[i] in " \t\n\r\v\f":
            i += 1
            continue
        start = i
        if text[i] == "(":
            end = text.find(")", i + 1)
            if end < 0:
                fail(path, f"line {text.count(chr(10), 0, i) + 1}: unterminated MUF comment")
            i = end + 1
            continue
        if text[i] == '"':
            i += 1
            while i < len(text) and text[i] != '"':
                if text[i] == "\n" or (text[i] == "\\" and text[i:i + 2] == "\\\n"):
                    fail(path, f"line {text.count(chr(10), 0, start) + 1}: unterminated MUF string")
                if text[i] == "\\":
                    i += 1
                i += 1
            if i >= len(text):
                fail(path, f"line {text.count(chr(10), 0, start) + 1}: unterminated MUF string")
            i += 1
        else:
            while i < len(text) and text[i] not in " \t\n\r\v\f":
                i += 1
        token = text[start:i]
        yield start, i, token
        if token.lower() == "$echo":
            end = text.find("\n", i)
            i = len(text) if end < 0 else end


class Seed:
    def __init__(self, path: Path):
        self.path = path.resolve(strict=True)
        with self.path.open(encoding="utf-8") as stream:
            self.document = mapping(load_yaml(stream, "seed"), "seed",
                                    {"version", "database", "objects", "tuning", "macros"},
                                    {"version", "database", "objects"})
        integer(self.document["version"], "version", 1, 1)
        database = mapping(self.document["database"], "database", {"format", "epoch"}, {"format"})
        if database["format"] != "foxen5":
            fail("database.format", "only foxen5 is supported")
        self.epoch = integer(database.get("epoch", 0), "database.epoch", 0)
        self.objects = mapping(self.document["objects"], "objects")
        self.numbers = {}
        self.legacy = {}
        self.by_number = {}
        self.properties = {}
        self.sources = {}
        self.locations = {}
        self.chains = {}
        self.next = {}
        self.flag_bits = {}
        self.notes = set()
        self.dependencies = []
        self._number()
        self._objects()
        self._topology()
        self._registrations()
        self._sources()
        self._tuning()
        self._macros()
        self.notes.add("Static dependencies cannot prove dynamic calls or complete MUF compilation.")

    def _number(self):
        used = set()
        for key, obj in sorted(self.objects.items()):
            if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                fail(f"objects.{key}", "invalid symbolic ID")
            mapping(obj, f"objects.{key}", required={"type", "name"})
            kind = obj["type"]
            if not isinstance(kind, str) or kind not in TYPES:
                fail(f"objects.{key}.type", "unsupported object type")
            mapping(obj, f"objects.{key}", COMMON | SPECIFIC[kind],
                    {"type", "name"} | ({"owner"} if kind != "garbage" else set()))
            if "dbref" in obj:
                number = integer(obj["dbref"], f"objects.{key}.dbref", 0, 1000000)
                if number in used:
                    fail(f"objects.{key}.dbref", "duplicate pinned dbref")
                used.add(number)
                self.numbers[key] = number
            if "source_dbref" in obj:
                old = integer(obj["source_dbref"], f"objects.{key}.source_dbref", 0)
                if old in self.legacy:
                    fail(f"objects.{key}.source_dbref", "duplicate legacy dbref")
                self.legacy[old] = key
        candidate = 0
        for key in sorted(self.objects):
            if key not in self.numbers:
                while candidate in used:
                    candidate += 1
                self.numbers[key] = candidate
                used.add(candidate)
        self.by_number = {number: key for key, number in self.numbers.items()}
        for number, kind in ((0, "room"), (1, "player")):
            key = self.by_number.get(number)
            if key is None or self.objects[key]["type"] != kind or self.objects[key].get("dbref") != number:
                fail("objects", f"a {kind} must be explicitly pinned to #{number}")

    def ref(self, value, path: str, kinds=None, specials=()) -> int:
        value = mapping(value, path, {"ref", "special"})
        if len(value) != 1:
            fail(path, "expected exactly one ref or special")
        if "special" in value:
            special = value["special"]
            if not isinstance(special, str) or special not in specials:
                fail(path, "special reference is not permitted here")
            return SPECIALS[special]
        key = value["ref"]
        if not isinstance(key, str) or key not in self.objects:
            fail(path, "unresolved object reference")
        kind = self.objects[key]["type"]
        if kind == "garbage" or (kinds is not None and kind not in kinds):
            fail(path, f"invalid reference target type {kind}")
        return self.numbers[key]

    def _flags(self, obj, path: str) -> int:
        bits = TYPES[obj["type"]]
        seen = set()
        for name in sequence(obj.get("flags", []), path + ".flags"):
            if not isinstance(name, str):
                fail(path + ".flags", "expected flag names")
            if name in ALIASES:
                kind, actual = ALIASES[name]
                if obj["type"] != kind:
                    fail(path + ".flags", f"{name} only applies to {kind}")
                name = actual
            if name not in FLAGS or name in seen:
                fail(path + ".flags", f"unknown or duplicate flag {name}")
            seen.add(name)
            bits |= FLAGS[name]
        extra = integer(obj.get("flags_extra", 0), path + ".flags_extra", 0)
        if extra & ~0x3000:
            fail(path + ".flags_extra", "only persistent unnamed gender bits (0x3000) are supported")
        level = integer(obj.get("mucker_level", 0), path + ".mucker_level", 0, 3)
        return bits | extra | (0x40000 if level & 2 else 0) | (0x100000 if level & 1 else 0)

    def _objects(self):
        player_names = set()
        for key, obj in sorted(self.objects.items()):
            path = f"objects.{key}"
            name = line(obj["name"], path + ".name", True)
            kind = obj["type"]
            if kind == "player":
                if (not re.fullmatch(r"[!-~]{1,16}", name) or name[0] in "*$#!"
                        or any(c in name for c in "=&|") or name.lower() in {"me", "here", "home"}):
                    fail(path + ".name", "invalid player name for this server")
                if name.lower() in player_names:
                    fail(path + ".name", "duplicate player name")
                player_names.add(name.lower())
            self.flag_bits[key] = self._flags(obj, path)
            timestamps = mapping(obj.get("timestamps", {}), path + ".timestamps",
                                 {"created", "modified", "lastused", "usecount"})
            for field, value in timestamps.items():
                integer(value, path + ".timestamps." + field, 0)
            number = self.numbers[key]
            location = self.ref(obj.get("location", NOTHING), path + ".location",
                                CONTAINERS, ("nothing",))
            if kind == "garbage":
                if obj.keys() & {"owner", "registrations", "contents", "exits", "properties"} or location != -1:
                    fail(path, "garbage cannot have owner, properties, registrations, children, or location")
            else:
                owner = self.ref(obj["owner"], path + ".owner", {"player"})
                if kind == "player" and owner != number:
                    fail(path + ".owner", "players must own themselves")
                if (number == 0 and location != -1) or (number != 0 and location < 0):
                    fail(path + ".location", "only #0 may have location nothing")
            self.locations[key] = location
            if kind == "player" and location >= 0 and self.objects[self.by_number[location]]["type"] == "player":
                fail(path + ".location", "players cannot be located inside players")
            if kind in {"player", "thing"}:
                if "home" not in obj:
                    fail(path + ".home", "required field")
                self.ref(obj["home"], path + ".home", {"room"} if kind == "player" else CONTAINERS)
                field = "pennies" if kind == "player" else "value"
                integer(obj.get(field, 0), path + "." + field)
            if kind == "room":
                self.ref(obj.get("dropto", NOTHING), path + ".dropto", {"room", "thing"},
                         ("nothing", "home"))
            if kind == "exit":
                for dest in sequence(obj.get("destinations", []), path + ".destinations"):
                    self.ref(dest, path + ".destinations", specials=("home",))
            if kind == "program" and "source" not in obj:
                fail(path + ".source", "required field")
            self.properties[key] = copy.deepcopy(mapping(obj.get("properties", {}), path + ".properties"))
        god = self.by_number[1]
        if not self.flag_bits[god] & FLAGS["wizard"] or self.flag_bits[god] & FLAGS["quell"]:
            fail("objects." + god + ".flags", "#1 must be an unquelled wizard")

    def _topology(self):
        for key, obj in sorted(self.objects.items()):
            seen = set()
            number = self.numbers[key]
            while number >= 0:
                if number in seen:
                    fail(f"objects.{key}.location", "containment cycle")
                seen.add(number)
                number = self.locations[self.by_number[number]]
            for field in ("contents", "exits"):
                children = sorted(self.numbers[child] for child in self.objects
                                  if self.locations[child] == self.numbers[key]
                                  and (self.objects[child]["type"] == "exit") == (field == "exits"))
                if "contents" in obj or "exits" in obj or children:
                    if obj["type"] not in CONTAINERS:
                        fail(f"objects.{key}.{field}", "object cannot contain objects or exits")
                if field in obj:
                    specified = [self.ref(item, f"objects.{key}.{field}") for item in
                                 sequence(obj[field], f"objects.{key}.{field}")]
                    if sorted(specified) != children:
                        fail(f"objects.{key}.{field}", "must list exactly the children implied by locations")
                    children = specified
                self.chains[key, field] = children[0] if children else -1
                for i, number in enumerate(children):
                    self.next[number] = children[i + 1] if i + 1 < len(children) else -1

    def _registrations(self):
        for key, obj in sorted(self.objects.items()):
            for i, reg in enumerate(sequence(obj.get("registrations", []), f"objects.{key}.registrations")):
                path = f"objects.{key}.registrations[{i}]"
                mapping(reg, path, {"name", "scope"}, {"name", "scope"})
                name = line(reg["name"], path + ".name", True)
                if name.startswith("/"):
                    fail(path + ".name", "registration names must be relative")
                prop = property_path("/_reg/" + name, path + ".name")
                scope = self.by_number[self.ref(reg["scope"], path + ".scope")]
                if prop in self.properties[scope]:
                    fail(path, "registration collides with an explicit property or another registration")
                self.properties[scope][prop] = {"type": "ref", "value": {"ref": key}}

    def _registered(self, name: str, context: str, path: str):
        number = self.ref(self.objects[context]["owner"], path + ".owner", {"player"})
        while number >= 0:
            key = self.by_number[number]
            record = self.properties[key].get("/_reg/" + name)
            if record is not None:
                mapping(record, path + ".registration", {"type", "value", "flags"}, {"type", "value"})
                if record["type"] != "ref":
                    fail(path, f"registration ${name} is not a typed reference")
                return self.ref(record["value"], path + ".registration")
            number = self.locations[key]
        fail(path, f"unresolved registration ${name}")

    def remap(self, text: str, path: str, context: str) -> str:
        tokens = list(muf_tokens(text, path))
        replacements = []
        for i, (start, end, token) in enumerate(tokens):
            where = f"{path}:line {text.count(chr(10), 0, start) + 1}"
            literal = token.removeprefix("\\")
            match = re.fullmatch(r"#([-+]?[0-9]+)", literal)
            if match:
                old = int(match[1])
                if old in (-1, -2, -3):
                    continue
                if old not in self.legacy:
                    fail(where, f"unresolved legacy object literal #{old}; add source_dbref")
                target = self.legacy[old]
                if self.objects[target]["type"] == "garbage":
                    fail(where, f"object literal #{old} refers to garbage")
                new = self.numbers[target]
                replacements.append((start, end, ("\\" if token.startswith("\\") else "") + f"#{new}"))
                self.dependencies.append({"source": where, "target": target, "kind": "literal"})
            if token.startswith('"') and re.search(r"#[0-9]+", token):
                self.notes.add(f"{where}: dbref inside string is not remapped; review manually.")
            if token.lower() == "$include":
                if i + 1 == len(tokens):
                    fail(where, "$include has no target")
                target = tokens[i + 1][2]
                if target.startswith("$"):
                    number = self._registered(target[1:], context, where)
                    self.dependencies.append({"source": where, "target": self.by_number[number],
                                              "kind": "include"})
                elif not re.fullmatch(r"#\+?[0-9]+", target):
                    fail(where, "$include requires a registered name or object literal")
            if token.startswith("$") and "/" in token and token.lower() != "$include":
                number = self._registered(token[1:], context, where)
                self.dependencies.append({"source": where, "target": self.by_number[number],
                                          "kind": "registration"})
        for start, end, value in reversed(replacements):
            text = text[:start] + value + text[end:]
        return text

    def _sources(self):
        for key, obj in sorted(self.objects.items()):
            if obj["type"] != "program":
                continue
            path = f"objects.{key}.source"
            source = mapping(obj["source"], path, {"file", "text"})
            if len(source) != 1:
                fail(path, "expected exactly one file or text")
            if "file" in source:
                relative = Path(line(source["file"], path + ".file", True))
                target = (self.path.parent / relative).resolve(strict=True)
                if relative.is_absolute() or not target.is_relative_to(self.path.parent) or not target.is_file():
                    fail(path + ".file", "must be a regular file inside the seed directory")
                text = target.read_text(encoding="utf-8")
                path += f"({relative.as_posix()})"
            else:
                text = source["text"]
            if not isinstance(text, str) or "\x00" in text or "\r" in text:
                fail(path, "MUF text must be UTF-8 without NUL or bare CR")
            for source_line in text.split("\n"):
                line(source_line, path)
            text = self.remap(text, path, key)
            for source_line in text.split("\n"):
                line(source_line, path)
            self.sources[key] = text if text.endswith("\n") else text + "\n"
        self.property_lines = {}
        for key in sorted(self.objects):
            self.property_lines[key] = []
            for name, record in sorted(self.properties[key].items()):
                path = f"objects.{key}.properties.{name}"
                property_path(name, path)
                mapping(record, path, {"type", "value", "flags"}, {"type", "value"})
                kind = record["type"]
                if not isinstance(kind, str) or kind not in PROP_TYPES:
                    fail(path, "unsupported property type")
                flags = integer(record.get("flags", 0), path + ".flags", 0)
                if flags & ~0x1F0:
                    fail(path + ".flags", "only persistent permission bits 0x10..0x100 are permitted")
                value = record["value"]
                if kind == "string":
                    value = line(value, path + ".value")
                    if not value.isascii():
                        fail(path + ".value", "Foxen5 compressed-property strings must be ASCII")
                    if name.startswith("/_defs/"):
                        value = self.remap(value, path, key)
                    elif re.search(r"#[0-9]+", value):
                        self.notes.add(f"{path}: possible embedded dbref is not remapped; review manually.")
                    omit = value == ""
                elif kind == "integer":
                    value = integer(value, path + ".value")
                    omit = value == 0
                elif kind == "ref":
                    value = self.ref(value, path + ".value", specials=("nothing", "home", "ambiguous"))
                    omit = value == -1
                else:
                    value = self.lock(value, path + ".value")
                    omit = value is None
                if omit:
                    self.notes.add(f"{path}: omitted backend-empty property.")
                    continue
                self.property_lines[key].append(line(f"{name[1:]}:{flags | PROP_TYPES[kind]}:{value}", path))

    def lock(self, expr, path: str):
        if expr is None:
            return None
        expr = mapping(expr, path, {"object", "not", "all", "any", "property"})
        if len(expr) != 1:
            fail(path, "expected exactly one lock operator")
        kind, value = next(iter(expr.items()))
        if kind == "object":
            return f"#{self.ref(value, path + '.object')}"
        if kind == "property":
            value = mapping(value, path, {"path", "value"}, {"path", "value"})
            name = property_path(value["path"], path + ".path")[1:]
            expected = line(value["value"], path + ".value", True)
            if (not expected.isascii() or any(c in name + expected for c in "&|()") or name != name.strip()
                    or any(c.isspace() for c in expected) or name.startswith("!")):
                fail(path, "property lock cannot contain parser operators, name boundary whitespace, or value whitespace")
            return f"{name}:{expected}"
        if kind == "not":
            child = self.lock(value, path + ".not")
            if child is None:
                fail(path, "null is only allowed as a complete unlocked lock")
            return f"!({child})"
        children = sequence(value, path + "." + kind)
        if len(children) < 2:
            fail(path, "all/any require at least two operands")
        result = None
        for child in children:
            part = self.lock(child, path + "." + kind)
            if part is None:
                fail(path, "null is only allowed as a complete unlocked lock")
            result = part if result is None else f"({result}{'&' if kind == 'all' else '|'}{part})"
        return result

    def _tuning(self):
        with Path(__file__).with_name("seed-tuning.yaml").open(encoding="utf-8") as stream:
            defaults = load_yaml(stream, "backend tuning")
        overrides = mapping(self.document.get("tuning", {}), "tuning", defaults)
        self.tuning = []
        for name, default in sorted(defaults.items()):
            path = "tuning." + name
            record = mapping(overrides.get(name, default), path, {"type", "value"}, {"type", "value"})
            kind = record["type"]
            if kind != default["type"]:
                fail(path + ".type", f"expected {default['type']}")
            value = record["value"]
            if kind == "ref":
                # The default denotes #0 without requiring a particular symbolic ID.
                value = self.ref(value, path, {"room"}) if name in overrides else 0
                encoded = f"#{value}"
            elif kind in {"integer", "duration"}:
                value = integer(value, path + ".value", 0 if kind == "duration" else -(2**31))
                encoded = str(value) + ("s" if kind == "duration" else "")
            elif kind == "boolean":
                if type(value) is not bool:
                    fail(path + ".value", "expected boolean true or false")
                encoded = "yes" if value else "no"
            else:
                value = line(value, path + ".value")
                # tune_load strips leading whitespace; tune_setparm strips one '-'.
                encoded = "-" + value
            self.tuning.append(line(name + "=" + encoded, path))

    def _macros(self):
        self.macro_lines = []
        macros = mapping(self.document.get("macros", {}), "macros")
        for name, record in sorted(macros.items()):
            path = "macros." + name
            line(name, path, True)
            if not re.fullmatch(r"[!-~]+", name) or name != name.lower():
                fail(path, "macro names must be lowercase printable ASCII without whitespace")
            mapping(record, path, {"owner", "definition"}, {"owner", "definition"})
            owner = self.ref(record["owner"], path + ".owner", {"player"})
            definition = self.remap(line(record["definition"], path + ".definition"),
                                    path, self.by_number[owner])
            self.macro_lines.extend((name, line(definition, path), str(owner)))

    def report(self):
        return {
            "version": 1, "format": "foxen5",
            "objects": {key: {"dbref": self.numbers[key],
                              "source_dbref": obj.get("source_dbref")}
                        for key, obj in sorted(self.objects.items())},
            "dependencies": sorted(self.dependencies, key=lambda item: (
                item["source"], item["target"], item["kind"])),
            "diagnostics": sorted(self.notes),
        }

    def dump(self, passwords) -> str:
        top = max(self.by_number) + 1
        lines = ["***Foxen5 TinyMUCK DUMP Format***", str(top), "1",
                 str(len(self.tuning)), *self.tuning]
        for number in reversed(range(top)):
            key = self.by_number.get(number)
            if key is None:
                obj = {"type": "garbage", "name": "<garbage>"}
                location, contents, next_obj, bits, props = -1, -1, -1, 6, []
            else:
                obj = self.objects[key]
                location = self.locations[key]
                contents = self.chains[key, "contents"]
                next_obj = self.next.get(number, -1)
                bits, props = self.flag_bits[key], self.property_lines[key]
            stamps = obj.get("timestamps", {})
            lines.extend((f"#{number}", obj["name"], str(location), str(contents), str(next_obj),
                          str(bits), str(stamps.get("created", self.epoch)),
                          str(stamps.get("lastused", self.epoch)), str(stamps.get("usecount", 0)),
                          str(stamps.get("modified", self.epoch)), "*Props*", *props, "*End*"))
            kind = obj["type"]
            exits = self.chains[key, "exits"] if key is not None else -1
            if kind != "garbage":
                owner = self.ref(obj["owner"], "owner")
            if kind == "room":
                lines.extend((str(self.ref(obj.get("dropto", NOTHING), "dropto", specials=("nothing", "home"))),
                              str(exits), str(owner)))
            elif kind in {"thing", "player"}:
                lines.extend((str(self.ref(obj["home"], "home")), str(exits)))
                if kind == "thing":
                    lines.extend((str(owner), str(obj.get("value", 0))))
                else:
                    lines.extend((str(obj.get("pennies", 0)), passwords[key]))
            elif kind == "exit":
                destinations = obj.get("destinations", [])
                lines.extend((str(len(destinations)), *(
                    str(self.ref(dest, "destinations", specials=("home",))) for dest in destinations),
                              str(owner)))
            elif kind == "program":
                lines.append(str(owner))
        return "\n".join((*lines, "***END OF DUMP***", ""))


def password_map(path: Path, seed: Seed):
    resolved = path.resolve(strict=True)
    if any((parent / ".git").exists() for parent in resolved.parents):
        fail("password map", "must be stored outside Git working trees")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            fail("password map", "must be a private regular file owned by the invoking user")
        try:
            document = mapping(load_yaml(stream, "password map"), "password map",
                               {"version", "players"}, {"version", "players"})
            integer(document["version"], "password map.version", 1, 1)
            players = mapping(document["players"], "password map.players")
            result = {}
            for key, record in players.items():
                if key not in seed.objects or seed.objects[key]["type"] != "player":
                    fail("password map", "unknown or non-player ID")
                mapping(record, "password map entry", {"hash", "disabled"})
                if len(record) != 1:
                    fail("password map entry", "expected exactly one hash or disabled: true")
                if "disabled" in record:
                    if record["disabled"] is not True:
                        fail("password map entry", "disabled must be true")
                    result[key] = "!"
                else:
                    hashed = record["hash"]
                    if (not isinstance(hashed, str) or not hashed.isascii()
                            or not canonical_password_hash(hashed.encode("ascii"))):
                        fail("password map entry", "invalid canonical bcrypt hash")
                    result[key] = hashed
            return result
        except (SeedError, UnicodeError):
            raise SeedError("password map: invalid schema, player ID, or credential; values withheld") from None


def credentials(seed: Seed, private_map: Path | None, allow_missing: bool):
    passwords = password_map(private_map, seed) if private_map is not None else {}
    for key, obj in sorted(seed.objects.items()):
        if obj["type"] != "player" or key in passwords:
            continue
        if allow_missing:
            passwords[key] = "!"
            continue
        if not sys.stdin.isatty():
            fail("credentials", f"missing password for {key}; supply --password-map or --allow-missing-passwords")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                first = getpass.getpass(f"Password for {obj['name']} ({key}): ")
                second = getpass.getpass("Confirm password: ")
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
            raise SeedError("Password entry canceled or hidden input is unavailable") from None
        if first != second or not re.fullmatch(r"[!-~]{1,72}", first):
            fail("credentials", "passwords must match and use 1-72 printable ASCII characters without spaces")
        passwords[key] = hash_password(first).decode("ascii")
        del first, second
    return passwords


def write_seed(seed: Seed, output: Path, passwords):
    output = output.absolute()
    if output.exists() or output.is_symlink():
        fail("output", "already exists; choose a new directory")
    with tempfile.TemporaryDirectory(prefix=".seed-", dir=output.parent) as temporary:
        stage = Path(temporary) / "instance"
        stage.mkdir(mode=0o700)
        for name in ("data", "muf", "logs"):
            (stage / name).mkdir(mode=0o700)

        def write(path: Path, text: str):
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(text)

        write(stage / "data/std-db.db", seed.dump(passwords))
        write(stage / "data/parmfile.cfg", "\n".join(seed.tuning) + "\n")
        runtime_data = Path(__file__).with_name("data")
        for name in RUNTIME_TEXT:
            write(stage / "data" / name, (runtime_data / name).read_text(encoding="utf-8"))
        for key, text in seed.sources.items():
            write(stage / f"muf/{seed.numbers[key]}.m", text)
        write(stage / "muf/macros", "\n".join(seed.macro_lines) + ("\n" if seed.macro_lines else ""))
        write(stage / "seed-report.json", json.dumps(seed.report(), indent=2, ensure_ascii=True) + "\n")
        # Claim the name exclusively, then atomically replace only our empty directory.
        output.mkdir(mode=0o700)
        try:
            stage.rename(output)
        except OSError:
            output.rmdir()
            raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path, help="seed YAML description")
    parser.add_argument("--output", type=Path, help="new instance directory (must not exist)")
    parser.add_argument("--check", action="store_true", help="validate and print a credential-free report only")
    parser.add_argument("--password-map", type=Path, help="explicit private YAML credential map outside the repository")
    parser.add_argument("--allow-missing-passwords", action="store_true",
                        help="disable unspecified accounts with ! instead of prompting")
    args = parser.parse_args(argv)
    if args.check and (args.output or args.password_map or args.allow_missing_passwords):
        parser.error("--check cannot be combined with output or credential options")
    if not args.check and args.output is None:
        parser.error("--output is required unless --check is used")
    try:
        seed = Seed(args.seed)
        if args.check:
            print(json.dumps(seed.report(), indent=2))
        else:
            if args.output.exists() or args.output.is_symlink():
                fail("output", "already exists; choose a new directory")
            passwords = credentials(seed, args.password_map, args.allow_missing_passwords)
            write_seed(seed, args.output, passwords)
            print(f"Generated {len(seed.objects)} objects in {args.output}")
            print("Review seed-report.json for remapping and dependency diagnostics.")
    except (SeedError, ControlError, OSError, UnicodeError) as error:
        print(f"seed_db: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
