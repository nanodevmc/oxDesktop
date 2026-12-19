import json
import math
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class ModelTests(unittest.TestCase):
    def test_models(self):
        source = (ROOT / "Telegram/SourceFiles/oxdesk/oxdesk_companion_model.cpp").read_text(encoding="utf-8")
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
                self.assertEqual([a["name"] for a in doc["animations"]], ["Idle", "Wave"])
                self.assertIn(len(doc["meshes"]), (5, 6))
                counts = [doc["accessors"][primitive["attributes"]["POSITION"]]["count"]
                          for mesh in doc["meshes"] for primitive in mesh["primitives"]]
                self.assertTrue(all(count % (6 * segments) == 0 for count in counts))
                self.assertGreaterEqual(sum(counts), 6 * segments * rings)
                smooth = False
                for mesh in doc["meshes"]:
                    for primitive in mesh["primitives"]:
                        attributes = primitive["attributes"]
                        position = doc["accessors"][attributes["POSITION"]]
                        normal = doc["accessors"][attributes["NORMAL"]]
                        self.assertEqual(normal["count"], position["count"])
                        self.assertEqual(normal["componentType"], 5126)
                        view = doc["bufferViews"][normal["bufferView"]]
                        offset = 28 + size + view.get("byteOffset", 0) + normal.get("byteOffset", 0)
                        values = struct.unpack_from("<" + "f" * (normal["count"] * 3), raw, offset)
                        vectors = list(zip(values[::3], values[1::3], values[2::3]))
                        self.assertTrue(all(abs(math.hypot(*v) - 1) < 0.001 for v in vectors))
                        smooth |= any(vectors[i] != vectors[i + 1]
                                      for i in range(0, len(vectors) - 1, 3))
                self.assertTrue(smooth)
                for view in doc["bufferViews"]:
                    self.assertLessEqual(view.get("byteOffset", 0) + view["byteLength"], bin_size)
                wave = doc["animations"][1]
                arm = next(channel for channel in wave["channels"]
                           if channel["target"] == {"node": 5, "path": "rotation"})
                output = doc["accessors"][wave["samplers"][arm["sampler"]]["output"]]
                view = doc["bufferViews"][output["bufferView"]]
                offset = 28 + size + view.get("byteOffset", 0) + output.get("byteOffset", 0)
                values = struct.unpack_from("<" + "f" * (output["count"] * 4), raw, offset)
                self.assertTrue(any(abs(values[i] - values[i % 4]) > .01
                                    for i in range(4, len(values))))
                for animation in doc["animations"]:
                    for sampler in animation["samplers"]:
                        accessor = doc["accessors"][sampler["input"]]
                        view = doc["bufferViews"][accessor["bufferView"]]
                        offset = 28 + size + view.get("byteOffset", 0)
                        times = struct.unpack_from("<" + "f" * accessor["count"], raw, offset)
                        self.assertTrue(all(a < b for a, b in zip(times, times[1:])))


if __name__ == "__main__":
    unittest.main()
