# oxDesktop SDK updates

The first line of `version.txt` is the application version. The second
line is the independent three-part SDK version. Increase the SDK version when
changing a bundled SDK file. The SDK archive contains a snapshot of its
second line, so application version changes leave the SDK archive unchanged.

The **Publish oxDesktop SDK** workflow packages the complete Python SDK tree,
including translations, schemas and the reflection database. Tests, bytecode
and cache directories are excluded. It publishes
`oxdesktop-sdk.zip` and `oxdesktop-sdk.json` to the `sdk-latest` prerelease.
The workflow rejects changed SDK content with an unchanged version and rejects
version downgrades. The Windows and Linux builds validate the same bundle and
include the bundled SDK as a fallback.

The client checks the official repository on startup and every five minutes.
An available version opens an update dialog. You can also select **Settings →
Plugins → oxDesktop SDK** to check manually. Download and installation start
when you select **Download and install**. Restart the client to activate it.
The client verifies the Ed25519 signature of the release manifest, then archive
and individual file checksums, and rejects downgrades and unsafe
archive paths. The manifest lists required native exports. Clients missing any export retain
their bundled SDK until a compatible client release is installed. The
active version appears in the same settings row.
The bundled SDK is used when the update is missing, incompatible or damaged.

The update source is the official GitHub repository over HTTPS. The manifest
signature authenticates a release against a hijacked download source. It does
not protect against a compromised signing key or CI pipeline: whoever can run
the release workflow can publish a signed SDK. Protect `main` and the release
environment accordingly. Changes to the native bridge or
plugin runtime require a client release and a new SDK runtime API number.
The **Plugin API compatibility** workflow checks Python references to
`_extera` against the C++ native method and constant registrations.

## DexTrace

DexTrace is pinned as the `Telegram/ThirdParty/DexTrace` Git submodule.
To update it, fetch and review the upstream revision, update the submodule
pointer and increase the SDK version in `version.txt`. The SDK package includes
the Python sources, opcode table and GPL-3.0-or-later license. Client builds copy
the same files into the bundled SDK.

The bridge supports reflective invocation of DEX methods and hooks registered
through the oxDesktop Python SDK. It supplies selected Java and Android APIs.
Unsupported calls raise an error. Android runtime classes, Xposed hooks and
Telegram UI classes require their own host integrations. A DEX file loading
successfully does not establish that its plugin works fully.

DEX file access is limited to the owning plugin's data and extracted archive
directories. DEX execution uses a bounded heap and instruction limit. The bridge
runs in the plugin's current process, so it does not provide an OS sandbox.
