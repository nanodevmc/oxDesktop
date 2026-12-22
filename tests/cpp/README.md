# oxDesktop C++ tests

This standalone Qt Core/Gui and GoogleTest target builds selected production sources without compiling Telegram. See [the inventory](INVENTORY.md) for scope and remaining work.

Install Qt 6 Core and Gui, CMake 3.25 or newer and a C++20 compiler. CMake downloads the pinned GoogleTest revision if no package is available.

Run the repository build reservation check before configuring or building locally.

```powershell
python .agents/skills/process-inbox/scripts/workspace.py build-wait
cmake -S tests/cpp -B "$env:TEMP/oxdesktop-tests" -DCMAKE_PREFIX_PATH="C:/path/to/Qt"
python .agents/skills/process-inbox/scripts/workspace.py build-wait
cmake --build "$env:TEMP/oxdesktop-tests" --config Debug
ctest --test-dir "$env:TEMP/oxdesktop-tests" -C Debug --output-on-failure --no-tests=error
```

On Linux use a temporary build directory and the same CMake and CTest commands. Set CMAKE_PREFIX_PATH when Qt is outside the system paths.

Clang supports separate OX_SANITIZER=address, undefined and thread builds on Linux. OX_COVERAGE enables LLVM source coverage. OX_FUZZ builds the libFuzzer harness with address and undefined instrumentation. The fuzz build runs independently of the sanitizer builds.

The quality workflow runs independently of release packaging. On main and pull requests the CI caller runs alongside the client builds. The quality workflow runs its scoped analysis before starting the test, sanitizer, fuzz, coverage and CodeQL jobs. Other branches run the quality workflow directly. Scheduled runs extend the fuzz duration.

The normal suite exercises production implementations with boundary and failure cases. Enable -DOX_EXTENDED_TESTS=ON to build the stress target and run ctest -L extended --output-on-failure --no-tests=error. It includes deterministic malformed input, concurrent metadata parsing, encoded URL cases and offscreen rendering across models, outfits and poses. Every quality workflow runs this target in a separate AddressSanitizer job after static analysis. Scheduled fuzzing runs for 30 minutes and retains its corpus and crash artifacts.

Coverage and CodeQL cover the listed standalone production sources, not the entire client. Qt, GoogleTest, upstream Telegram and uninstrumented modules are excluded. Plugin SDK and isolation checks run in the separate plugin workflows. Full-client analysis remains in the Windows build workflow.
