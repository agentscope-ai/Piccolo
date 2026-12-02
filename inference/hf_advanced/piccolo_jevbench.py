"""Run the official JevBench Python runner with local Piccolo predictions."""

from pathlib import Path

from piccolo_benchmark import LocalCandidates, checkpoint_identity, run_local, write_json


class PiccoloJevBench:
    name = "piccolo-hf"
    cost_basis = "self_hosted"
    price_input_per_m = None
    price_output_per_m = None

    def __init__(self, model, precision):
        self.model = model.name
        self.engine = LocalCandidates(model, precision)

    def reserve_estimate(self, task):
        return 0.0

    def run(self, task):
        from jevbench.adapters.base import DecisionResult, build_question

        question = build_question(task)
        questions = {"decision": question}
        request = {"state": task.state, "questions": questions}
        try:
            probabilities, prompt_tokens = self.engine.predict(task.state, questions)
            distribution = probabilities["decision"]
            if question["type"] == "noul":
                yes = distribution["true"]
                distribution = {"yes": yes, "no": 1.0 - yes}
        except Exception as error:
            return DecisionResult(self.name, ok=False, error=f"{type(error).__name__}: {error}",
                                  model=self.model, probs_source="native", request_body=request)
        return DecisionResult(
            self.name, ok=True, probs=distribution, probs_source="native", model=self.model,
            usage={"input_tokens": prompt_tokens["decision"], "output_tokens": 0},
            raw={"probabilities": distribution, "runtime": self.engine.runtime}, request_body=request,
        )


def run(model, precision, output, revision):
    """Evaluate the original, easy and hard public JevBench tasks."""
    from jevbench.budget import Ledger
    from jevbench.runner import Runner
    from jevbench.summarize import public_export, summarize
    from jevbench.tasks import dataset_hash, load_jsonl

    tasks = []
    for split in ("original", "easy", "hard"):
        tasks.extend(load_jsonl(str(Path("datasets/public") / f"{split}.jsonl")))

    run_dir = output
    if any(path.name != ".run.lock" for path in run_dir.iterdir()):
        raise SystemExit(f"JevBench requires a new run directory: {run_dir}")
    print(f"JevBench results: {run_dir}")
    adapter = PiccoloJevBench(model, precision)
    ledger = Ledger(str(run_dir / "ledger.jsonl"), cap_usd=0.0)
    runner = Runner(adapter, ledger, raw_dir=run_dir / "raw", default_reserve_usd=0.0)
    write_json(run_dir / "manifest.json", {
        "adapter": adapter.name, "model": str(model), "checkpoint_revision": checkpoint_identity(model),
        "benchmark_revision": revision, "runtime": adapter.engine.runtime,
        "dataset_hash": dataset_hash(tasks), "n_planned": len(tasks), "cost_basis": adapter.cost_basis,
    })
    records = runner.run_all(tasks, results_path=run_dir / "results.jsonl")
    summary = summarize(tasks, records, ledger.charged)
    export = public_export(summary, tasks, records)
    export["dataset_hash"] = dataset_hash(tasks)
    write_json(run_dir / "summary.json", export)
    if not summary["complete"] or summary["n_valid"] != summary["n_attempted"]:
        raise SystemExit(f"JevBench: incomplete run or inference failures; inspect {run_dir}")


if __name__ == "__main__":
    run_local(run)
