import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "sync_docs_version", Path(__file__).resolve().parents[1] / "tools/sync_docs_version.py"
)
SYNC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SYNC)


class DocsVersionTests(unittest.TestCase):
    def test_preserves_existing_release_on_failure_or_unchanged_response(self):
        release = {"version": "7.5.1", "tag_name": "v7.5.1"}
        previous = {**release, "updated_at": "original"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.json"
            original = json.dumps(previous)
            path.write_text(original, encoding="utf-8")
            for response in (None, release):
                with (
                    patch.object(SYNC, "VERSION_JSON", str(path)),
                    patch.object(SYNC, "fetch_latest_release", return_value=response),
                    patch.object(SYNC, "update_docs_html"),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    SYNC.main()
                self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_writes_new_release(self):
        release = {"version": "7.5.3", "tag_name": "v7.5.3"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.json"
            with (
                patch.object(SYNC, "VERSION_JSON", str(path)),
                patch.object(SYNC, "DOCS_DIR", directory),
                patch.object(SYNC, "fetch_latest_release", return_value=release.copy()),
                patch.object(SYNC, "update_docs_html") as update,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                SYNC.main()
            result = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result["version"], "7.5.3")
            self.assertIn("updated_at", result)
            update.assert_called_once_with(result)
