"""Download the recognition models from their authors and check their SHA-256.

    python3 fetch_models.py models.toml FOLDER

"just models" uses it, and install.sh on the Raspberry Pi. So it needs only Python.
A file that is already there and correct is not downloaded again.
"""

import hashlib
import os
import sys
import time
import tomllib
import urllib.request
from pathlib import Path


def download(url: str, tries: int = 3) -> bytes:
    for left in reversed(range(tries)):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data: bytes = response.read()
                return data
        except OSError:  # no connection, timeout, or an error from the server
            if left == 0:
                raise
            time.sleep(3)
    raise AssertionError("tries must be 1 or more")


def fetch(models: Path, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for entry in tomllib.loads(models.read_text(encoding="utf-8"))["file"]:
        path = folder / entry["name"]
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]:
            continue
        print(f"Downloading {entry['name']}", flush=True)
        try:
            data = download(entry["url"])
        except OSError as err:
            raise SystemExit(f"error: cannot download {entry['url']}: {err}") from err
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise SystemExit(f"error: {entry['name']} is not the expected file (SHA-256 differs)")
        # Replaced in one step: a running program never sees half a file.
        new = path.with_name(f".{path.name}.new")
        new.write_bytes(data)
        new.chmod(0o644)
        os.replace(new, path)
    print(f"Models ready in {folder}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: fetch_models.py models.toml FOLDER")
    fetch(Path(sys.argv[1]), Path(sys.argv[2]))
