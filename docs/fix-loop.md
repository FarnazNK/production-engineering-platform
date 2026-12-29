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
  access and `models: read`. A compromised package could change its output, so the write job
  validates the patch again from trusted code.
- **Human review.** The loop never merges. If the repository does not allow Actions to create pull
  requests, it pushes the branch and comments with the branch name instead.
- **Polling instead of `workflow_run`.** Runs started by Dependabot events get restricted tokens;
  a schedule runs as the repository and keeps one code path.
- **Free.** GitHub Models is included for public repositories, within its rate limits. Each run
  records cost as $0 along with tokens, attempts and model time.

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
`python -m agents.dependabot_fix_eval` (needs a token with `models: read`) or through the
**Fix loop eval** workflow.

## Turning it on or off

Set the repository variable `FIX_LOOP_ENABLED` to `true` to enable it; any other value stops it.
