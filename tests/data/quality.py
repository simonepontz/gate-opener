"""Measures how well plates are read, and compares the result with baseline.json.

    just data-test       compare with the baseline
    just data-baseline   store the present result as the new baseline

Every photo is shown three times with different camera noise, like three frames of a
waiting car. The frames go through the same recognizer and decision rules as on the Pi.
"""

import csv
import json
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from gate_opener.camera import Frame
from gate_opener.config import Config, load
from gate_opener.decision import Decider, Read
from gate_opener.doctor import ASSETS
from gate_opener.plates import normalize
from gate_opener.recognizer import Recognizer
from gate_opener.search import Search

HERE = Path(__file__).parent
BASELINE = HERE / "baseline.json"
OWN_PHOTOS = HERE / "photos"
PUBLIC_PHOTOS = HERE.parents[1] / ".cache" / "openalpr" / "endtoend" / "eu"

FULL = [0.0, 0.0, 1.0, 1.0]
CENTRE = [0.25, 0.25, 0.5, 0.5]
MARGIN = 0.03  # part of the photos that may get worse before the test fails


@dataclass(frozen=True)
class Photo:
    name: str
    plate: str
    image: Frame
    box: tuple[int, int, int, int] | None = None  # left, top, width, height of the plate


@dataclass
class Score:
    photos: int = 0
    read: int = 0  # right in the first frame
    opens: int = 0  # the gate opens for this car
    wrong: int = 0  # a wrong plate was read with enough confidence in some frame
    wrong_opens: int = 0  # the gate would open if exactly that wrong plate were allowed
    stranger_opens: int = 0  # the gate opens although only the other cars are allowed


def public_photos(pattern: re.Pattern[str]) -> list[Photo]:
    """Photos of the OpenALPR benchmark whose plate also fits the Italian format."""
    photos = []
    for label in sorted(PUBLIC_PHOTOS.glob("test_*.txt")):
        name, left, top, width, height, plate = label.read_text().split("\t")[:6]
        plate = normalize(plate)
        # Some labels have the letter O in the place of the digit 0.
        plate = plate[:2] + plate[2:5].replace("O", "0") + plate[5:]
        image = cv2.imread(str(PUBLIC_PHOTOS / name))
        if pattern.fullmatch(plate) and image is not None:
            photos.append(Photo(name, plate, image, (int(left), int(top), int(width), int(height))))
    return photos


def own_photos() -> dict[str, list[Photo]]:
    """Photos of labels.csv, grouped by the column "light"."""
    groups: dict[str, list[Photo]] = {}
    with (HERE / "labels.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            image = cv2.imread(str(OWN_PHOTOS / row["file"]))
            if image is None:
                raise FileNotFoundError(
                    f"{row['file']} is in labels.csv but cannot be read. Try: git lfs pull"
                )
            groups.setdefault(row["light"], []).append(Photo(row["file"], normalize(row["plate"]), image))
    return groups


def scene(photo: Photo, plate_width: int, centre: int = 640) -> Frame:
    """The photo scaled and moved so that its plate is in a 1280x720 picture, at half the height
    and with its middle at `centre` pixels from the left."""
    assert photo.box is not None
    left, top, width, height = photo.box
    scale = plate_width / width
    move = np.array(
        [[scale, 0, centre - scale * (left + width / 2)], [0, scale, 360 - scale * (top + height / 2)]]
    )
    # Without some blur, a strongly reduced photo gets jagged edges.
    smooth = cv2.GaussianBlur(photo.image, (0, 0), 0.4 / scale) if scale < 1 else photo.image
    return np.asarray(cv2.warpAffine(smooth, move, (1280, 720), borderValue=(70, 70, 70)))


def light(frame: Frame, level: float, gamma: float, noise: float, rng: np.random.Generator) -> Frame:
    """level 1 is the photo as it is. A lower level and more noise imitate a lamp at night."""
    table = np.clip((np.arange(256) / 255) ** gamma * level * 255, 0, 255).astype(np.uint8)
    grain = np.asarray(rng.normal(0, noise * 255, frame.shape), np.int16)
    return np.asarray(np.clip(table[frame] + grain, 0, 255), np.uint8)


def is_at(read: Read, x: int) -> bool:
    x1, y1, x2, y2 = read.box
    return x1 <= x <= x2 and y1 <= 360 <= y2


def score(
    photos: list[Photo],
    frames: Callable[[Photo, np.random.Generator], Iterator[Frame]],
    read: Callable[[Frame], list[Read]],
    config: Config,
) -> Score:
    result = Score()
    everyone = {photo.plate for photo in photos}

    def opens(allowed: set[str], sequence: list[list[Read]]) -> bool:
        decider = Decider(
            Config(
                allowed_plates=dict.fromkeys(allowed, ""),
                plate_patterns=config.plate_patterns,
                recognition=config.recognition,
                decision=config.decision,
            )
        )
        return any(decider.update(reads, float(second)) for second, reads in enumerate(sequence))

    judge = Decider(config)
    for number, photo in enumerate(photos):
        sequence = [read(frame) for frame in frames(photo, np.random.default_rng(number))]
        accepted = [{r.text for r in reads if judge.is_good(r)} for reads in sequence]
        wrong = set().union(*accepted) - {photo.plate}
        result.photos += 1
        result.read += photo.plate in accepted[0]
        result.opens += opens({photo.plate}, sequence)
        result.wrong += bool(wrong)
        result.wrong_opens += bool(wrong) and opens(wrong, sequence)
        result.stranger_opens += opens(everyone - {photo.plate}, sequence)
    return result


def measure() -> dict[str, Score]:
    config = load(ASSETS / "config.example.yaml")
    config.recognition.threads = 4
    repeats = range(config.decision.required_reads)
    results: dict[str, Score] = {}

    photos = public_photos(re.compile(config.plate_patterns[0]))
    if photos:
        recognizer = Recognizer(config.recognition, CENTRE)
        for name, width, centre, level, gamma, noise in (
            ("day, plate 120 px", 120, 640, 1.0, 1.0, 0.01),
            ("day, plate 80 px", 80, 640, 1.0, 1.0, 0.01),
            ("day, plate 60 px", 60, 640, 1.0, 1.0, 0.01),
            # The search area is 640 px wide and ends at 960.
            ("day, plate 700 px, wider than the search area", 700, 640, 1.0, 1.0, 0.01),
            ("day, plate 120 px, cut by the search area", 120, 940, 1.0, 1.0, 0.01),
            ("night filter, plate 100 px", 100, 640, 0.35, 1.5, 0.03),
        ):

            def frames(
                photo: Photo,
                rng: np.random.Generator,
                width: int = width,
                centre: int = centre,
                look: tuple[float, float, float] = (level, gamma, noise),
            ) -> Iterator[Frame]:
                picture = scene(photo, width, centre)
                return (light(picture, *look, rng) for _ in repeats)

            # Other cars in the photo have no label, so only the plate in this place counts.
            def read(frame: Frame, centre: int = centre) -> list[Read]:
                return [r for r in recognizer.read(frame) if is_at(r, centre)]

            results[f"public: {name}"] = score(photos, frames, read, config)

    recognizer_full = Recognizer(config.recognition, FULL)
    if photos:
        # The first frame gets a round over the 9 areas, the others follow the plate.
        scan = replace(config, camera=replace(config.camera, roi=FULL))
        current: list[Search] = []  # a new one for each photo

        def follow(frame: Frame) -> list[Read]:
            return [r for r in current[-1].read(frame, active=True) if is_at(r, 1000)]

        for name, width in (("plate 80 px", 80), ("plate 60 px", 60)):

            def film(photo: Photo, rng: np.random.Generator, width: int = width) -> Iterator[Frame]:
                current.append(Search(scan, recognizer_full, lambda _: False))
                return (light(scene(photo, width, 1000), 1.0, 1.0, 0.01, rng) for _ in repeats)

            results[f"public: scan of the full picture, day, {name}"] = score(photos, film, follow, config)
    for group, own in own_photos().items():
        results[f"own: {group}"] = score(
            own,
            lambda photo, rng: (light(photo.image, 1.0, 1.0, 0.01, rng) for _ in repeats),
            recognizer_full.read,
            config,
        )
    return results


def problems(results: dict[str, Score], baseline: dict[str, dict[str, int]]) -> list[str]:
    found = []
    for name in sorted(baseline.keys() - results.keys()):
        found.append(f"{name}: not measured, but in the baseline")
    for name, now in results.items():
        if now.stranger_opens:
            found.append(f"{name}: the gate opens for {now.stranger_opens} cars that are not on the list")
        if name not in baseline or baseline[name]["photos"] != now.photos:
            found.append(f"{name}: the photos changed. Run: just data-baseline")
            continue
        old = Score(**baseline[name])
        allowed = max(1, int(now.photos * MARGIN))
        for key in ("read", "opens"):
            before, after = getattr(old, key), getattr(now, key)
            if after < before - allowed:
                found.append(f"{name}: '{key}' fell from {before} to {after} of {now.photos}")
        for key in ("wrong", "wrong_opens"):
            before, after = getattr(old, key), getattr(now, key)
            if after > before + allowed:
                found.append(f"{name}: '{key}' rose from {before} to {after} of {now.photos}")
    return found


def table(results: dict[str, Score]) -> str:
    keys = list(Score.__dataclass_fields__)
    lines = ["| Photos | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    lines += [
        f"| {name} | " + " | ".join(str(getattr(s, k)) for k in keys) + " |" for name, s in results.items()
    ]
    return "\n".join(lines)


def main() -> int:
    results = measure()
    print(table(results))
    if any(s.stranger_opens for s in results.values()):
        print("not stored: the gate opens for a car that is not on the list", file=sys.stderr)
        return 1
    BASELINE.write_text(json.dumps({name: asdict(s) for name, s in results.items()}, indent=2) + "\n")
    print(f"stored in {BASELINE}. Commit it together with the change that caused it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
