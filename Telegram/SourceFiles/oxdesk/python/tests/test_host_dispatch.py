from pathlib import Path
import subprocess
import sys
import unittest


class HostDispatchTests(unittest.TestCase):
    def test_status_queries_do_not_wait_for_plugin_dispatch(self):
        script = """
import json, sys, threading, types
sys.path.insert(0, sys.argv[1])
sys.modules['_extera'] = types.ModuleType('_extera')
import extera_host
locked, release = threading.Event(), threading.Event()
def hold_lock():
    with extera_host._lock:
        locked.set()
        release.wait(5)
holder = threading.Thread(target=hold_lock)
holder.start()
assert locked.wait(2)
try:
    for method in ('active_count', 'sdk_update_status', 'sdk_version'):
        result = []
        reader = threading.Thread(target=lambda: result.append(
            json.loads(extera_host.dispatch(method, '{}'))))
        reader.start()
        reader.join(1)
        assert not reader.is_alive(), method
        assert result[0]['ok'], method
finally:
    release.set()
    holder.join()
"""
        root = str(Path(__file__).resolve().parents[1])
        subprocess.run([sys.executable, "-c", script, root], check=True, timeout=15)
