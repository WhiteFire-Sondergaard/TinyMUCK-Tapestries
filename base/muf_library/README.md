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

The `.muf` files were copied unchanged from the corresponding `<dbref>.m` files
in `/home/wfire/Tap/2026_11_17/tap/muf`.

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
the seed's candidate list-editing command. Its direct includes are `lib/lmgr`,
`lib/editor`, and `lib/strings`; the example also includes the editor's
transitive `lib/edit` and `lib/stackrng` dependencies. This is an additional
command, not another entry in the original registered-library list.

The [seed example](../seed.example.yaml) supplies registration declarations
and a command exit. Library `/_defs/` properties still need authoritative
metadata before claiming the command compiles and works.

### Missing macro programs

These 14 macro targets have no corresponding `<dbref>.m` source file in the
source directory and have not been copied or replaced with stubs:

| Missing file | Original dbref |
| --- | --- |
| `macro-cmd-parse.muf` | `#606` |
| `macro-eval.muf` | `#948` |
| `macro-getproploc.muf` | `#545` |
| `macro-in-realm.muf` | `#593` |
| `macro-pad.muf` | `#672` |
| `macro-print.muf` | `#949` |
| `macro-realm.muf` | `#438` |
| `macro-rsplit.muf` | `#47` |
| `macro-sedit_std.muf` | `#422` |
| `macro-showstack.muf` | `#21512` |
| `macro-sort-list.muf` | `#10358` |
| `macro-tolower.muf` | `#1029` |
| `macro-toupper.muf` | `#1028` |
| `macro-unparse.muf` | `#3519` |

### Installation caveats

**This is a source collection, not an installed database.** The macros and MUF
texts still contain their original dbrefs and registrations; importing them
into a new database requires assigning objects and updating those references.
Dependencies called by the copied programs themselves were not recursively
collected.
