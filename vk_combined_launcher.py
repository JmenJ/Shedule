"""Load the pinned private application on Render using its existing runtime token."""

import io
import os
import re
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import requests


REPOSITORY = "jmenj229-dotcom/dickbot1"
DEFAULT_COMMIT = "8fa1a9b1e4ecd5fe20692ac32986d6113c865070"
MAX_ARCHIVE_BYTES = 12 * 1024 * 1024
MAX_SOURCE_BYTES = 25 * 1024 * 1024


def fetch_archive(token: str, commit: str) -> bytes:
    if not token or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Missing source token or full Git commit SHA")
    url = f"https://api.github.com/repos/{REPOSITORY}/tarball/{commit}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    lookup = requests.get(url, headers=headers, allow_redirects=False, timeout=(5, 15))
    redirect = lookup.headers.get("Location", "")
    location = urlsplit(redirect)
    if lookup.status_code != 302 or location.netloc != "codeload.github.com" or location.scheme != "https":
        raise ValueError(f"GitHub archive lookup returned HTTP {lookup.status_code}")
    output = bytearray()
    with requests.get(redirect, allow_redirects=False, timeout=(5, 25), stream=True) as response:
        if response.status_code != 200:
            raise ValueError(f"GitHub archive returned HTTP {response.status_code}")
        for chunk in response.iter_content(chunk_size=64 * 1024):
            output.extend(chunk)
            if len(output) > MAX_ARCHIVE_BYTES:
                raise ValueError("The GitHub source archive exceeds the size limit")
    return bytes(output)


def unpack_source(archive: bytes, destination: Path) -> None:
    total_size = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as source:
        for member in source:
            parts = PurePosixPath(member.name).parts
            if any(part in ("/", "..") or "\\" in part for part in parts):
                raise ValueError("Unsafe path in the source archive")
            if len(parts) < 2:
                if member.isdir():
                    continue
                raise ValueError("Unexpected root entry in the source archive")
            relative = PurePosixPath(*parts[1:])
            if relative.as_posix() != "main.py" and relative.parts[0] != "bot":
                continue
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError("Unexpected entry in the source archive")
            total_size += member.size
            if total_size > MAX_SOURCE_BYTES:
                raise ValueError("The unpacked source exceeds the size limit")
            target = destination.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as reader, target.open("xb") as writer:
                writer.write(reader.read())
    if not (destination / "main.py").is_file() or not (destination / "bot/web/static/index.html").is_file():
        raise ValueError("Incomplete application archive")


def main() -> None:
    commit = os.getenv("COMBINED_APP_COMMIT", DEFAULT_COMMIT)
    source = Path(tempfile.mkdtemp(prefix="combined-vk-"))
    try:
        unpack_source(fetch_archive(os.getenv("GITHUB_TOKEN", ""), commit), source)
    except Exception as exc:
        # Request exceptions can contain GitHub's signed archive URL.
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"Private application could not be loaded: {detail}", file=sys.stderr)
        raise SystemExit(1) from None
    print(f"Starting combined application {commit}", flush=True)
    os.execv(sys.executable, [sys.executable, str(source / "main.py")])


if __name__ == "__main__":
    main()
