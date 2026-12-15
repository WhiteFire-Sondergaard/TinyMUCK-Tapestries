# MUF libraries and macros

This directory contains some of the basic MUF libraries used by Tapestries MUCK
as well as the [macros](macros) the system uses.

## Registered libraries

They are registered as follows on `#0`:

```text
ref /_reg/lib/case:lib-cases(#15157FM3)
ref /_reg/lib/command:lib-command(#1537FLSHM3)
ref /_reg/lib/edit:lib-edit(#15158FLM3)
ref /_reg/lib/editor:lib-editor(#15159FLM3)
ref /_reg/lib/flags:cmd-@flag-1.0.0b1(#125399FWLM3)
ref /_reg/lib/guild:cmd-guild(#111112FWLM3)
ref /_reg/lib/index:lib-index(#15160FLM3)
ref /_reg/lib/kesuseful:lib-kesuseful(#19991FLSBHM2)
ref /_reg/lib/lmgr:lib-lmgr(#15161FWLSBHM3)
ref /_reg/lib/look:lib-look(#15162FLSHM2)
ref /_reg/lib/match:lib-match(#15163FLM3)
ref /_reg/lib/mesg:lib-mesg(#15164FLM3)
ref /_reg/lib/mesgbox:lib-mesgbox(#15165FLM3)
ref /_reg/lib/mpi:lib-mpi(#15166FWLM3)
ref /_reg/lib/props:lib-props(#15167FLSBHM2)
ref /_reg/lib/reflist:lib-reflist(#15168FLSBHM2)
ref /_reg/lib/stackrng:lib-stackrng(#15169FLM3)
ref /_reg/lib/strings:lib-strings(#15172FLM3)
ref /_reg/lib/wfcommand:lib-wfcommand-1.4.0(#138843FLM3)
ref /_reg/lib/wfcommand-1.3.0:lib-wfcommand-1.3.0(#139602FLM3)
ref /_reg/lib/wfcommand-test:lib-wfcommand-1.3.0(#139602FLM3)
ref /_reg/lib/zoneadmin:cmd-@zoneadmin(#83424FWLM3)
```

## Source import

The `.muf` files were imported from the corresponding `<dbref>.m` files
in `/home/wfire/Tap/2026_11_17/tap/muf`. WhiteFire's programs have since had
their license notices updated to MIT.

All 21 distinct programs registered above are included, named after their
object names with the `.muf` extension. The `wfcommand-1.3.0` and `wfcommand-test`
registrations share [lib-wfcommand-1.3.0.muf](lib-wfcommand-1.3.0.muf) (`#139602`).

### Included macro programs

The following additional programs called by macros are included:

| File | Original dbref |
| --- | --- |
| [macro-compress.muf](macro-compress.muf) | `#1207` |
| [macro-envprop.muf](macro-envprop.muf) | `#486` |
| [macro-gen-eval-print.muf](macro-gen-eval-print.muf) | `#38` |
| [macro-pmatch.muf](macro-pmatch.muf) | `#56` |
| [macro-sls.muf](macro-sls.muf) | `#48` |
| [macro-split.muf](macro-split.muf) | `#1353` |
| [macro-sts.muf](macro-sts.muf) | `#43` |
| [macro-unparseobj.muf](macro-unparseobj.muf) | `#53` |
| [macro-wizmatch.muf](macro-wizmatch.muf) | `#4492` |
| [macro-sqfuncs.muf](macro-sqfuncs.muf) | `#22022` |

The `sqfuncs` macro supplies `#22022` to the named call in `omsg-sub`, so that
program is included even though `sqfuncs` does not itself contain a call.

### Starter commands

[cmd-lsedit.muf](cmd-lsedit.muf) was copied unchanged from `943.m` (`#943`) for
the seed's list-editing command. Its direct includes are `lib/lmgr`,
`lib/editor`, and `lib/strings`; the example also includes the editor's
transitive `lib/edit` and `lib/stackrng` dependencies. This is an additional
command, not another entry in the original registered-library list.
Its global command exit was `#944`, named `lsedit;lsedi;lsed;lse`; the seed
preserves these abbreviations.

[cmd-@register.muf](cmd-@register.muf) was copied unchanged from `963.m`
(`#963`). It defines its own helpers and has no `$include` dependencies. The
seed includes the global command exit from `#962`, including its abbreviated
names and guest-exclusion lock, and the program's WIZARD/MUCKER2 flags.

The [seed example](../seed.example.yaml) supplies registration declarations
and command exits. The curated [metadata catalog](library-metadata.yaml)
preserves the definitions and configuration needed to extend that example.
The [minimal seed](../seed.example.yaml) incorporates its selected programs'
definitions and flags. The [extended seed](../seed.extended.yaml) incorporates
all 33 collected programs and all 46 retained global macros, including all
registrations and inherited definitions. It is a standalone seed, not a runtime
include of the metadata catalog. All programs and macros are owned by the new
administrator; no production player objects are imported.

The guild program additionally refers to `#111113`, a data store rather than
another program. The extended seed deliberately supplies a fresh, empty
administrator-owned Guild Data thing for that reference, not a copy of
production guild state. No additional command exits are inferred from the
library inventory.

The native integration tests compile every included program in both seeds and
exercise the starter commands, including saving a list with `lsedit`. They also
execute the extended player-matching and leading-space helpers.

### Curated metadata

[library-metadata.yaml](library-metadata.yaml) covers all 33 collected programs:
21 registered libraries, 10 macro helpers, and the two starter commands. It
retains:

- Original program names and dbrefs for identification and remapping.
- Program-context flags (`setuid`, `harduid`, and `bound` where applicable)
  and mucker levels, including programs with level 0 or no LINK_OK flag.
- Global registration names from the inventory above.
- All non-debug valued program properties, including `/_defs/`, descriptions,
  help text, documentation pointers, and version/configuration properties.
- The two global definitions and the inherited `/_defs/.tellme` definition
  associated with each affected program, without retaining owner identities.

The catalog is reference material, **not** a standalone seed or an automatic
YAML include. `programs` is keyed by local source filename; `properties` uses
the seed format's typed records. `global_registrations` lists names to register
on the seed's global environment. `owner_definitions` records definitions that
were implicitly available through that program's owner; move them deliberately
to the seed owner or appropriate scope when curating the seed. Empty directory
nodes are implicit. All captured program locks were unlocked.

The original examine transcript is not needed and is excluded from Git. Player
examine details, owner identities, production locations, timestamps, usage and
compilation statistics, and `/.debug/` history are intentionally not retained.
The registration exit's aliases, guest lock, failure message, and program link
are already preserved in the [seed example](../seed.example.yaml).

String values are retained as displayed, including significant whitespace,
the `/_nl` value displayed as `\r`, and the unusual `/str /_global_*` paths.
Do not silently decode escapes or "correct" paths during generation. The global
`__muck` definition contains the original system name; adapt it explicitly for
a differently named seed. Production metadata is a reference, not a requirement
to reproduce production identities or grant every program the same privileges.

### Installation caveats

**This is a source collection, not an installed database.** The macros and MUF
texts still contain their original dbrefs and registrations. Use the
[seed generator](../README.md#generating-a-fresh-instance) to assign objects,
install properties/registrations, and remap references. The extended seed
resolves all statically discovered dependencies and passes actual-server
compilation; this does not reconstruct production application state or prove
every dynamic call or optional application configuration.
