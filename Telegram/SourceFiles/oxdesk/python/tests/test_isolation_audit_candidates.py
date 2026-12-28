import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_audit


class CandidateAuditTests(unittest.TestCase):
    def test_candidate_count_reports_without_class_without_changing_denominator(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "real.plugin").write_text(
                "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n", encoding="utf-8")
            (root / "mention.py").write_text(
                "# BasePlugin appears in a comment\n", encoding="utf-8")
            (root / "duplicate.py").write_text(
                "# BasePlugin appears in a comment\n", encoding="utf-8")
            result = isolation_audit.audit([root])
        self.assertEqual(result["unique_plugins"], 2)
        self.assertEqual(result["candidates_without_class_definitions"], 1)
        self.assertEqual(result["compatible"], 1)


if __name__ == "__main__":
    unittest.main()
