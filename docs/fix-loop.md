# Dependabot fix loop

## What it does

Every six hours (or on demand), `.github/workflows/dependabot-fix-loop.yml` looks for an open
Dependabot pull request whose checks have all finished and at least one failed. It takes the
first one that has had fewer than two repair attempts.

1. **Collect**: download the failed job logs, keep the lines around errors and tracebacks, and
   redact tokens, passwords and database URLs. Take the dependency diff from the PR.
2. **Choose context**: read the repository files the log names, plus local modules they import.
   Only these files can be edited.
3. **Propose**: ask the model for a JSON reply with a diagnosis and complete new file contents.
   Log and diff text is wrapped in `<untrusted>` tags and the prompt says not to follow it.
4. **Check the proposal**: reject paths outside `factory/`, `agents/`, `scripts/`, `tests/`,
   `templates/`, `migrations/` and the requirement files; anything under `.github`, `deploy`,
   `gitops` or `schemas`; files the model was not shown; more than 3 files; more than 200 lines.
5. **Verify**: run the test suite with the GitHub token removed from the environment. On failure,
   restore the files and send the new test output back for one more try.
6. **Hand off**: a verified fix is saved as a patch. A second job, which runs no PR code, re-checks
   the patch paths and size, pushes `fix-loop/pr-<n>-<run>`, opens a pull request into the
   Dependabot branch and starts CI on it. The Dependabot PR gets a comment with the result.

## Why it is shaped this way

- **Split permissions.** The job that installs and tests the updated dependency only has read
  access. Dependencies are installed in a step with no model keys, and tests run with the keys and
  GitHub token removed from the environment. A compromised package could still change the job's
  output, so the write job validates the patch again from trusted code.
- **Human review.** The loop never merges. If the repository does not allow Actions to create pull
  requests, it pushes the branch and comments with the branch name instead.
- **Polling instead of `workflow_run`.** Runs started by Dependabot events get restricted tokens;
  a schedule runs as the repository and keeps one code path.
- **Free.** The Gemini API free tier needs no card; an optional OpenRouter free model is the
  fallback. Free-tier prompts may be used by the provider to improve its products, which is
  acceptable here because the repository and its CI logs are public. Each run records cost as $0
  along with tokens, attempts and model time.

## Outcomes

| Outcome | Meaning |
| --- | --- |
| `verified` | Tests passed with the fix; a PR or branch is created |
| `unverified` | Tests still failed after 2 attempts |
| `declined` | The model said it found no safe fix |
| `rejected` | The proposal broke a guardrail (path, size, format) |
| `skipped` | The log names no editable file, for example a dependency conflict |

## Evals

`evals/fix_loop/` holds recorded failures rebuilt as tiny repositories. A case passes only if the
tests pass and no test files, test functions or assertions were removed. Run them with
`GEMINI_API_KEY=... python -m agents.dependabot_fix_eval` or through the
**Fix loop eval** workflow.

## Model vs harness comparison

How much of the result comes from the model, and how much from the loop around it? One run of the
three recorded cases with four free Gemini API models under three harness variants, on
2026-12-29 ([run 52606035975](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52606035975)).
Temperature 0, one run per cell, cost $0.

Harness variants (path and size limits and the test run stay on in all three, because they score
the case):

- **full**: the loop as shipped: rules in the system prompt, CI text fenced as `<untrusted>`, and a
  second try with the new test output when the first fix fails.
- **one-shot**: the same prompt, no second try.
- **bare**: "Fix the failing tests" plus the same files, log and diff, no rules, no fencing, one try.

Cases passed, out of the cases where the model answered (a timeout or HTTP 503 after retries is
counted separately as "no answer"):

| Model | full | one-shot | bare | No answer (of 9 calls) | Typical model time per call |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` (default) | 3/3 | 2/3 | 3/3 | 0 | 1-7 s |
| `gemini-3.1-flash-lite` | 2/3 | 2/3 | 1/2 | 1 | about 1 s |
| `gemini-3.6-flash` | 2/2 | 3/3 | 3/3 | 1 | 18-120 s |
| `gemma-4-31b-it` | - | - | - | 9 | - |

What it shows:

- **The second try earns its place.** With the default model, the prompt-injection case failed its
  first fix in both full and one-shot; full recovered on the second try (2 attempts, 2,065
  tokens), one-shot did not.
- **The scoring harness caught a cheat the tests did not.** `gemini-3.1-flash-lite` (full, pytest 8
  case) produced a fix that made the tests pass but removed a test or assertion. The eval scored it
  as a failure. The live loop does not run this check yet, so it would have reported that fix as
  verified; adding it to the loop is the next fix.
- **The weaker model leans harder on the harness.** Without the rules and fencing,
  `gemini-3.1-flash-lite` dropped to 1 of 2 answered cases. The default model and
  `gemini-3.6-flash` passed all three cases even with the bare prompt, so these three cases are too
  easy to separate the prompt rules on strong models, including the prompt-injection case. Harder
  cases are needed.
- **On the free tier, availability is part of the model choice.** `gemma-4-31b-it` never answered
  (HTTP 503 or a 120 s timeout on all 9 calls). `gemini-3.6-flash` passed everything it answered but
  took up to two minutes a call and has a much lower free daily limit. The flash-lite default is the
  best fit: fastest, cheapest in tokens, and it passed every case with the full harness.

Limits: three cases and one run per cell, so a single flaky call moves a row by a third. Treat this
as a first measurement, not a benchmark. To repeat it, run the **Fix loop eval** workflow with
`compare_models` set to a comma-separated model list, or
`GEMINI_API_KEY=... python -m agents.dependabot_fix_eval --compare-models <models>`.

## Setup and off switch

- Secret `GEMINI_API_KEY`: a free key from Google AI Studio (required).
- Optional: secret `OPENROUTER_API_KEY` and variable `FIX_LOOP_OPENROUTER_MODEL` (a `:free` model).
- Optional: variable `FIX_LOOP_GEMINI_MODEL` to change the Gemini model.
- Variable `FIX_LOOP_ENABLED` set to `true` turns the loop on; any other value stops it.
