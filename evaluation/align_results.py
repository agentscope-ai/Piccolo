#!/usr/bin/env python3
"""Convert local evaluations to the published results.json format."""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory


SCORE_FILES = {
    "harnessjevbench": "harness/scores-hard.json",
    "datajevbench": "scores.json",
    "jevbench": "summary.json",
    "decisionindex": "scores.json",
    "decisionindex-vision": "vision-scores.json",
}


def read_json(path):
    return json.loads(path.read_bytes())


def harness_metrics(path, scores):
    hard = scores["metrics"]
    soft = read_json(path.with_name("scores-soft.json"))["metrics"]
    hard_total = len(scores["questions"])
    hard_valid = hard["hard_valid_questions"]
    soft_valid = soft["soft_valid"]
    soft_total = soft["soft_expected"]
    soft_tv = soft["soft_tv_valid_only"]
    soft_rank_eligible = soft["soft_rank_eligible"]
    return "V0.5", "HarnessJevBench-V0.5/hard-task-macro+soft-two-view", {
        "accuracy": hard["hard_task_score"], "accuracy_n": hard["hard_tasks"],
        "hard_questions": hard_total, "hard_valid": hard_valid,
        "hard_invalid": hard_total - hard_valid,
        "hard_invalid_rate": (hard_total - hard_valid) / hard_total,
        "soft_tv": soft_tv if soft_rank_eligible else None, "soft_valid": soft_valid,
        "soft_total": soft_total,
        "soft_tv_valid_only_diagnostic": None if soft_rank_eligible else soft_tv,
    }


def data_metrics(scores):
    overall = scores["overall"]
    if not scores["complete"] or scores["errors"] or overall["missing"]:
        raise ValueError("DataJevBench run has missing or invalid answers")
    return "V0.5", "DataJevBench-V0.5/probability-sum-tol-1e-3", {
        "accuracy": overall["accuracy"], "accuracy_n": overall["total"],
        "correct": overall["correct"], "brier": overall["brier"], "ece": overall["ece"],
        "brier_n": overall["probabilistic"], "ece_n": overall["probabilistic"],
        "valid": overall["valid"], "missing": overall["missing"],
        "invalid_rate": overall["missing"] / overall["total"],
        "probability_sum_tolerance": 0.001,
    }


def jevbench_metrics(scores):
    attempted = scores["n_attempted"]
    valid = scores["n_valid"]
    if not scores["complete"] or valid != attempted:
        raise ValueError("JevBench run has missing or invalid answers")
    return "1.2", "JevBench-Public231", {
        "accuracy": scores["accuracy"], "accuracy_n": scores["n_scorable"],
        "correct": scores["n_correct"], "brier": scores["brier_mean"], "ece": scores["ece"],
        "brier_n": scores["calibration_n"], "ece_n": scores["calibration_n"],
        "valid": valid, "strict_valid": round(scores["schema_validity_strict"] * attempted),
        "renormalized": scores["n_renormalized"], "invalid_rate": (attempted - valid) / attempted,
    }


def decision_index_metrics(benchmark, scores):
    if not scores["complete"]:
        raise ValueError("Decision Index run is incomplete")
    edition = str(scores["edition"])
    if benchmark == "decisionindex":
        return edition, f"Decision-Index-Text-Public-{edition}", {
            "public_index": scores["decision_index"],
        }
    return edition, f"Decision-Index-Vision-Public-{edition}", {
        "public_index": scores["public_vision_index"],
    }


def result_for_run(benchmark, run, args):
    source = run / SCORE_FILES[benchmark]
    source_bytes = source.read_bytes()
    scores = json.loads(source_bytes)
    if benchmark == "harnessjevbench":
        version, protocol, metrics = harness_metrics(source, scores)
    elif benchmark == "datajevbench":
        version, protocol, metrics = data_metrics(scores)
    elif benchmark == "jevbench":
        version, protocol, metrics = jevbench_metrics(scores)
    else:
        version, protocol, metrics = decision_index_metrics(benchmark, scores)
    accuracy = "accuracy" in metrics
    return {
    "benchmark": benchmark,
    "version": version,
    "model": args.model,
    "model_id": args.model_id or args.model,
    "checkpoint_repo": args.checkpoint_repo,
    "checkpoint_revision": args.checkpoint_revision,
    "score": metrics["accuracy" if accuracy else "public_index"],
    "score_scale": [0.0, 1.0 if accuracy else 100.0],
    "metrics": metrics,
    "source": source.as_posix(),
    "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
    "protocol": protocol,
    "evaluated_at": args.evaluated_at.isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", choices=SCORE_FILES)
    parser.add_argument("run", type=Path, help="Run directory passed to the evaluation script")
    parser.add_argument("output", type=Path, help="Results JSON file to create or append to")
    parser.add_argument("--model", required=True, help="Model display name")
    parser.add_argument("--model-id", help="Model ID, defaults to the display name")
    parser.add_argument("--checkpoint-repo", help="Published checkpoint repository, if applicable")
    parser.add_argument("--checkpoint-revision", help="Published checkpoint revision, if known")
    parser.add_argument("--evaluated-at", required=True, type=date.fromisoformat)
    parser.add_argument("--release", type=date.fromisoformat,
                        help="Release date for a new file, defaults to --evaluated-at")
    args = parser.parse_args()

    entry = result_for_run(args.benchmark, args.run, args)
    output = args.output.resolve()
    if output.exists():
        result = read_json(output)
        if not isinstance(result, dict) or not isinstance(result.get("results"), list):
            parser.error(f"expected a results JSON object with a results array: {output}")
    else:
        result = {
            "release": (args.release or args.evaluated_at).isoformat(),
            "checkpoint_correspondence": "Benchmark results for the supplied Piccolo checkpoints.",
            "quantization_scope": "Conversion and quantization measurements are recorded in each GGUF model card.",
            "results": [],
        }
    result["results"].append(entry)

    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    with TemporaryDirectory(dir=output.parent) as directory:
        staged = Path(directory) / output.name
        staged.write_text(serialized + "\n", encoding="utf-8")
        staged.replace(output)


if __name__ == "__main__":
    main()
