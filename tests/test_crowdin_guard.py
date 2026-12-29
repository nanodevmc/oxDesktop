import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'tools'))
import check_crowdin_pr as guard


class CrowdinGuardTests(unittest.TestCase):
    def test_detects_old_translation_without_confusing_new_wording(self):
        old = {'lng_a': 'current', 'lng_b': 'current'}
        new = {'lng_a': 'previous', 'lng_b': 'new'}
        self.assertEqual(guard.historical_reverts(
            old, new, [{'lng_a': 'previous', 'lng_b': 'older'}]), ['lng_a'])

    def test_rejects_malformed_and_duplicate_entries(self):
        for text in ('"lng_a" = "broken"',
                     '"lng_a" = "a";\n"lng_a" = "b";'):
            with self.assertRaises(ValueError):
                guard.entries(text)
        self.assertEqual(guard.entries('/* note */\n"lng_a" = "ok";'),
                         {'lng_a': 'ok'})

    def test_source_sync_checks_both_catalogs(self):
        source = '"lng_a" = "New";'
        stale = '"lng_a" = "Old";'
        read = lambda revision, language: source if revision == 'base' else stale
        with patch.object(guard, 'read_file', side_effect=read), \
                patch.object(guard, 'read_python_file', side_effect=read):
            self.assertEqual(len(guard.check_source_synced('base', 'head')), 2)

    def test_lost_translation_and_placeholders_are_rejected(self):
        def read(revision, language):
            if language == 'en':
                return '"lng_a" = "Hello {name}";'
            if revision == 'base':
                return '"lng_a" = "Hola {name}";'
            return '"lng_a" = "Hola";'
        with patch.object(guard, 'read_file', side_effect=read):
            self.assertTrue(any('placeholder mismatch' in p
                                for p in guard.check('base', 'merged')))
        with patch.object(guard, 'read_file', side_effect=lambda r, l:
                          '"lng_a" = "Hello {name}";' if r == 'merged'
                          else read(r, l)):
            self.assertTrue(any('lost translation' in p
                                for p in guard.check('base', 'merged')))


if __name__ == '__main__':
    unittest.main()
