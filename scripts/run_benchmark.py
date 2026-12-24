"""Run the QuixBugs repair benchmark against one or more model configurations.

Examples:
  python scripts/run_benchmark.py --provider ollama --model llama3.2:latest --limit 10
  python scripts/run_benchmark.py --provider ollama --model qwen2.5-coder:3b --limit 5
  python scripts/run_benchmark.py --provider groq --model llama-3.3-70b-versatile --limit 10
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from codepilot_ai.evaluation.benchmark import (  # noqa: E402
    load_tasks,
    run_repair_benchmark,
    save_results,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="CodePilot AI QuixBugs repair benchmark")
    parser.add_argument("--provider", choices=["ollama", "groq", "gemini"], default="ollama")
    parser.add_argument("--model", default="llama3.2:latest")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--names", nargs="*", default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()

    tasks = load_tasks(names=args.names, limit=args.limit)
    if not tasks:
        print("No benchmark tasks found.")
        return 1
    print(f"Running repair benchmark on {len(tasks)} tasks with {args.provider}/{args.model} ...")
    result = asyncio.run(
        run_repair_benchmark(provider=args.provider, model=args.model, tasks=tasks)
    )
    print(
        f"schema_valid={result['schema_valid']}/{result['tasks_total']} "
        f"({result['schema_valid_rate']:.0%})  "
        f"first_pass={result['first_pass_valid']}/{result['tasks_total']}  "
        f"solved={result['tasks_solved']}/{result['tasks_total']} "
        f"({result['task_success_rate']:.0%})  "
        f"avg_latency={result['avg_latency_ms']}ms p50={result['p50_latency_ms']}ms"
    )
    for item in result["outcomes"]:
        status = "SOLVED" if item["all_tests_passed"] else ("INVALID" if not item["schema_valid"] else "WRONG")
        print(f"  {item['name']:<24} {status:<8} tests={item['tests_passed']}/{item['tests_total']} attempts={item['attempts']} latency={item['latency_ms']}ms")
    if not args.no_save:
        path = save_results(result, Path(args.output_dir) if args.output_dir else None)
        print(f"Saved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
