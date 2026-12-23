"""Checkpoint encoding with image I/O outside the shared processor lock."""

import os
import threading
from dataclasses import dataclass
from importlib import import_module
from typing import Any

from transformers import AutoProcessor


@dataclass
class GroundingTask:
    question_id: str
    kind: str
    grid: Any
    expected_options: int = 0


def _pack_decision(item):
    tensors = item.inputs
    tokens = tensors["input_ids"][0].tolist()
    ids = tensors["candidate_token_ids"][0].tolist()
    media = []
    if "pixel_values" in tensors:
        media = [
            {
                "format": "processor_output",
                "input_ids": tensors["input_ids"],
                "pixel_values": tensors["pixel_values"],
                "image_grid_thw": tensors["image_grid_thw"],
            }
        ]
    return tokens, ids, media


def download_image(url):
    from sglang.srt.multimodal.media_io import CLIENT_MEDIA_EXCEPTIONS, download_remote_media

    try:
        return download_remote_media(url, timeout=float(os.getenv("REQUEST_TIMEOUT", "3")))
    except CLIENT_MEDIA_EXCEPTIONS as error:
        raise ValueError(f"Could not download image URL: {error}") from error


class PiccoloEncoder:
    def __init__(self, manager, *, processor=None):
        self.processor = processor or AutoProcessor.from_pretrained(
            manager.model_path,
            revision=getattr(getattr(manager, "server_args", None), "revision", None),
            trust_remote_code=True,
        )
        export_required = "Re-export the checkpoint with the current Piccolo tools before serving"
        if not all(
            callable(getattr(self.processor, method, None))
            for method in ("encode_request", "prepare_media")
        ):
            raise RuntimeError(export_required)
        # These modules are bundled with the selected checkpoint's processor.
        package = type(self.processor).__module__.rpartition(".")[0]
        inputs = import_module(".common_inputs", package)
        self.request_schema = inputs.SystemOneTextRequest
        if not callable(getattr(self.request_schema, "prepare", None)):
            raise RuntimeError(export_required)
        self.grounding_types = getattr(inputs, "GROUNDING_QUESTION_TYPES", frozenset())
        self.prepare_grounding = getattr(inputs, "prepare_grounding", None)
        self.load_request_images = import_module(".piccolo_images", package).load_request_images
        self.processor.max_length = min(
            self.processor.max_length, manager.model_config.context_len, manager.max_req_input_len
        )
        self.lock = threading.Lock()
        self.ocr = None
        if os.getenv("PICCOLO_OCR_ENABLED") == "1":
            load_ocr = getattr(self.processor, "load_ocr", None)
            if load_ocr is None:
                raise RuntimeError("OCR requires a checkpoint exported with Torch OCR support")
            model_paths = {
                arg: path
                for arg, env in (
                    ("detector", "PICCOLO_OCR_DET_MODEL"),
                    ("recognizer", "PICCOLO_OCR_REC_MODEL"),
                )
                if (path := os.getenv(env))
            }
            self.ocr = load_ocr(device=os.getenv("PICCOLO_OCR_DEVICE", "cpu"), **model_paths)

    def encode_request(self, body):
        if any("path" in asset for asset in body.assets.values()):
            raise ValueError("Image assets require HTTP/HTTPS url or data_base64, not local paths")
        request = body.prepare()
        standard_keys, grounding_keys = self._partition_questions(body.questions)
        # Keep image downloads and decoding outside the shared processor lock.
        images = self.load_request_images(request.image_sources, download=download_image)

        standard_encoded, standard_questions = self._encode_standard(
            request, standard_keys, images, subset=bool(grounding_keys)
        )
        grounding_encoded, grounding_tasks = self._encode_grounding(
            request, grounding_keys, images
        )
        return iter(standard_encoded + grounding_encoded), standard_questions, grounding_tasks

    def _partition_questions(self, questions):
        standard_keys, grounding_keys = [], []
        for key, question in questions.items():
            target = grounding_keys if question.type in self.grounding_types else standard_keys
            target.append(key)
        return standard_keys, grounding_keys

    def _encode_standard(self, request, question_keys, images, *, subset=False):
        if not question_keys:
            return [], []
        ocr_texts = None
        if self.ocr is not None and images:
            images, ocr_texts = self.processor.prepare_media(images, ocr=self.ocr)
        kwargs = {"images": images, "ocr": ocr_texts}
        if subset:
            kwargs["question_keys"] = question_keys
        with self.lock:
            items = self.processor.encode_request(request, **kwargs)
        encoded = [_pack_decision(item) for item in items]
        questions = [(item.question_id, item.option_keys) for item in items]
        return encoded, questions

    def _encode_grounding(self, request, question_keys, images):
        if not question_keys:
            return [], []
        adaptive_grid = getattr(self.processor, "adaptive_grid", None)
        if not (callable(adaptive_grid) and callable(self.prepare_grounding)):
            raise ValueError(
                "Point and box questions require a checkpoint exported with grounding support"
            )
        tasks = []
        for key in question_keys:
            spec = self.prepare_grounding(request, key)
            grid = adaptive_grid(
                images[spec.asset_id],
                spec.instructions,
                prior_actions=spec.prior_actions,
                history=spec.history,
            )
            tasks.append(GroundingTask(key, spec.kind, grid))
        return self._encode_grids(tasks), tasks

    def _encode_grids(self, tasks):
        encoded = []
        with self.lock:
            for task in tasks:
                item = task.grid.encode()
                task.expected_options = len(item.option_keys)
                encoded.append(_pack_decision(item))
        return encoded

    def encode_grids(self, tasks):
        return iter(self._encode_grids(tasks))
