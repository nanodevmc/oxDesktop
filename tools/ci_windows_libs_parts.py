import argparse
import concurrent.futures
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile
import threading
import time
import uuid


PARTS = 20
FORMAT = 2
PREFIX = "oxDesktop-ThirdParty-win64-"
EXCLUDED = (".pdb", ".ilk", ".zip", ".tar.gz", ".tgz", ".7z", ".crate")
UPLOADS = threading.Semaphore(4)


def command(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def gh_json(args):
    return json.loads(command(["gh", *args], capture_output=True, text=True,
                              timeout=120).stdout)


def assets(repo):
    release = gh_json(["api", f"repos/{repo}/releases/tags/ci-cache"])
    return {asset["name"]: asset for asset in release["assets"]
            if asset.get("state") == "uploaded"}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def retry(action):
    for attempt in range(3):
        try:
            return action()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            if attempt == 2:
                raise
            print(f"Retrying cache operation: {error}", flush=True)
            time.sleep(2 ** (attempt + 1))


def download(repo, asset, path, expected=None):
    def run():
        digest = asset.get("digest") or ""
        expected_digest = expected or (digest[7:] if digest.startswith("sha256:") else None)
        hasher = hashlib.sha256()
        with tempfile.TemporaryFile() as errors, path.open("wb") as stream:
            with subprocess.Popen(
                    ["gh", "api", f"repos/{repo}/releases/assets/{asset['id']}",
                     "-H", "Accept: application/octet-stream"],
                    stdout=subprocess.PIPE, stderr=errors) as process:
                timeout = threading.Timer(1200, process.kill)
                timeout.start()
                try:
                    while chunk := process.stdout.read(1024 * 1024):
                        stream.write(chunk)
                        hasher.update(chunk)
                    if process.wait():
                        errors.seek(0)
                        raise subprocess.CalledProcessError(
                            process.returncode, process.args, stderr=errors.read(2000))
                finally:
                    timeout.cancel()
                    if process.poll() is None:
                        process.kill()
        if path.stat().st_size != asset["size"]:
            raise ValueError(f"Incomplete asset {asset['name']}")
        if expected_digest and hasher.hexdigest() != expected_digest:
            raise ValueError(f"Invalid digest for {asset['name']}")
    retry(run)


def seven_zip():
    executable = os.environ.get("OX_7Z") or shutil.which("7z")
    if not executable:
        raise RuntimeError("7z is unavailable")
    return executable


def extract(archive, destination, threads):
    result = subprocess.run(
        [seven_zip(), "x", str(archive), "-y", f"-mmt={threads}",
         f"-o{destination}"], capture_output=True, timeout=1200)
    if result.returncode:
        raise ValueError(f"7z extraction failed: {result.stderr[-2000:]!r}")


def manifest_name(archive, version=None):
    if not re.fullmatch(re.escape(PREFIX) + r"[0-9a-f-]+\.mt\.7z", archive):
        raise ValueError("Invalid cache archive name")
    return archive.removesuffix(".mt.7z") + f".parts-v{version or FORMAT}.json"


def read_manifest(repo, name, available, directory):
    asset = available[name]
    if asset["size"] > 65536:
        raise ValueError("Cache manifest is too large")
    path = directory / "manifest.json"
    download(repo, asset, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid cache manifest")
    match = re.fullmatch(r"(.+)\.parts-v([12])\.json", name)
    if not match:
        raise ValueError("Invalid cache manifest name")
    base, version = match[1], int(match[2])
    parts = data.get("parts")
    if data.get("format") != version or not isinstance(parts, list) or len(parts) != PARTS:
        raise ValueError("Invalid cache manifest")
    pattern = re.compile(
        re.escape(base) + rf"\.parts-v{version}-([0-9a-f]{{32}})-(\d{{2}})\.7z")
    indices = set()
    generations = set()
    for part in parts:
        if (not isinstance(part, dict)
                or not isinstance(part.get("name"), str)
                or not isinstance(part.get("sha256"), str)
                or not isinstance(part.get("size"), int)
                or not 0 < part["size"] < 2 * 1024 ** 3):
            raise ValueError("Invalid cache part")
        match = pattern.fullmatch(part["name"])
        if not match or not re.fullmatch(r"[0-9a-f]{64}", part["sha256"]):
            raise ValueError("Invalid cache part")
        generations.add(match[1])
        indices.add(int(match[2]))
        asset = available.get(part["name"])
        if not asset or asset["size"] != part["size"]:
            raise ValueError(f"Missing cache part {part['name']}")
        digest = asset.get("digest")
        if digest and digest != "sha256:" + part["sha256"]:
            raise ValueError(f"Invalid cache part digest {part['name']}")
    if len(generations) != 1 or indices != set(range(1, PARTS + 1)):
        raise ValueError("Duplicate or missing cache parts")
    return parts


def install_tree(staging, workspace):
    roots = ("Libraries", "ThirdParty")
    for name in roots:
        source, target = staging / name, workspace / name
        if not source.is_dir():
            raise ValueError(f"Cache is missing {name}")
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise ValueError(f"Cache destination already exists: {target}")
    moved = []
    try:
        for name in roots:
            source, target = staging / name, workspace / name
            if target.exists():
                target.rmdir()
            source.replace(target)
            moved.append(name)
    except OSError:
        for name in reversed(moved):
            (workspace / name).replace(staging / name)
        raise


def restore_parts(repo, name, available, directory, staging):
    parts = read_manifest(repo, name, available, directory)

    def restore(part):
        path = directory / part["name"]
        download(repo, available[part["name"]], path, part["sha256"])
        extract(path, staging, 1)
        path.unlink()

    with concurrent.futures.ThreadPoolExecutor(max_workers=PARTS) as pool:
        list(pool.map(restore, parts))


def restore_legacy(repo, name, available, directory, staging):
    marker = directory / "complete"
    download(repo, available[name], marker)
    count = int(marker.read_text(encoding="utf-8-sig").strip())
    if not 1 <= count <= 999:
        raise ValueError("Invalid legacy volume count")
    archive = name.removesuffix(".complete")
    volumes = [f"{archive}.{index:03}" for index in range(1, count + 1)]
    if any(volume not in available for volume in volumes):
        raise ValueError("Missing legacy cache volumes")
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARTS) as pool:
        list(pool.map(lambda volume: download(repo, available[volume], directory / volume),
                      volumes))
    extract(directory / volumes[0], staging, "on")


def restore():
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    archive = os.environ["OX_LIBS_ARCHIVE"]
    exact = manifest_name(archive)
    sources = [os.environ["GH_REPO"], os.environ.get("CI_CACHE_UPSTREAM", "")]
    sources += os.environ.get("CI_CACHE_FALLBACK_REPOS", "").split(",")
    releases = []
    for repo in dict.fromkeys(source.strip() for source in sources if source.strip()):
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            continue
        try:
            releases.append((repo, assets(repo)))
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            print(f"Cache release unavailable in {repo}: {error}", flush=True)

    candidates = []
    previous_format = manifest_name(archive, 1)
    for name, kind, current in ((exact, "parts", True),
                       (previous_format, "parts", False),
                       (archive + ".complete", "legacy", False),
                       (archive.replace(".mt.7z", ".7z") + ".complete", "legacy", False)):
        candidates.extend((repo, name, kind, current, available)
                          for repo, available in releases if name in available)
    previous = []
    for repo, available in releases:
        for name, asset in available.items():
            if not name.startswith(PREFIX):
                continue
            if (name.endswith((".parts-v1.json", ".parts-v2.json"))
                    and name not in (exact, previous_format)):
                previous.append((asset["updated_at"], repo, name, "parts", available))
            elif name.endswith(".7z.complete") and name not in (
                    archive + ".complete", archive.replace(".mt.7z", ".7z") + ".complete"):
                previous.append((asset["updated_at"], repo, name, "legacy", available))
    candidates.extend((repo, name, kind, False, available)
                      for _, repo, name, kind, available in
                      sorted(previous, key=lambda item: item[0], reverse=True))
    for repo, name, kind, current, available in candidates:
        print(f"Restoring {name} from {repo}", flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix=".ox-libs-", dir=workspace) as temp:
                directory = Path(temp)
                staging = directory / "tree"
                staging.mkdir()
                if kind == "parts":
                    restore_parts(repo, name, available, directory, staging)
                else:
                    restore_legacy(repo, name, available, directory, staging)
                install_tree(staging, workspace)
            source = ("parts" if kind == "parts" else "release") if current else kind + "-previous"
            write_result(True, source)
            return
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            print(f"Cache restore failed for {name}: {error}", flush=True)
    write_result(False, "none")


def write_result(hit, source):
    result = Path(os.environ["RUNNER_TEMP"]) / "ox-libs.env.ready"
    result.write_text(f"LIBS_CACHE_HIT={str(hit).lower()}\nLIBS_SOURCE={source}\n",
                      encoding="utf-8")


def partition(workspace):
    config = runpy.run_path(str(
        Path(__file__).resolve().parents[1] / "Telegram/build/qt_version.py"))
    if not config["resolve"]("x64"):
        raise ValueError("Unsupported Qt version")
    qt = os.environ["QT"]
    files = []
    for root in ("Libraries", "ThirdParty"):
        start = workspace / root
        if not start.is_dir():
            raise ValueError(f"Missing cache directory {root}")
        for folder, dirs, names in os.walk(start, followlinks=False):
            dirs[:] = [name for name in dirs if name != ".git"]
            if root == "Libraries" and Path(folder) == start / "win64":
                dirs[:] = [name for name in dirs
                           if not (match := re.fullmatch(
                               r"qt[_-](\d+(?:\.\d+){1,2})", name, re.IGNORECASE))
                           or match[1] == qt]
            kept = [name for name in names if name != ".git"
                    and not name.lower().endswith(EXCLUDED)]
            for name in kept:
                path = Path(folder) / name
                size = path.stat().st_size
                if name.lower().endswith(".pch") and size > 1024 * 1024:
                    continue
                files.append((size, path.relative_to(workspace).as_posix()))
            if not any(Path(folder).iterdir()):
                files.append((0, Path(folder).relative_to(workspace).as_posix()))
    if len(files) < PARTS:
        raise ValueError("Not enough files to partition the cache")
    groups = [[] for _ in range(PARTS)]
    sizes = [(0, index) for index in range(PARTS)]
    heapq.heapify(sizes)
    for size, name in sorted(files, reverse=True):
        total, index = heapq.heappop(sizes)
        groups[index].append(name)
        heapq.heappush(sizes, (total + size + 1, index))
    return groups


def upload(repo, path):
    def run():
        with UPLOADS:
            command(["gh", "release", "upload", "ci-cache", str(path),
                     "--repo", repo, "--clobber"], capture_output=True, timeout=1200)
    retry(run)


def publish():
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    repo = os.environ["GH_REPO"]
    archive = os.environ["OX_LIBS_ARCHIVE"]
    marker = manifest_name(archive)
    try:
        available = assets(repo)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        command(["gh", "release", "create", "ci-cache", "--repo", repo,
                 "--title", "CI Cache (Automated Prebuilt Assets)",
                 "--notes", "Automated build caches", "--prerelease"],
                capture_output=True, timeout=120)
        available = {}
    if marker in available:
        try:
            with tempfile.TemporaryDirectory() as temp:
                read_manifest(repo, marker, available, Path(temp))
            print("Partitioned cache already published.", flush=True)
            return
        except (ValueError, KeyError):
            print("Replacing incomplete partitioned cache.", flush=True)
    groups = partition(workspace)
    generation = uuid.uuid4().hex
    base = marker.removesuffix(f".parts-v{FORMAT}.json")
    with tempfile.TemporaryDirectory(prefix=".ox-publish-", dir=workspace) as temp:
        directory = Path(temp)

        def pack(index):
            name = f"{base}.parts-v{FORMAT}-{generation}-{index + 1:02}.7z"
            path = directory / name
            listing = directory / f"files-{index}.txt"
            listing.write_text("\n".join(groups[index]) + "\n", encoding="utf-8")
            result = subprocess.run(
                [seven_zip(), "a", "-t7z", str(path), "@" + str(listing),
                 "-scsUTF-8", "-mx=1", "-ms=64m", "-mmt=1", "-y"],
                cwd=workspace, capture_output=True, timeout=1200)
            if result.returncode:
                raise ValueError(f"7z packing failed: {result.stderr[-2000:]!r}")
            size = path.stat().st_size
            if size >= 2 * 1024 ** 3:
                raise ValueError(f"Cache part exceeds GitHub's asset limit: {name}")
            digest = sha256(path)
            upload(repo, path)
            path.unlink()
            listing.unlink()
            print(f"Published {name}", flush=True)
            return {"name": name, "size": size, "sha256": digest}

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            parts = list(pool.map(pack, range(PARTS)))
        path = directory / marker
        path.write_text(json.dumps({"format": FORMAT, "parts": parts}), encoding="utf-8")
        upload(repo, path)
    print(f"Published {PARTS} independent cache archives.", flush=True)


def cleanup():
    repo = os.environ["GH_REPO"]
    archive = os.environ["OX_LIBS_ARCHIVE"]
    marker = manifest_name(archive)
    if os.environ.get("LIBS_SOURCE") != "parts":
        print("Waiting for a successful restore of the new cache.", flush=True)
        return
    available = assets(repo)
    if marker not in available:
        print("No partitioned cache in this repository; skipping cleanup.", flush=True)
        return
    with tempfile.TemporaryDirectory() as temp:
        read_manifest(repo, marker, available, Path(temp))

    def delete(name):
        asset = available[name]
        retry(lambda: command(
            ["gh", "api", "--method", "DELETE",
             f"repos/{repo}/releases/assets/{asset['id']}"],
            capture_output=True, timeout=120))
        print(f"Removed obsolete cache asset {name}", flush=True)

    previous_marker = manifest_name(archive, 1)
    if previous_marker in available:
        with tempfile.TemporaryDirectory() as temp:
            previous = read_manifest(repo, previous_marker, available, Path(temp))
        delete(previous_marker)
        for part in previous:
            delete(part["name"])

    legacy = re.compile(re.escape(PREFIX) + r"[0-9a-f-]+(?:\.mt)?\.7z\.complete")
    for name in sorted(available):
        if not legacy.fullmatch(name):
            continue
        archive = name.removesuffix(".complete")
        delete(name)
        for volume in sorted(available):
            if re.fullmatch(re.escape(archive) + r"\.\d{3}", volume):
                delete(volume)
    obsolete = re.compile(
        r"oxDesktop-(?:ThirdParty-win64\.7z|out-win64\.7z(?:\.\d{3})?|centos-env\.tar\.zst)")
    for name in sorted(available):
        if obsolete.fullmatch(name):
            delete(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("restore", "publish", "cleanup"))
    operation = parser.parse_args().operation
    if operation == "restore":
        restore()
    elif operation == "publish":
        publish()
    else:
        cleanup()
