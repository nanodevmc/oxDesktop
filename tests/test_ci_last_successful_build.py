import unittest
from unittest.mock import patch

from tools.ci_last_successful_build import last_build


class LastBuildTests(unittest.TestCase):
    def test_uses_successful_platform_from_failed_workflow(self):
        responses = [
            {'workflow_runs': [
                {'id': 42, 'status': 'completed', 'conclusion': 'failure', 'head_sha': 'abc'},
            ]},
            {'jobs': [
                {'name': 'windows / build', 'conclusion': 'success'},
                {'name': 'linux / Rocky Linux 8', 'conclusion': 'failure'},
            ]},
            {'artifacts': [
                {'name': 'oxDesktop-windows-portable', 'expired': False},
            ]},
        ]
        with patch('tools.ci_last_successful_build.api', side_effect=responses):
            self.assertEqual(last_build('windows', 'owner/repo', 'main'),
                             {'databaseId': 42, 'headSha': 'abc'})

    def test_rejects_expired_artifact(self):
        responses = [
            {'workflow_runs': [{'id': 42, 'status': 'completed', 'head_sha': 'abc'}]},
            {'jobs': [{'name': 'linux / Rocky Linux 8', 'conclusion': 'success'}]},
            {'artifacts': [{'name': 'oxDesktop-linux-x64', 'expired': True}]},
        ]
        with patch('tools.ci_last_successful_build.api', side_effect=responses):
            self.assertIsNone(last_build('linux', 'owner/repo', 'main'))

    def test_skips_pending_runs(self):
        with patch('tools.ci_last_successful_build.api', return_value={
            'workflow_runs': [{'id': 42, 'status': 'queued'}],
        }) as api:
            self.assertIsNone(last_build('windows', 'owner/repo', 'new/badge-companions'))
            self.assertEqual(api.call_count, 1)


if __name__ == '__main__':
    unittest.main()
