import os
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_launcher as launcher


class WorkerCleanupTests(unittest.TestCase):
    def make_worker(self, process):
        worker = launcher.WorkerProcess.__new__(launcher.WorkerProcess)
        worker.process = process
        worker._io_lock = threading.RLock()
        worker._closed = False
        worker._idle = False
        worker._windows_reader_stop = None
        worker._wake_read = worker._wake_write = None
        worker._stage_dir = unittest.mock.Mock()
        worker._fail_pending_events = unittest.mock.Mock()
        return worker

    def test_failed_signal_keeps_resources_for_retry(self):
        process = unittest.mock.Mock()
        process.poll.return_value = None
        worker = self.make_worker(process)
        stage = worker._stage_dir
        with patch.object(launcher.os, "name", "posix"), patch.object(
                launcher, "_signal_worker_group", side_effect=OSError("failed")):
            with self.assertRaisesRegex(launcher.IsolationUnavailable, "staging retained"):
                worker.close()
        self.assertFalse(worker._closed)
        stage.cleanup.assert_not_called()
        process.stdin.close.assert_not_called()
        process.stdout.close.assert_not_called()
        process.poll.return_value = 0
        with patch.object(launcher.os, "name", "posix"):
            worker.close()
        stage.cleanup.assert_called_once()
        self.assertTrue(worker._closed)

    def test_kill_wait_is_bounded_and_preserves_resources(self):
        process = unittest.mock.Mock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("worker", 0.1)
        worker = self.make_worker(process)
        with patch.object(launcher.os, "name", "posix"), patch.object(
                launcher.signal, "SIGKILL", 9, create=True), patch.object(
                launcher, "_signal_worker_group") as send_signal:
            with self.assertRaisesRegex(launcher.IsolationUnavailable, "staging retained"):
                worker.close(timeout=0.1)
        self.assertEqual(send_signal.call_count, 2)
        self.assertEqual(process.wait.call_count, 2)
        self.assertEqual(process.wait.call_args.kwargs, {"timeout": 0.1})
        self.assertFalse(worker._closed)
        worker._stage_dir.cleanup.assert_not_called()

    def test_unavailable_process_status_allows_retry(self):
        process = unittest.mock.Mock()
        process.poll.side_effect = OSError("status unavailable")
        worker = self.make_worker(process)
        with patch.object(launcher.os, "name", "posix"):
            with self.assertRaisesRegex(launcher.IsolationUnavailable, "staging retained"):
                worker.close()
        self.assertFalse(worker._closed)
        worker._stage_dir.cleanup.assert_not_called()

    def test_failed_start_defers_cleanup_until_process_exit(self):
        process = unittest.mock.Mock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("worker", 2)
        stage = unittest.mock.Mock()
        pending = []

        def fake_thread(*, target, **kwargs):
            pending.append(target)
            return unittest.mock.Mock()

        with patch.object(launcher.signal, "SIGKILL", 9, create=True), patch.object(
                launcher, "_signal_worker_group"), patch.object(
                launcher.threading, "Thread", side_effect=fake_thread):
            self.assertTrue(launcher._cleanup_failed_start(process, stage))
        self.assertIn((process, stage), launcher._FAILED_STARTS)
        stage.cleanup.assert_not_called()
        process.stdin.close.assert_not_called()
        process.poll.return_value = 0
        pending[0]()
        process.stdin.close.assert_called_once()
        process.stdout.close.assert_called_once()
        stage.cleanup.assert_called_once()
        self.assertNotIn((process, stage), launcher._FAILED_STARTS)

    def test_failed_start_with_exited_process_cleans_pipes_synchronously(self):
        process = unittest.mock.Mock()
        process.poll.return_value = 0
        stage = unittest.mock.Mock()
        self.assertFalse(launcher._cleanup_failed_start(process, stage))
        process.stdin.close.assert_called_once()
        process.stdout.close.assert_called_once()
        stage.cleanup.assert_not_called()  # The caller still owns it.


if __name__ == "__main__":
    unittest.main()
