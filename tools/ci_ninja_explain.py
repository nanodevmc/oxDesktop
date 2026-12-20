import collections
import pathlib
import re
import subprocess
import sys


def report(output):
    reasons = []
    counts = collections.Counter()
    steps = 0
    for line in output.splitlines():
        if line.startswith('ninja explain: '):
            reason = line.removeprefix('ninja explain: ')
            if 'older than' in reason:
                category = 'older output'
            elif 'command line changed' in reason:
                category = 'command changed'
            elif 'deps for' in reason and 'missing' in reason:
                category = 'missing dependencies'
            elif "doesn't exist" in reason:
                category = 'missing output'
            else:
                category = 'other'
            counts[category] += 1
            if len(reasons) < 12:
                reasons.append(reason)
        match = re.match(r'^\[(\d+)/(\d+)\]', line)
        if match:
            steps = max(steps, int(match.group(2)))
    print(f'[ninja] planned steps: {steps}; reasons: {dict(counts)}')
    for reason in reasons:
        print(f'[ninja] {reason}')


def main():
    directory = pathlib.Path(sys.argv[1])
    build_file = 'build-Release.ninja' if (directory / 'build-Release.ninja').exists() else 'build.ninja'
    try:
        result = subprocess.run(
            ['ninja', '-C', str(directory), '-f', build_file, '-n', '-d', 'explain', 'Telegram'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    except OSError as error:
        print(f'[ninja] diagnostic unavailable: {error}')
        return
    report(result.stdout)
    if result.returncode:
        print(f'[ninja] dry run exited {result.returncode}; build will continue')


if __name__ == '__main__':
    main()
