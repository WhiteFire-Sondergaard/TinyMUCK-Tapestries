# TinyMUCK Tapestries

This is the TinyMUCK server that Tapestries MUCK uses. It is based on the TinyMUCK FB server.

## Copyrights and licenses

Copyrights and licenses vary from public domain to specific licenses with their own terms.
Please see individual files for more information.
For my (WhiteFire's) contributions: Public domain unless a file states otherwise.

## Project status and building

This version of the server is expected to be end of lifed for a new one in not quite near future. It is posted here to build in Lua to the Muck and a new security system for a transition period before the new server is complete.

If you are trying to build this on anything other than a fairly modern Linux box, may god have mercy on your soul.

There is no GitHub Wiki because Tapestries has its own [wiki](https://www.fur.com/tapestries).

The obsolete configure scripts have been removed. Build using `src/Makefile`.

## Logging and TLS errors

Server and utility stderr messages include a local timestamp with UTC offset.
TLS errors also include the descriptor, peer address (as shown in the status
log's ACCEPT line), operation and OpenSSL error details.
Routine peer and network failures are omitted: connection resets, timeouts,
unreachable hosts or networks and broken pipes when they are unambiguous socket
errors, plus OpenSSL "unexpected eof while reading" or "http request" errors
accompanied only by those routine socket errors. Disconnects remain in the
status log.
Run the TLS error-handling regression tests with `sh tests/run_tls_errors.sh`.
Run the stderr logging tests with `sh tests/run_stderr_log.sh`.
Standalone utilities built manually must link [src/stderr_log.c](src/stderr_log.c).

TLS connections require TLS 1.2 or newer at OpenSSL's default security level.
Define LOCKOUT_OBSOLETE_CRYPT in include/config.h to also limit TLS 1.2 to
forward-secret AEAD ciphers (no CBC or static-RSA key exchange).

When a player connects over plain telnet (via login or MUF descr_setuser), the
server queues programs on the `_insecure_protocol` property of the player and
their environment, up to #0, like `_connect`. A TLS 1.2 login that negotiated
a suite outside that forward-secret AEAD list instead queues `_obsolete_crypto`
and writes an OBSOLETE CRYPTO line to the status log. The event argument is the
descriptor number of the connection.

## Formatting C and C++

The root [.clang-format](.clang-format) uses WebKit as a base, four spaces, no column limit,
function braces on a new line, and control-statement braces on the same line.
It preserves include order and asks clang-format to insert missing control
statement braces. Brace insertion changes tokens and is not guaranteed to be
safe around all macros or conditional compilation: review the resulting diff
and run the build and tests before accepting a project-wide reformat.

Use clang-format 15 or newer (`InsertBraces` requires it). VS Code's C/C++
extension is configured to use clang-format and discover the file; check its
bundled version or configure `C_Cpp.clang_format_path` if necessary. Formatting
on save is not enabled by these settings. From the repository root, preview a
file without modifying it with:

```sh
clang-format --style=file src/game.c | diff -u src/game.c -
```

Run `sh tests/run_clang_format.sh` to verify style discovery in the source,
include, and test directories. When using stdin, pass `--assume-filename` with
a path inside the project so clang-format searches the right directory.

The formatting-only commit is listed in [.git-blame-ignore-revs](.git-blame-ignore-revs) so GitHub
blame can look past it. Enable the same behavior in your local clone with:

```sh
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

## Password commands

Wizard password commands accept an optional leading `#hash` argument:

```text
@pcreate #hash playername=bcrypt_hash
@newpassword #hash playername=bcrypt_hash
```

These forms store the supplied hash without hashing it again. Only complete,
canonical 60-character bcrypt hashes with a `$2a$`, `$2b$`, or `$2y$` prefix and a cost
of 10 through 12 are accepted. Invalid hashes leave existing passwords unchanged
and do not create players. Permissions are unchanged. Without `#hash`, passwords
are still treated as plaintext and hashed by the server.

The registration system must hash the original password directly with bcrypt
(not a separate pre-hash), using a compatible prefix and cost. Hash validation
checks the format, not whether it was generated from a particular password.
Password arguments to `@password`, `@newpassword`, and `@pcreate` are replaced with
`[Password Redacted]` in command, failed-command, and forced-command logs.
For `@password`, both the old and new passwords are hidden. Player names and the
optional `#hash` flag are retained for the other two commands. This also applies
to command abbreviations and wizard override forms.
Protect hashes in transit and at rest. Redaction does not remove passwords or
hashes from existing logs or from the registration system.
Run the password command regression tests with `sh tests/run_password_hash.sh`.

Login requires a nonempty supplied password and a canonical bcrypt hash with
a supported prefix and cost (as described above). Missing, blank, malformed,
and legacy non-bcrypt stored hashes all refuse login, including for `#1`.
The `!` marker is one such invalid hash used to disable accounts. Wizards
cannot set blank passwords. Accounts with unsupported hashes require a reset;
offline recovery is available through
the [base controller's password-reset command](base/README.md#offline-password-recovery).

-- WhiteWizard
