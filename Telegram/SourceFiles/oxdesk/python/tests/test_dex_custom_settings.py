import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SDK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SDK))
sys.path.insert(0, str(SDK.parents[2] / "ThirdParty/DexTrace/src"))
if "_extera" not in sys.modules:
    sys.modules["_extera"] = types.ModuleType("_extera")

import android_views as views
from ui.settings import Custom, describe


class CustomSettingsTests(unittest.TestCase):
    def test_custom_view_preserves_children_and_clicks(self):
        root = views.LinearLayout()
        child = views.TextView(text="Choose")
        clicked = []
        child.setOnClickListener(lambda view: clicked.append(view))
        root.addView(child)
        row = describe(Custom(view=root), 4)
        self.assertEqual(row["kind"], "custom_view")
        self.assertEqual(row["index"], 4)
        self.assertEqual(row["view"]["children"][0]["view"]["id"], child._id)
        self.assertTrue(child._live)
        self.assertTrue(views.dispatch_click(child._id))
        self.assertEqual(clicked, [child])

    def test_radial_gradient_is_preserved_in_canvas_paint(self):
        paint = views.Paint()
        paint.setShader(views.RadialGradient(3, 4, 5, [0xFFFFFFFF, 0xFF000000], None, None))
        self.assertEqual(paint._data()["gradient"]["radial"], [3, 4, 5])
        self.assertEqual(len(paint._data()["gradient"]["colors"]), 2)

    def test_json_catalog_rows_and_defaults(self):
        from dex_java import register_json
        from dextrace.vm.heap import ObjectHeap

        registry = {}
        register_json(registry)
        heap = ObjectHeap()
        root = heap.allocate("Lorg/json/JSONObject;")
        source = heap.allocate("Ljava/lang/String;", '{"cards":[{"name":"Blue"}]}')
        registry["Lorg/json/JSONObject;-><init>(Ljava/lang/String;)V"]([root, source], heap, [])
        key = heap.allocate("Ljava/lang/String;", "cards")
        array = registry["Lorg/json/JSONObject;->optJSONArray(Ljava/lang/String;)Lorg/json/JSONArray;"](
            [root, key], heap, []).handle
        card = registry["Lorg/json/JSONArray;->optJSONObject(I)Lorg/json/JSONObject;"](
            [array, 0], heap, []).handle
        name = heap.allocate("Ljava/lang/String;", "name")
        fallback = heap.allocate("Ljava/lang/String;", "")
        result = registry["Lorg/json/JSONObject;->optString(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;"](
            [card, name, fallback], heap, []).handle
        self.assertEqual(heap.get_value(result), "Blue")

    def test_bitmap_decoding_uses_native_image_backend(self):
        import oxd_android

        with patch.object(oxd_android._extera, "views_decode_bitmap",
                          return_value=(80, 40), create=True) as decode:
            options = oxd_android.BitmapFactory.Options()
            bitmap = oxd_android.BitmapFactory.decodeByteArray([1, 2, 3], 0, 3, options)
            self.assertEqual((bitmap.width, bitmap.height), (80, 40))
            self.assertTrue(bitmap._rendered)
            self.assertEqual(decode.call_args.args[1:], (b"\x01\x02\x03", 1))


if __name__ == "__main__":
    unittest.main()
