"""Get the public test photos into .cache/openalpr (about 15 MB).

They stay out of this repository: they show real plates, and their repository has
its own licence (AGPL-3.0). The commit is fixed, so the photos never change.
"""

import subprocess
import sys
from pathlib import Path

REPOSITORY = "https://github.com/openalpr/benchmarks"
COMMIT = "9790ed20d475be1e940a7e2a3f492a97c2ebed9b"
FOLDER = Path(__file__).parents[1] / ".cache" / "openalpr"


def git(*args: str) -> None:
    subprocess.run(["git", "-C", str(FOLDER), *args], check=True)


def main() -> int:
    if (FOLDER / ".complete").exists():
        return 0
    FOLDER.mkdir(parents=True, exist_ok=True)
    print("downloading the test photos")
    git("init", "--quiet")
    git("config", "remote.origin.url", REPOSITORY)
    git("config", "remote.origin.promisor", "true")
    git("config", "remote.origin.partialclonefilter", "blob:none")
    git("sparse-checkout", "set", "--no-cone", "/endtoend/eu/")
    git("fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("checkout", "--quiet", "FETCH_HEAD")
    (FOLDER / ".complete").touch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
