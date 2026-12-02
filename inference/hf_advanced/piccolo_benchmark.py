"""Shared checkout, run metadata and local candidate inference for the benchmarks."""

import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parent
SOURCES = PROJECT.parents[1] / "evaluation" / "benchmarks.json"


def git(path, *args):
    return subprocess.check_output(["git", "-C", path, *args], text=True).strip()


def prepare_checkout(name, cache, checkout):
    source = json.loads(SOURCES.read_text())[name]
    revision = source["revision"]
    if checkout is None:
        parent = cache / name
        parent.mkdir(parents=True, exist_ok=True)
        checkout = parent / revision
        with (parent / ".prepare.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not checkout.exists():
                with tempfile.TemporaryDirectory(dir=parent) as temporary:
                    staging = Path(temporary) / "checkout"
                    staging.mkdir()
                    git(staging, "init", "-q")
                    git(staging, "remote", "add", "origin", source["repository"])
                    git(staging, "config", "remote.origin.promisor", "true")
                    git(staging, "fetch", "--depth=1", "--filter=blob:none", "origin", revision)
                    git(staging, "sparse-checkout", "set", *source["paths"])
                    git(staging, "checkout", "--detach", revision)
                    staging.rename(checkout)
    root = Path(git(checkout, "rev-parse", "--show-toplevel")).resolve()
    if root != checkout or git(checkout, "rev-parse", "HEAD") != revision:
        raise ValueError(f"{name} checkout must be at {revision}: {checkout}")
    if git(checkout, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError(f"{name} checkout has tracked modifications: {checkout}")
    return checkout, revision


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


def run_local(run):
    parser = argparse.ArgumentParser(description=run.__doc__)
    parser.add_argument("benchmark")
    parser.add_argument("precision")
    parser.add_argument("model", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    model = args.model.resolve(strict=True)
    cache = Path(os.environ.get("BENCHMARK_CACHE", PROJECT / ".cache")).expanduser().resolve()
    code = os.environ.get("BENCHMARK_CODE")
    checkout = Path(code).expanduser().resolve() if code else None
    checkout, revision = prepare_checkout(args.benchmark, cache, checkout)
    output = args.output.resolve() if args.output is not None else None
    sys.path.insert(0, str(checkout))
    os.chdir(checkout)
    if output is None:
        runs = PROJECT / "runs"
        runs.mkdir(exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix=f"{args.benchmark}-{args.precision}.", dir=runs))
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".run.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, f"Run directory is already in use: {output}\n")
        run(model, args.precision, output, revision)
