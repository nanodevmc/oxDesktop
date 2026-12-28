from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .ci_last_successful_build import last_build
else:
    from ci_last_successful_build import last_build


PROXY_PATHS = (
    'tools/go-utils/proxy/',
    'tools/go-utils/cmd/oxWsProxy/',
)
PROXY_FILES = {'tools/go-utils/go.mod', 'tools/go-utils/go.sum'}


def proxy_changed(paths):
    return any(path.startswith(PROXY_PATHS) or path in PROXY_FILES
               for path in paths)


def proxy_job(workflow):
    match = re.search(r'(?ms)^  proxy:\n(.*?)(?=^  [\w-]+:\n|\Z)', workflow)
    if not match:
        raise ValueError('Proxy job is missing from the workflow')
    return match.group(1)


def previous_proxy_run(platform, repo, branch):
    build = last_build(platform, repo, branch)
    if not build:
        return ''
    sha = build['headSha']
    if subprocess.run(['git', 'cat-file', '-e', f'{sha}^{{commit}}'],
                      capture_output=True).returncode:
        subprocess.run(['git', 'fetch', '--no-tags', '--no-recurse-submodules',
                        '--depth=1', 'origin', sha], check=True)
    changes = subprocess.check_output(
        ['git', 'diff', '--no-renames', '--name-only', '-z', sha, 'HEAD']
    ).decode('utf-8').split('\0')
    workflow = f'.github/workflows/{platform}-build.yml'
    if proxy_changed(changes) or 'tools/ci_proxy_reuse.py' in changes:
        return ''
    if workflow in changes:
        old = subprocess.check_output(
            ['git', 'show', f'{sha}:{workflow}'], text=True, encoding='utf-8')
        current = Path(workflow).read_text(encoding='utf-8')
        if proxy_job(old) != proxy_job(current):
            return ''
    return str(build['databaseId'])


if __name__ == '__main__':
    try:
        print(previous_proxy_run(*sys.argv[1:]))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f'Proxy reuse unavailable: {error}', file=sys.stderr)
        print('')
