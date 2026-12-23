"""Checkpoint encoding with image I/O outside the shared processor lock."""

import os
import threading
from dataclasses import dataclass
from importlib import import_module
from typing import Any

import torch
from pydantic import Field, create_model
from transformers import AutoProcessor


@dataclass
class GroundingTask:
    question_id: str
    kind: str
    grid: Any
    expected_options: int = 0


@dataclass
class PostReasoningTask:
    question_id: str
    score_index: int
    prompt_ids: list[int]
    candidate_token_ids: list[int]
    media: list[dict[str, Any]]
    max_new_tokens: int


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
        self.request_schema = create_model(
            "SystemOneTextRequest",
            __base__=inputs.SystemOneTextRequest,
            # SGLang dispatches on this flag. Keep it out of the processor payload.
            stream=(bool, Field(default=False, strict=True, exclude=True)),
        )
        if not callable(getattr(self.request_schema, "prepare", None)):
            raise RuntimeError(export_required)
        self.grounding_types = getattr(inputs, "GROUNDING_QUESTION_TYPES", frozenset())
        self.prepare_grounding = getattr(inputs, "prepare_grounding", None)
        self.load_request_images = import_module(".piccolo_images", package).load_request_images
        self.processor.max_length = min(
            self.processor.max_length, manager.model_config.context_len, manager.max_req_input_len
        )
        self.post_reasoning_guide_ids = None
        self.post_reasoning_stop_token_ids = None
        if all(
            callable(getattr(self.processor, method, None))
            for method in (
                "post_reasoning_guide_token_ids",
                "post_reasoning_stop_token_ids",
                "post_reasoning_max_new_tokens",
            )
        ):
            self.post_reasoning_guide_ids = self.processor.post_reasoning_guide_token_ids()
            self.post_reasoning_stop_token_ids = self.processor.post_reasoning_stop_token_ids()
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

        standard_encoded, standard_questions, post_reasoning_tasks = self._encode_standard(
            request, standard_keys, images, subset=bool(grounding_keys)
        )
        grounding_encoded, grounding_tasks = self._encode_grounding(
            request, grounding_keys, images
        )
        return (
            iter(standard_encoded + grounding_encoded),
            standard_questions,
            grounding_tasks,
            post_reasoning_tasks,
        )

    def _partition_questions(self, questions):
        standard_keys, grounding_keys = [], []
        for key, question in questions.items():
            target = grounding_keys if question.type in self.grounding_types else standard_keys
            target.append(key)
        return standard_keys, grounding_keys

    def _encode_standard(self, request, question_keys, images, *, subset=False):
        if not question_keys:
            return [], [], []
        ocr_texts = None
        if self.ocr is not None and images:
            images, ocr_texts = self.processor.prepare_media(images, ocr=self.ocr)
        kwargs = {"images": images, "ocr": ocr_texts}
        if subset:
            kwargs["question_keys"] = question_keys
        with self.lock:
            items = self.processor.encode_request(request, **kwargs)
        encoded = []
        questions = []
        post_reasoning_tasks = []
        for index, item in enumerate(items):
            tokens, ids, media = _pack_decision(item)
            encoded.append((tokens, ids, media))
            questions.append((item.question_id, item.option_keys))
            if getattr(item, "post_reasoning", False) or bool(
                request.payload["questions"][item.question_id].get("post_reasoning", False)
            ):
                if (
                    self.post_reasoning_guide_ids is None
                    or self.post_reasoning_stop_token_ids is None
                ):
                    raise ValueError(
                        "Post reasoning requires a checkpoint exported with post reasoning support"
                    )
                max_new_tokens = self.processor.post_reasoning_max_new_tokens(
                    len(tokens),
                    guide_length=len(self.post_reasoning_guide_ids),
                    max_length=self.processor.max_length,
                )
                post_reasoning_tasks.append(
                    PostReasoningTask(
                        question_id=item.question_id,
                        score_index=index,
                        prompt_ids=tokens,
                        candidate_token_ids=ids,
                        media=media,
                        max_new_tokens=max_new_tokens,
                    )
                )
        return encoded, questions, post_reasoning_tasks

    def build_post_reasoning_input(
        self, task: PostReasoningTask, selected_index: int
    ) -> tuple[list[int], list[dict[str, Any]]]:
        if self.post_reasoning_guide_ids is None:
            raise ValueError(
                "Post reasoning requires a checkpoint exported with post reasoning support"
            )
        selected_token_id = task.candidate_token_ids[selected_index]
        full_ids = task.prompt_ids + [selected_token_id] + self.post_reasoning_guide_ids
        if not task.media:
            return full_ids, []
        media = [dict(task.media[0], input_ids=torch.tensor([full_ids], dtype=torch.long))]
        return full_ids, media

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
