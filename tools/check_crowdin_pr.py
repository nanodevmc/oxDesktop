#!/usr/bin/env python3

import re
import subprocess
import sys

from check_localizations import ENTRY, INVALID_ESCAPE, placeholders, source_value_for_key


def read_file(revision: str, language: str) -> str:
    path = f'Telegram/Resources/langs/oxdesktop_{language}.strings'
    return subprocess.check_output(
        ['git', 'show', f'{revision}:{path}'],
        encoding='utf-8',
    )


def entries(text: str) -> dict[str, str]:
    uncommented = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    remainder = ENTRY.sub('', uncommented).strip()
    if remainder:
        raise ValueError(f'unparsed localization text: {remainder[:80]!r}')
    matches = ENTRY.findall(text)
    result = dict(matches)
    if len(result) != len(matches):
        raise ValueError('duplicate localization keys')
    return result


def check_source_synced(base: str, head: str) -> list[str]:
    """Crowdin must translate the same English source as the target branch."""
    current = entries(read_file(base, 'en'))
    exported = entries(read_file(head, 'en'))
    problems = [f'English source is out of sync: {key}'
                for key, value in current.items() if exported.get(key) != value]
    current_python = entries(read_python_file(base, 'en'))
    exported_python = entries(read_python_file(head, 'en'))
    problems += [f'Python English source is out of sync: {key}'
                 for key, value in current_python.items()
                 if exported_python.get(key) != value]
    return problems


def merged_tree(base: str, head: str) -> str:
    """Validate what Git would actually merge, including conflicts."""
    result = subprocess.run(
        ['git', 'merge-tree', '--write-tree', base, head],
        capture_output=True, encoding='utf-8',
    )
    if result.returncode:
        raise ValueError('Pull request does not merge cleanly')
    return result.stdout.splitlines()[0]


def read_python_file(revision: str, language: str) -> str:
    path = ('Telegram/SourceFiles/oxdesk/python/langs/'
            f'oxdesktop_python_{language}.strings')
    return subprocess.check_output(
        ['git', 'show', f'{revision}:{path}'], encoding='utf-8')


def check_python(base: str, merged: str) -> list[str]:
    def read(revision: str, language: str) -> dict[str, str]:
        return entries(read_python_file(revision, language))

    old_source = read(base, 'en')
    source = read(merged, 'en')
    problems = []
    for language in ('ru', 'es', 'be', 'uk'):
        old, new = read(base, language), read(merged, language)
        for key, value in old.items():
            if (key in old_source and value != old_source[key] and key in source
                    and (key not in new or new[key] == source[key])):
                problems.append(f'python/{language}: lost translation {key}')
        for key, value in new.items():
            if key not in source:
                problems.append(f'python/{language}: unknown key {key}')
            elif placeholders(value) != placeholders(source[key]):
                problems.append(f'python/{language}: placeholder mismatch {key}')
            if INVALID_ESCAPE.search(value):
                problems.append(f'python/{language}: invalid escape {key}')
    return problems


def historical_reverts(old: dict[str, str], new: dict[str, str],
                       history: list[dict[str, str]]) -> list[str]:
    return [key for key, value in new.items()
            if key in old and old[key] != value
            and any(previous.get(key) == value for previous in history)]


def check_history(base: str, merged: str) -> list[str]:
    """Flag exports that restore an older translation over the current one."""
    problems = []
    for folder, prefix in (
            ('Telegram/Resources/langs', 'oxdesktop_'),
            ('Telegram/SourceFiles/oxdesk/python/langs', 'oxdesktop_python_')):
        for language in ('ru', 'es', 'be', 'uk'):
            path = f'{folder}/{prefix}{language}.strings'

            def read(revision: str) -> dict[str, str]:
                return entries(subprocess.check_output(
                    ['git', 'show', f'{revision}:{path}'], encoding='utf-8'))

            old, new = read(base), read(merged)
            candidates = {key for key in new
                          if key in old and new[key] != old[key]}
            if not candidates:
                continue
            revisions = subprocess.check_output(
                ['git', 'log', '-n', '40', '--format=%H', base, '--', path],
                encoding='utf-8').splitlines()
            history = []
            for revision in revisions:
                try:
                    previous = read(revision)
                except (ValueError, subprocess.CalledProcessError):
                    continue
                history.append({key: previous[key] for key in candidates
                                if key in previous})
            for key in historical_reverts(old, new, history):
                problems.append(f'{language}: older translation restored: {key}')
    return problems


def check(base: str, head: str) -> list[str]:
    old_source = entries(read_file(base, 'en'))
    new_source = entries(read_file(head, 'en'))
    problems = []
    for language in ('ru', 'es', 'be', 'uk'):
        old = entries(read_file(base, language))
        localized = read_file(head, language)
        if 'English Source' in localized.splitlines()[0]:
            problems.append(f'{language}: English source header in translation')
        new = entries(localized)
        for key, value in old.items():
            source = source_value_for_key(old_source, key)
            current_source = source_value_for_key(new_source, key)
            if source is None or value == source or current_source is None:
                continue
            current = new.get(key)
            if current is None or (current == current_source and current != value):
                problems.append(f'{language}: lost translation {key}')
        for key, value in new.items():
            if old.get(key) == value:
                continue
            source = source_value_for_key(new_source, key)
            if source is not None and placeholders(value) != placeholders(source):
                problems.append(f'{language}: placeholder mismatch {key}')
            if INVALID_ESCAPE.search(value):
                problems.append(f'{language}: invalid escape {key}')
    return problems


if __name__ == '__main__':
    base, head = sys.argv[1:3]
    try:
        merged = merged_tree(base, head)
        problems = (check(base, merged) + check_python(base, merged)
                    + check_history(base, merged))
        if '--require-source-sync' in sys.argv[3:]:
            problems += check_source_synced(base, head)
    except (ValueError, subprocess.CalledProcessError) as error:
        print(f'Could not validate translations: {error}')
        sys.exit(1)
    for problem in problems:
        print(problem)
    print(f'{len(problems)} localization problems')
    sys.exit(bool(problems))
