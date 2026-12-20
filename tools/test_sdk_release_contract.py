import re
import unittest

import package_sdk
import sdk_bindings


class ReleaseContractTests(unittest.TestCase):
    def test_native_capabilities_match_manifest(self):
        source = package_sdk.native_api.NATIVE.read_text(encoding="utf-8")
        block = source.split("PyObject *NativeCapabilities(", 1)[1].split("\n}", 1)[0]
        native = {name: int(version) for name, version in
                  re.findall(r'"([a-z][a-z0-9_.]*)",\s*(\d+)', block)}
        manifest, _ = package_sdk.build()
        self.assertEqual(native, manifest["capabilities"])
        for capability, (export, version) in sdk_bindings._BINDINGS.items():
            self.assertGreaterEqual(native[capability], version)
            self.assertIn(f'"{export}"', source)

    def test_bundle_contains_update_verifier_and_bindings(self):
        manifest, _ = package_sdk.build()
        for name in ("sdk_signature.py", "sdk_capabilities.py", "sdk_bindings.py",
                     "native_qt.py"):
            self.assertIn(name, manifest["files"])


if __name__ == "__main__":
    unittest.main()
