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
    rationale: str | None = None
    rationale_finish_reason: str | None = None
    choices: list[str] | None = None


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
                multi_choice = "multi_choice_keys" in item.inputs
                prompt_tokens = (
                    int(item.inputs["attention_mask"].sum()) if multi_choice
                    else item.inputs["input_ids"].shape[-1]
                )
                result = self.model(**item.inputs.to(self.device))
                rationale = None
                rationale_finish_reason = None
                if result.rationale_ids is not None:
                    rationale = self.processor.decode_rationale(
                        result.rationale_ids[0]
                    )
                    rationale_finish_reason = result.rationale_finish_reason[0]
                predictions.append(PiccoloPrediction(
                    question_id=item.question_id,
                    option_keys=tuple(item.option_keys),
                    logits=result.logits.cpu(),
                    probabilities=result.probabilities.cpu(),
                    choices=result.choices if multi_choice else None,
                    prompt_tokens=prompt_tokens,
                    image_tokens=image_tokens,
                    rationale=rationale,
                    rationale_finish_reason=rationale_finish_reason,
                ))
        return predictions
