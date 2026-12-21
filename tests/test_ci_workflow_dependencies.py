import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class WorkflowDependencyTests(unittest.TestCase):
    def test_windows_waits_for_python_cache_before_fetch(self):
        workflow = (ROOT / ".github/workflows/windows-build.yml").read_text(encoding="utf-8")
        restore = workflow.index("- name: Restore embedded Python 3.11 cache")
        wait = workflow.index("- name: Wait for embedded Python cache")
        fetch = workflow.index("- name: Fetch embedded Python 3.11")
        self.assertLess(restore, wait)
        self.assertLess(wait, fetch)
        self.assertIn("wait: [cache-python311]", workflow[wait:fetch])
        self.assertIn("steps.cache-python311.outputs.cache-hit", workflow[fetch:])

    def test_windows_restores_before_using_cache_outputs(self):
        workflow = (ROOT / ".github/workflows/windows-build.yml").read_text(encoding="utf-8")
        wait = workflow.index("- name: Wait for restored build tree and version")
        check = workflow.index("- name: Check restored sccache size")
        mtimes = workflow.index("- name: Keep unchanged sources older than the restored build tree")
        build = workflow.index("- name: Configure and build")
        self.assertLess(wait, check)
        self.assertLess(wait, mtimes)
        self.assertLess(mtimes, build)
        self.assertIn("wait: [build_tree, sync_version, restore_sccache]", workflow[wait:check])
        self.assertIn("wait: [cargo_release, source_mtimes, check_restored_sccache]",
                      workflow[mtimes:build])

    def test_linux_restores_before_applying_source_times(self):
        workflow = (ROOT / ".github/workflows/linux-build.yml").read_text(encoding="utf-8")
        wait = workflow.index("- name: Wait for Linux preparation")
        mtimes = workflow.index("- name: Keep unchanged sources older than the restored build tree")
        self.assertLess(wait, mtimes)
        self.assertIn("build_tree", workflow[wait:mtimes])


if __name__ == "__main__":
    unittest.main()
