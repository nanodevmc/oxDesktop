from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import log_utils
import plugin_settings as settings


class HelperTests(unittest.TestCase):
    def test_logger_levels_handlers_and_children(self):
        logger = log_utils.Logger("test", show_location=False)
        records = []
        logger.add_handler(records.append)
        logger.level = "DEBUG"
        child = logger.child("child")
        self.assertIs(child, logger.child("child"))
        with patch.object(log_utils, "_extera", None):
            child.debug("value %s", 42)
            logger.level = log_utils.LogLevel.OFF
            child.error("ignored")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].text, "value 42")
        self.assertEqual(records[0].tag, "test.child")

    def test_settings_are_copied_and_persisted(self):
        previous = settings._settings_dir
        try:
            with tempfile.TemporaryDirectory() as directory:
                settings.configure(directory)
                data = {"nested": [1]}
                settings.set_all_settings("test", data)
                data["nested"].append(2)
                fetched = settings.get_all_settings("test")
                fetched["nested"].append(3)
                settings.invalidate()
                self.assertEqual(settings.get_all_settings("test"), {"nested": [1]})
                settings.clear_settings("test")
                self.assertEqual(settings.get_all_settings("test"), {})
                self.assertTrue((Path(directory) / "test.json").is_file())
        finally:
            settings.configure(previous)

    def test_failed_save_restores_bulk_settings(self):
        previous = settings._settings_dir
        try:
            with tempfile.TemporaryDirectory() as directory:
                settings.configure(directory)
                settings.set_all_settings("test", {"old": True})
                with patch.object(settings, "_save_settings_to_file", return_value=False):
                    settings.set_all_settings("test", {"new": True})
                self.assertEqual(settings.get_all_settings("test"), {"old": True})
        finally:
            settings.configure(previous)


if __name__ == "__main__":
    unittest.main()
