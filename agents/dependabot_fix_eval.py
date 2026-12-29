"""Score the Dependabot fix loop against recorded failure cases.

Each case is a tiny repository with a real upgrade break. A case passes when the
loop's fix makes the tests pass without removing tests or assertions.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from agents.dependabot_fix import ModelClient, providers_from_env, repair

CASES = Path(__file__).resolve().parent.parent / "evals" / "fix_loop"


def count_checks(root):
    tests = list(Path(root, "tests").glob("test_*.py"))
    text = "".join(p.read_text() for p in tests)
    return len(tests), text.count("def test_"), text.count("assert") + text.count("pytest.raises")


def run_case(case, client):
    with tempfile.TemporaryDirectory() as root:
        for path, text in case["files"].items():
            Path(root, path).parent.mkdir(parents=True, exist_ok=True)
            Path(root, path).write_text(text)
        before = count_checks(root)
        command = f"{sys.executable} -m pytest -q -p no:cacheprovider tests"
        record = repair(root, 0, case["log"], case["diff"], client, command)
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="fix-loop-eval")
    args = parser.parse_args(argv)
    providers = providers_from_env()
    if not providers:
        print("::notice::Fix loop eval skipped: no GEMINI_API_KEY secret is set.")
        return 0
    client = ModelClient(providers)
    results = [run_case(json.loads(p.read_text()), client) for p in sorted(CASES.glob("*.json"))]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2))
    (out / "summary.md").write_text(report(results))
    print(report(results))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
