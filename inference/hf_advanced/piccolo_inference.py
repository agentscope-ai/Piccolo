"""Load a Piccolo checkpoint and score candidate answers on one device."""

from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

import torch
from transformers import AutoProcessor

from piccolo_quantization import MODEL_LOAD_LOCK, load_model, validate_precision


@dataclass(frozen=True)
class PiccoloPrediction:
    question_id: str
    option_keys: tuple[str, ...]
    logits: torch.Tensor
    probabilities: torch.Tensor
    prompt_tokens: int
    image_tokens: int | None
    post_reasoning: str | None = None
    post_reasoning_finish_reason: str | None = None


class PiccoloInference:
    def __init__(self, model_path, *, device="cuda:0", ocr_models=None,
                 ocr_device=None, max_pixels=None, precision="bf16"):
        """Load a local checkpoint and its processor for one inference device.

        When OCR models are supplied, load them on the same device by default.
        """
        self.model_path = str(Path(model_path).expanduser().resolve())
        self.device = torch.device(device)
        validate_precision(precision, self.device)
        self.precision = precision
        self.dtype = torch.float32 if self.device.type == "cpu" else torch.bfloat16
        self.ocr_device = torch.device(ocr_device) if ocr_device is not None else self.device

        with self._device_context():
            self.processor = AutoProcessor.from_pretrained(
                self.model_path, trust_remote_code=True, local_files_only=True
            )
            image_processor = self.processor.image_processor
            if max_pixels is not None:
                image_processor.size["longest_edge"] = max_pixels
            self.image_budget = dict(image_processor.size)
            self.merge_size = image_processor.merge_size
            self.model = load_model(self.model_path, self.device, self.dtype, precision)

            self.ocr = None
            self.ocr_paths = {}
            if ocr_models is not None:
                directory = Path(ocr_models).expanduser().resolve()
                self.ocr_paths = {
                    "detector": str(directory / "PP-OCRv5_mobile_det_safetensors"),
                    "recognizer": str(directory / "en_PP-OCRv5_mobile_rec_safetensors"),
                }
                # OCR also constructs Transformers models and shares the same dtype lock.
                with MODEL_LOAD_LOCK:
                    self.ocr = self.processor.load_ocr(**self.ocr_paths, device=str(self.ocr_device))

    def _device_context(self):
        return torch.cuda.device(self.device) if self.device.type == "cuda" else nullcontext()

    @torch.inference_mode()
    def predict(self, payload, *, images=None):
        """Score all questions in a Piccolo request and return results in request order."""
        options = {}
        if images is not None:
            options["images"] = images
        if self.ocr is not None:
            options["ocr"] = self.ocr

        predictions = []
        with self._device_context():
            for item in self.processor.encode_request(payload, **options):
                grid = item.inputs.get("image_grid_thw")
                image_tokens = None if grid is None else sum(
                    t * h * w // self.merge_size**2 for t, h, w in grid.tolist()
                )
                prompt_tokens = item.inputs["input_ids"].shape[-1]
                result = self.model(**item.inputs.to(self.device))
                post_reasoning = None
                post_reasoning_finish_reason = None
                if result.post_reasoning_ids is not None:
                    post_reasoning = self.processor.decode_post_reasoning(
                        result.post_reasoning_ids[0]
                    )
                    post_reasoning_finish_reason = result.post_reasoning_finish_reason[0]
                predictions.append(PiccoloPrediction(
                    question_id=item.question_id,
                    option_keys=tuple(item.option_keys),
                    logits=result.logits.cpu(),
                    probabilities=result.probabilities.cpu(),
                    prompt_tokens=prompt_tokens,
                    image_tokens=image_tokens,
                    post_reasoning=post_reasoning,
                    post_reasoning_finish_reason=post_reasoning_finish_reason,
                ))
        return predictions
