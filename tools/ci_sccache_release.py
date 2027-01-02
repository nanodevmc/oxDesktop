#!/usr/bin/env python3
"""Restore and publish the Windows sccache directory via the ci-cache release."""

from __future__ import annotations

import concurrent.futures
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

import ci_windows_libs_parts as release_cache


PREFIX = "oxDesktop-sccache-windows-v1-"
VOLUME_SIZE = "1800m"
MAX_ASSET_SIZE = 2 * 1024**3


def log(message: str) -> None:
    print(message, flush=True)


def set_restore_output(hit: bool) -> None:
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"cache-hit={'true' if hit else 'false'}\n")


def cache_assets(repo: str) -> dict[str, dict]:
    return release_cache.assets(repo)


def manifest_pattern() -> re.Pattern[str]:
    return re.compile(re.escape(PREFIX) + r"[0-9a-f]{32}\.json")


def load_manifest(repo: str, name: str, available: dict[str, dict], temp: Path) -> list[dict]:
    if not manifest_pattern().fullmatch(name):
        raise ValueError(f"Invalid sccache manifest name: {name}")
    asset = available.get(name)
    if not asset or asset["size"] > 65536:
        raise ValueError(f"Missing or oversized sccache manifest: {name}")
    path = temp / "manifest.json"
    release_cache.download(repo, asset, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid sccache manifest")
    generation = name.removeprefix(PREFIX).removesuffix(".json")
    parts = data.get("parts")
    if data.get("format") != 1 or not isinstance(parts, list) or not parts:
        raise ValueError("Invalid sccache manifest")
    if len(parts) > 32:
        raise ValueError("Too many sccache archive parts")
    for index, part in enumerate(parts, start=1):
        expected = f"{PREFIX}{generation}.7z.{index:03d}"
        if (
            not isinstance(part, dict)
            or part.get("name") != expected
            or not isinstance(part.get("size"), int)
            or not 0 < part["size"] < MAX_ASSET_SIZE
            or not isinstance(part.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", part["sha256"])
        ):
            raise ValueError("Invalid sccache archive part entry")
        asset = available.get(expected)
        if not asset or asset["size"] != part["size"]:
            raise ValueError(f"Missing sccache archive part: {expected}")
        digest = asset.get("digest")
        if digest and digest != "sha256:" + part["sha256"]:
            raise ValueError(f"Release digest mismatch: {expected}")
    return parts


def restore() -> None:
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    cache_dir = workspace / ".sccache"
    repo = os.environ["GH_REPO"]
    sources = [repo, os.environ.get("CI_CACHE_UPSTREAM", "")]
    sources += os.environ.get("CI_CACHE_FALLBACK_REPOS", "").split(",")
    releases = []
    for source in dict.fromkeys(value.strip() for value in sources if value.strip()):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", source):
            continue
        try:
            releases.append((source, cache_assets(source)))
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            log(f"sccache release unavailable in {source}: {error}")

    manifests = []
    for source, available in releases:
        for name, asset in available.items():
            if manifest_pattern().fullmatch(name):
                manifests.append((asset.get("updated_at", ""), source, name, available))
    for _, source, name, available in sorted(manifests, reverse=True):
        log(f"Restoring sccache {name} from {source}")
        try:
            with tempfile.TemporaryDirectory(prefix="ox-sccache-") as raw_temp:
                temp = Path(raw_temp)
                parts = load_manifest(source, name, available, temp)
                archive = temp / parts[0]["name"]
                for part in parts:
                    destination = temp / part["name"]
                    release_cache.download(
                        source,
                        available[part["name"]],
                        destination,
                        part["sha256"],
                    )
                staged = temp / "extracted"
                staged.mkdir()
                release_cache.extract(archive, staged, 2)
                restored = staged / ".sccache"
                if not restored.is_dir() or not any(restored.iterdir()):
                    raise ValueError("Archive did not contain a populated .sccache directory")
                shutil.copytree(restored, cache_dir, dirs_exist_ok=True)
            log(f"Restored {len(parts)} sccache release-cache parts")
            set_restore_output(True)
            return
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            log(f"sccache restore failed for {name}: {error}")
    log("No usable sccache release cache found; checking the legacy Actions cache")
    set_restore_output(False)


def publish() -> None:
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    cache_dir = workspace / ".sccache"
    if not cache_dir.is_dir() or not any(cache_dir.iterdir()):
        log("No sccache files to publish")
        return
    repo = os.environ["GH_REPO"]
    generation = uuid.uuid4().hex
    base = f"{PREFIX}{generation}.7z"
    try:
        available = cache_assets(repo)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        subprocess.run(
            ["gh", "release", "create", "ci-cache", "--repo", repo,
             "--title", "CI Cache (Automated Prebuilt Assets)",
             "--notes", "Automated build caches", "--prerelease"],
            check=True,
            capture_output=True,
            timeout=120,
        )
        available = {}

    with tempfile.TemporaryDirectory(prefix="ox-sccache-publish-") as raw_temp:
        temp = Path(raw_temp)
        archive = temp / base
        packed = subprocess.run(
            [release_cache.seven_zip(), "a", "-t7z", str(archive), ".sccache",
             "-mx=1", "-mmt=2", f"-v{VOLUME_SIZE}", "-y"],
            cwd=workspace,
            capture_output=True,
            timeout=3600,
        )
        if packed.returncode:
            raise ValueError(f"7z sccache packing failed: {packed.stderr[-2000:]!r}")
        volumes = sorted(temp.glob(base + ".*"))
        if not volumes:
            raise ValueError("7z did not create any sccache archive volumes")

        def upload(path: Path) -> dict:
            size = path.stat().st_size
            if not 0 < size < MAX_ASSET_SIZE:
                raise ValueError(f"Release asset exceeds GitHub's limit: {path.name}")
            digest = release_cache.sha256(path)
            release_cache.upload(repo, path)
            log(f"Published {path.name} ({size} bytes)")
            return {"name": path.name, "size": size, "sha256": digest}

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            parts = list(pool.map(upload, volumes))
        manifest_name = f"{PREFIX}{generation}.json"
        manifest = temp / manifest_name
        manifest.write_text(
            json.dumps({"format": 1, "parts": parts}, separators=(",", ":")),
            encoding="utf-8",
        )
        release_cache.upload(repo, manifest)

        # The complete release generation now exists. The one-time legacy
        # Actions Cache copy can be removed without losing the migrated data.
        try:
            response = subprocess.run(
                ["gh", "api", "--paginate",
                 f"repos/{repo}/actions/caches?per_page=100",
                 "--jq", ".actions_caches[] | select(.key | test(\"sccache\"; \"i\")) | .id"],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )
            for cache_id in response.stdout.split():
                release_cache.command(
                    ["gh", "api", "--method", "DELETE",
                     f"repos/{repo}/actions/caches/{cache_id}"],
                    capture_output=True,
                    timeout=120,
                )
            if response.stdout.strip():
                log("Removed migrated sccache entries from the Actions cache")
        except (OSError, subprocess.SubprocessError) as error:
            log(f"Legacy Actions cache cleanup skipped: {error}")

    # Keep two complete generations so concurrent builds never remove the
    # generation another runner is restoring.
    try:
        available = cache_assets(repo)
        old = sorted(
            (
                (asset.get("updated_at", ""), name, asset)
                for name, asset in available.items()
                if manifest_pattern().fullmatch(name) and name != manifest_name
            ),
            reverse=True,
        )
        for _, name, asset in old[1:]:
            try:
                with tempfile.TemporaryDirectory(prefix="ox-sccache-cleanup-") as raw_temp:
                    parts = load_manifest(repo, name, available, Path(raw_temp))
            except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
                log(f"Skipping old incomplete sccache generation {name}: {error}")
                continue
            for part in parts:
                old_part = available[part["name"]]
                release_cache.command(
                    ["gh", "api", "--method", "DELETE",
                     f"repos/{repo}/releases/assets/{old_part['id']}"],
                    capture_output=True,
                    timeout=120,
                )
            release_cache.command(
                ["gh", "api", "--method", "DELETE",
                 f"repos/{repo}/releases/assets/{asset['id']}"],
                capture_output=True,
                timeout=120,
            )
            log(f"Removed obsolete sccache generation {name}")
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        log(f"sccache release-cache cleanup skipped: {error}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("restore", "publish"))
    operation = parser.parse_args().operation
    if operation == "restore":
        restore()
    else:
        publish()
