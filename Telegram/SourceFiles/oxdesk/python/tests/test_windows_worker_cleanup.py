import os
import sys
import threading
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_launcher as launcher


@unittest.skipUnless(os.name == "nt", "Windows cleanup behavior")
class WorkerWindowsCleanupTests(unittest.TestCase):
    def make_worker(self, process):
        worker = launcher.WorkerProcess.__new__(launcher.WorkerProcess)
        worker.process = process
        worker._io_lock = threading.RLock()
        worker._closed = False
        worker._idle = False
        worker._windows_reader_stop = threading.Event()
        worker._wake_read = worker._wake_write = None
        worker._stage_dir = None
        worker._fail_pending_events = lambda: None
        return worker

    def test_native_cleanup_runs_before_pipe_close_after_terminate_error(self):
        actions = []
        class Pipe:
            def close(self):
                raise AssertionError("outer cleanup must not close pipes first")
        class Process:
            stdin = stdout = Pipe()
            def poll(self):
                return None
            def close(self):
                actions.append("native cleanup")
        worker = self.make_worker(Process())
        with patch.object(launcher, "_signal_worker_group", side_effect=OSError("terminate failed")):
            with self.assertRaises(OSError):
                worker.close()
        self.assertEqual(actions, ["native cleanup"])

    def test_unconfirmed_worker_exit_keeps_pipes_open_and_allows_retry(self):
        class Pipe:
            def close(self):
                raise AssertionError("pipe closed while worker is alive")
        class Process:
            stdin = stdout = Pipe()
            def poll(self):
                return None
            def close(self):
                raise RuntimeError("worker still alive")
        worker = self.make_worker(Process())
        with patch.object(launcher, "_signal_worker_group", side_effect=OSError("terminate failed")):
            with self.assertRaisesRegex(RuntimeError, "worker still alive"):
                worker.close()
        self.assertFalse(worker._closed)


if __name__ == "__main__":
    unittest.main()
