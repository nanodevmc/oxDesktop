from pathlib import Path
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "ThirdParty/DexTrace/src"))


class AppendableSignaturesTests(unittest.TestCase):
    def setUp(self):
        try:
            from dextrace.vm.android_stubs import REGISTRY
        except Exception:
            self.skipTest("DexTrace submodule is not checked out")
        sys.modules.setdefault("_extera", types.SimpleNamespace(log=lambda m: None))
        import dex_java
        self.registry = {k: v for k, v in REGISTRY.items()
                         if k.startswith("Ljava/lang/StringBuilder;->")}
        dex_java.register_collections(self.registry)
        dex_java.register_java(self.registry, object())

    def test_appendable_variants_are_registered(self):
        prefix = "Ljava/lang/StringBuilder;->append("
        for params in ("C", "Ljava/lang/CharSequence;", "Ljava/lang/CharSequence;II"):
            for ret in ("Ljava/lang/StringBuilder;", "Ljava/lang/Appendable;"):
                self.assertIn(prefix + params + ")" + ret, self.registry)


if __name__ == "__main__":
    unittest.main()
