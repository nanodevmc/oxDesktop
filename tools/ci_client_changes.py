import subprocess
import sys
from pathlib import Path
import re


PACKAGE_PATHS = (
    'Telegram/SourceFiles/oxdesk/python/',
    'Telegram/SourceFiles/oxdesk/rust/',
    'tools/ox_installer/',
    'tools/oxdesktop-go/',
    'tools/go-utils/',
    'tools/plugin_isolation_tests/',
    'Telegram/ThirdParty/DexTrace/',
)
OTHER_PATHS = (
    '.agents/', '.claude/', '.grok/', '.github/', 'docs/', 'tests/',
    'bot/', 'companions/', 'flatpak/', 'snap/',
)
PACKAGE_FILES = {
    'Telegram/ThirdParty/DexTrace',
    'Telegram/SourceFiles/oxdesk/oxDesktop-launcher.sh',
    'tools/package_sdk.py', 'tools/prepare_ocr.py',
    'tools/stamp_git_revision.py', 'tools/check_windows_python_runtime.py',
    'tools/audit_linux_runtime.sh',
}


def client_change(path):
    if path.startswith(PACKAGE_PATHS + OTHER_PATHS) or path in PACKAGE_FILES:
        return False
    if path.startswith('tools/ci_') or path.startswith('tools/test_'):
        return False
    if '/' not in path and (
            path.endswith('.md') or path in ('changelog.txt', 'badges.json')):
        return False
    return True


def build_steps(workflow):
    names = {
        'Configure and build', 'Build', 'Build ThirdParty libraries',
        'Libraries', 'Generate Dockerfile', 'Synchronize version from version.txt',
    }
    return {
        match.group(1): match.group(2)
        for match in re.finditer(
            r'(?ms)^      - name: ([^\n]+)\n(.*?)(?=^      - |^  [\w-]+:|\Z)',
            workflow)
        if match.group(1) in names
    }


def main(sha, platform):
    changes = subprocess.check_output(
        ['git', 'diff', '--no-renames', '--name-only', '-z', sha, 'HEAD']
    ).decode('utf-8').split('\0')
    if 'version.txt' in changes:
        old = subprocess.check_output(['git', 'show', f'{sha}:version.txt'])
        new = Path('version.txt').read_bytes()
        if old.splitlines()[:1] == new.splitlines()[:1]:
            changes.remove('version.txt')
    workflow = f'.github/workflows/{platform}-build.yml'
    if workflow in changes:
        old = subprocess.check_output(
            ['git', 'show', f'{sha}:{workflow}'], text=True, encoding='utf-8')
        new = Path(workflow).read_text(encoding='utf-8')
        python_urls = lambda text: re.findall(
            r'https://(?:www\.python\.org/ftp/python/|www\.nuget\.org/api/v2/package/python/)[^"\s]+',
            text)
        if build_steps(old) != build_steps(new) or python_urls(old) != python_urls(new):
            print(workflow + ' (client build steps changed)')
    for path in changes:
        if path and client_change(path):
            print(path)


if __name__ == '__main__':
    main(*sys.argv[1:])
