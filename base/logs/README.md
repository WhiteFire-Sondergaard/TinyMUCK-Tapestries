# MUCK logs

The server creates these logs as needed:

| File | Contents |
| --- | --- |
| `status` | Server status and administrative events. |
| `commands` | Command logging, when enabled. |
| `programs` | MUF program-change logging, when enabled. |
| `muf-errors` | MUF errors and diagnostics. |
| `gripes` | Player gripe reports. |
| `concentrator` | Connection/concentrator diagnostics. |
| `restarts` | Launch timestamps and PIDs recorded by the controller. |
| `stdouterr.log` | Combined server stdout/stderr captured by the controller. |
| `netmuck`, `netmuck.err` | Additional held-open output files in legacy detached builds. |

Configure each file independently using the commented `[log:...]` examples in
[muckctl.ini](../muckctl.ini). Rotation is disabled until policies are enabled.
The output-log examples use `interval = startup`, archiving the previous output
before each launch. Other examples use daily, monthly, or quarterly checks.
See [controller documentation](../README.md#per-file-log-rotation) for manual,
cron, retention, compression, and offline-safety behavior.

The controller stores its tracking state in `.muckctl-rotation.json` and managed
archives in private `archive/<policy-name>/` directories. Do not edit that state
or rename managed archives casually. Archives can contain sensitive commands,
program source, and player data: protect them like live logs. They are not
included in ordinary database backups.
