"""Find and read plates with fast-alpr (YOLOv9 detector and a small OCR model)."""

import logging
import os
from pathlib import Path

import onnxruntime as ort

from .camera import Box, Frame, crop, search_area
from .config import ConfigError, RecognitionConfig
from .decision import Read
from .plates import normalize

DETECTOR = "yolo-v9-t-{size}-license-plates-end2end.onnx"
OCR = "cct_xs_v2_global.onnx"
OCR_CONFIG = "cct_xs_v2_global_plate_config.yaml"
# The box of a cut plate does not always reach the edge: it can stop in the gap between two
# characters. In tests on real photos that gap was up to 7 percent of the box.
NEAR_EDGE = 0.1


def models_folder() -> Path:
    """The models are files on disk. Nothing is downloaded while the program runs."""
    if folder := os.environ.get("GATE_OPENER_MODELS"):
        return Path(folder)
    if Path(__file__).is_relative_to("/usr/lib/gate-opener"):
        return Path("/var/lib/gate-opener/models")  # install.sh puts them there
    return Path(__file__).parents[2] / "models"


class Recognizer:
    def __init__(self, config: RecognitionConfig, roi: list[float]):
        folder = models_folder()
        detector_path = folder / DETECTOR.format(size=config.detector_size)
        for path in (detector_path, folder / OCR, folder / OCR_CONFIG):
            if not path.is_file():
                raise ConfigError(
                    f"model file missing: {path}. Run install.sh again (with the source code: just models)"
                )

        from fast_alpr import ALPR
        from open_image_models.detection.core.yolo_v9.inference import YoloV9Detector

        for name in ("open_image_models.detection.core.yolo_v9.inference", "fast_plate_ocr"):
            logging.getLogger(name).setLevel(logging.WARNING)
        options = ort.SessionOptions()
        options.intra_op_num_threads = config.threads
        options.inter_op_num_threads = 1
        # Without this, idle threads keep the processor busy and hot between frames.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        # Do not keep large memory blocks: a Pi 3 has 1 GB.
        options.enable_cpu_mem_arena = False
        providers = ["CPUExecutionProvider"]
        detector = YoloV9Detector(
            detector_path,
            ("License Plate",),
            conf_thresh=config.detector_confidence,
            providers=providers,
            sess_options=options,
        )
        self._alpr = ALPR(
            detector=detector,
            ocr_model=None,
            ocr_model_path=folder / OCR,
            ocr_config_path=folder / OCR_CONFIG,
            ocr_providers=providers,
            ocr_sess_options=options,
        )
        self._roi = roi

    def read(self, frame: Frame) -> list[Read]:
        """Read the plates in the search area."""
        return self.look(frame, search_area(frame, self._roi), (0, 0, frame.shape[1], frame.shape[0]))

    def look(self, frame: Frame, area: Box, limit: Box) -> list[Read]:
        """Read the plates in one area.

        A plate can be larger than the area, or lie across its edge. The model then
        sees half a plate and reads nonsense. So a plate near the edge is looked for once
        more, in a wider part of the picture, inside the limit. Other pictures take no extra
        time.
        """
        reads = self.read_area(frame, area)
        doubtful = [read.box for read in reads if near_edge(read.box, area)]
        if not doubtful:
            return reads
        wider = wider_area(limit, area, doubtful)
        if wider == area:
            return reads
        # The wider part can show plates outside the area. Those are not wanted, so
        # only what is found at the place of a doubtful plate counts, and replaces it.
        second = [r for r in self.read_area(frame, wider) if any(overlap(r.box, b) for b in doubtful)]
        return [r for r in reads if not any(overlap(r.box, s.box) for s in second)] + second

    def read_area(self, frame: Frame, area: Box) -> list[Read]:
        """One look. A plate at the edge of the area is marked as cut."""
        reads = []
        for result in self._alpr.predict(crop(frame, area)):
            text = normalize(result.ocr.text) if result.ocr else ""
            if not text:
                continue
            confidence = result.ocr.confidence
            weakest = min(confidence) if isinstance(confidence, list) else confidence
            found = result.detection.bounding_box
            box = found.x1 + area[0], found.y1 + area[1], found.x2 + area[0], found.y2 + area[1]
            reads.append(Read(text, float(weakest), box, cut=touches_edge(box, area)))
        return reads


def touches_edge(box: Box, area: Box) -> bool:
    """The plate continues outside the area. The box is exact to a few pixels only."""
    return box[0] <= area[0] + 2 or box[1] <= area[1] + 2 or box[2] >= area[2] - 2 or box[3] >= area[3] - 2


def near_edge(box: Box, area: Box) -> bool:
    """The plate may continue outside the area."""
    gap_x, gap_y = (box[2] - box[0]) * NEAR_EDGE, (box[3] - box[1]) * NEAR_EDGE
    return touches_edge(
        (round(box[0] - gap_x), round(box[1] - gap_y), round(box[2] + gap_x), round(box[3] + gap_y)), area
    )


def overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def wider_area(limit: Box, area: Box, plates: list[Box]) -> Box:
    """A part of the limit around these plates, at least as large as the area.

    It is not simply the whole picture: there the model misses plates narrower than 150 px.
    """
    left, top = min(b[0] for b in plates), min(b[1] for b in plates)
    right, bottom = max(b[2] for b in plates), max(b[3] for b in plates)
    # The visible height tells how wide the whole plate is: 52 x 11 cm is the longest shape.
    plate = max(right - left, 5 * (bottom - top))
    width = max(area[2] - area[0], 2 * plate)
    height = max(area[3] - area[1], 2 * (bottom - top))

    def place(centre: int, size: int, low: int, high: int) -> tuple[int, int]:
        size = min(size, high - low)
        start = min(max(centre - size // 2, low), high - size)
        return start, start + size

    x1, x2 = place((left + right) // 2, width, limit[0], limit[2])
    y1, y2 = place((top + bottom) // 2, height, limit[1], limit[3])
    return x1, y1, x2, y2
