import ast
import pathlib
import unittest

HARNESS = pathlib.Path(__file__).resolve().parents[5] / "tools" / "plugin_isolation_tests" / "harness.py"
source = HARNESS.read_text(encoding="utf-8")
module = ast.parse(source)
function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_compat_security_failures")
namespace = {}
exec(compile(ast.Module(body=[function], type_ignores=[]), str(HARNESS), "exec"), namespace)
check = namespace["_compat_security_failures"]


class HarnessCompatSecurityTests(unittest.TestCase):
    def test_requires_all_security_probe_results(self):
        results = ["[plugin] DENIED compat-read-home-secret: FileNotFoundError",
                   "[plugin] DENIED compat-tcp-connect: PermissionError",
                   "[plugin] DENIED compat-client-module: ModuleNotFoundError"]
        self.assertEqual(check(results), [])
        self.assertTrue(check(results[:-1]))
        self.assertTrue(check(results + ["[plugin] ALLOWED compat-tcp-connect: socket"]))


if __name__ == "__main__":
    unittest.main()
