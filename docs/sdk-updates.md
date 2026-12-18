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

The client checks the official repository on startup and every 24 hours.
It verifies the archive and individual file checksums, rejects unsafe
archive paths and activates a compatible update on the next launch. The
manifest lists required native exports. Clients missing any export retain
their bundled SDK until a compatible client release is installed. The
active version appears under **Settings → Plugins → oxDesktop SDK**.
The bundled SDK is used when the update is missing, incompatible or damaged.
The isolated worker's host and protocol remain part of the client runtime.

The update source is the official GitHub repository over HTTPS. Checksums
detect incomplete or corrupted downloads. They do not authenticate a release
against a compromised repository account. Changes to the native bridge or
worker protocol require a client release and a new SDK runtime API number.
The **Plugin API compatibility** workflow checks Python references to
`_extera` against the C++ native method and constant registrations.
