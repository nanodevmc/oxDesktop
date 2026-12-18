import json
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class ModelTests(unittest.TestCase):
    def test_models(self):
        source = (ROOT / "Telegram/SourceFiles/extera/extera_companion_model.cpp").read_text(encoding="utf-8")
        segments = int(re.search(r"constexpr auto kSegments = (\d+);", source)[1])
        rings = int(re.search(r"constexpr auto kRings = (\d+);", source)[1])
        files = sorted((ROOT / "models" / "companions").glob("*.glb"))
        self.assertEqual(len(files), 15)
        for file in files:
            with self.subTest(model=file.name):
                raw = file.read_bytes()
                magic, version, length, size, kind = struct.unpack_from("<5I", raw)
                self.assertEqual((magic, version, length, kind),
                                 (0x46546c67, 2, len(raw), 0x4e4f534a))
                doc = json.loads(raw[20:20 + size])
                bin_size, bin_kind = struct.unpack_from("<2I", raw, 20 + size)
                self.assertEqual(bin_kind, 0x004e4942)
                self.assertEqual(bin_size, doc["buffers"][0]["byteLength"])
                self.assertEqual(len(doc["animations"]), 2)
                self.assertIn(len(doc["meshes"]), (5, 6))
                counts = [doc["accessors"][primitive["attributes"]["POSITION"]]["count"]
                          for mesh in doc["meshes"] for primitive in mesh["primitives"]]
                self.assertTrue(all(count % (6 * segments) == 0 for count in counts))
                self.assertGreaterEqual(sum(counts), 6 * segments * rings)
                for view in doc["bufferViews"]:
                    self.assertLessEqual(view.get("byteOffset", 0) + view["byteLength"], bin_size)
                for animation in doc["animations"]:
                    for sampler in animation["samplers"]:
                        accessor = doc["accessors"][sampler["input"]]
                        view = doc["bufferViews"][accessor["bufferView"]]
                        offset = 28 + size + view.get("byteOffset", 0)
                        times = struct.unpack_from("<" + "f" * accessor["count"], raw, offset)
                        self.assertTrue(all(a < b for a, b in zip(times, times[1:])))


if __name__ == "__main__":
    unittest.main()
