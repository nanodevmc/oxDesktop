from pathlib import Path
import re


def parse_version(contents):
    if isinstance(contents, bytes):
        contents = contents.decode("utf-8-sig")
    lines = contents.splitlines()
    value = lines[1].strip() if len(lines) > 1 else ""
    if not re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){2}", value):
        raise ValueError("Invalid SDK version in version.txt")
    return value


def version_file():
    source = Path(__file__).resolve()
    adjacent = source.with_name("version.txt")
    if adjacent.is_file():
        return adjacent
    if source.parents[2].name == "SourceFiles":
        return source.parents[4] / "version.txt"
    raise FileNotFoundError("SDK version.txt is missing")


__version__ = parse_version(version_file().read_bytes())
version = tuple(map(int, __version__.split(".")))
SDK_RUNTIME_API = 1
version_str = __version__
__beta__ = False
beta = __beta__


class SafeModeImporter:
    IS_OLD_VERSION = False
    I = True
    E = False

    @classmethod
    def c(cls):
        return None


Z = SafeModeImporter.INSTANCE = SafeModeImporter()
