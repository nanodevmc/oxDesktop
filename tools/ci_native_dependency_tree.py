import subprocess


def native_dependency_tree():
    entries = subprocess.check_output([
        'git', 'ls-tree', '-z', 'HEAD:Telegram/ThirdParty',
    ]).split(b'\0')
    entries = [entry for entry in entries if entry and not entry.endswith(b'\tDexTrace')]
    return subprocess.check_output(
        ['git', 'mktree', '-z'], input=b'\0'.join(entries) + b'\0',
    ).decode().strip()


if __name__ == '__main__':
    print(native_dependency_tree())
