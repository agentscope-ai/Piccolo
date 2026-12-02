"""Run Decision Index vision requests through a local Piccolo HF checkpoint."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import SimpleQueue

import torch

from decision_index.engines.base import Engine
from decision_index.vision import images as image_io
from decision_index.vision.engines import resize_policy, single_choice

from piccolo_inference import PiccoloInference


class PiccoloVision(Engine):
    latency = "Request wall time including GPU wait, image loading, OCR and inference; excludes model loading."

    def __init__(self, model, image_root, ocr_models, max_pixels=image_io.MAX_PIXELS, precision="bf16"):
        """Keep one model and OCR instance resident on each visible GPU.

        Workers borrow an available instance from the queue, so each GPU handles
        one inference request at a time and the next free GPU can take new work.
        """
        count = torch.cuda.device_count()
        if count == 0:
            raise RuntimeError("PiccoloVision requires at least one visible CUDA GPU.")
        torch.set_num_threads(4)
        self.image_root = Path(image_root)
        self.max_pixels = max_pixels
        self.devices = [torch.device("cuda", index) for index in range(count)]
        self.available = SimpleQueue()
        with ThreadPoolExecutor(max_workers=count) as pool:
            initializations = [
                pool.submit(
                    PiccoloInference, model, device=device,
                    ocr_models=ocr_models, max_pixels=max_pixels, precision=precision,
                )
                for device in self.devices
            ]
            for initialization in initializations:
                inference = initialization.result()
                self.available.put(inference)
        self.provenance = {
            "kind": "piccolo-checkpoint",
            "model_path": inference.model_path,
            "dtype": "bfloat16",
            "precision": inference.precision,
            "gdn_projections": "bf16" if inference.precision == "bf16" else "fp8",
            "attention": "sdpa",
            "max_pixels": max_pixels,
            "image_resize": resize_policy(max_pixels),
            "processor_image_budget": inference.image_budget,
            "ocr": {**inference.ocr_paths, "device": "same CUDA device as Piccolo"},
        }

    def runtime(self):
        return {
            "torch": torch.__version__,
            "gpus": [torch.cuda.get_device_name(device) for device in self.devices],
        }

    def __call__(self, state, questions, images=(), prompt=None):
        # The checkpoint template handles candidate scoring, including letter-only options.
        question_id, _, _ = single_choice(questions)
        assets, opened, image_pixels = {}, {}, []
        for index, relative in enumerate(images):
            asset_id = f"[decision_index_image_{index}]"
            path = (self.image_root / relative).resolve()
            image = image_io.pil(str(path), self.image_root)
            width, height = image_io.fit(*image.size, self.max_pixels)
            image_pixels.append(width * height)
            assets[asset_id] = {"type": "image", "path": str(path)}
            opened[asset_id] = image

        payload = {"state": state, "questions": questions, "assets": assets}
        inference = self.available.get()
        try:
            (prediction,) = inference.predict(payload, images=opened)
        finally:
            self.available.put(inference)

        probabilities = dict(zip(
            prediction.option_keys, prediction.probabilities[0].tolist(), strict=True
        ))
        answer = {
            "type": "choice",
            "choice": max(probabilities, key=probabilities.get),
            "probabilities": probabilities,
        }
        raw = {
            "image_pixels": image_pixels,
            "image_tokens": prediction.image_tokens,
            "prompt_tokens": prediction.prompt_tokens,
        }
        return {"model": inference.model_path, "answers": {question_id: answer}}, raw

