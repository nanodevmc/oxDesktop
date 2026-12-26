# oxDesktop Go tools

This module builds oxWsProxy, the installer and the Windows uninstaller.
The release workflows build standalone executables with CGO disabled.
The installer embeds a ZIP assembled from the release payload. The
uninstaller has no dependency on that payload.

## Development

Install Go 1.24 or newer. From this directory run

```sh
go test ./...
go vet ./...
go test -race ./proxy
go test ./proxy -run '^$' -fuzz FuzzSplitter -fuzztime 15s
```

The race detector requires a supported platform and C toolchain.
The Windows installer uses native dialogs, per-user shortcuts and the
per-user uninstall registry entry. Linux uses Zenity when available and
otherwise the terminal, with XDG desktop integration.

## Packaging

Build the uninstaller first on Windows and copy it to the payload as
`uninstall.exe`. Populate the payload with the client, version, revision,
changelog and runtime files. Package version, revision and changelog under
`modules/infos/`. Linux requires `oxDesktop.AppImage` and the version and
revision files there. The installer writes its manifest and component choices
to the same directory and migrates metadata from older installations.

```sh
go run ./cmd/pack-installer build/payload bundle/payload/client.zip
CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o build/ox_installer ./cmd/ox_installer
```

On Windows add `-H=windowsgui` to the linker flags and use an `.exe`
output. The generated payload and build directory are ignored by Git.
The checked-in Windows icon resources can be regenerated with
`windres --target=pe-x86-64 -i icon.rc -O coff` from
`installer/assets`, writing the resulting resource to each command's
`icon_windows_amd64.syso`.

The installer supports `--prefix=PATH`, `--silent`,
`--components=ocr,plugins,proxy|none`, `--verify`, `--repair` and
`--uninstall`. Windows also accepts `/DIR=`, `/SILENT`,
`/COMPONENTS=`, `/VERIFY`, `/REPAIR` and `/WAITPID=`.
Verification compares installed files with the embedded payload and checks
the Git revision. Installation stages files before replacing them and
rolls back failed replacements. Uninstall removes only manifest-owned
files and preserves user data.


## Source layout and settings

- `installer/paths.go` validates installation paths. `payload.go` validates
  archives, `stage.go` prepares files, and `transaction.go` handles rollback.
- `installer/sdk.go`, `ocr.go` and `downloads.go` handle optional downloads.
  Verification lives in `verify.go`.
- `installer/internal/settings/defaults.json` contains installer limits.
- `proxy/internal/settings/defaults.json` contains routes, timeouts and
  connection limits. Both settings files are embedded at build time.
- `proxy/protocol.go` and `splitter.go` implement MTProto framing.
  `relay.go` handles both stream directions.
- `internal/pack` owns archive creation. The command in
  `cmd/pack-installer` provides its CLI.

Edit the appropriate defaults file and rebuild to change embedded settings.
Wire-format constants and Windows API values remain in source.
