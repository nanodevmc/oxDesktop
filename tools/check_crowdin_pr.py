#!/usr/bin/env python3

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
    matches = ENTRY.findall(text)
    result = dict(matches)
    if len(result) != len(matches):
        raise ValueError('duplicate localization keys')
    return result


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
    problems = check(*sys.argv[1:])
    for problem in problems:
        print(problem)
    print(f'{len(problems)} localization problems')
    sys.exit(bool(problems))
