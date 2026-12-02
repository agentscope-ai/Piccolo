"""Shared run metadata and local candidate inference for the benchmarks."""

import hashlib
import json
import math


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def checkpoint_identity(model):
    digest = hashlib.sha256()
    files = sorted(path for path in model.iterdir() if path.is_file())
    for path in files:
        if path.suffix in {".safetensors", ".bin"}:
            stat = path.stat()
            digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}\n".encode())
        elif path.suffix in {".json", ".py", ".jinja", ".txt", ".model"}:
            digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


class LocalCandidates:
    def __init__(self, model, precision):
        import torch

        from piccolo_inference import PiccoloInference

        if not torch.cuda.is_available():
            raise RuntimeError("Local benchmark evaluation requires a visible CUDA GPU.")
        torch.set_num_threads(4)
        self.inference = PiccoloInference(model, precision=precision)
        self.runtime = {"device": torch.cuda.get_device_name(self.inference.device),
                        "torch": str(torch.__version__), "precision": precision}

    def predict(self, state, questions):
        predictions = self.inference.predict({"state": state, "questions": questions})
        probabilities = {
            p.question_id: dict(zip(p.option_keys, p.probabilities[0].tolist(), strict=True))
            for p in predictions
        }
        if any(not math.isfinite(value) for distribution in probabilities.values()
               for value in distribution.values()):
            raise ValueError("Piccolo returned non-finite candidate probabilities")
        prompt_tokens = {p.question_id: p.prompt_tokens for p in predictions}
        return probabilities, prompt_tokens
