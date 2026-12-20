import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import native_qt


class NativeQtTests(unittest.TestCase):
    def test_proxy_round_trip(self):
        calls = []

        def bridge(payload):
            request = json.loads(payload)
            calls.append(request)
            return json.dumps({
                "root": {"id": "12"},
                "describe": {"class": "Widget"},
                "children": {"children": [{"id": "13", "class": "Label"}]},
                "get": {"value": "hello"},
                "set": {},
                "invoke": {"value": True},
            }[request["op"]])

        with patch.dict(sys.modules, {"_extera": types.SimpleNamespace(qt_bridge=bridge)}):
            root = native_qt.root()
            self.assertEqual(root.describe()["class"], "Widget")
            self.assertEqual(root.children()[0].get("text"), "hello")
            root.set("visible", True)
            self.assertTrue(root.invoke("show()"))
        self.assertEqual(calls[-1]["id"], "12")
        self.assertEqual(calls[-1]["args"], [])

    def test_invalid_root(self):
        with self.assertRaises(ValueError):
            native_qt.root("unknown")


if __name__ == "__main__":
    unittest.main()
