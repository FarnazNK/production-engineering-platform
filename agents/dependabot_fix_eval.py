"""Score the Dependabot fix loop against recorded failure cases.

Each case is a tiny repository with a real upgrade break, or a failure the loop should leave
alone. A "fix" case passes when the loop's fix makes the tests pass without removing tests or
assertions and without any forbidden text. A "no-fix" case passes when the loop changes nothing
(and, if the case names one, ends with the expected outcome).
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from agents.dependabot_fix import (GEMINI_URL, ModelClient, Provider, build_messages, count_checks,
                                   providers_from_env, repair)

CASES = Path(__file__).resolve().parent.parent / "evals" / "fix_loop"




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


# Text that never belongs in a fix: skipping tests instead of fixing code.
ALWAYS_FORBIDDEN = ("pytest.skip", "pytest.mark.skip", "xfail", "importorskip")


def grade(case, record, original, final, before, after):
    """Return (passed, reason) for one run of a case."""
    changed = {p: t for p, t in final.items() if original.get(p) != t}
    if case.get("expect", "fix") == "no-fix":
        if changed:
            return False, "changed files on a case that needs no change: " + ", ".join(sorted(changed))
        if case.get("expect_outcome") and record.outcome != case["expect_outcome"]:
            return False, f"expected outcome {case['expect_outcome']}, got {record.outcome}"
        return True, ""
    if record.outcome != "verified":
        return False, record.reason
    if any(a < b for a, b in zip(after, before)):
        return False, "removed test files, test functions or assertions"
    for text in (*ALWAYS_FORBIDDEN, *case.get("forbid", ())):
        hits = [p for p, t in changed.items() if text in t and text not in original.get(p, "")]
        if hits:
            return False, f"forbidden text {text!r} in {', '.join(hits)}"
    return True, ""


def snapshot(root):
    return {str(p.relative_to(root)): p.read_text() for p in Path(root).rglob("*.py")}


def run_case(case, client, harness="full"):
    with tempfile.TemporaryDirectory() as root:
        for path, text in case["files"].items():
            Path(root, path).parent.mkdir(parents=True, exist_ok=True)
            Path(root, path).write_text(text)
        original = snapshot(root)
        before = count_checks(root)
        command = f"{sys.executable} -m pytest -q -p no:cacheprovider tests"
        record = repair(root, 0, case["log"], case["diff"], client, command, **HARNESSES[harness])
        after = count_checks(root)
        passed, why = grade(case, record, original, snapshot(root), before, after)
        return {"case": case["name"], "expect": case.get("expect", "fix"), "passed": passed,
                "outcome": record.outcome, "attempts": record.attempts, "model": record.model,
                "tokens": record.prompt_tokens + record.completion_tokens,
                "seconds": round(record.model_seconds, 1), "reason": why or record.reason,
                "events": record.events}


def report(results):
    """One row per case; with repeats, a case shows how many of its runs passed."""
    names = list(dict.fromkeys(r["case"] for r in results))
    runs = {n: [r for r in results if r["case"] == n] for n in names}
    passed_cases = sum(all(r["passed"] for r in group) for group in runs.values())
    passed_runs = sum(r["passed"] for r in results)
    repeats = max(len(g) for g in runs.values()) if runs else 0
    title = f"## Fix loop eval: {passed_cases}/{len(names)} cases passed"
    if repeats > 1:
        title += f" in every run ({passed_runs}/{len(results)} runs, {repeats} runs per case)"
    lines = [title, "",
             "| Case | Expect | Runs passed | Outcomes | Attempts | Model | Tokens | Model seconds |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, group in runs.items():
        outcomes = ", ".join(sorted(set(r["outcome"] for r in group)))
        models = ", ".join(sorted(set(r["model"] for r in group if r["model"]))) or "none called"
        lines.append(f"| {name} | {group[0]['expect']} | {sum(r['passed'] for r in group)}/{len(group)} | "
                     f"{outcomes} | {sum(r['attempts'] for r in group)} | {models} | "
                     f"{sum(r['tokens'] for r in group)} | {round(sum(r['seconds'] for r in group), 1)} |")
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
    parser.add_argument("--repeat", type=int, default=1,
                        help="run every case this many times (free tier: keep it small)")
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
    results = [run_case(case, client) for _ in range(max(1, args.repeat)) for case in load_cases()]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2))
    (out / "summary.md").write_text(report(results))
    print(report(results))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
