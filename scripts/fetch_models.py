"""Download the models listed in models.toml into models/ and check their SHA-256."""

import hashlib
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parents[1]


def main() -> int:
    folder = ROOT / "models"
    folder.mkdir(exist_ok=True)
    for entry in tomllib.loads((ROOT / "models.toml").read_text())["file"]:
        path = folder / entry["name"]
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]:
            continue
        print(f"downloading {entry['name']}")
        with urllib.request.urlopen(entry["url"], timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            print(f"error: {entry['name']} is not the expected file (SHA-256 differs)", file=sys.stderr)
            return 1
        path.write_bytes(data)
    print(f"models ready in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
