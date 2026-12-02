"""Run Decision Index text requests through a local Piccolo HF checkpoint."""

import torch
from decision_index.engines.base import Engine, Unsupported
from pydantic import ValidationError

from piccolo_inference import PiccoloInference


class PiccoloText(Engine):
    def __init__(self, model, precision="bf16"):
        if not torch.cuda.is_available():
            raise RuntimeError("PiccoloText requires a visible CUDA GPU.")
        torch.set_num_threads(4)
        self.inference = PiccoloInference(model, precision=precision)
        self.provenance = {
            "kind": "piccolo-checkpoint",
            "model_path": self.inference.model_path,
            "dtype": "bfloat16",
            "precision": self.inference.precision,
            "gdn_projections": "bf16" if precision == "bf16" else "fp8",
            "attention": "sdpa",
        }

    def runtime(self):
        return {
            "torch": torch.__version__,
            "gpus": [torch.cuda.get_device_name(self.inference.device)],
        }

    def __call__(self, state, questions):
        try:
            predictions = self.inference.predict({"state": state, "questions": questions})
        except ValidationError as exc:
            # The processor reports oversized choice dictionaries as a field length error.
            if all(
                error["type"] == "too_long" and error["loc"][-2:] == ("choice", "criteria")
                for error in exc.errors()
            ):
                raise Unsupported("Piccolo choice exceeds the checkpoint's option limit") from exc
            raise
        except ValueError as exc:
            if str(exc) == "Piccolo prompt exceeds max_length; no truncation":
                raise Unsupported(str(exc)) from exc
            raise

        answers, prompt_tokens = {}, {}
        for prediction in predictions:
            question_id = prediction.question_id
            question = questions[question_id]
            probabilities = dict(zip(
                prediction.option_keys, prediction.probabilities[0].tolist(), strict=True
            ))
            if question["type"] == "noul":
                answer = {"type": "noul", "noul": probabilities["true"]}
            else:
                answer = {
                    "type": "choice",
                    "choice": max(question["criteria"], key=probabilities.__getitem__),
                    "probabilities": probabilities,
                }
            answers[question_id] = answer
            prompt_tokens[question_id] = prediction.prompt_tokens

        return {"model": self.inference.model_path, "answers": answers}, {"prompt_tokens": prompt_tokens}
