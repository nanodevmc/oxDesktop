"""Run one harmless worker from a temporary copy of a packaged Windows client.

This checks startup, one brokered log message, and process cleanup. It does
not perform the destructive negative-access probes in harness.py.
"""

import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time


def run(app_dir, sdk_dir):
    app_dir = Path(app_dir).resolve()
    sdk_dir = Path(sdk_dir).resolve()
    executable = app_dir / "oxDesktop.exe"
    runtime = app_dir / "python"
    if not executable.is_file() or not (runtime / "python311.dll").is_file():
        raise ValueError("Packaged Windows client is incomplete")
    if not (sdk_dir / "isolation_launcher.py").is_file():
        raise ValueError("Python SDK directory is incomplete")

    with tempfile.TemporaryDirectory(prefix="oxd-worker-smoke-") as temporary:
        root = Path(temporary)
        copied = root / "client"
        copied.mkdir()
        shutil.copy2(executable, copied / executable.name)
        shutil.copytree(runtime, copied / "python", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copytree(sdk_dir, copied / "python" / "extera", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("tests", "__pycache__"))
        plugins = root / "plugins"
        plugins.mkdir()
        source = plugins / "smoke.py"
        source.write_text("def on_start(api):\n    api.log('SMOKE_OK')\n", encoding="utf-8")

        sys.path.insert(0, str(sdk_dir))
        import isolation_launcher
        original_executable = sys.executable
        sys.executable = str(copied / executable.name)
        worker = None
        try:
            worker = isolation_launcher.start_worker(
                str(source), str(plugins), "oxd.smoke", ("host.log",))
            logs = []
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                frame = worker.handle_next_frame(
                    timeout=min(1.0, deadline - time.monotonic()),
                    plugin_id="oxd.smoke", allowed_capabilities=("host.log",),
                    log_callback=lambda _plugin, message: logs.append(message),
                    setting_get_callback=lambda *_args: None,
                    setting_set_callback=lambda *_args: False)
                if frame is not None and frame.get("kind") == "exit":
                    if not frame.get("ok") or logs != ["SMOKE_OK"]:
                        raise RuntimeError("Worker did not finish the smoke probe cleanly")
                    break
            else:
                raise TimeoutError("Worker smoke probe timed out")
        finally:
            try:
                if worker is not None:
                    worker.close()
                    if worker.process.poll() is None:
                        raise RuntimeError("Worker remained alive after close")
            finally:
                sys.executable = original_executable
                sys.path.remove(str(sdk_dir))
    print("Worker smoke probe passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app_dir")
    parser.add_argument("sdk_dir")
    arguments = parser.parse_args()
    if os.name != "nt":
        parser.error("The temporary-copy smoke probe currently supports Windows")
    run(arguments.app_dir, arguments.sdk_dir)
