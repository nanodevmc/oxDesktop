import os
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_windows_launcher as launcher


class Attributes:
    def GetFileAttributesW(self, path):
        return 0x10 if os.path.isdir(path) else 0x80


class WindowsStagingLimitsTests(unittest.TestCase):
    def test_worker_temp_is_separate_from_read_only_stage(self):
        stage = os.path.join("C:\\Users\\test\\AppData\\Local\\Temp", "oxd-worker-test")
        self.assertEqual(
            launcher._worker_temp_path(stage),
            os.path.join(stage, "tmp"),
        )
        self.assertNotEqual(launcher._worker_temp_path(stage), stage)

    def test_worker_temp_acl_grants_write_inside_private_folder(self):
        sddl = launcher._worker_temp_sddl(
            "S-1-5-21-1000", "S-1-15-2-1234"
        )
        self.assertIn("(A;OICI;GRGX;;;S-1-5-21-1000)", sddl)
        self.assertIn("(A;OICI;GA;;;S-1-15-2-1234)", sddl)
        self.assertNotIn("(A;OICI;M;;;", sddl)

    def test_worker_stage_acl_inherits_read_execute_not_write(self):
        sddl = launcher._worker_stage_sddl(
            "S-1-5-21-1000", "S-1-15-2-1234"
        )
        self.assertIn("(A;OICI;GRGX;;;S-1-15-2-1234)", sddl)
        self.assertNotIn("(A;OICI;GA;;;S-1-15-2-1234)", sddl)

    def test_scanning_rejects_excessive_copied_file_sizes(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "first"), "wb") as target:
                target.write(b"1234")
            with open(os.path.join(root, "second"), "wb") as target:
                target.write(b"5678")
            with patch.object(launcher, "_MAX_STAGED_BYTES", 7):
                with self.assertRaises(launcher.WindowsIsolationUnavailable):
                    launcher._scan_tree(Attributes(), root)

    def test_scan_accepts_tree_at_size_limit(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "first"), "wb") as target:
                target.write(b"1234")
            with patch.object(launcher, "_MAX_STAGED_BYTES", 4):
                self.assertEqual(len(launcher._scan_tree(Attributes(), root)), 2)


@unittest.skipUnless(os.name == "nt", "Windows handles required")
class WindowsBoundedCopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = os.path.join(self.temp.name, "source")
        self.output = os.path.join(self.temp.name, "output")
        os.mkdir(self.root)
        os.mkdir(self.output)
        self.source = os.path.join(self.root, "module.py")
        with open(self.source, "wb") as target:
            target.write(b"12345678")
        self.target = os.path.join(self.output, "module.py")
        self.kernel = launcher._apis()[0]

    def test_stage_is_removed_when_copy_fails(self):
        app = os.path.join(self.temp.name, "app")
        os.mkdir(app)
        os.mkdir(os.path.join(app, "python"))
        executable = os.path.join(app, "oxDesktop.exe")
        with open(executable, "wb") as target:
            target.write(b"client")
        stage = os.path.join(self.temp.name, "stage")
        os.mkdir(stage)
        advapi = launcher._apis()[2]
        with patch.object(launcher.tempfile, "mkdtemp", return_value=stage), \
                patch.object(launcher, "_copy_bounded_runtime_file", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                launcher._stage_runtime(executable, b"plugin", None, self.kernel, advapi)
        self.assertFalse(os.path.exists(stage))

    def test_dependency_replacement_with_external_hardlink_is_rejected(self):
        import isolated_plugin_bundle as bundle
        outside = os.path.join(self.temp.name, "outside.py")
        with open(outside, "wb") as target:
            target.write(b"abcdefgh")
        original = bundle._read_package_file
        def replace_before_open(path, root, info, remaining):
            os.remove(path)
            os.link(outside, path)
            return original(path, root, info, remaining)
        with patch.object(bundle, "_read_package_file", side_effect=replace_before_open):
            with self.assertRaises((ValueError, launcher.WindowsIsolationUnavailable)):
                bundle.package_files(self.root)

    def test_dependency_replacement_with_same_size_file_is_rejected(self):
        import isolated_plugin_bundle as bundle
        replacement = os.path.join(self.temp.name, "replacement.py")
        with open(replacement, "wb") as target:
            target.write(b"abcdefgh")
        original = bundle._read_package_file
        def replace_before_open(path, root, info, remaining):
            os.replace(replacement, path)
            return original(path, root, info, remaining)
        with patch.object(bundle, "_read_package_file", side_effect=replace_before_open):
            with self.assertRaises((ValueError, launcher.WindowsIsolationUnavailable)):
                bundle.package_files(self.root)

    def test_dependency_snapshot_allows_regular_file(self):
        import isolated_plugin_bundle as bundle
        self.assertEqual(bundle.package_files(self.root), {"module.py": b"12345678"})

    def test_bounded_copy_rejects_before_writing(self):
        with self.assertRaises(launcher.WindowsIsolationUnavailable):
            launcher._copy_bounded_runtime_file(
                self.kernel, self.source, self.root, self.target, [7, 1])
        self.assertFalse(os.path.exists(self.target))

    def test_copy_accounts_for_bytes_and_files(self):
        budget = [8, 1]
        launcher._copy_bounded_runtime_file(
            self.kernel, self.source, self.root, self.target, budget)
        self.assertEqual(budget, [0, 0])
        with open(self.target, "rb") as source:
            self.assertEqual(source.read(), b"12345678")

    def test_rejects_runtime_hardlink_to_file_outside_root(self):
        outside = os.path.join(self.temp.name, "outside.py")
        with open(outside, "wb") as target:
            target.write(b"secret")
        linked = os.path.join(self.root, "linked.py")
        os.link(outside, linked)
        with self.assertRaises(launcher.WindowsIsolationUnavailable):
            launcher._copy_bounded_runtime_file(
                self.kernel, linked, self.root, self.target, [100, 1])
        self.assertFalse(os.path.exists(self.target))

    def test_rejects_source_outside_root(self):
        outside = os.path.join(self.temp.name, "outside.py")
        with open(outside, "wb") as target:
            target.write(b"secret")
        with self.assertRaises(launcher.WindowsIsolationUnavailable):
            launcher._copy_bounded_runtime_file(
                self.kernel, outside, self.root, self.target, [100, 1])
        self.assertFalse(os.path.exists(self.target))

    def test_rejects_copy_when_file_budget_exhausted(self):
        with self.assertRaises(launcher.WindowsIsolationUnavailable):
            launcher._copy_bounded_runtime_file(
                self.kernel, self.source, self.root, self.target, [100, 0])
        self.assertFalse(os.path.exists(self.target))


if __name__ == "__main__":
    unittest.main()
