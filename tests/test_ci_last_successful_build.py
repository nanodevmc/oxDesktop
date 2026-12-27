import unittest
from unittest.mock import patch

from tools.ci_last_successful_build import last_build, last_windows_native_build


class LastBuildTests(unittest.TestCase):
    def test_native_snapshot_from_failed_run(self):
        responses = [
            {'artifacts': [
                {'expired': True},
                {'expired': False, 'workflow_run': {'id': 42}},
            ]},
            {'id': 42, 'event': 'push', 'head_branch': 'main',
             'path': '.github/workflows/ci.yml', 'head_sha': 'abc'},
        ]
        with patch('tools.ci_last_successful_build.api', side_effect=responses):
            self.assertEqual(last_windows_native_build('owner/repo', 'main'),
                             {'databaseId': 42, 'headSha': 'abc', 'native': True})

    def test_native_snapshot_rejects_other_branches_and_workflows(self):
        responses = [
            {'artifacts': [
                {'expired': False, 'workflow_run': {'id': 1}},
                {'expired': False, 'workflow_run': {'id': 2}},
            ]},
            {'event': 'push', 'head_branch': 'other', 'path': '.github/workflows/ci.yml'},
            {'event': 'push', 'head_branch': 'main', 'path': '.github/workflows/other.yml'},
        ]
        with patch('tools.ci_last_successful_build.api', side_effect=responses):
            self.assertIsNone(last_windows_native_build('owner/repo', 'main'))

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
