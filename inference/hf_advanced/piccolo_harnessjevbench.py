"""Run HarnessJevBench Hard and Soft with the official Python engine interface."""

import json
from pathlib import Path
import tempfile

from piccolo_benchmark import LocalCandidates, checkpoint_identity, run_local, write_json


class PiccoloHarness:
    def __init__(self, model, precision, checkpoint_revision):
        self.engine = LocalCandidates(model, precision)
        self.model = model
        self.provenance = {"checkpoint_revision": checkpoint_revision, "backend": "piccolo-hf"}

    def runtime(self):
        return self.engine.runtime

    def __call__(self, state, questions):
        distributions, prompt_tokens = self.engine.predict(state, questions)
        answers = {}
        for question_id, question in questions.items():
            probabilities = distributions[question_id]
            kind = question["type"]
            if kind == "noul":
                answers[question_id] = {"type": kind, "noul": probabilities["true"]}
            elif kind == "choice":
                choice = max(question["criteria"], key=probabilities.__getitem__)
                answers[question_id] = {"type": kind, "choice": choice, "probabilities": probabilities}
            else:
                score = sum(int(key) * probability for key, probability in probabilities.items())
                answers[question_id] = {"type": kind, "score": score, "probabilities": probabilities}
        return {"model": self.model, "answers": answers}, {"prompt_tokens": prompt_tokens}


def run(model, precision, output, revision):
    """Evaluate both official HarnessJevBench splits."""
    from evaluation.__main__ import verify
    from evaluation.inference import predict

    verify()
    run_dir = output / "harness"
    print(f"HarnessJevBench results: {run_dir}")
    config = {"models": {model.name: {
        "engine": "piccolo_harnessjevbench:PiccoloHarness",
        "model_id": model.name,
        "concurrency": 1,
        "options": {"model": str(model), "precision": precision,
                    "checkpoint_revision": checkpoint_identity(model)},
    }}}
    with tempfile.TemporaryDirectory() as temporary:
        config_path = Path(temporary) / "engine.json"
        write_json(config_path, config)
        predict(config_path, model.name, run_dir, split="both", resume=run_dir.exists())

    failures = 0
    for split in ("hard", "soft"):
        scores = json.loads((run_dir / f"scores-{split}.json").read_text())
        failures += sum(question["status"] != "valid" for question in scores["questions"])
    if failures:
        raise SystemExit(f"HarnessJevBench: {failures} missing or invalid answers; inspect {run_dir}")


if __name__ == "__main__":
    run_local(run)
