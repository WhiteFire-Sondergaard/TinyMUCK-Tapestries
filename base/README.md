# Base system

This directory is the starting layout for a MUCK instance:

- [data/](data/README.md): database, server parameters, and player-facing text.
- [muf/](muf/README.md): runtime MUF program texts and macros.
- [muf_library/](muf_library/README.md): sources to import into a seed database.
- [logs/](logs/README.md): server logs.

## Seed database description

[seed.example.yaml](seed.example.yaml) illustrates the proposed v1 seed format.
[SEED_FORMAT.md](SEED_FORMAT.md) documents object identities, typed properties,
MUF sources, macros, scoped registration names, and dbref remapping. V1 creates
fresh testing/new-system seeds; any later export is for sharing an extended
seed, not backing up or faithfully importing an existing system.

The example starts in Start, provides `out` to a main gathering area, and
includes a candidate `lsedit` command with its library sources and a global
`@register` command for managing registrations. Production library definition
metadata has been [curated](muf_library/library-metadata.yaml);
it still needs incorporating into the example before testing compilation.

This is a format/design starting point, **not a complete or generated seed**.
The YAML generator is not implemented yet. Its required guarantees are valid
YAML/references and a loadable database; loader/sanity integration tests should
verify these. Library compilation is a separate test. Reproducibility excludes
only player password-field contents, never the rest of the seed.

## Control command

[muckctl.py](muckctl.py) uses Python 3.10 or newer and the standard library on
Linux. Configure defaults in [muckctl.ini](muckctl.ini), put an executable
`netmuck` and `resolver` in the game directory, and supply a complete
`data/std-db.db`. TLS listeners also require the server's TLS certificate/key
files. The seed layout is not yet a runnable database.
Password reset additionally uses the system `libcrypt` bcrypt implementation,
the same library used by the server; it does not depend on Python's removed
`crypt` module.

```sh
python3 base/muckctl.py start
python3 base/muckctl.py status
python3 base/muckctl.py restart
python3 base/muckctl.py stop
python3 base/muckctl.py backup --label before-upgrade
python3 base/muckctl.py password-reset SeedWizard
```

Commands can be run from any directory. The default config is next to the
control script. `game_dir` is relative to the config file; database and binary
paths are relative to `game_dir`. Backup and test directories are also relative
to `game_dir` but may be outside it. Command-line options override config values:

```sh
python3 base/muckctl.py start --config /srv/muck/muckctl.ini --ports 4201 s4202
python3 base/muckctl.py start --server-arg=-wizonly
python3 base/muckctl.py restart --timeout 60
python3 base/muckctl.py start --dry-run
python3 base/muckctl.py --help
```

`--ports` replaces the entire listener list. Prefix a TLS port with `s`.
`--server-arg` is repeatable and replaces the configured argument list; supported
values are `-wizonly`, `-nosanity`, `-sanfix`, and `-decompress`. Conversion and
interactive database repair are deliberately not background control commands.

[restart](restart) and [backup](backup) are compatibility entry points.
`./restart 4201 s4202` and `./backup before-upgrade` retain the old calling
conventions. The original scripts remain in [restart.orig](restart.orig) and
[backup.orig](backup.orig) for reference.

### Isolated test runs

Test mode snapshots `data/` and `muf/` into a separate directory, copies the
binary, resolver, control files, and TLS files, and creates fresh logs.
Runtime symlinks are dereferenced so test writes do not reach the live files.
The copied database is recovered **only in the test directory**, and subsequent
dumps go to `data/std-db.test`, never the live `data/std-db.new`.

```sh
python3 base/muckctl.py start --test --ports 14201 s14202
python3 base/muckctl.py status --test
python3 base/muckctl.py restart --test
python3 base/muckctl.py stop --test
python3 base/muckctl.py backup --test --label test-result
```

Set `test_ports` in the config or provide `--ports` when creating a test.
Choose unused ports, different from the running system. The default test
directory is a sibling named `<game_dir>.test`; use `--test-dir` or `test_dir`
to choose another. Supply the same directory option on subsequent commands.
An existing test directory is never overwritten: use `restart --test` to reuse
it, or choose a new directory for a fresh snapshot. Its generated config keeps
the test ports and `.test` output, including for the compatibility restart
entry point. `--db-out` is not allowed with `--test`.

Do an in-game `@dump` before snapshotting a busy live system. If its database or
macros change during copying, snapshot creation aborts and leaves the partial
test directory for inspection; choose a new directory to retry. This is not a
transactional online snapshot, and external paths referenced by database
properties or MUF programs are not rewritten. Test copies contain the same
private player data and TLS keys: protect them and remove them when finished.

### Recovery, shutdown, and backups

- Control commands use a per-instance advisory lock. PID checks verify both
  the process directory and executable before signalling it. Startup checks
  for occupied ports and waits for the PID and listeners; a timeout means
  startup is **unconfirmed**, so inspect logs and run `status` before retrying.
- Complete PANIC dumps take precedence over normal output dumps. The previous
  input is retained as `.old`. Complete delta dumps are appended, and an
  incomplete delta tail is preserved in `data/deltas-file.incomplete`.
  Invalid database dumps or delta files with no complete dump abort recovery
  rather than being deleted.
- **`stop` sends SIGTERM, which this server handles by writing a PANIC dump.**
  It may also produce a core dump depending on the server build. `restart`
  waits for that process to exit and then recovers the complete PANIC dump.
  For a graceful shutdown, use the in-game `@shutdown` command instead. The
  controller never escalates to SIGKILL.
- Backups are synchronously compressed `.tar.bz2` archives with unique
  timestamped names. They include `data/`, `muf/`, and the control/config files;
  binaries and logs are not included. A failed archive is not published as a
  successful backup. Backups of a running instance warn that files can change
  during archiving; stop the server for a consistent backup.
- New control-created files use a restrictive `077` umask. The controller does
  not raise resource limits or run with elevated privileges.

The server's existing in-game `@restart` passes numeric ports to `restart` and
does not preserve TLS port prefixes or command-line server options. Prefer the
control command for restarts when those settings matter.

### Offline password recovery

```sh
python3 base/muckctl.py password-reset SeedWizard --dry-run
python3 base/muckctl.py password-reset SeedWizard
```

`password-reset` looks up a unique player name case-insensitively (ASCII case
rules), including the player at `#1`. It requires an offline instance and a
complete full Foxen5 input database. Both compressed and uncompressed dumps
are supported without rewriting other records or decompressing property data.

The command refuses any `data/deltas-file`, normal output dump, or PANIC output
dump, **even an empty file**, and also rejects delta sections appended to the
input. Recover or consolidate these deliberately before resetting; otherwise
a later restart could overwrite the new password with an older dump. No
recovery, server shutdown, or deletion of pending files is performed by reset.

Two hidden prompts request and confirm the new password. There is no plaintext
or hash argument, environment-variable input, or fallback to echoed input.
Passwords must be 1-72 printable ASCII characters without whitespace, matching
the server's login/password rules and avoiding bcrypt truncation.

The replacement hash is bcrypt with fresh random salt and cost 12. The command
holds the instance lock, checks for running server processes (including a
missing PID file), and rechecks pending files and database identity before an
atomic replacement. Do not launch the server manually during this operation.
Run as the database owner or root; replacement and backup files are private,
and root preserves the original ownership.

A unique `std-db.db.password-reset-*.bak` beside the input preserves the entire
original database, including its old credentials. Protect and retain it only as
long as needed. The command never prints a password or hash. `--dry-run` performs
the safety/record checks without prompting or creating a backup.

Seed generation will support an explicit `--allow-missing-passwords` option
that writes the nonempty `!` disabled-login marker for unspecified accounts.
The server rejects all missing, empty, malformed, and noncanonical stored hashes
before hashing, including for `#1`. Login also rejects an empty supplied
password, even if its stored bcrypt hash is valid. Only canonical bcrypt
`$2a$`/`$2b$`/`$2y$` hashes with cost 10-12 are accepted; legacy hashes require a
reset. Wizards cannot set blank passwords. Reset replaces the disabled marker
or other invalid hash with a usable hash.
This seed-generator option remains a design requirement, not implemented code.

Databases and private credential maps belong outside the source repository.
Ignore rules cover conventional local runtime/map names as a secondary guard,
not as permission to commit these files.

Focused control tests run without starting a real MUCK:

```sh
python3 -m unittest discover -s tests -p 'test_muckctl.py'
```

## TODO

- [ ] Backup retention: configurable age/count limits, applied only after a
  successful backup.
- [ ] systemd integration: service lifecycle, restart policy, and explicit
  coordination with the server's existing in-game restart behavior.
- [ ] Log file rotation: rotation/retention for server logs, accounting for
  open file descriptors so the server continues logging correctly.
- [ ] Implement seed YAML validation and generation of a loadable fresh database
  using the [proposed format](SEED_FORMAT.md), with isolated loader/sanity tests.
- [ ] Consider later export of selected objects/dependencies as a shareable
  extended seed; full-system backup/import is outside v1.
