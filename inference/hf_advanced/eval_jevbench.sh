#!/usr/bin/env bash
set -euo pipefail

source "$(dirname -- "${BASH_SOURCE[0]}")/eval_local_benchmark.sh"
run_local_benchmark jevbench piccolo_jevbench.py "$@"
