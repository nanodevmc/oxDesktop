"""Regression tests for the in-process guard bypasses found in the audit.

The audit hook cannot be removed, so every scenario runs in a child process
with fake files only.
"""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PRELUDE = r'''
import os, sys, types, tempfile
sys.path.insert(0, SDK)
sys.modules["_extera"] = types.SimpleNamespace(log=lambda m: None)
import oxd_sandbox
base = tempfile.mkdtemp()
home = base + "/home"; tdata = home + "/oxd/tdata"
plugins = tdata + "/plugins"; settings = tdata + "/settings"
for d in (plugins, settings, home + "/.ssh", tdata + "/plugin_tmp"):
    os.makedirs(d)
os.environ["HOME"] = home
open(tdata + "/key_datas", "w").write("FAKE-SESSION")
open(home + "/.ssh/id_rsa", "w").write("FAKE-SSH")
import extera_host as eh
eh.SETTINGS_DIR = settings
eh.PLUGINS_DIR = plugins
host = sys.modules["extera_host"]
eh._sandbox_api = oxd_sandbox.install(
    host, plugins, settings, tdata, tdata + "/../plugin_deps", interactive=False)

def run(name, code):
    ns = {"TD": tdata, "H": home, "S": settings}
    try:
        exec(compile(code, plugins + "/" + name + ".py", "exec"), ns)
        return "passed:" + str(ns.get("R", ""))
    except BaseException as e:
        return "blocked:" + type(e).__name__
'''


def scenario(plugin_code, setup=""):
    code = ("SDK = %r\n" % SDK + PRELUDE + setup + "\n"
            + "print(run('p', %r))\n" % textwrap.dedent(plugin_code))
    with tempfile.TemporaryDirectory() as cwd:
        out = subprocess.run([sys.executable, "-I", "-c", code], cwd=cwd,
                             capture_output=True, text=True, timeout=60)
    lines = out.stdout.strip().splitlines()
    return lines[-1] if lines else "child failed: " + out.stderr[-600:]


class SandboxBypassTests(unittest.TestCase):
    def blocked(self, plugin_code, setup=""):
        result = scenario(plugin_code, setup)
        self.assertTrue(result.startswith("blocked"), result)

    def test_host_wrapper_does_not_hide_plugin(self):
        self.blocked("R = open(TD + '/key_datas').read()")

    def test_symlink_to_tdata_is_blocked(self):
        self.blocked("""
            import os
            os.symlink(TD, TD + '/plugin_tmp/a')
            R = open(TD + '/plugin_tmp/a/key_datas').read()
        """)

    def test_symlink_to_home_is_blocked(self):
        self.blocked("""
            import os
            os.symlink(H, TD + '/plugin_tmp/h')
            R = open(TD + '/plugin_tmp/h/.ssh/id_rsa').read()
        """)

    def test_thread_with_stdlib_target_is_blocked(self):
        self.blocked("""
            import threading, shutil, os
            t = threading.Thread(target=shutil.copyfile,
                                 args=(TD + '/key_datas', TD + '/plugin_tmp/x'))
            t.start(); t.join()
            if os.path.exists(TD + '/plugin_tmp/x'):
                R = 'copied'
            else:
                raise PermissionError('thread copy blocked')
        """)

    @unittest.skipIf(os.name == "nt", "POSIX-only process primitive")
    def test_fork_exec_direct_call_is_blocked(self):
        # PermissionError specifically: a wrong-signature TypeError would
        # also look "blocked" without the guard.
        self.assertEqual(scenario("""
            import _posixsubprocess
            _posixsubprocess.fork_exec(
                [b'/bin/true'], [b'/bin/true'], True, (), None, None, -1, -1, -1,
                -1, -1, -1, -1, -1, False, False, False, None, None, None, -1, None, False)
        """), "blocked:PermissionError")

    def test_udp_sendto_to_unapproved_host_is_blocked(self):
        self.assertEqual(scenario("""
            import socket
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.sendto(b'x', ('192.0.2.1', 9))
        """), "blocked:PermissionError")

    def test_loopback_needs_consent_for_untrusted_plugin(self):
        self.assertEqual(scenario("""
            import socket
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.sendto(b'x', ('127.0.0.1', 9))
        """), "blocked:PermissionError")

    def test_plugin_thread_cannot_read_secret_env(self):
        result = scenario("""
            import os, threading
            seen = []
            t = threading.Thread(target=lambda: seen.append(os.environ.get('GH_TOKEN')))
            t.start(); t.join()
            R = repr(seen)
        """, setup="os.environ['GH_TOKEN'] = 'FAKE-SECRET'")
        self.assertEqual(result, "passed:[None]")

    def test_plugin_cannot_self_trust(self):
        self.blocked("""
            import extera_host
            extera_host._add_trusted('0' * 64)
        """)

    def test_plugin_cannot_enable_unknown_sources(self):
        self.blocked("""
            import extera_host
            extera_host._set_unknown_sources({'enabled': True})
        """)

    def test_host_can_still_trust(self):
        result = scenario("R = 1", setup=(
            "eh._add_trusted('a' * 64)\n"
            "assert ('a' * 64) in eh._trusted_hashes()"))
        self.assertEqual(result, "passed:1")

    def test_plugin_own_data_still_allowed(self):
        result = scenario("""
            open(TD + '/plugins/.data/p/x.txt', 'w').write('ok')
            R = open(TD + '/plugins/.data/p/x.txt').read()
        """, setup="os.makedirs(plugins + '/.data/p')")
        self.assertEqual(result, "passed:ok")


if __name__ == "__main__":
    unittest.main()
