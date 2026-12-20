"""Sign an SDK manifest with the Ed25519 release key from the environment."""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Telegram/SourceFiles/oxdesk/python"))
import sdk_signature


def sign(manifest, private_key):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        key, message = root / "key.pem", root / "manifest"
        key.write_text(private_key, encoding="ascii")
        key.chmod(0o600)
        message.write_bytes(sdk_signature.manifest_bytes(manifest))
        signature = subprocess.check_output([
            "openssl", "pkeyutl", "-sign", "-rawin", "-inkey", str(key),
            "-in", str(message),
        ], stderr=subprocess.PIPE)
    signed = dict(manifest, signature=base64.b64encode(signature).decode("ascii"))
    sdk_signature.verify_manifest(signed)
    return signed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    key = os.environ.get("SDK_SIGNING_PRIVATE_KEY")
    if not key:
        parser.error("SDK_SIGNING_PRIVATE_KEY is required")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    signed = sign(manifest, key)
    args.manifest.write_text(json.dumps(signed, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
