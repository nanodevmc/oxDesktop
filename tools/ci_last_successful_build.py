import json
import subprocess
import sys
from urllib.parse import quote


BUILDS = {
    'windows': ('windows / build', 'oxDesktop-windows-portable'),
    'linux': ('linux / Rocky Linux 8', 'oxDesktop-linux-x64'),
}


def api(path):
    output = subprocess.check_output(['gh', 'api', path], timeout=30)
    return json.loads(output)


def last_build(platform, repo, branch):
    job_name, artifact_name = BUILDS[platform]
    query = quote(branch, safe='')
    runs = api(
        f'repos/{repo}/actions/workflows/ci.yml/runs'
        f'?branch={query}&event=push&per_page=20'
    )['workflow_runs']
    for run in runs:
        if run['status'] in ('queued', 'pending', 'waiting'):
            continue
        run_id = run['id']
        jobs = api(f'repos/{repo}/actions/runs/{run_id}/jobs?per_page=100')['jobs']
        if not any(j['name'] == job_name and j['conclusion'] == 'success' for j in jobs):
            continue
        artifacts = api(
            f'repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100'
        )['artifacts']
        if any(a['name'] == artifact_name and not a['expired'] for a in artifacts):
            return {'databaseId': run_id, 'headSha': run['head_sha']}
    return None


if __name__ == '__main__':
    try:
        result = last_build(*sys.argv[1:])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f'Could not inspect previous builds: {error}', file=sys.stderr)
        result = None
    if result:
        print(json.dumps(result))
