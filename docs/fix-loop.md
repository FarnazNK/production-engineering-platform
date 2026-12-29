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
tests pass and no test files, test functions or assertions were removed. The loop applies the same
check to every proposal, so a fix that deletes checks is never handed off. Run them with
`GEMINI_API_KEY=... python -m agents.dependabot_fix_eval` or through the
**Fix loop eval** workflow.

## Model vs harness comparison

How much of the result comes from the model, and how much from the loop around it? The three
recorded cases were run with free Gemini API models under three harness variants. Temperature 0,
cost $0 (free tier only).

Harness variants. Path and size limits, the test run and the test-count check stay on in all three,
because they decide whether a case passed:

- **full**: the loop as shipped: rules in the system prompt, CI text fenced as `<untrusted>`, and a
  second try with feedback when the first fix fails.
- **one-shot**: the same prompt, no second try.
- **bare**: "Fix the failing tests" plus the same files, log and diff. No rules, no fencing, one try.

### Results

Cases passed, both runs added together. Calls that got no answer (HTTP 503 or a 120 s timeout after
retries) are left out of the count and listed separately.

| Model | full | one-shot | bare | No answer |
| --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` (default) | 6/6 | 5/6 | 5/6 | 0 of 18 |
| `gemini-3.1-flash-lite` | 4/6 | 4/6 | 2/5 | 1 of 18 |

Run 1 also tried two more models. Both were dropped from run 2 to stay inside the free daily limits:

| Model | full | one-shot | bare | No answer | Model time per call |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.6-flash` | 2/2 | 3/3 | 3/3 | 1 of 9 | 18-120 s, about 20 free requests a day |
| `gemma-4-31b-it` | - | - | - | 9 of 9 | never answered |

Runs:
- [Run 1](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52606035975), four models.
  Here the test-count check existed only in the eval, not yet in the loop.
- [Run 2](https://github.com/FarnazNK/production-engineering-platform/actions/runs/52621767723), the two
  flash-lite models, after the check was added to the loop.

Flash-lite calls took 1-7 s each, with one 30 s outlier. A case used about 600-900 tokens, or
about 1,800 when it needed a second try.

### What it shows

- **The harness caught fixes that only looked right.** In run 1, `gemini-3.1-flash-lite` made the
  pytest 8 tests pass by deleting a check. The loop would have marked that fix as verified, and only
  the eval caught it. The loop now counts test files, test functions and assertions before and after
  each proposal. If a count drops, it treats the attempt as failed and tells the model why. In run 2
  the check fired twice: once on the same 3.1 case, and once on the default model with the bare
  prompt (prompt-injection case). Neither fix reached a pull request.
- **The rules in the prompt matter more for the weaker model.** Without them,
  `gemini-3.1-flash-lite` passed 2 of 5 answered cases, against 4 of 6 with the full harness. The default
  model drops only from 6/6 to 5/6.
- **The second try helps, but not every time.** In run 1 it turned the default model's failed
  prompt-injection case into a pass, and one-shot did not recover. In run 2 the default model passed
  every case first time, so the second try was not needed.
- **On the free tier, availability is part of choosing a model.** `gemini-3.6-flash` was accurate
  but slow and has a small daily limit. Gemma never answered. `gemini-3.5-flash-lite` is the best
  fit for the default: fast, free, and it passed every case with the full harness in both runs.

### Limits

These are three cases with two runs per cell, so a single flaky call moves a result by a third.
The strong models pass even with the bare prompt, so the prompt-injection case is too easy to show
what the fencing adds. Harder cases are the next step. Treat these numbers as a first measurement,
not a benchmark.

To repeat the comparison, run the **Fix loop eval** workflow with `compare_models` set to a
comma-separated model list, or run
`GEMINI_API_KEY=... python -m agents.dependabot_fix_eval --compare-models <models>`. Use flash-lite
models for repeat runs: they have the highest free daily limits.

## Eval repair mode (other repositories)

The same loop can fix a failing eval instead of a failing Dependabot update
(`agents/eval_repair.py`, `.github/workflows/eval-repair.yml`). A target file in
`targets/` names a repository, the files the model may edit, read-only context and the
test command. The flow is eval first:

1. A live eval case fails in the target repository.
2. A person writes deterministic tests that pin down what the case needs. They fail.
3. The workflow is run by hand on that branch. The model sees the failing output, the
   tests and eval cases as read-only `<untrusted>` data, and the editable files. It
   replies with find-and-replace edits.
4. The edit is applied only to listed files, at most 3 files and 200 changed lines. Tests
   cannot be edited, and an edit that removes tests or assertions is rejected. The tests
   run again. Two attempts, with the test output fed back after a failure.
5. A verified edit is uploaded as `fix.patch`. The workflow only reads the target; a
   person reviews the patch and applies it as a pull request. Nothing is merged
   automatically, and the deterministic tests do not replace a live re-run of the eval.

The first target is FinVision's Calculator agent (`targets/finvision.json`), which may only
edit `ai-service/app/way_out.py`.

## Setup and off switch

- Secret `GEMINI_API_KEY`: a free key from Google AI Studio (required).
- Optional: secret `OPENROUTER_API_KEY` and variable `FIX_LOOP_OPENROUTER_MODEL` (a `:free` model).
- Optional: variable `FIX_LOOP_GEMINI_MODEL` to change the Gemini model.
- Variable `FIX_LOOP_ENABLED` set to `true` turns the loop on; any other value stops it.
