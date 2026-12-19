# Plugin process isolation status

## Current state

oxDesktop supports OS-restricted workers for a limited set of plugins on Linux
and Windows. Runtime verification is required on each platform. macOS is
unsupported. Ordinary plugins can still run in the client process when
automatic isolation is off. The plugin manager shows the effective mode.

The global all-plugin isolation flags remain false. Python audit hooks and
permission prompts provide best-effort guardrails for in-process plugins.
They do not form an OS security boundary.

## Worker modes

A standalone Python plugin can declare `__isolation__ = "worker-v1"` and use
the small `isolated_plugin_sdk.api` interface for logging and plugin-scoped
settings. Its `on_start(api)` callback runs in the worker.

Automatic isolation can route compatible ordinary plugins through the compat
worker. The compatibility classifier rejects unsupported APIs, external
requirements and package formats. A plugin that cannot run in the selected
worker stays disabled. A failed worker is never retried in the client process.
Self-contained EAF and Elyx archives can use the compat worker when they contain
only the entry point, manifest and optional refmap. Archives with additional
files require the in-process loader.

The compat worker supports `threading` and `pathlib`. Filesystem access remains
limited by the operating-system policy. On Linux, `/tmp` is private to the
worker and the plugin entry point is read-only. Files on the host are not
automatically available through `pathlib`.

## Supported hooks

The compat worker supports bounded message snapshots and send hooks. Send
hooks can modify plain text or cancel a send. Incoming hooks observe messages
after the client receives them.

Supported UI includes bounded layouts, text and edit fields, dialogs, bottom
sheets and menu callbacks. The host owns the native views. Input and caption
hooks expose only the mapped methods and validated values. Caption controls
are read-only. Arbitrary Java reflection and native client objects remain
unavailable in the worker.

## Broker limits

The broker validates versioned JSON frames and accepts only known
capabilities. Frames are limited to 64 KiB and setting values to 16 KiB.
Worker v1 has a 15-second startup deadline, a 180-second lifetime and a
4,096-request limit. Compat workers remain active while their plugins are
enabled. Their events and callbacks have separate bounds.

The host snapshots the plugin source before launch. The worker receives a
read-only copy. The broker owns shutdown and prevents a failed worker from
being restarted inside the client process.

## Platform checks

The Linux launcher uses OS namespaces and requires the configured sandbox
launcher. It permits shared-process threads while blocking new processes and
namespace changes. The Windows launcher uses an AppContainer and a Job Object.
Both require successful policy setup and runtime checks. Failure leaves the
worker unavailable.

The `plugin-isolation-runtime.yml` workflow runs the packaged-client probes
from `tools/plugin_isolation_tests`. Run these probes in a disposable,
unprivileged environment. Host unit tests cover protocol validation, routing,
UI ownership and input hooks.

## Regression checks

When changing the launcher or broker, run the packaged-client isolation
probes on each supported platform. Check denied filesystem and network access,
process creation, malformed frames, startup failure, and rapid disable and
re-enable. Verify that a stopped worker cannot change the state of its
replacement.

Linux checks require an unprivileged user with bubblewrap and user namespaces.
Windows checks must verify the AppContainer token, restricted staging access
and Job cleanup. The Job limits processes and memory. Neither platform imposes
a separate thread-count limit.
