import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _native_stub import register

native = register(types.ModuleType("_extera"))
native.log = lambda message: None
import android_views as views
import android_utils
import extera_host
import oxd_android
import plugin_fragments


class AndroidViewsBridgeTests(unittest.TestCase):
    def test_listener_runs_with_plugin_owner(self):
        seen = []
        with extera_host._plugin_context("test"):
            button = views.TextView(text="Open")
            button.setOnClickListener(android_utils.OnClickListener(
                lambda view: seen.append((view, extera_host.current_plugin_id()))))
        self.assertTrue(views.dispatch_click(button._id))
        self.assertEqual(seen, [(button, "test")])
        self.assertIsNone(extera_host.current_plugin_id())

    def test_scheduled_callback_keeps_owner(self):
        pending, seen = [], []
        with patch.object(views._extera, "run_on_main",
                          lambda callback, delay: pending.append(callback), create=True):
            with extera_host._plugin_context("test"):
                android_utils.run_on_ui_thread(
                    lambda: seen.append(extera_host.current_plugin_id()))
            pending[0]()
        self.assertEqual(seen, ["test"])
        self.assertIsNone(extera_host.current_plugin_id())

    def test_scroll_and_resource_properties(self):
        scroll = views.HorizontalScrollView()
        scroll.setHorizontalScrollBarEnabled(False)
        scroll.setClipToPadding(False)
        image = views.ImageView()
        image.setImageResource(int(oxd_android.R.drawable.msg_search))
        image.setColorFilter(0xFF123456)
        image.setContentDescription("Search")
        self.assertEqual(scroll._data()["type"], "horizontalscrollview")
        self.assertFalse(scroll._data()["horizontal_scrollbar"])
        self.assertEqual(image._data()["resource"], "msg_search")
        self.assertEqual(image._data()["tint"], 0xFF123456)
        self.assertEqual(image._data()["description"], "Search")

    def test_video_layout_nodes_and_image_scale(self):
        frame = views.FrameLayout()
        aspect = views.AspectRatioFrameLayout()
        aspect.setAspectRatio(16 / 9)
        aspect.setResizeMode(aspect.RESIZE_MODE_ZOOM)
        aspect.addView(views.TextureView(), views.LayoutHelper.createFrame(-1, -1))
        frame.addView(aspect, views.LayoutHelper.createFrame(-1, -1))
        frame.addView(views.ProgressBar(), views.LayoutHelper.createFrame(42, 42))
        image = views.ImageView()
        image.setScaleType(image.ScaleType.CENTER_CROP)
        tree = views._node(frame)
        self.assertEqual(tree["children"][0]["view"]["type"], "aspectratio")
        self.assertEqual(tree["children"][0]["view"]["children"][0]["view"]["type"], "textureview")
        self.assertEqual(tree["children"][1]["view"]["type"], "progressbar")
        self.assertEqual(image._data()["scale_type"], image.ScaleType.CENTER_CROP)

    def test_fragment_parent_activity(self):
        fragment = plugin_fragments.UniversalFragment(object())
        self.assertIsNotNone(fragment.getParentActivity())

    def test_fragment_lifecycle(self):
        events = []

        class Delegate:
            def onFragmentCreate(self):
                events.append("create")

            def beforeCreateView(self):
                events.append("before")

            def getTitle(self):
                return "Title"

            def afterCreateView(self, root):
                root.addView(views.TextView(text="Content"))
                events.append("content")

            def onFragmentDestroy(self):
                events.append("destroy")

        fragment = plugin_fragments.UniversalFragment(Delegate())
        with patch.object(views._extera, "views_show_sheet", lambda *args: None, create=True):
            self.assertTrue(fragment.show())
            fragment._destroy()
            fragment._destroy()
        self.assertEqual(events, ["create", "before", "content", "destroy"])


if __name__ == "__main__":
    unittest.main()
