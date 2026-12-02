"""Run DataJevBench with its official Python engine factory and scorer."""

import json
from pathlib import Path
import tempfile

from piccolo_benchmark import LocalCandidates, checkpoint_identity, run_local, write_json


def create_engine(model, precision):
    engine = LocalCandidates(model, precision)

    def predict(request):
        probabilities, _ = engine.predict(request["state"], {"decision": request["question"]})
        distribution = probabilities["decision"]
        answer = min(distribution, key=lambda label: (-distribution[label], label))
        return {"answer": answer, "probabilities": distribution}

    return predict


def run(model, precision, output, revision):
    """Evaluate the official 500-question DataJevBench release."""
    import torch

    from datajevbench.cli import main

    run_dir = output
    print(f"DataJevBench results: {run_dir}")
    with tempfile.TemporaryDirectory() as temporary:
        options = Path(temporary) / "engine.json"
        settings = Path(temporary) / "settings.json"
        write_json(options, {"model": str(model), "precision": precision})
        write_json(settings, {
            "inference_method": "native candidate probabilities",
            "input_format": "state and questions",
            "hardware": torch.cuda.get_device_name(0),
            "retry_policy": "retry failed tasks on resume",
            "dependency_revisions": {"datajevbench": revision, "torch": str(torch.__version__)},
        })
        args = ["run", "--engine", "piccolo_datajevbench:create_engine", "--engine-options", str(options),
                "--settings", str(settings), "--model-id", model.name,
                "--model-revision", checkpoint_identity(model), "--backend", "piccolo-hf",
                "--backend-revision", str(torch.__version__), "--out", str(run_dir)]
        if (run_dir / "environment.json").exists():
            args.append("--resume")
        main(args)
    main(["score", "--run", str(run_dir)])
    scores = json.loads((run_dir / "scores.json").read_text())
    if scores["errors"] or not scores["complete"]:
        raise SystemExit(f"DataJevBench: incomplete run or inference failures; inspect {run_dir}")


if __name__ == "__main__":
    run_local(run)
