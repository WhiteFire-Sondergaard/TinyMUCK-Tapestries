# MUCK data files

The server reads these paths relative to its instance directory. The text files
here are editable game content; the database, tuning state, credentials, and
other operational files in a running instance are separate and should not be
committed.

## Bundled files

| Path | Purpose |
| --- | --- |
| `edit-help.txt` | Help displayed by the MUF program editor's help command. |
| `help.txt` | General `help` command topic index and fallback text. A matching file in the optional `help/` subtopic directory takes precedence. |
| `man.txt` | MUF manual topic index and fallback text for `man`. A matching file in `man/` takes precedence. |
| `man/testfile` | Example standalone `man` topic, showing how to add a subtopic page. |
| `motd.txt` | Message of the day shown to players. Wizards can update or clear it in-game, so it is writable runtime content. |
| `mssp.txt` | Static MSSP (MUD Server Status Protocol) metadata. The server combines it with dynamic values such as uptime and object counts when replying to MSSP requests. |
| `news.txt` | `news` command topic index and fallback news text. A matching file in the optional `news/` subtopic directory takes precedence. |
| `welcome.txt` | Text shown on connection. If it is missing, the server uses its built-in welcome message instead. |

The indexed files (`help.txt`, `man.txt`, and `news.txt`) use `~`-delimited
topics. The optional `help/`, `man/`, `news/`, and `mpihelp/` directories hold
standalone subtopic files; only `man/` is bundled here. `mpihelp.txt` and
`mpihelp/` are supported by the server, but are not included in this template.

## `info/`

`info/` contains documents browsable with `info` and `info <name>`. The command
lists the directory's files and displays a selected document; the bundled
filenames and subjects are:

| File | Subject |
| --- | --- |
| `changesfb` | Fuzzball 2.2 change notes. |
| `changesfb2` | Fuzzball 2.2fb2 change notes. |
| `changesfb3` | Fuzzball 2.2fb3 change notes. |
| `changesfb4` | Fuzzball 2.2fb4 change notes. |
| `changesfb5` | Fuzzball 2.2fb5 change notes. |
| `mpidocs` | MPI language manual, first part. |
| `mpidocs2` | Continuation of the MPI language manual. |
| `mpi-intro` | Introductory MPI programming guide. |
| `mpi-intro2` | Intermediate MPI programming guide. |
| `muf-cheat` | Concise MUF/Forth command and reference sheet. |
| `muf-tutorial` | Introductory MUF programming tutorial. |
| `new.muck` | Legacy collection of server and player notes; its sections vary in age. |
| `new.muf` | TinyMUCK MUF language documentation. |
| `new.prims` | List and short descriptions of MUF primitives. |
| `players-newstuff` | Player-oriented notes on changes from standard TinyMUD to Fuzzball. |

## Files created or used in an instance

The [seed generator](../seed_db.py) copies only the seven bundled top-level text
files listed above. It does not copy `README.md`, `info/`, or `man/`; deploy
those documents separately if the new instance should include them. It also
creates:

| Path | Purpose |
| --- | --- |
| `std-db.db` | Initial full database dump generated from the seed. |
| `parmfile.cfg` | Server tuning parameters generated from the seed; the server reads it at startup and can save updated tuning values to it. |

During operation, the server may also use or create:

| Path | Purpose |
| --- | --- |
| `deltas-file` | Database change journal used to preserve changes between full database dumps. |
| `backup-excludes` | Optional backup filter specifying files or directories to omit from backups. |
| `lockout.txt` | Optional lockout data file when the server is built with lockout support. |
| `ssl_key.pem` | TLS certificate and private key when TLS listeners are enabled. Keep the private key secret and out of version control. |

These instance files are operational state or secrets, not game-content
templates. Back them up and protect them according to their role; do not replace
them with the bundled text defaults.
