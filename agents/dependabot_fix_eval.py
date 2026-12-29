"""Score the Dependabot fix loop against recorded failure cases.

Each case is a tiny repository with a real upgrade break. A case passes when the
loop's fix makes the tests pass without removing tests or assertions.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from agents.dependabot_fix import (GEMINI_URL, ModelClient, Provider, build_messages,
                                   providers_from_env, repair)

CASES = Path(__file__).resolve().parent.parent / "evals" / "fix_loop"


def count_checks(root):
    tests = list(Path(root, "tests").glob("test_*.py"))
    text = "".join(p.read_text() for p in tests)
    return len(tests), text.count("def test_"), text.count("assert") + text.count("pytest.raises")


BARE_PROMPT = """Fix the failing tests. Reply with JSON only:
{"diagnosis": str, "confidence": "high"|"medium"|"low", "files": [{"path": str, "content": str}]}
where content is the complete new file."""


def bare_messages(log, diff, sources):
    """The same inputs with no rules, no <untrusted> fencing and no task framing."""
    shown = "\n\n".join(f"### {path}\n```\n{text}\n```" for path, text in sources.items())
    return [{"role": "system", "content": BARE_PROMPT},
            {"role": "user", "content": f"CI log:\n{log}\n\nDiff:\n{diff}\n\nFiles:\n{shown}"}]


# Harness variants for the comparison. Path and size guardrails and the test run stay on in all
# of them: they are how a case is scored.
HARNESSES = {
    "full": {"max_attempts": 2, "messages_builder": build_messages},
    "one-shot": {"max_attempts": 1, "messages_builder": build_messages},
    "bare": {"max_attempts": 1, "messages_builder": bare_messages},
}


def run_case(case, client, harness="full"):
    with tempfile.TemporaryDirectory() as root:
        for path, text in case["files"].items():
            Path(root, path).parent.mkdir(parents=True, exist_ok=True)
            Path(root, path).write_text(text)
        before = count_checks(root)
        command = f"{sys.executable} -m pytest -q -p no:cacheprovider tests"
        record = repair(root, 0, case["log"], case["diff"], client, command, **HARNESSES[harness])
        after = count_checks(root)
        passed = record.outcome == "verified" and after[0] >= before[0] and after[1] >= before[1] and after[2] >= before[2]
        return {"case": case["name"], "passed": passed, "outcome": record.outcome,
                "attempts": record.attempts, "model": record.model,
                "tokens": record.prompt_tokens + record.completion_tokens,
                "seconds": round(record.model_seconds, 1), "reason": record.reason, "events": record.events}


def report(results):
    passed = sum(r["passed"] for r in results)
    lines = [f"## Fix loop eval: {passed}/{len(results)} cases passed", "",
             "| Case | Passed | Outcome | Attempts | Model | Tokens | Model seconds |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    lines += [f"| {r['case']} | {'yes' if r['passed'] else 'no'} | {r['outcome']} | {r['attempts']} | "
              f"{r['model']} | {r['tokens']} | {r['seconds']} |" for r in results]
    for r in results:
        if not r["passed"] and r["reason"]:
            lines.append(f"\n- {r['case']}: {r['reason'][:300]}")
    lines += ["", "Cost: $0 (free-tier models only)."]
    return "\n".join(lines) + "\n"


def load_cases():
    return [json.loads(p.read_text()) for p in sorted(CASES.glob("*.json"))]


def compare(models, harnesses, out, env=os.environ):
    """Run every case for each model x harness pair on the Gemini free tier, one call at a time."""
    rows = []
    for model in models:
        client = ModelClient([Provider("gemini", GEMINI_URL, env["GEMINI_API_KEY"], model)],
                             retry_delays=(15, 45, 90))
        for harness in harnesses:
            for case in load_cases():
                result = run_case(case, client, harness)
                result.update(requested_model=model, harness=harness)
                rows.append(result)
                print(json.dumps({k: result[k] for k in ("requested_model", "harness", "case", "passed",
                                                          "outcome", "attempts", "tokens", "seconds")}))
    lines = ["## Model vs harness comparison", "",
             "| Model | Harness | Passed | Attempts | Tokens | Model seconds | Outcomes |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for model in models:
        for harness in harnesses:
            group = [r for r in rows if r["requested_model"] == model and r["harness"] == harness]
            outcomes = ", ".join(f"{r['case']}={r['outcome']}" for r in group)
            lines.append(f"| {model} | {harness} | {sum(r['passed'] for r in group)}/{len(group)} | "
                         f"{sum(r['attempts'] for r in group)} | {sum(r['tokens'] for r in group)} | "
                         f"{round(sum(r['seconds'] for r in group), 1)} | {outcomes} |")
    failures = [r for r in rows if not r["passed"]]
    for r in failures:
        lines.append(f"\n- {r['requested_model']} / {r['harness']} / {r['case']}: "
                     f"{(r['reason'] or '')[:200]} {' | '.join(r['events'])[:300]}")
    lines += ["", "Cost: $0 (Gemini API free tier)."]
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.json").write_text(json.dumps(rows, indent=2))
    (out / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="fix-loop-eval")
    parser.add_argument("--compare-models", default="",
                        help="comma-separated Gemini models; runs the model x harness comparison")
    parser.add_argument("--harnesses", default=",".join(HARNESSES))
    args = parser.parse_args(argv)
    if args.compare_models:
        if not os.environ.get("GEMINI_API_KEY"):
            print("::notice::Comparison skipped: no GEMINI_API_KEY secret is set.")
            return 0
        return compare([m.strip() for m in args.compare_models.split(",") if m.strip()],
                       [h.strip() for h in args.harnesses.split(",")], Path(args.out))
    providers = providers_from_env()
    if not providers:
        print("::notice::Fix loop eval skipped: no GEMINI_API_KEY secret is set.")
        return 0
    client = ModelClient(providers)
    results = [run_case(case, client) for case in load_cases()]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2))
    (out / "summary.md").write_text(report(results))
    print(report(results))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
