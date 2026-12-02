"""Write official evaluator configs and check completed application benchmark runs."""

import argparse
import json
from pathlib import Path

from piccolo_benchmark import checkpoint_identity, write_json


def harness_config(args):
    write_json(args.directory / "engine.json", {"models": {args.model_id: {
        "engine": "piccolo_harnessjevbench:PiccoloHarness",
        "model_id": args.model_id,
        "concurrency": 1,
        "options": {"model": str(args.model), "precision": args.precision,
                    "checkpoint_revision": checkpoint_identity(args.model)},
    }}})


def data_config(args):
    import torch

    directory = args.directory
    backend_revision = str(torch.__version__)
    write_json(directory / "engine.json", {"model": str(args.model), "precision": args.precision})
    write_json(directory / "settings.json", {
        "inference_method": "native candidate probabilities",
        "input_format": "state and questions",
        "hardware": torch.cuda.get_device_name(0),
        "retry_policy": "retry failed tasks on resume",
        "dependency_revisions": {"datajevbench": args.revision, "torch": backend_revision},
    })
    (directory / "checkpoint-revision").write_text(checkpoint_identity(args.model))
    (directory / "backend-revision").write_text(backend_revision)


def check_harness(args):
    run = args.run
    failures = 0
    for split in ("hard", "soft"):
        scores = json.loads((run / f"scores-{split}.json").read_text())
        failures += sum(question["status"] != "valid" for question in scores["questions"])
    if failures:
        raise SystemExit(f"HarnessJevBench: {failures} missing or invalid answers; inspect {run}")


def check_data(args):
    run = args.run
    scores = json.loads((run / "scores.json").read_text())
    if scores["errors"] or not scores["complete"]:
        raise SystemExit(f"DataJevBench: incomplete run or inference failures; inspect {run}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for name, extra, configure, check in (
        ("harness", "model_id", harness_config, check_harness),
        ("data", "revision", data_config, check_data),
    ):
        config_parser = commands.add_parser(f"{name}-config")
        config_parser.add_argument("directory", type=Path)
        config_parser.add_argument("model", type=Path)
        config_parser.add_argument("precision")
        config_parser.add_argument(extra)
        config_parser.set_defaults(action=configure)

        check_parser = commands.add_parser(f"{name}-check")
        check_parser.add_argument("run", type=Path)
        check_parser.set_defaults(action=check)

    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
