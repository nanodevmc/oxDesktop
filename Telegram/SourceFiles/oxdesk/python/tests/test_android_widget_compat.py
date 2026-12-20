import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

native = types.ModuleType("_extera")
native.log = lambda message: None
from _native_stub import register
native = register(native)

import _compat
import android_api
import android_views
import oxd_android


class AndroidWidgetTests(unittest.TestCase):
    def test_seekbar_listener_and_range(self):
        events = []

        class Listener(_compat._dynamic_proxy(android_views.SeekBar.OnSeekBarChangeListener)):
            def onProgressChanged(self, view, progress, from_user):
                events.append(("progress", progress, from_user))

            def onStartTrackingTouch(self, view):
                events.append(("start",))

            def onStopTrackingTouch(self, view):
                events.append(("stop",))

        slider = android_views.SeekBar()
        slider.setMax(20)
        slider.setMin(5)
        slider.setOnSeekBarChangeListener(Listener())
        slider.setProgress(10)
        android_views.dispatch_seek_event(slider._id, "pressed")
        android_views.dispatch_seek_event(slider._id, "dragged", 0.5)
        android_views.dispatch_seek_event(slider._id, "released", 0.5)
        self.assertEqual(slider.getProgress(), 13)
        self.assertEqual(events, [
            ("progress", 10, False), ("start",), ("progress", 13, True), ("stop",)])
        slider.setProgress(100)
        self.assertEqual(slider.getProgress(), 20)

    def test_downloads_and_invalid_paths(self):
        with patch.dict(os.environ, {"XDG_DOWNLOAD_DIR": ""}), patch(
                "os.path.expanduser", return_value=os.path.join("home", "user")):
            directory = oxd_android.Environment.getExternalStoragePublicDirectory(
                oxd_android.Environment.DIRECTORY_DOWNLOADS)
        self.assertEqual(directory.getPath(), os.path.join("home", "user", "Downloads"))
        with self.assertRaises(ValueError):
            oxd_android.Environment.getExternalStoragePublicDirectory("../other")

    def test_reflection_on_unimplemented_classes(self):
        name = "org.telegram.ui.ProfileActivity$ListAdapter"
        stub = _compat.Stub(name)
        self.assertEqual(stub.getName(), name)
        self.assertEqual(stub._class.getName(), name)
        self.assertEqual(stub._class.getSimpleName(), "ListAdapter")

    def test_reflection_includes_desktop_methods_alongside_metadata(self):
        class DesktopClass:
            def existing(self):
                return "existing"

            def desktopOnly(self, value):
                return value

        ref = android_api.ClassRef("example.DesktopClass", DesktopClass)
        metadata = {"m": [["existing", android_api.PUBLIC, "String", []]]}
        with patch.object(ref, "_entry", return_value=metadata):
            methods = ref.getDeclaredMethods()
            self.assertEqual([method.getName() for method in methods],
                             ["existing", "desktopOnly"])
            self.assertEqual(ref.getDeclaredMethod("desktopOnly", object).invoke(
                DesktopClass(), "value"), "value")


if __name__ == "__main__":
    unittest.main()
