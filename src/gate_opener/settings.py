"""Change single values in config.yaml and keep the comments and the other settings."""

import json
import os
import re
import tempfile
from pathlib import Path

from .config import ConfigError


def _quote(value: object) -> str:
    # JSON strings, numbers, true, false and null are also valid YAML.
    return json.dumps(value, ensure_ascii=False)


def set_value(text: str, key: str, value: object) -> str:
    """Set "dry_run" or "camera.type". The key must already be in the text."""
    section, _, name = key.rpartition(".")
    start, end = 0, len(text)
    if section:
        head = re.search(rf"^{re.escape(section)}:[^\n]*\n", text, re.M)
        if head is None:
            raise ConfigError(f"section '{section}' not found in the configuration")
        start = head.end()
        after = re.compile(r"^[^\s#]", re.M).search(text, start)
        end = after.start() if after else len(text)
    indent = r"[ ]+" if section else ""
    line = re.compile(rf"^({indent}{re.escape(name)}:)([^\n#]*?)([ ]*(?:#[^\n]*)?)$", re.M)
    found = line.search(text, start, end)
    if found is None:
        raise ConfigError(f"setting '{key}' not found in the configuration")
    return f"{text[: found.start()]}{found[1]} {_quote(value)}{found[3]}{text[found.end() :]}"


def set_plates(text: str, plates: dict[str, str]) -> str:
    block = re.compile(r"^allowed_plates:[^\n]*\n(?:[ ]+[^\n]*\n)*", re.M)
    lines = [f"  {_quote(plate)}: {_quote(name)}\n" for plate, name in plates.items()]
    new = "allowed_plates:\n" + "".join(lines) if plates else "allowed_plates: {}\n"
    text, count = block.subn(lambda _: new, text, count=1)
    if not count:
        raise ConfigError("setting 'allowed_plates' not found in the configuration")
    return text


def write(path: Path, text: str) -> None:
    """Replace the file in one step, with the same owner and rights."""
    old = path.stat() if path.exists() else None
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            if old:
                os.fchmod(handle, old.st_mode & 0o777)
                os.fchown(handle, old.st_uid, old.st_gid)
            file.write(text)
            file.flush()
            os.fsync(handle)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
