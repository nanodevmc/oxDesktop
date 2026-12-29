# Plugin process isolation

## Status

Compatible plugins run in an OS-restricted worker on Linux and Windows.
Worker startup failure never falls back to in-process execution. Platform
verification must be repeated with the packaged client after launcher changes.
The source-level tests do not establish OS containment.

All plugins must run in a restricted worker. Incompatible plugins are
blocked, including trusted and previously forced files. Consent cannot enable
in-process execution. No policy file or setting can opt out of isolation.
Trust and dependency consent do not grant the plugin access to the client
process. Global isolation flags remain disabled pending acceptance checks.

## Bundles and dependencies

The host validates archive paths, entry types, duplicate names and size
limits before staging a read-only tree. Workers can import modules within
that tree. Dependencies are installed by the host after consent into a
per-plugin directory. Only pure-Python wheels are accepted for isolated
dependencies. The worker receives a separate read-only snapshot; the host
does not add the dependency directory to its import path.

Plugin storage uses directory handles on Windows and POSIX directory
descriptors on Linux to keep file operations within each plugin's storage.
The Windows path has local tests. The Linux path still needs a runtime
check on Linux.

## Broker

The protocol accepts only named capabilities and frames up to 64 KiB.
Dialog pages expose IDs, names and types. Public peer queries expose only
IDs, names, usernames and types, and are limited to peers shown to the
plugin. Message reads use a bounded cache of messages delivered to the
worker. Edits and deletions are limited to outgoing cached messages and
are rate-limited. Operations are queued and can still be rejected by the
client or server.

Update batches and pre/post request hooks are observation-only. Snapshots
drop unknown fields and sensitive values. Request observations are filtered
by the plugin's registered hooks and never block, cancel or modify requests.
The bounded event queue drops events under pressure.

Arbitrary TL calls, native Java objects, full DexTrace execution and
mutation of pre/post requests are not supported. The existing restricted
TL send bridge remains available.

## Local compatibility audit

Run `python isolation_audit.py <directory-or-zip> ... --output isolation_report.json`
from this directory. The tool reads source without importing plugins,
deduplicates source by SHA-256 and reports reason counts and groups locally.
It counts source candidates containing `BasePlugin`, not active users or
verified runtime compatibility. It does not evaluate archive layouts or
inferred requirements in this source-only mode.

The December 2026 audit used public source from
`makarworld/awesome-telegram-plugins`, `corerudo/for-vibecoders`,
`mr-Vestr/plugins`, `Yuyaniel/exteraless-plugins`, and other public
repositories. The measured source corpus contained 109 unique candidates.
The initial classifier accepted 13 and the current classifier accepts 24.
Four candidates contain no class definitions and may not be plugins.
The largest remaining groups are client internals (57), modules (43),
Android APIs (35) and Telegram APIs (14). Groups overlap. This is well
below the roadmap's 95% acceptance target. A local audit of 16 unique
sources in the installed client and downloads accepted 5, while 2 of the
6 currently installed plugin files passed static classification. These
figures do not establish that the plugins run correctly in the worker or
represent the distribution of plugins used by other clients.

## Verification

Run `python -I -m unittest discover -s tests` from this directory.
Run `tools/plugin_isolation_tests/harness.py` via the packaged-client
workflow on both Windows and Linux in disposable unprivileged environments.
Check denied filesystem/network/process access, malformed frames,
rapid restarts and process cleanup. These runtime checks are still required
for this revision.
