"""Find and read plates with fast-alpr (YOLOv9 detector and a small OCR model)."""

import logging
import os
from pathlib import Path

import onnxruntime as ort

from .camera import Frame, crop
from .config import ConfigError, RecognitionConfig
from .decision import Read
from .plates import normalize

DETECTOR = "yolo-v9-t-{size}-license-plates-end2end.onnx"
OCR = "cct_xs_v2_global.onnx"
OCR_CONFIG = "cct_xs_v2_global_plate_config.yaml"


def models_folder() -> Path:
    """The models are files on disk. Nothing is downloaded while the program runs."""
    if folder := os.environ.get("GATE_OPENER_MODELS"):
        return Path(folder)
    installed = Path("/usr/lib/gate-opener/models")
    return installed if installed.is_dir() else Path(__file__).parents[2] / "models"


class Recognizer:
    def __init__(self, config: RecognitionConfig, roi: list[float]):
        folder = models_folder()
        detector_path = folder / DETECTOR.format(size=config.detector_size)
        for path in (detector_path, folder / OCR, folder / OCR_CONFIG):
            if not path.is_file():
                raise ConfigError(f"model file missing: {path}")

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
        view, left, top = crop(frame, self._roi)
        reads = []
        for result in self._alpr.predict(view):
            text = normalize(result.ocr.text) if result.ocr else ""
            if not text:
                continue
            confidence = result.ocr.confidence
            weakest = min(confidence) if isinstance(confidence, list) else confidence
            box = result.detection.bounding_box
            reads.append(
                Read(text, float(weakest), (box.x1 + left, box.y1 + top, box.x2 + left, box.y2 + top))
            )
        return reads
