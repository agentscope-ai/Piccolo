"""Run EvalSafe O*NET with local Piccolo predictions and score them against the consensus targets."""

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

from piccolo_benchmark import checkpoint_identity, write_json

DATASET = "typesafeAI/evalsafe-onet"
REVISION = "bda14bdd85be4d93140a842332359f526543b314"
DATA_FILES = {
    "cases": "255d496f8ba070225de4702f762fbf848b908032c714c4eb6a689675e5d80ebd",
    "questions": "117ffbd9b0c38607e64ad9555aac614864140ac2cfd58adcbe2100c7c89b8b87",
}
KINDS = ("noul", "score", "choice")


def read_table(data, name, columns):
    import pyarrow.parquet as pq

    path = data / "data" / f"{name}.parquet"
    if hashlib.sha256(path.read_bytes()).hexdigest() != DATA_FILES[name]:
        raise SystemExit(f"{path} does not match {DATASET}@{REVISION}")
    return pq.read_table(path, columns=columns).to_pylist()


def load_cases(data):
    """Return documents in dataset order with their questions and consensus targets."""
    questions = {
        row["question_instance_id"]: {
            "id": row["question_instance_id"],
            "kind": row["kind"],
            "question": json.loads(row["question_json"]),
            "target": {item["option"]: item["probability"] for item in row["consensus"]["probabilities"]},
        }
        for row in read_table(data, "questions", ["question_instance_id", "kind", "question_json", "consensus"])
    }
    return [
        {"case_id": row["case_id"], "state": json.loads(row["input_json"]),
         "questions": [questions[question_id] for question_id in row["question_instance_ids"]]}
        for row in read_table(data, "cases", ["case_id", "input_json", "question_instance_ids"])
    ]


def piccolo_question(kind, question):
    instructions = question["instruction"]
    if kind == "noul":
        levels = {level["label"]: level["description"] for level in question["levels"]}
        criteria = {"true": levels["True"], "false": levels["False"]}
    elif kind == "score":
        criteria = [level["description"] for level in sorted(question["levels"], key=lambda level: level["value"])]
    else:
        criteria = {choice["name"]: choice["description"] for choice in question["choices"]}
    return {"type": kind, "instructions": instructions, "criteria": criteria}


def expected_score(distribution):
    return sum(float(option) * probability for option, probability in distribution.items())


def jsd(p, q):
    """Jensen-Shannon divergence with base-2 logarithms."""
    divergence = 0.0
    for option in p.keys() | q.keys():
        a, b = p.get(option, 0.0), q.get(option, 0.0)
        m = (a + b) / 2
        if a > 0:
            divergence += a * math.log2(a / m) / 2
        if b > 0:
            divergence += b * math.log2(b / m) / 2
    return divergence


def question_score(kind, question, prediction, target):
    if kind == "score":
        values = [level["value"] for level in question["levels"]]
        error = abs(expected_score(prediction) - expected_score(target))
        return 1 - error / (max(values) - min(values))
    return 1 - jsd(prediction, target)


def summarize(results):
    """Aggregate (kind, score or None) pairs; missing or failed answers score zero."""
    by_type = {}
    for kind in KINDS:
        values = [0.0 if value is None else value for result_kind, value in results if result_kind == kind]
        by_type[kind] = sum(values) / len(values)
    n_valid = sum(value is not None for _, value in results)
    return {
        "performance": sum(by_type.values()) / len(by_type),
        "performance_by_type": by_type,
        "noul_choice_intelligence": (by_type["noul"] + by_type["choice"]) / 2,
        "n_questions": len(results),
        "n_valid": n_valid,
        "coverage": n_valid / len(results),
    }


def read_predictions(run):
    """Return the latest record for each question."""
    path = run / "predictions.jsonl"
    records = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            records[record["question_instance_id"]] = record
    return records


def score(data, run):
    records = read_predictions(run)
    results, latency, prompt_tokens = [], [], []
    for case in load_cases(data):
        for item in case["questions"]:
            record = records.get(item["id"])
            if record is None or record["status"] != "ok":
                results.append((item["kind"], None))
                continue
            value = question_score(item["kind"], item["question"], record["probabilities"], item["target"])
            results.append((item["kind"], value))
            latency.append(record["latency_seconds"])
            prompt_tokens.append(record["prompt_tokens"])
    summary = {
        "benchmark": "evalsafe-onet",
        "dataset": DATASET,
        "dataset_revision": REVISION,
        "reference": "consensus",
        **summarize(results),
        "mean_latency_seconds": sum(latency) / len(latency) if latency else None,
        "mean_prompt_tokens": sum(prompt_tokens) / len(prompt_tokens) if prompt_tokens else None,
        **json.loads((run / "manifest.json").read_text()),
    }
    write_json(run / "scores.json", summary)
    print(json.dumps({key: summary[key] for key in ("performance", "performance_by_type", "n_valid", "n_questions")}))
    if summary["n_valid"] != summary["n_questions"]:
        raise SystemExit(f"EvalSafe O*NET: missing or failed answers; inspect {run}")


def run(model, precision, data, output):
    from piccolo_benchmark import LocalCandidates

    cases = load_cases(data)
    records = read_predictions(output)
    pending = sum(records.get(item["id"], {}).get("status") != "ok"
                  for case in cases for item in case["questions"])
    print(f"EvalSafe O*NET results: {output} ({pending} questions to run)")

    engine = LocalCandidates(model, precision)
    manifest = {"model": str(model), "checkpoint_revision": checkpoint_identity(model),
                "precision": precision, "runtime": engine.runtime}
    manifest_path = output / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        if (previous["checkpoint_revision"], previous["precision"]) != (manifest["checkpoint_revision"], precision):
            raise SystemExit(f"{output} was started with a different checkpoint or precision")
    else:
        write_json(manifest_path, manifest)

    with (output / "predictions.jsonl").open("a", encoding="utf-8") as predictions:
        for case in cases:
            for item in case["questions"]:
                if records.get(item["id"], {}).get("status") == "ok":
                    continue
                record = {"case_id": case["case_id"], "question_instance_id": item["id"], "kind": item["kind"]}
                started = time.perf_counter()
                try:
                    probabilities, tokens = engine.predict(
                        case["state"], {item["id"]: piccolo_question(item["kind"], item["question"])})
                    record.update(status="ok", probabilities=probabilities[item["id"]],
                                  prompt_tokens=tokens[item["id"]])
                except Exception as error:
                    record.update(status="error", error=f"{type(error).__name__}: {error}")
                record["latency_seconds"] = time.perf_counter() - started
                predictions.write(json.dumps(record, ensure_ascii=False) + "\n")
                predictions.flush()
    score(data, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    run_parser = commands.add_parser("run", help="predict missing or failed questions, then score")
    run_parser.add_argument("model", type=Path)
    run_parser.add_argument("precision")
    run_parser.add_argument("data", type=Path)
    run_parser.add_argument("output", type=Path)
    run_parser.set_defaults(action=lambda args: run(args.model, args.precision, args.data, args.output))
    score_parser = commands.add_parser("score", help="score an existing run directory")
    score_parser.add_argument("data", type=Path)
    score_parser.add_argument("output", type=Path)
    score_parser.set_defaults(action=lambda args: score(args.data, args.output))
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
