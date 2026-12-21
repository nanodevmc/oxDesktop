import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import isolated_graphics as graphics
import isolation_classifier as classifier
from isolated_uri import Uri


class GraphicsTests(unittest.TestCase):
    def test_color_channels_and_alpha(self):
        color = graphics.Color.argb(128, 12, 34, 56)
        self.assertEqual((graphics.Color.alpha(color), graphics.Color.red(color),
                          graphics.Color.green(color), graphics.Color.blue(color)),
                         (128, 12, 34, 56))
        self.assertEqual(graphics.Color.parseColor("#0c2238"), 0xff0c2238)
        self.assertEqual(graphics.Color.parseColor("#800c2238"), color)
        with self.assertRaises(ValueError):
            graphics.Color.parseColor("invalid")

    def test_paint_and_path_are_local_values(self):
        paint = graphics.Paint()
        paint.setColor(graphics.Color.RED)
        paint.setAlpha(64)
        paint.setStrokeWidth(3)
        self.assertEqual(paint.getColor(), 0x40ff0000)
        self.assertEqual(paint.getStrokeWidth(), 3)
        path = graphics.Path()
        path.moveTo(1, 2)
        path.addRoundRect(graphics.RectF(0, 0, 10, 20), 2, 2, path.Direction.CW)
        self.assertEqual(path.commands[-1], ["rrect", 0, 0, 10, 20, 2, 2])
        path.reset()
        self.assertEqual(path.commands, [])

    def test_classifier_accepts_local_graphics_but_rejects_host_access(self):
        source = "from base_plugin import BasePlugin\nfrom android.graphics import Paint, Path\nclass Plugin(BasePlugin): pass\n"
        self.assertTrue(classifier.check(source)[0])
        self.assertTrue(classifier.check(source + "from org.telegram.tgnet import ConnectionsManager\n")[0])
        self.assertFalse(classifier.check(source + "from org.telegram.tgnet import NativeBridge\n")[0])

    def test_uri_preserves_encoded_text_and_reads_parameters(self):
        uri = Uri.parse("https://example.org/a%20b?q=hello+world")
        self.assertEqual(uri.getHost(), "example.org")
        self.assertEqual(uri.getLastPathSegment(), "a b")
        self.assertEqual(uri.getQueryParameter("q"), "hello world")
        self.assertEqual(str(uri), "https://example.org/a%20b?q=hello+world")


if __name__ == "__main__":
    unittest.main()
