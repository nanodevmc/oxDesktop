#!/usr/bin/env python3

import hashlib
import json
import os
import pathlib
import subprocess
import sys


def command(*args: str) -> str:
    return subprocess.check_output(args, encoding='utf-8').strip()


def status(head: str, state: str, description: str) -> None:
    subprocess.run([
        'gh', 'api', f'repos/{os.environ["GITHUB_REPOSITORY"]}/statuses/{head}',
        '-f', f'state={state}', '-f', 'context=Crowdin / translations',
        '-f', f'description={description}',
        '-f', f'target_url={os.environ["GITHUB_SERVER_URL"]}/'
        f'{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{os.environ["GITHUB_RUN_ID"]}',
    ], check=True, stdout=subprocess.DEVNULL)


def main() -> int:
    repository = os.environ['GITHUB_REPOSITORY']
    # A pull request's base.sha may still refer to the branch tip from when
    # it was opened. Always validate against the current target branch.
    command('git', 'fetch', '--no-tags', 'origin', 'refs/heads/main')
    target = command('git', 'rev-parse', 'FETCH_HEAD')
    validator = hashlib.sha256(pathlib.Path(
        'tools/check_crowdin_pr.py').read_bytes()).hexdigest()[:8]
    pages = json.loads(command(
        'gh', 'api', '--paginate', '--slurp',
        f'repos/{repository}/pulls?state=open&base=main&per_page=100',
    ))
    failed = False
    for pull in (pull for page in pages for pull in page):
        number = pull['number']
        base = target
        head = pull['head']['sha']
        description = f'Compared with {base} ({validator})'
        statuses = json.loads(command(
            'gh', 'api', f'repos/{repository}/commits/{head}/statuses?per_page=100',
        ))
        latest = next((item for item in statuses
            if item['context'] == 'Crowdin / translations'), None)
        if (latest and latest['description'] == description
                and latest['state'] in ('success', 'failure')):
            continue
        status(head, 'pending', 'Checking translations')
        try:
            command('git', 'fetch', '--no-tags', 'origin',
                f'refs/pull/{number}/head')
            if command('git', 'rev-parse', 'FETCH_HEAD') != head:
                raise ValueError('Pull request changed during the check')
            args = [sys.executable, '-B', 'tools/check_crowdin_pr.py', base, head]
            if pull['head']['ref'] == 'l10n_main':
                args.append('--require-source-sync')
            result = subprocess.run(args)
            state = 'success' if result.returncode == 0 else 'failure'
            failed |= result.returncode != 0
            status(head, state, description)
        except (subprocess.CalledProcessError, ValueError):
            status(head, 'error', 'Could not check translations')
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main())
