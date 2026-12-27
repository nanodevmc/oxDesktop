import unittest
from unittest.mock import patch

from tools.ci_client_changes import build_steps, client_change
from tools.ci_proxy_reuse import previous_proxy_run, proxy_changed, proxy_job


class ComponentChangesTests(unittest.TestCase):
    def test_package_changes_do_not_rebuild_client(self):
        for path in (
            'tools/ox_installer/src/main.rs',
            'tools/oxdesktop-go/installer/files.go',
            'tools/go-utils/installer/core/cli.go',
            'tools/go-utils/proxy/server.go',
            'tools/oxdesktop-go/proxy/server.go',
            'Telegram/SourceFiles/oxdesk/python/sdk_bootstrap.py',
            'Telegram/SourceFiles/oxdesk/rust/ox_ws_proxy_v2/src/main.rs',
            'Telegram/ThirdParty/DexTrace',
            '.github/workflows/windows-build.yml',
        ):
            with self.subTest(path=path):
                self.assertFalse(client_change(path))

    def test_proxy_changes_require_rebuilding_both_platforms(self):
        for path in (
            'tools/go-utils/proxy/server.go',
            'tools/go-utils/proxy/watchdog_windows.go',
            'tools/go-utils/proxy/watchdog_unix.go',
            'tools/go-utils/proxy/internal/settings/defaults.json',
            'tools/go-utils/cmd/oxWsProxy/main.go',
            'tools/go-utils/go.mod',
            'tools/go-utils/go.sum',
        ):
            with self.subTest(path=path):
                self.assertTrue(proxy_changed([path]))
        self.assertFalse(proxy_changed(['tools/go-utils/installer/core/cli.go']))

    def test_changed_proxy_never_reuses_previous_binary(self):
        for platform in ('windows', 'linux'):
            for path in ('tools/go-utils/proxy/server.go',
                         'tools/go-utils/cmd/oxWsProxy/main.go',
                         'tools/go-utils/go.mod',
                         'tools/ci_proxy_reuse.py'):
                with self.subTest(platform=platform, path=path):
                    with patch('tools.ci_proxy_reuse.last_build',
                               return_value={'headSha': 'abc', 'databaseId': 42}), \
                         patch('tools.ci_proxy_reuse.subprocess.run'), \
                         patch('tools.ci_proxy_reuse.subprocess.check_output',
                               return_value=path.encode() + b'\0'):
                        self.assertEqual(previous_proxy_run(platform, 'repo', 'main'), '')

    def test_unknown_build_inputs_rebuild_client(self):
        for path in (
            'Telegram/SourceFiles/oxdesk/example.cpp',
            'Telegram/Resources/icons/example.svg',
            'tools/new_build_script.py',
            'CMakeLists.txt',
            'version.txt',
        ):
            with self.subTest(path=path):
                self.assertTrue(client_change(path))

    def test_workflow_steps_are_compared_separately(self):
        workflow = '  proxy:\n    run: proxy\n  build:\n      - name: Configure and build\n        run: build\n      - name: Package\n        run: package\n'
        self.assertIn('run: proxy', proxy_job(workflow))
        self.assertEqual(set(build_steps(workflow)), {'Configure and build'})
        changed = workflow.replace('run: package', 'run: package-new')
        self.assertEqual(build_steps(workflow), build_steps(changed))
        self.assertEqual(proxy_job(workflow), proxy_job(changed))
        self.assertNotEqual(build_steps(workflow), build_steps(
            workflow.replace('run: build', 'run: build-new')))


if __name__ == '__main__':
    unittest.main()
