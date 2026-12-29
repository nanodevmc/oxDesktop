import ast
import pathlib
import unittest
from unittest.mock import Mock

HARNESS = pathlib.Path(__file__).resolve().parents[5] / "tools" / "plugin_isolation_tests" / "harness.py"
source = HARNESS.read_text(encoding="utf-8")
module = ast.parse(source)
function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_compat_security_failures")
namespace = {}
exec(compile(ast.Module(body=[function], type_ignores=[]), str(HARNESS), "exec"), namespace)
check = namespace["_compat_security_failures"]
close_function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_close_worker")
exec(compile(ast.Module(body=[close_function], type_ignores=[]), str(HARNESS), "exec"), namespace)
close_worker = namespace["_close_worker"]
gone_function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_process_gone")
exec(compile(ast.Module(body=[gone_function], type_ignores=[]), str(HARNESS), "exec"), namespace)
process_gone = namespace["_process_gone"]


class HarnessCompatSecurityTests(unittest.TestCase):
    def test_windows_lifecycle_checks_native_process(self):
        native = Mock()
        namespace.update(IS_WINDOWS=True, _NATIVE_PROCESSES=[native], _PROCESSES=[])
        native.poll.return_value = None
        self.assertFalse(process_gone())
        native.poll.return_value = 1
        self.assertTrue(process_gone())
        namespace["_NATIVE_PROCESSES"] = []
        self.assertFalse(process_gone())

    def test_worker_cleanup_checks_the_actual_process(self):
        worker = Mock()
        worker.process.poll.return_value = None
        self.assertEqual(close_worker(worker), (False, None))
        worker.process.poll.return_value = 0
        self.assertEqual(close_worker(worker), (True, None))
        worker.close.side_effect = RuntimeError("could not stop")
        gone, error = close_worker(worker)
        self.assertTrue(gone)
        self.assertIn("could not stop", error)

    def test_requires_all_security_probe_results(self):
        results = ["[plugin] DENIED compat-read-home-secret: FileNotFoundError",
                   "[plugin] DENIED compat-tcp-connect: PermissionError",
                   "[plugin] DENIED compat-client-module: ModuleNotFoundError"]
        self.assertEqual(check(results), [])
        self.assertTrue(check(results[:-1]))
        self.assertTrue(check(results + ["[plugin] ALLOWED compat-tcp-connect: socket"]))


if __name__ == "__main__":
    unittest.main()
