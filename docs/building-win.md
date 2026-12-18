# Build instructions for Windows

## Prepare folder

Use Visual Studio 2022 with the Desktop development with C++ workload and a
Windows SDK. Install Git and Python 3, then open the x64 Native Tools Command
Prompt for Visual Studio 2022.

Choose a working folder with enough space for the source and dependencies.
The commands below use `tdesktop` as the checkout directory.

## Obtain your API credentials

For a distributable build, obtain your own Telegram API credentials using
[the API guide](api_credentials.md).

## Clone source code and prepare libraries

From the working folder, run

```cmd
git clone --recursive https://github.com/nanodevmc/oxDesktop.git tdesktop
tdesktop\Telegram\build\prepare\win.bat
```

Dependency preparation can take a long time on the first run. Keep the
terminal open until it finishes.

## Build the project

From `tdesktop\Telegram`, configure the x64 build with your credentials.

```cmd
configure.bat x64 -D TDESKTOP_API_ID=YOUR_API_ID -D TDESKTOP_API_HASH=YOUR_API_HASH
```

Open the generated solution in `tdesktop\out` and build the Telegram target.
The Debug executable is in `out\Debug`. For a test-only configuration, see
the API credentials guide.

## Compiler cache

The root `build_win.bat` helper detects `sccache` or `ccache` when available.
The cache helps when compiler inputs match a previous build. See
[BUILD.md](../BUILD.md) for the CI cache and rebuild behavior.
