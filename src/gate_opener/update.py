"""Bring config.yaml of another version in line with the installed one.

The example file of a version is the list of its settings. So nothing has to be written per
release: an upgrade adds what the example has and config.yaml has not, a rollback removes what
the older version does not know.
"""

import re
import subprocess
from pathlib import Path

import yaml

from . import settings
from .config import ConfigError, load

EXAMPLE = Path(__file__).parent / "assets/config.example.yaml"
KEY = re.compile(r"( *)(\w+):")
Blocks = dict[str, tuple[int, int]]


def _indent(lines: list[str], start: int, end: int) -> str:
    return next((found[1] for line in lines[start:end] if (found := KEY.match(line))), "  ")


def _blocks(lines: list[str], start: int, end: int) -> Blocks:
    """First and last line of each setting, with the comment above it."""
    indent = _indent(lines, start, end)
    keys = [(i, found[2]) for i in range(start, end) if (found := KEY.match(lines[i])) and found[1] == indent]
    ends = [i for i, _ in keys[1:]] + [end]
    blocks: Blocks = {}
    done = start
    for (at, name), after in zip(keys, ends, strict=False):
        top = at
        while top > done and lines[top - 1].startswith(f"{indent}#"):
            top -= 1
        last = at
        for i in range(at + 1, after):
            if lines[i].startswith((f"{indent} ", f"{indent}- ")) and lines[i].strip():
                last = i
        blocks[name] = top, last + 1
        done = last + 1
    return blocks


def _inside(lines: list[str], blocks: Blocks, section: str) -> Blocks:
    start, end = blocks[section]
    head = next(i for i in range(start, end) if lines[i].startswith(f"{section}:"))
    return _blocks(lines, head + 1, end)


def _missing(text: str, example: str) -> list[str]:
    """Settings of the example that the text does not have: "search" or "search.tile"."""
    lines, wanted = text.splitlines(), example.splitlines()
    have, want = _blocks(lines, 0, len(lines)), _blocks(wanted, 0, len(wanted))
    missing = []
    for name in want:
        if name not in have:
            missing.append(name)
            continue
        inside = _inside(lines, have, name)
        missing += [f"{name}.{key}" for key in _inside(wanted, want, name) if key not in inside]
    return missing


def add_missing(text: str, example: str) -> tuple[str, list[str]]:
    lines, wanted = text.splitlines(), example.splitlines()
    want = _blocks(wanted, 0, len(wanted))
    missing = _missing(text, example)
    for name in missing:
        section, _, key = name.rpartition(".")
        if not section:
            start, end = want[key]
            lines += ["", *wanted[start:end]]
            continue
        start, end = _inside(wanted, want, section)[key]
        top, at = _blocks(lines, 0, len(lines))[section]
        head = next(i for i in range(top, at) if lines[i].startswith(f"{section}:"))
        indent = _indent(lines, head + 1, at)
        lines[at:at] = [indent + line[2:] for line in wanted[start:end]]
    return "\n".join(lines) + "\n", missing


def remove_unknown(text: str, example: str, older: str) -> tuple[str, list[str]]:
    """Remove the settings that are in this version's example, but not in the older one."""
    lines = text.splitlines()
    removed = []
    for name in _missing(older, example):
        section, _, key = name.rpartition(".")
        blocks = _blocks(lines, 0, len(lines))
        if section:
            blocks = _inside(lines, blocks, section) if section in blocks else {}
        if key in blocks:
            start, end = blocks[key]
            if start and not lines[start - 1] and (end == len(lines) or not lines[end]):
                start -= 1  # one of the two empty lines around it
            del lines[start:end]
            removed.append(name)
    return "\n".join(lines) + "\n", removed


def upgrade(path: Path) -> list[str]:
    """Add the missing settings. How the program works must stay exactly the same."""
    before = load(path)
    old = path.read_text(encoding="utf-8")
    text, added = add_missing(old, EXAMPLE.read_text(encoding="utf-8"))
    if not added:
        return []
    # A setting that is not in the file has the default of the program, and that one can differ
    # from the example. Write the value that is in use now.
    example = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    for name in _single(added):
        section, _, key = name.rpartition(".")
        value = getattr(getattr(before, section) if section else before, key)
        if value != (example[section] if section else example)[key]:
            text = settings.set_value(text, name, value)
    trial = path.with_name(f".{path.name}.trial")  # next to secrets.yaml, which load() reads too
    try:
        settings.write(trial, text)
        same = load(trial) == before
    except ConfigError:
        same = False
    finally:
        trial.unlink(missing_ok=True)
    if not same:
        raise ConfigError(f"cannot add {', '.join(added)} to {path}. The file was not changed")
    settings.write(path, text)
    return added


def _single(names: list[str]) -> list[str]:
    """ "search" becomes "search.mode", "search.tile" and so on."""
    lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
    blocks = _blocks(lines, 0, len(lines))
    single = []
    for name in names:
        inside = _inside(lines, blocks, name) if name in blocks else {}
        single += [f"{name}.{key}" for key in inside] or [name]
    return single


def example_in(package: Path) -> str:
    """The example file inside a .deb."""
    command = 'dpkg-deb --fsys-tarfile "$1" | tar -xO ./usr/share/gate-opener/config.example.yaml'
    done = subprocess.run(
        ["/bin/sh", "-c", command, "sh", str(package)], capture_output=True, text=True, check=False
    )
    if done.returncode or not done.stdout:
        raise ConfigError(f"cannot read the settings of {package}")
    return done.stdout
