# Seed YAML format (v1)

## Scope and status

V1 describes input to [seed_db.py](seed_db.py), which builds **fresh databases for
testing or new systems**. [Usage and verification](README.md#generating-a-fresh-instance)
are documented alongside the controller.
[seed.example.yaml](seed.example.yaml) is the supported seventeen-object minimal
seed. [seed.extended.yaml](seed.extended.yaml) is the separate 41-object
developer/testing seed, including all 33 collected programs, all 46 retained
macros, and a fresh guild-data store. Both use this same format without
includes or inheritance; the minimal seed remains independently supported.

An eventual export would help share an extended seed, not back up a live system
or promise full export/import fidelity. That functionality is not required in
v1; dependency/remapping diagnostic reports may be sufficient indefinitely.

The format separates **object identity** from **database numbering**. References
use stable symbolic IDs; the builder allocates compact dbrefs. Old dbrefs are
recorded only to remap legacy sources and macros.

The initial backend targets the server's **Foxen5** dump format. It emits an
uncompressed full dump, MUF texts in `muf/<dbref>.m`, and `muf/macros`. The output
directory is a command option, not part of the seed's logical model. Existing
output directories are never overwritten; there is deliberately no force option.

Player-facing data files, logs, binaries, and controller configuration remain
outside this schema. The builder copies the bundled text templates and required
compression dictionary, creates an empty log directory, and leaves binary
installation and controller configuration to the operator.
Generation validates the YAML/references and produces
a database loadable by the target server. Test loadability with the actual
server in an isolated directory; sanity checking is a useful integration test.
Successful generation does not promise MUF compilation or functional command
tests, and must never modify or launch an existing instance.

The initial layout reserves the global environment at `#0`, the administrator
at `#1`, and Start at `#2`. Players arrive in Start and take `out` to the main
gathering area. A global `@register` command manages registrations, and a
`lsedit` command exercises several core libraries. Library definitions and flags
for this minimal subset are incorporated from the
[curated metadata catalog](muf_library/library-metadata.yaml).
An isolated native-server integration test verifies loading, sanity, compilation,
`out`, `@register`, and an `lsedit` save, without opening network listeners.

## YAML rules

- Use one YAML 1.2 document, safe loading, and no explicit tags, aliases, anchors,
  merge keys, duplicate mapping keys, or unknown schema fields.
- Object IDs match `[a-z][a-z0-9_]*`. Names shown to players are separate strings.
- References are mappings, not strings beginning with `#` or YAML tags.
- Source-file paths are relative to the YAML file, must remain inside its
  directory after symlink resolution, and must name regular files.
- Text is UTF-8. Backend line-record fields such as object names, property paths,
  property strings, macro definitions, and tuning strings cannot contain NUL,
  LF, or CR. MUF sources may contain line breaks. Unsupported input is an error,
  not silently truncated or coerced.
- Property paths use one leading `/`, no empty components or trailing `/`, and
  no `:` delimiter. A property may have both a value and child properties.
- Mapping order has no database meaning. Sequence order is preserved.
- YAML nesting is limited to 64 levels. Backend numbers are signed 32-bit
  integers; epochs, timestamps and use counts must be nonnegative.
- This legacy server interprets high-bit property-string bytes as compression
  tokens. Property string values and property-lock comparison values must
  therefore be ASCII; the builder rejects unsupported text rather than
  corrupting it. YAML and MUF files are UTF-8.

## Top-level fields

| Field | Meaning |
| --- | --- |
| `version` | Required integer schema version, initially `1`. |
| `database` | Required mapping: `format: foxen5`, optional `epoch` integer Unix seconds, default `0`. |
| `objects` | Required mapping from symbolic IDs to object records. |
| `tuning` | Optional mapping of server parameter names to typed values. |
| `macros` | Optional mapping of global macro names to owner/definition records. |

`epoch` supplies deterministic default object timestamps. No current-time
defaults are used. Repeated builds with identical YAML, source files, and backend
version must produce identical **non-credential contents**. Player password-field
contents are excluded, whether they contain a supplied hash, a freshly salted
interactive hash, or a disabled marker. All other fields and companion files
remain part of the reproducibility standard.

Tests can compare canonical dumps with only structurally identified player
password records masked, plus exact MUF/macro files. They must not record hashes
in repository fixtures or mask arbitrary matching text elsewhere in the dump.

## References and numbering

A reference is exactly one of:

```yaml
owner: {ref: admin}
location: {special: nothing}
destinations: [{special: home}]
```

`ref` names an object in this document. `special` is `nothing` (`-1`),
`ambiguous` (`-2`), or `home` (`-3`), accepted only where the server permits it.
`ambiguous` is reserved for contexts that genuinely support that sentinel; it
is not a way to tolerate an unresolved reference.

Every object may have:

- `dbref`: a nonnegative output number to pin (at most `1000000`, to bound
  accidental numbering holes). Pin the global environment to
  `0` and the self-owned wizard player to `1`; the server reserves God as `#1`.
- `source_dbref`: a nonnegative legacy number used for source-text remapping.
  It does **not** reserve an output slot.

Both kinds of numbers must be unique in their respective namespaces. Allocate
unpinned objects in ASCII object-ID order to the lowest free nonnegative
dbrefs. Use contiguous pins for normal seeds. Unoccupied slots below the highest
pin become garbage records, never references to absent live objects.

The example pins `global`, `admin`, `start_room`, and `gathering_area` to
`0`, `1`, `2`, and `3`. Its unpinned `cmd_lsedit` and `cmd_register` become
`4` and `5`; `exit_lsedit`, `exit_out`, and `exit_register` become `6`, `7`,
and `8`. `lib_cases` becomes `9`, `macro_compress` becomes `15`, and
`macro_split` becomes `16`. The legacy `#1207 call` and `#1353 call` macros
therefore become `#15 call` and `#16 call`.

Emit a dbref assignment/remapping report as a build result. The YAML generator
must not infer object identity from a name or mutate the source files.

## Object records

Required common fields are `type`, `name`, and `owner` (except that garbage
records have no stored owner). `type` is `room`,
`player`, `thing`, `exit`, `program`, or `garbage`; non-garbage owners must refer
to players. A player owns itself.

| Optional field | Meaning/default |
| --- | --- |
| `location` | Containing object; defaults to `{special: nothing}`. |
| `flags` | List of persistent symbolic flags, default `[]`. |
| `flags_extra` | Additional persistent numeric flag bits, default `0`. |
| `mucker_level` | Integer `0` through `3`, default `0`, encoded separately from flag names. |
| `timestamps` | Mapping of integer `created`, `modified`, `lastused`, and `usecount`; times default to `epoch`, use count to `0`. |
| `properties` | Mapping of full property paths to typed records, default `{}`. |
| `registrations` | Scoped registration declarations for this object, default `[]`. |
| `contents` | Optional ordered list of contained non-exit object references. |
| `exits` | Optional ordered list of attached exit references. |

Flag names are lowercase names from the target server, such as `wizard`,
`link_ok`, `dark`, `sticky`, `builder`, `chown_ok`, `jump_ok`, `haven`, `abode`,
`quell`, `vehicle`, `zombie`, and `xforcible`. Type-specific aliases such as
`zone` must be interpreted in context. Unknown names are errors. `flags_extra`
cannot overlap the type, mucker-level, named-flag, or internal/transient bits.
V1 accepts only the unnamed persistent gender bits (`0x3000`) through this field.
Program aliases `setuid`, `bound`, `harduid`, and `autostart` mean `sticky`,
`builder`, `haven`, and `abode`, respectively; `zone` is a room alias for `zombie`.
No runtime cache, editor, dirty, or delta bookkeeping flags are serialized.

Type-specific fields:

| Type | Fields |
| --- | --- |
| `room` | `dropto` reference, default `nothing`. |
| `player` | Required `home`; integer `pennies`, default `0`. Credentials are supplied separately. |
| `thing` | Required `home`; integer `value`, default `0`. |
| `exit` | Ordered `destinations` references, default `[]`. |
| `program` | Required `source` mapping. |
| `garbage` | Retained for export/numbering holes; no source, home, or destinations. |

Fields belonging to another object type are errors. Ownership, locations,
homes, droptos, and destinations must satisfy the target server's type and
sanity rules, including permitted sentinel values.

The builder derives `contents`, `exits`, and linked-list `next` pointers from
locations. If a list is omitted, use ascending assigned dbref order. If supplied,
it must list exactly the appropriate children, without duplicates, and agree
with every child's `location`. Reject containment cycles. YAML can specify these
lists to control fresh-seed traversal order; preserving every original list is
not a v1 requirement. Raw `next` pointers are not part of the YAML interface. Only the global
environment may lack a location; garbage must lack one. Programs, exits, and
garbage cannot contain objects, and a player cannot be inside another player.
Player homes are rooms; thing homes are rooms, things, or players. Room droptos
may be rooms, things, `nothing`, or `home`. Exit destinations are live objects
or `home`; use an empty destination list for an unlinked exit.

## Properties, registrations, and locks

Property values always have an explicit type; do not guess from a YAML scalar:

```yaml
properties:
  /_reg/lib/case:
    type: ref
    value: {ref: lib_cases}
  /seed/version:
    type: integer
    value: 1
  /_/de:
    type: string
    value: A starting room.
  /_/lok:
    type: lock
    value: {object: {ref: admin}}
```

Types are `string`, `integer`, `ref`, and `lock`. Each record requires `value`
and may include `flags`, a nonnegative integer of persistent property-permission
bits, default `0`. Type bits are generated from `type`; compression and internal
loaded/touched bits are not user flags. Empty directories are implicit.

Locks are expression trees: `null` means unlocked; `{object: <reference>}` is an
object constant; `{not: <expression>}` negates; `{all: [<expressions>]}` and
`{any: [<expressions>]}` require at least two operands and fold left in sequence
order. A property test is
`{property: {path: /some/path, value: "expected string"}}`. These map to the
server's existing constant, NOT, AND, OR, and string-property boolexp forms.
Do not represent locks as raw strings containing embedded numeric dbrefs.
The backend's property-lock parser cannot preserve `&`, `|`, `(`, or `)` in
property tests, boundary whitespace in test paths, or any whitespace in their
comparison values. These inputs are rejected. `null` is allowed only as the
complete lock, not nested inside operators.

Registrations are ordinary reference properties under `/_reg/`, usually on
`global`. Multiple registrations may refer to one program. Library definitions
under `/_defs/` are ordinary string properties.

Every non-garbage object can declare its own registration names and properties.
`properties` are stored on the declaring object. `registrations` is a convenience
for reference properties that must be stored on another object:

```yaml
lib_cases:
  # Other required object fields omitted here.
  registrations:
    - name: lib/case
      scope: {ref: global}
  properties:
    /_defs/case:
      type: string
      value: begin dup
```

Each registration requires `name` and `scope`. `name` is a relative property path,
without a leading/trailing `/`, empty components, or `:`; `scope` is a reference to
the non-garbage object holding that registration. The builder creates
`/_reg/<name>` on `scope`, with a typed reference to the declaring object.
Registrations are not restricted to programs: a room can register as `start`
or `main`, and any object may have multiple names/scopes.

Each `(scope, name)` must be unique across all declarations. A declaration that
collides with an explicit property is an error, even if both appear equivalent;
use one representation, never implicit precedence. Explicit typed `/_reg/`
properties remain valid for seeds that prefer them. A registration does not
create a command exit: the example separately links global `lsedit` and
`@register` exits to their command programs. The `@register` action retains its
production abbreviations and negated `@guest?:yes` property lock.

**MUF text alone is not a complete library description.** The minimal seed
supplies the definition properties and flags for all its selected programs.
Other collected libraries may require
properties, flags, registrations, and dependencies not present in their source
files. Do not assume that copying or compiling the text recreates those.
The [metadata catalog](muf_library/library-metadata.yaml) preserves this
configuration for all collected programs, plus the captured global and inherited
owner definitions, without depending on the original production transcript.
It is a curation aid, not an extension of the seed schema or an automatic include.

The Foxen5 writer omits empty strings, zero integer properties, `nothing`
reference properties, and unlocked lock properties. Treat them as absent in
the canonical model and report that normalization; full-system round-trip
preservation is not a v1 goal.

## Program sources and macros

A program's `source` contains exactly one of `file` or `text`:

```yaml
source:
  file: muf_library/macro-compress.muf
```

`text` is a YAML literal string for small inline programs. External `.muf` files
are preferred; the builder writes the resolved text to `muf/<assigned-dbref>.m`.
MUF bytecode is runtime state, not stored in this description.

Global macros have a required `owner` player reference and single-line
`definition`. Names are nonempty lowercase printable ASCII without whitespace;
legacy punctuation such as `?`, `!`, and a leading `.` is preserved. The compiler
adds its own leading dot when invoking a macro, so a stored name `.null?` is
invoked as `..null?`.
Macros are emitted in macro-name order to the server's three-line
name/definition/implementor format. The minimal seed deliberately selects `compress`
and the `split`/`tell` macros needed by `lsedit`, instead of importing the whole
legacy macro file with its production owners. The extended seed includes all
retained definitions and explicitly reassigns every macro to the administrator.

### Legacy reference remapping

Use the `source_dbref` to assigned-dbref map for MUF object literals in program
sources, macro definitions, and `/_defs/` string values (which are MUF
definitions, not ordinary prose). This requires a MUF-aware tokenizer, not
regex replacement across arbitrary text:

- Remap actual `#<number>` object literals, including named calls and literals
  inside macro expansions; do not limit discovery to `#<number> call`.
- Preserve quoted strings, comments, ordinary integers, and special dbrefs.
  Comments follow this compiler's non-nested parenthesis rules. Strings cannot
  cross a line; escaped object literals are remapped, and `$echo` prose is
  preserved.
- Resolve `$include` through registrations and inspect global macros and
  `/_defs/` strings when determining dependencies. Strings that intentionally
  carry dbrefs, such as a reflist or an MPI program call, are **not**
  automatically rewritten. Report potential embedded references for review;
  curated seeds must migrate them explicitly when necessary.
- Fail on unresolved object literals or registrations with the source path,
  line, and dbref/registration in the diagnostic. Do not create placeholder
  programs or use `#0` as a fallback.

Some dependencies are dynamic and cannot be proven by token inspection.
Report that limit; successful generation is not a claim that every MUF program
compiles or works. The retained [macro collection](muf_library/macros) still
requires owner and program reference remapping before direct use in a fresh
seed; the extended YAML supplies those owners and the generator remaps its
definitions.
The static scan examines conditional branches and definition bodies without
executing the preprocessor. An unavailable dependency in an unused branch must
be removed or curated explicitly; no missing-object placeholders are generated.
Registration lookup follows the declared owner and its location chain. Runtime
caller-specific scopes and dynamically constructed macro/call names remain
outside the static guarantee.

## Tuning and credentials

Tuning values use `{type, value}` records with `string`, `integer`, `boolean`,
`duration` (integer seconds), or `ref`. Validate names, types, reference target
types, and ranges against the target server's parameter table. Omitted values
use that backend version's defaults. The builder materializes the complete
effective tuning table in the dump, not just supplied overrides, so omitted
values cannot accidentally inherit a pre-existing parameter file's settings.
Unknown parameters must produce an explicit unsupported-input error.
The checked-in [backend defaults](seed-tuning.yaml) are verified against the
native parameter table by [a small test helper](../tests/dump_seed_tuning.c).
RWHO is disabled by default, with its server and shared-password defaults
deliberately empty rather than reproducing the historical shared credential.
Integer settings use the target table's signed 32-bit domain; durations must
also be nonnegative. `player_start` must refer to a room.

Seed YAML contains **no passwords, hashes, environment-variable names, or
credential-file paths**. Credentials are optional external inputs to the
builder, supplied with an explicit `--password-map /private/password-map.yaml`
option. Never automatically discover a map, read `.env`, or use a login default.

The private map is a separate YAML document with `version: 1` and a `players`
mapping keyed by exactly the same symbolic player IDs as the seed. Each entry
contains exactly one of `hash` (a canonical bcrypt string) or `disabled: true`.
Reject duplicate/unknown IDs, non-player IDs, unknown fields, and invalid hashes.
Hash validation uses the same 60-character `$2a$`/`$2b$`/`$2y$` and cost `10`
through `12` restrictions as the server's hash-taking password commands.

The map must be a regular, non-symlink file owned by the invoking user, with no
group/other permissions, and stored outside Git working trees. Treat it as
sensitive credential material, including in backups. Do not log its values.
The seed and any private map are separate deliverables, never a shared archive
or an embedded credential section.

For a player absent from the map, the normal interactive builder prompts
privately for and confirms a password, then hashes it locally. Unattended builds
fail if a credential is missing. An explicitly supplied invalid hash is always
an error, never treated as a missing entry.

The explicit **`--allow-missing-passwords`** build option instead uses the
nonempty **`!` disabled-login marker** for unspecified players, without prompting.
It does not disable players with valid supplied hashes. A `disabled: true` map
entry deliberately locks that account regardless of the missing-entry policy.
There is no guessed password, random password to retain, or blank hash; the
server requires every login to have a nonempty supplied password and a canonical
stored bcrypt hash with a supported prefix and cost. Missing, empty, malformed,
legacy non-bcrypt hashes, and the disabled marker all refuse login, including
for `#1`. A valid bcrypt hash of an empty password cannot enable blank login.

Any later export of an extended seed must produce credential-free seed YAML.
An explicit private-map export option could write hashes and disabled entries
to a separate owner-only file, without overwriting an existing map by default.
Such an export must use the same generated player IDs for the seed and map;
do not match credentials by display name or dbref. Never convert an unsupported
existing password format into a different credential silently.

Rebuilding an export requires a map, interactive entry, or an explicit choice
to disable missing accounts. Credential equivalence is guaranteed only when
the corresponding map is supplied. The default export would be intentionally
decoupled from existing login credentials, not a complete credential backup.

### Offline account recovery

[muckctl.py](muckctl.py) implements `password-reset <username>` independently of
the builder. It privately prompts twice and replaces exactly the named
player's password field in a complete Foxen5 dump. It supports `#1` without
requiring another in-game wizard, and can enable an account carrying `!`.

Reset requires an offline instance, no delta file, no pending normal/PANIC output
dump, and no appended delta sections in the input. It retains a private backup
and publishes the updated database atomically under the controller's lock.
It never accepts passwords through command arguments or environment variables.
See [operational safeguards](README.md#offline-password-recovery).

## Sharing an extended seed (later scope)

V1 does not require an exporter, a general database importer, or a backup
round-trip contract. Its purpose is to describe a deliberately selected fresh
system. Reports about references, missing metadata, and potentially embedded
dbrefs may be all that is needed to prepare and share larger seeds.

If export is added later, it should select objects and their necessary
dependencies for an extended seed, not reproduce all players, garbage slots,
runtime history, or original dbrefs of a production system. It would need the
database **and its MUF directory**, since source texts and global macros are
not stored in the dump. Missing dependencies and unsupported values must be
reported explicitly rather than replaced with empty programs or `#0`.

An extended seed should use symbolic identities, reviewed properties and
registrations, and credential-free YAML. Automatic rewriting of arbitrary
string-encoded references and preservation of every original field remain
outside scope unless a later requirement justifies them.

## Generation acceptance criteria

A successful v1 build must:

1. Validate the schema, object references, registration uniqueness, source
   paths, object topology, and typed values with useful field-path diagnostics.
2. Emit a complete Foxen5 database loadable by the target server, accompanied
   by its MUF sources and macros, without touching an existing instance.
3. Emit assignment/remapping and dependency diagnostics, distinguishing hard
   unresolved references from limits of static analysis.
4. Be reproducible in all non-credential contents as defined above.

An isolated integration test must exercise the actual server loader; sanity
checking is useful additional coverage for object chains and references.
Command/library compilation and functional tests, including `lsedit` and
`@register`, are separate from the generator's loadability guarantee. The example's library
definition metadata and starter behavior are also covered by the native
integration test. This is separate from the guarantees for arbitrary seed inputs.

## Implementation milestones

- [x] Safe YAML loading and strict schema/reference validation with useful
  field paths in diagnostics.
- [x] Deterministic numbering and MUF/macro/definition dependency/remapping
  analysis.
- [x] Foxen5 writer and staged output publication, including MUF/macros and a
  remapping report, without touching an existing instance.
- [x] Isolated actual-server loader tests, with sanity checks for generated
  topology and reference fixtures.
- [x] Reproducibility tests that mask only player credential records and do not
  commit passwords or hashes.
- [x] Incorporate the curated library definition properties and flags and
  separately test compilation/behavior of `lsedit` and `@register`.
- [ ] Consider later selected-object export only if extended-seed sharing needs
  more than diagnostic reports; full backup/import fidelity is not a v1 task.
