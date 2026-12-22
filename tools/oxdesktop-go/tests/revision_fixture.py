import sys
from pathlib import Path

client = Path(sys.argv[1])
metadata = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
original = ("OXDESKTOP_GIT_REVISION_V1[" + metadata[0] + "|" + metadata[1] + "]").encode()
other_hash = "123456789abc" if metadata[0] != "123456789abc" else "abcdef123456"
replacement = ("OXDESKTOP_GIT_REVISION_V1[" + other_hash + "|2000-01-01T00:00:00Z]").encode()
data = client.read_bytes()
if data.count(original) != 1:
    raise SystemExit("Expected exactly one revision record in the installed fixture")
client.write_bytes(data.replace(original, replacement))
