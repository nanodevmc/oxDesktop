"""Tests for recursion protection around in-process Python plugins."""

import os
import sys
import threading
import types
import unittest

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

_fake = types.ModuleType("_extera")
_fake.log = lambda message: None
_fake.plugins_changed = lambda: None
_fake.run_on_main = lambda callback, delay: callback()
_fake.settings_changed = lambda plugin_id: None
_fake.toast = lambda message: None
from _native_stub import register
_fake = register(_fake)

import extera_host


class PluginRuntimeGuardTests(unittest.TestCase):
    def test_plugin_context_depth_is_bounded_and_unwinds(self):
        contexts = []
        try:
            for index in range(extera_host._MAX_PLUGIN_CONTEXT_DEPTH):
                context = extera_host._plugin_context("nested-%d" % index)
                context.__enter__()
                contexts.append(context)
            self.assertEqual(
                extera_host.current_plugin_id(),
                "nested-%d" % (extera_host._MAX_PLUGIN_CONTEXT_DEPTH - 1))
            with self.assertRaises(RecursionError):
                with extera_host._plugin_context("too-deep"):
                    self.fail("over-deep callback entered plugin code")
        finally:
            for context in reversed(contexts):
                context.__exit__(None, None, None)
        self.assertIsNone(extera_host.current_plugin_id())

    def test_plugin_context_is_thread_local(self):
        seen = []
        with extera_host._plugin_context("main-thread-plugin"):
            thread = threading.Thread(
                target=lambda: seen.append(extera_host.current_plugin_id()))
            thread.start()
            thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(seen, [None])

    def test_plugin_cannot_raise_python_recursion_limit(self):
        before = sys.getrecursionlimit()
        with extera_host._plugin_context("recursion-limit-plugin"):
            with self.assertRaises(PermissionError):
                sys.setrecursionlimit(extera_host._PLUGIN_RECURSION_LIMIT + 1)
        self.assertEqual(sys.getrecursionlimit(), before)

    def test_host_can_change_python_recursion_limit_outside_plugin(self):
        before = sys.getrecursionlimit()
        requested = before - 1 if before > 500 else before + 1
        sys.setrecursionlimit(requested)
        self.assertEqual(sys.getrecursionlimit(), requested)
        sys.setrecursionlimit(before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
