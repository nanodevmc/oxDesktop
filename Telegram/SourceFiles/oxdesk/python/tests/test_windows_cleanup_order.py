import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_windows_launcher as launcher


class CloseOrderingTests(unittest.TestCase):
    def test_worker_stops_before_pipes_close(self):
        actions = []
        class Kernel:
            def CloseHandle(self, handle):
                actions.append(("close_handle", handle))
                return True
            def WaitForSingleObject(self, handle, timeout):
                actions.append(("wait", handle))
                return launcher._WAIT_OBJECT_0
        class Pipe:
            def close(self):
                actions.append(("close_pipe", None))
        info = types.SimpleNamespace(hProcess=1, hThread=2, dwProcessId=123)
        process = launcher._NativeProcess(
            info, 3, Pipe(), Pipe(), None, None, None, None, None, Kernel())
        process.close()
        self.assertLess(actions.index(("wait", 1)), actions.index(("close_pipe", None)))
        self.assertEqual(actions[0], ("close_handle", 3))

    def test_failed_termination_keeps_pipes_and_resources(self):
        actions = []
        class Kernel:
            def CloseHandle(self, handle):
                actions.append(("close_handle", handle))
                return True
            def WaitForSingleObject(self, handle, timeout):
                return launcher._WAIT_TIMEOUT
            def TerminateProcess(self, handle, exit_code):
                return False
        class Pipe:
            def close(self):
                actions.append(("close_pipe", None))
        info = types.SimpleNamespace(hProcess=1, hThread=2, dwProcessId=123)
        process = launcher._NativeProcess(
            info, 3, Pipe(), Pipe(), None, None, None, None, None, Kernel())
        with self.assertRaises(launcher.WindowsIsolationUnavailable):
            process.close()
        self.assertNotIn(("close_pipe", None), actions)
        self.assertFalse(process._closed)
        self.assertEqual(process._process, 1)


if __name__ == "__main__":
    unittest.main()
