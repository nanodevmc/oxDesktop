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


def manifest_name(archive):
    if not re.fullmatch(re.escape(PREFIX) + r"[0-9a-f-]+\.mt\.7z", archive):
        raise ValueError("Invalid cache archive name")
    return archive.removesuffix(".mt.7z") + f".parts-v{FORMAT}.json"


def read_manifest(repo, name, available, directory):
    asset = available[name]
    if asset["size"] > 65536:
        raise ValueError("Cache manifest is too large")
    path = directory / "manifest.json"
    download(repo, asset, path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid cache manifest")
    suffix = f".parts-v{FORMAT}.json"
    if not name.endswith(suffix):
        raise ValueError("Invalid cache manifest name")
    base = name.removesuffix(suffix)
    parts = data.get("parts")
    if data.get("format") != FORMAT or not isinstance(parts, list) or len(parts) != PARTS:
        raise ValueError("Invalid cache manifest")
    pattern = re.compile(
        re.escape(base) + rf"\.parts-v{FORMAT}-([0-9a-f]{{32}})-(\d{{2}})\.7z")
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

    candidates = [(repo, exact, True, available)
                  for repo, available in releases if exact in available]
    previous = []
    for repo, available in releases:
        for name, asset in available.items():
            if not name.startswith(PREFIX):
                continue
            if name.endswith(f".parts-v{FORMAT}.json") and name != exact:
                previous.append((asset["updated_at"], repo, name, available))
    candidates.extend((repo, name, False, available)
                      for _, repo, name, available in
                      sorted(previous, key=lambda item: item[0], reverse=True))
    for repo, name, current, available in candidates:
        print(f"Restoring {name} from {repo}", flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix=".ox-libs-", dir=workspace) as temp:
                directory = Path(temp)
                staging = directory / "tree"
                staging.mkdir()
                restore_parts(repo, name, available, directory, staging)
                install_tree(staging, workspace)
            write_result(True, "parts" if current else "parts-previous")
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
<<<<<<< HEAD
                 "-scsUTF-8", "-mx=1", "-ms=64m", "-mmt=1", "-y"],
=======
                 "-scsUTF-8", "-mx=6", "-ms=64m", "-mmt=1", "-y"],
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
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

    pattern = re.compile(re.escape(PREFIX) + rf"[0-9a-f-]+\.parts-v{FORMAT}\.json")
    previous = sorted(
        (name for name in available if name != marker and pattern.fullmatch(name)),
        key=lambda name: available[name]["updated_at"], reverse=True)
    for name in previous[1:]:
        try:
            with tempfile.TemporaryDirectory() as temp:
                parts = read_manifest(repo, name, available, Path(temp))
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            print(f"Skipping invalid cache manifest {name}: {error}", flush=True)
            continue
        delete(name)
        for part in parts:
            delete(part["name"])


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
