# Base system

This directory is the starting layout for a MUCK instance:

- [data/](data/README.md): database, server parameters, and player-facing text.
- [muf/](muf/README.md): runtime MUF program texts and macros.
- [muf_library/](muf_library/README.md): sources to import into a seed database.
- [logs/](logs/README.md): server logs.

## Upgrading compressed databases

The server no longer reads compressed databases or pre-Foxen5 formats, and no
longer accepts `-decompress`. Before upgrading, make a backup and work on an
isolated copy of the complete instance. Using the previous compression-enabled
server, reconcile any pending delta dumps, then use `-convert -decompress` to
produce a full, uncompressed Foxen5 database. Verify the converted database
before replacing the live instance and preserve the original backup.

Compressed Foxen5 base dumps are rejected, but compressed Foxen5 deltas do not
carry a reliable compression marker. Even an uncompressed base can therefore
contain undetectable compressed deltas; convert the complete, reconciled
database with the previous server rather than relying on the base header.
For older formats, or Foxen5 dumps containing legacy property sections instead
of `*Props*` sections, use a previous version to convert them first. The
obsolete `olddecompress` utility has also been removed.

Database compression is separate from compressed backup archives: existing
archives remain compressed and must be extracted before conversion.

## Seed database description

Two standalone seed descriptions are available:

| Seed | Objects | Programs | Global macros | Purpose |
| --- | ---: | ---: | ---: | --- |
| [seed.example.yaml](seed.example.yaml) | 17 | 10 | 3 | Minimal new system. |
| [seed.extended.yaml](seed.extended.yaml) | 41 | 33 | 46 | MUF development and testing with the full collected library set. |

[SEED_FORMAT.md](SEED_FORMAT.md) documents object identities, typed properties,
MUF sources, macros, scoped registration names, and dbref remapping. V1 creates
fresh testing/new-system seeds; any later export is for sharing an extended
seed, not backing up or faithfully importing an existing system.

The example starts in Start, provides `out` to a main gathering area, and
includes `lsedit` with its six required libraries, two macro helpers, and a global
`@register` command. Their definition properties and flags are incorporated from
the [curated metadata](muf_library/library-metadata.yaml). This seventeen-object
minimal seed remains independent and unchanged by the extended seed.

### Extended library seed

[seed.extended.yaml](seed.extended.yaml) includes all 21 distinct registered library
programs, all ten macro helpers, and both starter command programs from the
catalog. It preserves their properties, program flags, mucker levels, global
registrations (including the two aliases for `lib-wfcommand-1.3.0`), and inherited
owner definitions. All 46 retained global macros are included, with their owners
deliberately reassigned to the seed administrator rather than importing
production players.

```sh
python3 base/seed_db.py base/seed.extended.yaml --check
python3 base/seed_db.py base/seed.extended.yaml --output /srv/muck/developer-instance
```

The same credential options and offline password recovery apply to both seeds.
Only `#0` through `#3` are pinned; other assigned numbers differ between seeds.
Use registrations, symbolic IDs and the generated report, not numbers from the
minimal seed.

The guild program's original `#111113` reference is remapped to a fresh, empty,
administrator-owned **Guild Data** thing carried by the administrator. It
imports no production guild definitions, memberships, player references or
other state. Application data can be initialized on the new system.

This is a developer library environment, not a reconstruction of every
production command. The only installed exits remain `out`, `lsedit` and
`@register`; the additional command/library programs are registered for MUF use,
without guessing new command aliases. Captured privileges such as WIZARD and
SETUID are preserved, not assigned uniformly; review them before public use.

The extended seed needs no further production captures for generation or
compilation. Its two embedded-dbref diagnostics concern `#0` strings in
`@register`, intentionally unchanged because the global environment stays at
`#0`. Static analysis cannot prove arbitrary dynamic calls or application
configuration.

### Generating a fresh instance

[seed_db.py](seed_db.py) requires Python 3.10+ and PyYAML. Install the
[dependency](requirements.txt) into your preferred virtual environment, then:

```sh
python3 -m pip install -r base/requirements.txt
python3 base/seed_db.py base/seed.example.yaml --check
python3 base/seed_db.py base/seed.example.yaml --output /srv/muck/new-instance
```

`--check` validates without prompting or writing files and prints a JSON
assignment/dependency report. A normal build privately prompts twice for each
player's password and hashes it with the system `libcrypt`. There are no
distributed login credentials. For unattended builds, either provide an explicit
private [password map](SEED_FORMAT.md#tuning-and-credentials) or disable accounts
without supplied credentials:

```sh
python3 base/seed_db.py base/seed.example.yaml \
    --password-map /private/password-map.yaml --output /srv/muck/new-instance
python3 base/seed_db.py base/seed.example.yaml \
    --allow-missing-passwords --output /srv/muck/throwaway-instance
```

The output directory must **not exist**; its parent must exist. Generation stages
private files and publishes the completed directory without overwriting an
instance. Output contains:

- `data/std-db.db`: a full, uncompressed Foxen5 database.
- `muf/<dbref>.m` and `muf/macros`: remapped sources and selected global macros.
- `data/parmfile.cfg`: the complete effective tuning table.
- The bundled player-facing text files and default `data/mssp.txt`; customize
  the latter for your MUCK's MSSP information.
- An empty `logs/` directory and credential-free `seed-report.json`.

No binary is launched or copied. Install `netmuck` and `resolver` into the
generated directory and use a controller configuration pointing there, or
override the instance directory explicitly:

```sh
python3 base/muckctl.py start --game-dir /srv/muck/new-instance --ports 14201
```

The initial administrator is `SeedWizard` at `#1`. A missing-password build uses
`!`, which cannot authenticate. Before starting it for interactive use, enable
the account offline:

```sh
python3 base/muckctl.py password-reset SeedWizard --game-dir /srv/muck/throwaway-instance
```

The generator validates schema, topology, dependencies and backend values.
All non-credential file contents are reproducible; only structurally identified
player password records are excluded. The isolated integration test loads and
sanity-checks both actual databases, compiles all ten minimal and all 33 extended
programs, takes `out`, creates a registration, and edits/saves a list using
`lsedit`. It also executes extended player-matching and leading-space helpers.
Generation itself does not promise compilation or functional correctness of
arbitrary additional programs.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests python3 -m unittest test_seed_db test_muckctl
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests SEED_SERVER_TESTS=1 python3 -m unittest test_seed_db
```

The second command requires the server's existing 32-bit compiler/linker
dependencies and builds in a temporary directory, never over the working
server binary. It opens no network listeners.

## Control command

[muckctl.py](muckctl.py) uses Python 3.10 or newer and the standard library on
Linux. Configure defaults in [muckctl.ini](muckctl.ini), put an executable
`netmuck` and `resolver` in the game directory, and supply a complete
`data/std-db.db`. TLS listeners also require the server's TLS certificate/key
files. Generate a database as described above before starting a fresh instance.
Password reset additionally uses the system `libcrypt` bcrypt implementation,
the same library used by the server; it does not depend on Python's removed
`crypt` module.

```sh
python3 base/muckctl.py start
python3 base/muckctl.py status
python3 base/muckctl.py restart
python3 base/muckctl.py stop
python3 base/muckctl.py emergency-stop
python3 base/muckctl.py backup --label before-upgrade
python3 base/muckctl.py password-reset SeedWizard
python3 base/muckctl.py rotate-logs --dry-run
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
values are `-wizonly`, `-nosanity`, and `-sanfix`. Conversion and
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

- RWHO support has been removed. Legacy RWHO tuning values in databases and
  parameter files are ignored on load and omitted from newly saved files.
  Existing dumps and backups can still contain the old plaintext password.
- Control commands use a per-instance advisory lock. PID checks verify both
  the process directory and executable before signalling it. Startup checks
  for occupied ports and waits for the PID and listeners; a timeout means
  startup is **unconfirmed**, so inspect logs and run `status` before retrying.
- Complete PANIC dumps take precedence over normal output dumps. The previous
  input is retained as `.old`. Complete delta dumps are appended, and an
  incomplete delta tail is preserved in `data/deltas-file.incomplete`.
  Invalid database dumps or delta files with no complete dump abort recovery
  rather than being deleted.
- `stop` requests a **graceful shutdown** through the local administrative
  channel. It requires confirmed final-save completion and process exit.
  `restart` performs that same stop before recovering the saved database and
  launching with the controller's configured ports/options. An unavailable
  channel, timeout, or reported save failure never causes a signal fallback
  or automatic replacement launch.
- **`emergency-stop` explicitly sends SIGTERM**, which this server handles by
  writing a PANIC dump. Depending on the build, it may also produce a core dump.
  Use this only when normal shutdown is unavailable or unresponsive. Inspect
  the recovery files before a separate `start`; there is no emergency-restart
  shortcut and the controller never escalates to SIGKILL.
- Backups are synchronously compressed `.tar.bz2` archives with unique
  timestamped names. They include `data/`, `muf/`, and the control/config files;
  binaries, logs and runtime sockets are not included. A live backup requests
  a coordinated snapshot over the local channel; an unavailable channel or
  failed snapshot never falls back to copying a running instance's files.
  See [Coordinated backups](#coordinated-backups) for the pause, verification
  and restore behavior.
- New control-created files use a restrictive `077` umask. The controller does
  not raise resource limits or run with elevated privileges.

The server's existing in-game `@restart` passes numeric ports to `restart` and
does not preserve TLS port prefixes or command-line server options. Prefer the
control command for restarts when those settings matter.

### Local administrative channel

The server creates a Linux Unix-domain `SOCK_SEQPACKET` socket at
`run/control.sock` inside its instance directory. The directory is private
(`0700`), the socket is `0600`, and both endpoints verify Linux `SO_PEERCRED`.
Only the **same effective Unix UID** is accepted; root is not a special bypass.
The controller also checks the server PID, executable and working directory.
There is no TCP control port, wizard login, password, token, or environment
variable involved. Anyone with access to the instance's Unix account already
has access to its database; this is not isolation between processes of that UID.

An exclusive server-lifetime `run/control.lock` prevents two cooperating servers
from sharing the endpoint. Startup refuses symlinks, unsafe runtime permissions
and occupied endpoints; it only removes an owned stale socket after acquiring
that lock. Runtime state and sockets are neither snapshotted into test instances
nor included in database backups.

**Upgrade the server binary as well as the controller.** An older running binary
has no control channel: use its in-game `@shutdown`, or explicitly choose
`emergency-stop` if necessary, before starting the updated binary. Normal
stop/restart deliberately does not retain the old implicit SIGTERM behavior.
No live server binary is rebuilt or replaced by the tests.

The protocol supports `status`, `shutdown`, `backup`, `backup-filtered`, and `query`.
The channel is not a shell, MUF interpreter, or unrestricted in-game console.

Each connection accepts one ASCII request packet, at most 255 bytes:

```text
MUCKCTL 1 <32-lowercase-hex-request-id> <command>\n
```

Replies are separate packets of at most 512 bytes:

```text
MUCKCTL 1 <request-id> <command> <state> pid=<server-pid> <detail>\n
```

States are `accepted`, `running`, `completed`, and `failed`. `status` advertises
supported commands in its details. Unknown commands and malformed/version-
mismatched requests are rejected. There are at most eight clients and idle
clients expire after five seconds, without blocking ordinary MUCK processing.

Shutdown follows the normal server shutdown path rather than invoking the
legacy self-restart wrapper. A completed response means the final database,
macros, and tuning saves succeeded; the controller separately waits for process
exit and checks the full output database. Save failures are reported, produce
a nonzero server exit, and prevent automatic restart. Recovery files that remain
must be inspected before manually restarting; a failed shutdown is not a promise
that every in-memory change reached disk.

Request identifiers let you investigate a timed-out operation without submitting
another shutdown or backup:

```sh
python3 base/muckctl.py control-status <request-id>
python3 base/muckctl.py control-status <request-id> --test
```

The latest terminal shutdown result is atomically recorded in the private
`run/control.shutdown` receipt, so it remains queryable after exit. In-memory
request history is bounded and does not survive a process restart. An unknown
request, connection loss, or timeout is **unconfirmed**, not proof of failure or
success. While the synchronous final save is running, the event loop cannot
answer new queries; retry the read-only status check after it finishes.
`timeout` governs ordinary controller waits; backup snapshot and resume requests
use `backup_timeout`. No mutating request is automatically retried.

### Coordinated backups

```sh
python3 base/muckctl.py backup --label daily
python3 base/muckctl.py backup --test --label test-result
python3 base/muckctl.py backup --backup-timeout 600 --label large-system
```

For a running instance, the server handles `backup` at a command-loop boundary:

1. Make a checked full checkpoint of the current in-memory database and macros,
   and save the current tuning parameters.
2. While game commands and deltas remain paused, copy the fresh database,
   selected `data/` files and `muf/` into a private
   `run/backup-<request-id>/` directory.
   Regular files are independent byte copies, not hard links to mutable MUF
   sources. Safe relative symbolic links are preserved.
   Files and directories are synced before reporting `snapshot-ready`.
3. Resume play. The controller builds the archive from those frozen copies,
   not the live database or MUF files. The archive contains the fresh full dump
   once, at the configured input database path; the configured output, old,
   delta and PANIC recovery files are omitted so restore cannot replay stale
   changes.
   Controller/config files are copied separately. Avoid external edits to
   instance files during snapshot preparation and to controller/config files
   throughout the backup.
4. Read the entire compressed archive back, checking its member list, file
   sizes, SHA-256 contents, symbolic-link targets and compression integrity
   against the snapshot.
   Publish and sync the private archive only after verification, then remove
   that request's staging directory. Existing backups are never pruned here.

The pause includes checkpointing, copying and syncing, but not hashing,
compression or archive verification. Allow sufficient free space for the fresh
checkpoint, its staged copy, the selected data/MUF files and compressed archive.
Disk-space and permission errors fail explicitly; failed or incomplete archives
are not advertised as successful backups. Relative symbolic links to regular
files also included in the backup are preserved, including chains and links
between `data/` and `muf/`. For example, `data/ssl_key.pem -> localhost.pem`
remains a link after restoration. Absolute, escaping, broken and cyclic links,
links to directories or omitted files, and special files are refused.

#### Excluding old database copies

The server automatically skips its startup input and current output database
when copying `data/` and `muf/`; the fresh checkpoint is staged separately.
To omit other copies during the pause, create `data/backup-excludes` in the
instance directory, for example:

```text
# Relative to the instance directory, one pattern per line
data/std-db.*
```

Patterns use shell-style `*`, `?` and bracket matching and are matched against
file paths with `/` as a directory separator: `*` does not match `/`. They
apply to files and links under `data/`, not directories or `muf/`; nested
directories need their own patterns. Blank lines and lines beginning with `#`
are ignored. Patterns must begin with `data/`, must not contain `..`, and are
limited to 256 lines and 64 KiB total. The exclusion file itself and
`data/parmfile.cfg` are always included. The fresh checkpoint is always included
at the configured input path, even if a pattern matches that path. Nothing is
deleted from the running instance.

There are no automatic filename-pattern exclusions: configure patterns for
extra copies such as `.old`, `.testing`, and `.PANIC`. Be specific; any other
matching file will also be excluded. A preserved symbolic link whose target is
excluded causes the backup to fail rather than creating a broken restore.
Invalid or unreadable exclusion files fail the backup. For stopped-server
backups the same patterns apply, except the configured input, output, old and
output `.PANIC` databases and `data/deltas-file` are always retained when
present. `muf/macros.PANIC` is also retained for PANIC recovery. Other
database copies must match a configured exclusion pattern to be omitted.

**Upgrade both server and controller** for filtered live backups. The updated
controller refuses a live backup from an older server rather than silently
copying all databases. A snapshot already created by an older server can still be
resumed, but its staging contents were selected by that older server.

Backup announcements are independent of normal dump messages and
`dbdump_warning`. Configure them in-game with `@tune`:

| Parameter | Meaning |
| --- | --- |
| `backup_warning` | Enable/disable backup snapshot announcements (default yes). |
| `backup_mesg` | The snapshot pause is starting. |
| `backupdone_mesg` | The snapshot is ready and play resumes; archiving is still pending. |
| `backupfail_mesg` | Snapshot preparation failed; inspect server logs. |

These are snapshot messages, not a claim that the final archive has been
published. The controller reports archive completion or failure separately.
Normal dumps retain their existing messages and settings.

`backup_timeout` in `[muck]` defaults to **300 seconds**, independently of the
ordinary 30-second `timeout`. Both settings must be greater than zero and at
most 3600 seconds. `--backup-timeout` overrides the backup setting for one
invocation. For compatibility, `backup --timeout 600` also overrides its
snapshot wait, unless `--backup-timeout` is explicitly supplied. These limits
apply to snapshot preparation or its read-only resume query, not subsequent
hashing, compression or archive verification.

A timeout or disconnected controller does **not** cancel an accepted snapshot.
Use `control-status <request-id>` after the synchronous operation finishes;
`backup-filtered completed ... snapshot-ready` confirms only the snapshot, not an
archive. To finish archiving that existing snapshot without another pause:

```sh
python3 base/muckctl.py backup --resume <request-id> --label resumed
python3 base/muckctl.py backup --test --resume <request-id>
```

Resume sends only an authenticated read-only `query`. It requires a completed
`backup-filtered` (or older `backup`) result with `snapshot-ready` and the
retained private staging directory.
The same resume command can recover from an archive/compression failure while
the snapshot remains available. It still verifies the archive before publishing
it and removes staging only after success. An already archived/removed snapshot,
unknown ID, failed or unfinished request, shutdown ID or unavailable control
channel is refused, never replaced with a fresh checkpoint or a live file copy.

Backup request history is in memory (the last 64 accepted operations), not a
persistent archive-completion receipt. Resume therefore requires the original
server to remain running and retain that request's history; it is not an
offline recovery command and cannot confirm a snapshot after a server restart.
Do not retry a mutating request blindly. Failed or abandoned staging directories
remain private for inspection.
Remove only the particular `run/backup-<request-id>/` once its terminal outcome
is known or the server has stopped; never remove a possibly active snapshot.
Scheduling, retention and automatic abandoned-stage cleanup are not implemented.

If the instance is confirmed stopped, `backup` archives its existing selected
files and pending recovery files without launching or modifying it.
Restore into a private directory, provide matching server/resolver binaries
and a `logs/` directory, and review `muckctl.ini` paths and ports before startup.
Live snapshots contain a fresh full input dump and no pending deltas;
offline backups may need the controller's ordinary recovery on startup.
Backups contain private player data and any credentials/keys under `data/`:
protect both the archive and extracted directory.

### Per-file log rotation

Rotation is opt-in: [muckctl.ini](muckctl.ini) contains fully commented examples.
Uncomment the sections you want, or add independent `[log:name]` policies.
The examples rotate commands daily and retain three calendar months, rotate
status quarterly without age/count deletion, and rotate other named logs monthly
with one year of retention. Combined stdout/stderr rotates **before each server
launch**, rather than trying to reopen an active stream.

```ini
[log:commands]
path = logs/commands
interval = daily
retention = 3months
max_size = 0
keep = 0
compress = true
mode = reopen

[log:stdouterr]
path = logs/stdouterr.log
interval = startup
retention = 1year
compress = true
mode = offline
```

| Setting | Meaning |
| --- | --- |
| `path` | Required file path under `logs/`, outside the archive/state paths; symlinks are refused. |
| `enabled` | Defaults to `true`; set `false` to disable rotation and archive maintenance for this policy. |
| `interval` | `none`, `startup`, `daily`, `weekly`, `monthly`, `quarterly`, or `yearly`; default `monthly`. |
| `retention` | `forever` or a positive number of days/months/years, such as `3months`; default `1year`. |
| `max_size` | Optional additional trigger, in bytes or `KiB`/`MiB`/`GiB`; default `0` disables it. |
| `keep` | Maximum archive count, in addition to age retention; default `0` means unlimited. |
| `compress` | Gzip closed retained archives; default `false`. |
| `mode` | `reopen` for files opened/closed per write, or `offline` for held-open files. |

```sh
python3 base/muckctl.py rotate-logs --dry-run
python3 base/muckctl.py rotate-logs
python3 base/muckctl.py rotate-logs --log commands --log status
python3 base/muckctl.py rotate-logs --log stdouterr --force
python3 base/muckctl.py rotate-logs --test
```

`rotate-logs` checks due policies and maintains existing archives, including when
an active log is empty or missing. `--log` is repeatable and selects policy names,
not filenames. `--force` rotates nonempty enabled selected logs without waiting
for an interval/size trigger, but **never bypasses offline safety**. Deferred
offline rotations, including forced requests, are remembered for a later safe
check. Neither option is accepted by other commands.

`start` and `restart` check all enabled policies before opening the server's
output stream and launching it. `startup` rotates at each such launch only;
manual checks do not rotate it unless forced, size-triggered, or already pending.
There is no background timer or automatic restart. For calendar rotation while
the system stays up, schedule the command using cron, for example:

```cron
5 0 * * * /usr/bin/python3 /srv/muck/muckctl.py rotate-logs --config /srv/muck/muckctl.ini
```

Calendar intervals use local timezone boundaries, not elapsed 24-hour/30-day
approximations. Weeks start Monday; quarters begin January, April, July, and
October. Month/year retention uses calendar arithmetic, clamping unavailable
days to the end of the destination month. Age is measured from an archive's
rotation timestamp. Age and count limits both apply; `forever` with `keep = 0`
retains all archives.

The controller records each file's baseline in `logs/.muckctl-rotation.json`,
so ongoing writes do not postpone rotation. On first observation only, it uses
the active file's modification time because older history is unknown; use
`--force` once if you want to archive existing logs immediately. Empty logs are
not rotated. A dry run changes no log, archive, or rotation state, although the
normal instance lock file may be created.

Archives live in private `logs/archive/<policy-name>/` directories and have
UTC timestamps plus unique suffixes. Only files matching that policy's archive
naming scheme are maintained. Keep policy names/paths stable; a changed path
requires a new name, leaving the old archive history alone. Test snapshots copy
policies, but start with independent logs, archives, and state. Ordinary database
backups do not include them.

Named server logs reopen on each write, so they can be renamed online without
copy/truncation. In-flight writes may finish in the renamed archive; compression
and deletion are deferred while an inspected process still has that inode open.
The controller checks instance processes, their children, and its own descriptors
through Linux `/proc`. Unrelated inaccessible processes are excluded; inability
to inspect a possible server or identified instance process aborts the operation.
Run as the instance owner with access to its processes, and do not manually
launch another server while a control command holds the advisory lock.

The current controller combines stdout and stderr in `logs/stdouterr.log`;
legacy detached builds also hold `logs/netmuck` and `logs/netmuck.err` open.
These paths always require `offline` mode. Their examples use `startup`, so an
old output log is archived before the new server opens it. If an old server or
child still holds it open, rotation is explicitly deferred, never copy/truncated
or forced by restarting the server.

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

Seed generation supports an explicit `--allow-missing-passwords` option
that writes the nonempty `!` disabled-login marker for unspecified accounts.
The server rejects all missing, empty, malformed, and noncanonical stored hashes
before hashing, including for `#1`. Login also rejects an empty supplied
password, even if its stored bcrypt hash is valid. Only canonical bcrypt
`$2a$`/`$2b$`/`$2y$` hashes with cost 10-12 are accepted; legacy hashes require a
reset. Wizards cannot set blank passwords. Reset replaces the disabled marker
or other invalid hash with a usable hash.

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
- [ ] Consider later export of selected objects/dependencies as a shareable
  extended seed; full-system backup/import is outside v1.
