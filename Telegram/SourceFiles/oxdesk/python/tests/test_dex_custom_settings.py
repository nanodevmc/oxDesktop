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
    def test_dex_view_attaches_before_serialization(self):
        root = views.FrameLayout()
        events = []

        class Module:
            methods = {"LExample;->onAttachedToWindow()V",
                       "LExample;->onDetachedFromWindow()V"}

            def invoke(self, signature, target, args):
                events.append(signature)
                if "onAttachedToWindow" in signature:
                    root.addView(views.TextView(text="Catalog"))

        root._dex_view = (Module(), object(), "LExample;")
        row = describe(Custom(view=root), 0)
        self.assertEqual(row["view"]["children"][0]["view"]["text"], "Catalog")
        views._mark_live(root, root._id)
        root._live = False
        self.assertEqual(events, ["LExample;->onAttachedToWindow()V",
                                  "LExample;->onDetachedFromWindow()V"])

    def test_android_linear_orientation_and_weight(self):
        root = views.LinearLayout()
        root.setOrientation(views.LinearLayout.VERTICAL)
        self.assertEqual(root._data()["orientation"], 0)
        root.setOrientation(views.LinearLayout.HORIZONTAL)
        self.assertEqual(root._data()["orientation"], 1)
        params = views.LinearLayout.LayoutParams(0, -2, 1.0)
        self.assertEqual(views._params(params)["weight"], 1.0)
        self.assertIsNone(params.gravity)

    def test_dex_view_round_trips_as_its_original_object(self):
        from test_dex_bridge import fixture
        from dex_bridge import DexModule, DexObject

        module = DexModule(fixture(False))
        handle = module._vm._heap.allocate("LTest;")
        view = views.FrameLayout()
        view._dex_view = (module, DexObject(module, handle), "LTest;")
        self.assertEqual(module._to_vm(view, "Landroid/view/View;"), handle)
        self.assertEqual(module._from_vm(module._to_vm("label", "Ljava/lang/CharSequence;"),
                                         "Ljava/lang/CharSequence;"), "label")

    def test_drawn_views_measure_with_their_column_width(self):
        root = views.LinearLayout()
        root.setOrientation(views.LinearLayout.HORIZONTAL)

        class Module:
            methods = {"LExample;->onMeasure(II)V"}

            def invoke(self, signature, target, args):
                if "onMeasure" in signature:
                    target.setMeasuredDimension(views.View.MeasureSpec.getSize(args[0]), 30)

        module = Module()
        for _ in range(2):
            child = views.View()
            child._dex_view = (module, child, "LExample;")
            child._dex_draw = (module, child, "LExample;->onDraw(Landroid/graphics/Canvas;)V")
            root.addView(child, views.LinearLayout.LayoutParams(0, -2, 1.0))
        node = views._node(root)
        for entry in node["children"]:
            self.assertEqual(entry["params"]["h"], 30)
        self.assertEqual(root.getChildAt(0).getWidth(), root.getWidth() // 2)

    def test_drawn_columns_respect_window_padding_and_margins(self):
        root = views.LinearLayout()
        root.setOrientation(views.LinearLayout.HORIZONTAL)
        root.setPadding(10, 0, 10, 0)
        for weight, margin in ((1.0, 4), (2.0, 6)):
            child = views.View()
            params = views.LinearLayout.LayoutParams(0, -2, weight)
            params.setMargins(margin, 0, margin, 0)
            root.addView(child, params)
        views._node(root, width=130)
        self.assertEqual(root.getChildAt(0).getWidth(), 30)
        self.assertEqual(root.getChildAt(1).getWidth(), 60)

    def test_dynamic_children_keep_parent_width(self):
        root = views.LinearLayout()
        root.setOrientation(views.LinearLayout.HORIZONTAL)
        views._node(root, width=320)
        views._mark_live(root, 1)
        with patch.object(views, "_send_update") as send:
            for _ in range(2):
                root.addView(views.View(), views.LinearLayout.LayoutParams(0, -2, 1.0))
        self.assertEqual(root.getChildAt(0).getWidth(), 160)
        self.assertEqual(root.getChildAt(1).getWidth(), 160)
        self.assertEqual(len(send.call_args.args[0]["children"]), 2)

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
