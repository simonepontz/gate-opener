"""Command line of the gate opener."""

import argparse
import logging
import os
import platform
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

from .config import SYSTEM_CONFIG, Config, ConfigError, load

PACKAGES = Path("/var/lib/gate-opener/packages")


def _need_root(path: Path) -> None:
    if path == SYSTEM_CONFIG and os.geteuid() != 0:
        raise ConfigError("this command needs sudo")


def _systemctl(*args: str) -> None:
    if Path("/run/systemd/system").is_dir():
        subprocess.run(["systemctl", *args], check=True)


def cmd_run(args: argparse.Namespace) -> int:
    from .main import App

    App(load(args.config)).run()
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    from . import setup

    _need_root(args.config)
    config = setup.run(args.config)
    if args.config == SYSTEM_CONFIG:
        _systemctl("enable", "gate-opener")
        _systemctl("restart", "gate-opener")
    mode = "test mode: the gate will not move" if config.dry_run else "LIVE: an allowed plate opens the gate"
    print(f"\nThe service runs in {mode}.\nNext: sudo gate-opener doctor")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from . import doctor

    _need_root(args.config)
    return doctor.run(load(args.config))


def cmd_mode(args: argparse.Namespace) -> int:
    from . import setup

    _need_root(args.config)
    live = args.command == "enable"
    setup.set_test_mode(args.config, on=not live)
    if args.config == SYSTEM_CONFIG:
        _systemctl("restart", "gate-opener")
    print("Live: an allowed plate now opens the gate." if live else "Test mode: the gate will not move.")
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    os.execvp("journalctl", ["journalctl", "-u", "gate-opener", "-n", "50", "-f", "-o", "short-iso"])  # noqa: S606


def _compare(a: str, operator: str, b: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", a, operator, b], check=False).returncode == 0


def previous_package(folder: Path, installed: str) -> Path | None:
    """The newest saved package that is older than the installed version."""
    best: tuple[str, Path] | None = None
    for path in folder.glob("gate-opener_*_*.deb"):
        found = path.name.split("_")[1]
        if _compare(found, "lt", installed) and (best is None or _compare(found, "gt", best[0])):
            best = found, path
    return best[1] if best else None


def cmd_update_config(args: argparse.Namespace) -> int:
    from . import update

    _need_root(args.config)
    added = update.upgrade(args.config)
    print(f"config.yaml: {'added ' + ', '.join(added) if added else 'has all settings'}")
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    from . import settings, update

    _need_root(SYSTEM_CONFIG)
    query = ["dpkg-query", "-W", "-f=${Version}", "gate-opener"]
    installed = subprocess.run(query, capture_output=True, text=True, check=True).stdout
    package = previous_package(PACKAGES, installed)
    if package is None:
        raise ConfigError(f"no version older than {installed} is saved in {PACKAGES}")
    # A version refuses settings that it does not know, so they must go first.
    old = SYSTEM_CONFIG.read_text(encoding="utf-8")
    example = update.EXAMPLE.read_text(encoding="utf-8")
    text, removed = update.remove_unknown(old, example, update.example_in(package))
    if removed:
        copy = SYSTEM_CONFIG.with_name(f"config.yaml.{installed}")
        shutil.copy2(SYSTEM_CONFIG, copy)
        shutil.chown(copy, "root", "root")
        settings.write(SYSTEM_CONFIG, text)
        print(f"Removed from config.yaml, because the older version does not know it: {', '.join(removed)}")
        print(f"The complete file is saved as {copy}")
    print(f"Going back from {installed} to {package.name}", flush=True)
    command = ["apt-get", "install", "-y", "--no-install-recommends", "--allow-downgrades", str(package)]
    code = subprocess.run(command, check=False).returncode
    if code and removed:
        settings.write(SYSTEM_CONFIG, old)
        print("The rollback failed. config.yaml is as before.")
    return code


def cmd_image(args: argparse.Namespace) -> int:
    """Read plates from pictures. Never contacts Home Assistant."""
    import cv2

    from .decision import Decider
    from .recognizer import Recognizer
    from .search import Search

    config = _config_or_default(args.config)
    roi = config.camera.roi if args.roi else [0.0, 0.0, 1.0, 1.0]
    recognizer, decider = Recognizer(config.recognition, roi), Decider(config)
    for path in args.files:
        frame = cv2.imread(path)
        if frame is None:
            print(f"{path}: cannot read this picture")
            continue
        if args.roi and config.search.mode == "scan":
            # The pictures are not a film, so each one gets a full round.
            reads = Search(config, recognizer, lambda _: False).read(frame, active=True)
        else:
            reads = recognizer.read(frame)
        if not reads:
            print(f"{path}: no plate found")
        for read in reads:
            if read.cut:
                verdict = "rejected (part of the plate is outside the picture)"
            elif not decider.is_good(read):
                verdict = "rejected (format, confidence or size)"
            else:
                verdict = "allowed" if read.text in config.allowed_plates else "not on the list"
            print(f"{path}: {read.text}  confidence {read.confidence:.2f}  width {read.width} px  {verdict}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    """Measure the time per picture on this computer."""
    import cv2
    import numpy as np

    from .doctor import ASSETS
    from .recognizer import Recognizer
    from .search import tiles

    config = _config_or_default(args.config)
    cam, search = config.camera, config.search
    frame = cv2.imread(str(ASSETS / "sample.jpg"))
    if frame is None:
        raise ConfigError("the test picture is missing")
    recognizer = Recognizer(config.recognition, [0.0, 0.0, 1.0, 1.0])
    recognizer.read(frame)
    times = []
    for _ in range(args.count):
        start = time.perf_counter()
        recognizer.read(frame)
        times.append(time.perf_counter() - start)
    rules = config.recognition
    print(f"{platform.machine()}, detector {rules.detector_size}, {rules.threads} threads")
    print(f"median {statistics.median(times) * 1000:.0f} ms per picture, slowest {max(times) * 1000:.0f} ms")
    if search.mode == "scan":
        areas = len(tiles(np.empty((cam.height, cam.width)), cam.roi, search.tile, search.overlap))
        seconds = areas * statistics.median(times)
        print(f"scan: {areas} areas, about {seconds:.1f} s for a full round")
    print(f"peak memory {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB")
    return 0


def _config_or_default(path: Path) -> Config:
    from .doctor import ASSETS

    return load(path if os.access(path, os.R_OK) else ASSETS / "config.example.yaml")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gate-opener")
    parser.add_argument("-c", "--config", type=Path, default=SYSTEM_CONFIG, help=f"default: {SYSTEM_CONFIG}")
    parser.add_argument("--version", action="version", version=version("gate-opener"))
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, call, text in (
        ("setup", cmd_setup, "ask for the gate, the token and the plates"),
        ("doctor", cmd_doctor, "check every part, without moving the gate"),
        ("logs", cmd_logs, "follow what the service reads"),
        ("enable", cmd_mode, "leave test mode: allowed plates open the gate"),
        ("disable", cmd_mode, "back to test mode"),
        ("update-config", cmd_update_config, "add new settings to config.yaml (an upgrade does this)"),
        ("rollback", cmd_rollback, "install the previous version again"),
        ("run", cmd_run, "watch the camera (the service does this)"),
    ):
        commands.add_parser(name, help=text).set_defaults(call=call)
    sub = commands.add_parser("image", help="read plates from picture files")
    sub.add_argument("files", nargs="+")
    sub.add_argument("--roi", action="store_true", help="search only the area set in the configuration")
    sub.set_defaults(call=cmd_image)
    sub = commands.add_parser("bench", help="measure speed and memory")
    sub.add_argument("--count", type=int, default=10)
    sub.set_defaults(call=cmd_bench)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    from .camera import CameraError
    from .hass import HomeAssistantError

    try:
        code: int = args.call(args)
        return code
    except (ConfigError, CameraError, HomeAssistantError, OSError, subprocess.SubprocessError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print()
        return 130
