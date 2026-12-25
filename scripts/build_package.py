"""Build dist/gate-opener-<version>-pi.tar.gz, everything the Raspberry Pi needs.

Runs on Linux or macOS with uv and dpkg-deb. Nothing is compiled: the Python
libraries are ready-made ARM64 wheels, unpacked into the .deb.
"""

import compileall
import gzip
import hashlib
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]
PACKAGING = ROOT / "packaging"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
# These two come from apt on the Pi. picamera2 needs the numpy of the system.
FROM_APT = ("numpy", "pyyaml")
PLATFORM = "aarch64-manylinux_2_28"


def run(*command: str | Path) -> str:
    done = subprocess.run([str(c) for c in command], cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True)
    return done.stdout


def python_libraries(target: Path) -> None:
    """The versions and hashes come from uv.lock, so each build gets the same files."""
    skip = [part for name in FROM_APT for part in ("--no-emit-package", name)]
    requirements = BUILD / "requirements.txt"
    requirements.write_text(run("uv", "export", "--frozen", "--no-dev", "--no-emit-project", *skip))
    install = ("uv", "pip", "install", "--quiet", "--no-deps", "--target", target, "--python-version", "3.13")
    run(
        *install,
        "--python-platform",
        PLATFORM,
        "--only-binary",
        ":all:",
        "--require-hashes",
        "-r",
        requirements,
    )
    run("uv", "build", "--quiet", "--wheel", "--out-dir", BUILD / "wheel")
    (wheel,) = (BUILD / "wheel").glob("*.whl")
    run(*install, wheel)
    shutil.rmtree(target / "bin", ignore_errors=True)
    for path in (*target.rglob("direct_url.json"), *target.rglob("uv_cache.json"), target / ".lock"):
        path.unlink(missing_ok=True)
    for record in target.rglob("RECORD"):
        # Its order changes, and it lists files removed above whose hashes include the build path.
        removed = ("../", "bin/")
        lines = sorted(record.read_text().splitlines(keepends=True))
        lines = [
            line
            for line in lines
            if not line.startswith(removed)
            and "/direct_url.json," not in line
            and "/uv_cache.json," not in line
        ]
        record.write_text("".join(lines))
    for library in target.rglob("*.so*"):
        if library.read_bytes()[18:20] != b"\xb7\x00":  # ELF machine number of ARM64
            raise SystemExit(f"error: {library} is not an ARM64 file")
    # Compiled once here. The program folder is read-only for the service.
    prefix = "/usr/lib/gate-opener/python"
    mode = py_compile.PycInvalidationMode.UNCHECKED_HASH
    compileall.compile_dir(target, quiet=2, stripdir=str(target), prependdir=prefix, invalidation_mode=mode)


def package_tree(root: Path) -> None:
    library = root / "usr/lib/gate-opener"
    python_libraries(library / "python")
    models = library / "models"
    models.mkdir()
    for entry in tomllib.loads((ROOT / "models.toml").read_text())["file"]:
        data = (ROOT / "models" / entry["name"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise SystemExit(f"error: models/{entry['name']} is not the expected file. Run: just models")
        (models / entry["name"]).write_bytes(data)
    share = root / "usr/share/gate-opener"
    share.mkdir(parents=True)
    for name in ("config.example.yaml", "secrets.example.yaml"):
        shutil.copy(ROOT / "src/gate_opener/assets" / name, share)
    for source, place in (("gate-opener", "usr/bin"), ("gate-opener.service", "usr/lib/systemd/system")):
        (root / place).mkdir(parents=True, exist_ok=True)
        shutil.copy(PACKAGING / source, root / place / source)


def files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file())


def set_rights(root: Path, epoch: int) -> None:
    programs = {"usr/bin/gate-opener", "DEBIAN/postinst", "DEBIAN/prerm", "DEBIAN/postrm"}
    for path in (root, *root.rglob("*")):
        executable = path.is_dir() or str(path.relative_to(root)) in programs
        path.chmod(0o755 if executable else 0o644)
        os.utime(path, (epoch, epoch))


def build_deb(version: str, epoch: int) -> Path:
    root = BUILD / "root"
    package_tree(root)
    size = sum(p.stat().st_size for p in files(root)) // 1024
    sums = "".join(f"{hashlib.md5(p.read_bytes()).hexdigest()}  {p.relative_to(root)}\n" for p in files(root))  # noqa: S324
    control = root / "DEBIAN"
    control.mkdir()
    (control / "md5sums").write_text(sums)
    text = (PACKAGING / "debian/control").read_text()
    (control / "control").write_text(text.replace("@VERSION@", version).replace("@SIZE@", str(size)))
    for name in ("postinst", "prerm", "postrm"):
        shutil.copy(PACKAGING / "debian" / name, control)
    set_rights(root, epoch)
    deb = BUILD / f"gate-opener_{version}_arm64.deb"
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", root, deb)
    return deb


def build_archive(version: str, deb: Path, epoch: int) -> Path:
    name = f"gate-opener-{version}-pi"
    folder = BUILD / name
    folder.mkdir()
    shutil.copy(deb, folder)
    shutil.copy(PACKAGING / "install.sh", folder)
    shutil.copy(PACKAGING / "README.txt", folder)
    shutil.copy(ROOT / "src/gate_opener/assets/config.example.yaml", folder)
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in files(folder))
    (folder / "SHA256SUMS").write_text(sums)

    def clean(entry: tarfile.TarInfo) -> tarfile.TarInfo:
        entry.uid = entry.gid = 0
        entry.uname = entry.gname = "root"
        entry.mtime = epoch
        entry.mode = 0o755 if entry.isdir() or entry.name.endswith("install.sh") else 0o644
        return entry

    DIST.mkdir(exist_ok=True)
    archive = DIST / f"{name}.tar.gz"
    # The .deb is already compressed, so a low level saves time.
    with (
        archive.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1, mtime=epoch) as zipped,
        tarfile.open(fileobj=zipped, mode="w") as tar,
    ):
        tar.add(folder, arcname=name, filter=clean)
    checksum = f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n"
    (DIST / f"{archive.name}.sha256").write_text(checksum)
    return archive


def main() -> int:
    if shutil.which("dpkg-deb") is None:
        print(
            "error: dpkg-deb is missing. Debian and Ubuntu have it. macOS: brew install dpkg", file=sys.stderr
        )
        return 1
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        print(f"error: version {version} must look like 1.2.3", file=sys.stderr)
        return 1
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1767225600"))  # fixed, for equal builds
    os.environ["SOURCE_DATE_EPOCH"] = str(epoch)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    archive = build_archive(version, build_deb(version, epoch), epoch)
    print(f"{archive.relative_to(ROOT)}  {archive.stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
