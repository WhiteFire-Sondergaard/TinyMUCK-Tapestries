# Seed YAML format (proposed v1)

## Scope and status

This describes the proposed input to a future seed builder and output from a
future database exporter. Neither command exists yet.
[seed.example.yaml](seed.example.yaml) is an illustrative five-object seed,
not a manifest of all the collected libraries or a ready-to-run database.

The format separates **object identity** from **database numbering**. References
use stable symbolic IDs; the builder allocates compact dbrefs. Old dbrefs are
recorded only to remap legacy sources and macros.

The initial backend targets the server's **Foxen5** dump format. It emits an
uncompressed full dump, MUF texts in `muf/<dbref>.m`, and `muf/macros`. The output
directory is a command option, not part of the seed's logical model. Existing
output files must not be overwritten without an explicit option.

Player-facing data files, logs, binaries, and controller configuration remain
outside this schema. A seed builder does not launch or compile a running MUCK.

## YAML rules

- Use one YAML 1.2 document, safe loading, and no custom tags, aliases, anchors,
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

## Top-level fields

| Field | Meaning |
| --- | --- |
| `version` | Required integer schema version, initially `1`. |
| `database` | Required mapping: `format: foxen5`, optional `epoch` integer Unix seconds, default `0`. |
| `objects` | Required mapping from symbolic IDs to object records. |
| `tuning` | Optional mapping of server parameter names to typed values. |
| `macros` | Optional mapping of global macro names to owner/definition records. |

`epoch` supplies deterministic default object timestamps. No current-time
defaults are used. Repeated builds with identical YAML, source files, backend
version, and credential inputs must produce identical output.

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

- `dbref`: a nonnegative output number to pin. Pin the global environment to
  `0` and the self-owned wizard player to `1`; the server reserves God as `#1`.
- `source_dbref`: a nonnegative legacy number used for source-text remapping.
  It does **not** reserve an output slot.

Both kinds of numbers must be unique in their respective namespaces. Allocate
unpinned objects in ASCII object-ID order to the lowest free nonnegative
dbrefs. Use contiguous pins for normal seeds; export may pin every object to
preserve an existing database's numbering. Unoccupied slots below the highest
pin become garbage records, never references to absent live objects.

The example pins `global`, `admin`, and `start_room` to `0`, `1`, and `2`;
`lib_cases` becomes `3`, and `macro_compress` becomes `4`. Its legacy
`#1207 call` macro therefore becomes `#4 call`.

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
| `flags_extra` | Additional persistent numeric flag bits, default `0`; see export rules. |
| `mucker_level` | Integer `0` through `3`, default `0`, encoded separately from flag names. |
| `timestamps` | Mapping of integer `created`, `modified`, `lastused`, and `usecount`; times default to `epoch`, use count to `0`. |
| `properties` | Mapping of full property paths to typed records, default `{}`. |
| `contents` | Optional ordered list of contained non-exit object references. |
| `exits` | Optional ordered list of attached exit references. |

Flag names are lowercase names from the target server, such as `wizard`,
`link_ok`, `dark`, `sticky`, `builder`, `chown_ok`, `jump_ok`, `haven`, `abode`,
`quell`, `vehicle`, `zombie`, and `xforcible`. Type-specific aliases such as
`zone` must be interpreted in context. Unknown names are errors. `flags_extra`
cannot overlap the type, mucker-level, named-flag, or internal/transient bits.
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
with every child's `location`. Reject containment cycles. The exporter writes
these lists explicitly to preserve traversal order; raw `next` pointers are not
part of the YAML interface.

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

Registrations are ordinary reference properties under `/_reg/`, usually on
`global`. Multiple registrations may refer to one program. Library definitions
under `/_defs/` are ordinary string properties.

**MUF text alone is not a complete library description.** The example supplies
the case definitions described in the comments of
[lib-cases.muf](muf_library/lib-cases.muf). Other collected libraries may require
properties, flags, registrations, and dependencies not present in their source
files. Do not assume that copying or compiling the text recreates those.

The Foxen5 writer omits empty strings, zero integer properties, `nothing`
reference properties, and unlocked lock properties. Treat them as absent in
the canonical model; they cannot be promised an exact presence-preserving
round trip through this backend.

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
`definition`. They are emitted in macro-name order to the server's three-line
name/definition/implementor format. The example deliberately selects one macro
instead of importing the whole legacy macro file with unresolved owners/calls.

### Legacy reference remapping

Use the `source_dbref` to assigned-dbref map for MUF object literals in program
sources, macro definitions, and `/_defs/` string values (which are MUF
definitions, not ordinary prose). This requires a MUF-aware tokenizer, not
regex replacement across arbitrary text:

- Remap actual `#<number>` object literals, including named calls and literals
  inside macro expansions; do not limit discovery to `#<number> call`.
- Preserve quoted strings, comments, ordinary integers, and special dbrefs.
- Resolve `$include` through registrations and inspect global macros and
  `/_defs/` strings when determining dependencies. Strings that intentionally
  carry dbrefs, such as a reflist or an MPI program call, are **not**
  automatically rewritten; migrate them explicitly before a compact build.
- Fail on unresolved object literals or registrations with the source path,
  line, and dbref/registration in the diagnostic. Do not create placeholder
  programs or use `#0` as a fallback.

Some dependencies are dynamic and cannot be proven by token inspection.
Report that limit; successful generation is not a claim that every MUF program
compiles or works. The missing targets in the
[library inventory](muf_library/README.md) must be resolved or explicitly
removed before using the full legacy macro collection.

## Tuning and credentials

Tuning values use `{type, value}` records with `string`, `integer`, `boolean`,
`duration` (integer seconds), or `ref`. Validate names, types, reference target
types, and ranges against the target server's parameter table. Omitted values
use that backend version's defaults. Export records every stored parameter;
unknown parameters must produce an explicit unsupported-input error.

Seed YAML contains **no passwords, hashes, environment-variable names, or
credential-file paths**. Credentials are optional external inputs to the future
builder, supplied with an explicit `--password-map /private/password-map.yaml`
option. Never automatically discover a map, read `.env`, or use a login default.

The private map is a separate YAML document with `version: 1` and a `players`
mapping keyed by exactly the same symbolic player IDs as the seed. Each entry
contains exactly one of `hash` (a canonical bcrypt string) or `disabled: true`.
Reject duplicate/unknown IDs, non-player IDs, unknown fields, and invalid hashes.
Hash validation uses the same 60-character `$2a$`/`$2b$`/`$2y$` and cost `10`
through `12` restrictions as the server's hash-taking password commands.

The map must be a regular, non-symlink file owned by the invoking user, with no
group/other permissions, and stored outside the repository. Treat it as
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

Normal export produces credential-free seed YAML. An explicit private-map
export option may write hashes and disabled entries to a separate owner-only
file, without overwriting an existing map by default. Export uses the same
generated player IDs for the seed and map; do not match credentials by display
name or dbref. Never convert an unsupported existing password format into a
different credential silently.

Rebuilding an export requires a map, interactive entry, or an explicit choice
to disable missing accounts. Credential equivalence is guaranteed only when
the corresponding map is supplied. The default export is intentionally
decoupled from existing login credentials, not a complete credential backup.

### Offline account recovery

[muckctl.py](muckctl.py) implements `password-reset <username>` independently of
the future builder. It privately prompts twice and replaces exactly the named
player's password field in a complete Foxen5 dump. It supports `#1` without
requiring another in-game wizard, and can enable an account carrying `!`.

Reset requires an offline instance, no delta file, no pending normal/PANIC output
dump, and no appended delta sections in the input. It retains a private backup
and publishes the updated database atomically under the controller's lock.
It never accepts passwords through command arguments or environment variables.
See [operational safeguards](README.md#offline-password-recovery).

## Reverse export and round-trip contract

A future export command needs **both the database and its MUF directory**:
the dump does not contain program source texts or the global macro table.
Start with complete Foxen5 dumps, including complete appended delta sections;
apply deltas before constructing the object model. Reject incomplete dumps,
unsupported older formats, and undecodable text explicitly. Compressed Foxen5
input must be decoded before semantic export; uncompressed output is canonical.

The exporter should:

1. Generate deterministic IDs, using `global` and `admin` for the reserved
   objects and `obj_<dbref>` for other objects. Do not guess identity from names.
2. Pin every exported `dbref` and set `source_dbref` to that same number.
   This retains numbering by default; a later compact rebuild is an explicit
   migration requiring reference review.
3. Preserve persistent object flags, unknown persistent bits in `flags_extra`,
   timestamps, property types/permissions, lock trees, ordered contents/exits,
   exit destinations, ownership, tuning, and garbage slots.
4. Export program text to relative `.muf` files and macros to the YAML mapping,
   preserving source/definition text and implementors. Missing source or macro
   files are errors, not empty replacements.
5. Require credentials separately as described above.

The contract is **semantic equivalence**, not byte-identical dump formatting,
compression, YAML comments, or original hand-chosen IDs. Runtime-only state and
properties omitted by the server's writer are outside that contract. Any
unsupported persistent value must cause an error rather than silently vanish.

## Implementation milestones

- [ ] Safe YAML loading and strict schema/reference validation with useful
  field paths in diagnostics.
- [ ] Deterministic numbering and MUF/macro/definition dependency/remapping
  analysis.
- [ ] Foxen5 writer and staged output publication, including MUF/macros and a
  remapping report, without touching an existing instance.
- [ ] Verify generated dumps using the actual server's loader/sanity checks in
  an isolated directory; verify required library definitions and compilation.
- [ ] Foxen5 reader, delta application, compressed input handling, and companion
  MUF/macro export.
- [ ] Round-trip fixtures for every object/property type, unknown persistent
  flags, locks, ordered lists, aliases, sources, macros, tuning, and credentials.
