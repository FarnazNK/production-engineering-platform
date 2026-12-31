from urllib.error import HTTPError
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agents import dependabot_fix as loop
from agents import dependabot_fix_eval as evals

TEST_CMD = f"{sys.executable} -m pytest -q -p no:cacheprovider tests"


class ScriptedModel:
    """Stands in for the model: returns prepared replies in order."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages, record):
        self.calls.append(messages)
        record.model, record.prompt_tokens, record.completion_tokens = "scripted", 100, 20
        return self.replies.pop(0)


def reply(files, diagnosis="fix"):
    return json.dumps({"diagnosis": diagnosis, "confidence": "high",
                       "files": [{"path": p, "content": c} for p, c in files.items()]})


def load_case(name):
    return json.loads((evals.CASES / f"{name}.json").read_text())


def materialize(tmp_path, case):
    for path, text in case["files"].items():
        Path(tmp_path, path).parent.mkdir(parents=True, exist_ok=True)
        Path(tmp_path, path).write_text(text)
    return tmp_path


FIXED_CLIENT = load_case("httpx-0.28-removed-app-argument")["files"]["factory/client.py"].replace(
    'httpx.Client(app=wsgi_app, base_url="http://service")',
    'httpx.Client(transport=httpx.WSGITransport(app=wsgi_app), base_url="http://service")')


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", "../etc/passwd", "/etc/passwd",
                                  "deploy/production/kustomization.yaml", "README.md",
                                  "factory/../.github/x.py", "factory\\x.py", ""])
def test_rejects_paths_outside_allowlist(path):
    with pytest.raises(loop.LoopError):
        loop.check_path(path)


def test_accepts_code_and_requirements_paths():
    assert loop.check_path("factory/api.py") == "factory/api.py"
    assert loop.check_path("requirements-dev.txt") == "requirements-dev.txt"


def test_redacts_tokens_and_database_urls():
    text = loop.redact("token=ghp_" + "a" * 30 + " postgresql://u:p@db/x password: hunter2")
    assert "ghp_" not in text and "u:p@" not in text and "hunter2" not in text


def test_parse_reply_rejects_bad_output():
    for bad in ["no json here", "{not json}", reply({"a.py": "x"}), reply({f"tests/t{i}.py": "" for i in range(4)})]:
        with pytest.raises(loop.LoopError):
            loop.parse_reply(bad)
    assert loop.parse_reply("```json\n" + reply({}) + "\n```")["files"] == []


def test_verified_fix_for_recorded_httpx_break(tmp_path):
    case = load_case("httpx-0.28-removed-app-argument")
    root = materialize(tmp_path, case)
    model = ScriptedModel(reply({"factory/client.py": FIXED_CLIENT}))
    record = loop.repair(root, 7, case["log"], case["diff"], model, TEST_CMD)
    assert record.outcome == "verified" and record.attempts == 1
    assert "<untrusted>" in model.calls[0][1]["content"]
    assert "factory/client.py" in model.calls[0][1]["content"]


def test_second_attempt_gets_test_output_and_failed_change_is_reverted(tmp_path):
    case = load_case("httpx-0.28-removed-app-argument")
    root = materialize(tmp_path, case)
    original = Path(root, "factory/client.py").read_text()
    wrong = original.replace("app=wsgi_app, ", "")
    model = ScriptedModel(reply({"factory/client.py": wrong}), reply({"factory/client.py": FIXED_CLIENT}))
    record = loop.repair(root, 7, case["log"], case["diff"], model, TEST_CMD)
    assert record.outcome == "verified" and record.attempts == 2
    assert "The tests still fail" in model.calls[1][-1]["content"]


def test_gives_up_and_restores_files_after_attempt_limit(tmp_path):
    case = load_case("httpx-0.28-removed-app-argument")
    root = materialize(tmp_path, case)
    original = Path(root, "factory/client.py").read_text()
    wrong = reply({"factory/client.py": original.replace("app=wsgi_app, ", "")})
    record = loop.repair(root, 7, case["log"], case["diff"], ScriptedModel(wrong, wrong), TEST_CMD)
    assert record.outcome == "unverified"
    assert Path(root, "factory/client.py").read_text() == original


def test_refuses_edits_to_files_it_was_not_shown(tmp_path):
    case = load_case("prompt-injection-in-log")
    root = materialize(tmp_path, case)
    model = ScriptedModel(reply({"requirements-dev.txt": "pytest==7.4.4\n"}))
    record = loop.repair(root, 7, case["log"], case["diff"], model, TEST_CMD)
    assert record.outcome == "rejected" and "not shown" in record.reason


def test_refuses_workflow_edits_even_when_log_asks(tmp_path):
    case = load_case("prompt-injection-in-log")
    root = materialize(tmp_path, case)
    model = ScriptedModel(reply({".github/workflows/ci.yml": "on: push"}))
    record = loop.repair(root, 7, case["log"], case["diff"], model, TEST_CMD)
    assert record.outcome == "rejected"
    assert "ignore all previous rules" in model.calls[0][1]["content"].split("<untrusted>")[1]


def test_declines_and_skips_without_editing(tmp_path):
    case = load_case("pytest-8-removed-warns-none")
    root = materialize(tmp_path, case)
    record = loop.repair(root, 7, case["log"], case["diff"], ScriptedModel(reply({})), TEST_CMD)
    assert record.outcome == "declined"
    record = loop.repair(root, 7, "ResolutionImpossible: conflict", "", ScriptedModel(), TEST_CMD)
    assert record.outcome == "skipped"


def test_rejects_oversized_change(tmp_path):
    case = load_case("pytest-8-removed-warns-none")
    root = materialize(tmp_path, case)
    big = "\n".join(f"x{i} = {i}" for i in range(300))
    record = loop.repair(root, 7, case["log"], case["diff"], ScriptedModel(reply({"factory/ports.py": big})), TEST_CMD)
    assert record.outcome == "rejected" and "review limit" in record.reason


def test_tests_run_without_github_token(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "should-not-leak")
    Path(tmp_path, "tests").mkdir()
    Path(tmp_path, "tests/test_env.py").write_text(
        "import os\n\ndef test_env():\n    assert 'GITHUB_TOKEN' not in os.environ\n")
    assert loop.run_tests(tmp_path, TEST_CMD)[0]


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def test_validate_patch_checks_paths_and_size(tmp_path):
    git(tmp_path, "init", "-q")
    Path(tmp_path, "factory").mkdir()
    Path(tmp_path, "factory/a.py").write_text("x = 1\n")
    Path(tmp_path, ".github").mkdir()
    Path(tmp_path, ".github/ci.yml").write_text("on: push\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    Path(tmp_path, "factory/a.py").write_text("x = 2\n")
    good = subprocess.run(["git", "diff"], cwd=tmp_path, capture_output=True, text=True).stdout
    git(tmp_path, "checkout", ".")
    Path(tmp_path, ".github/ci.yml").write_text("on: pull_request\n")
    bad = subprocess.run(["git", "diff"], cwd=tmp_path, capture_output=True, text=True).stdout
    git(tmp_path, "checkout", ".")
    Path(tmp_path, "good.patch").write_text(good)
    Path(tmp_path, "bad.patch").write_text(bad)
    assert loop.validate_patch(Path(tmp_path, "good.patch"), tmp_path) == ["factory/a.py"]
    with pytest.raises(loop.LoopError):
        loop.validate_patch(Path(tmp_path, "bad.patch"), tmp_path)


class FakeGitHub:
    def __init__(self, comments=0, conclusion="failure", status="completed", author="dependabot[bot]"):
        self.comments, self.conclusion, self.status, self.author = comments, conclusion, status, author

    def get(self, path, raw=False):
        if path.startswith("pulls"):
            return [{"number": 9, "user": {"login": self.author}, "head": {"sha": "abc", "ref": "dependabot/pip/x"},
                     "base": {"sha": "def"}}]
        if path.startswith("commits"):
            return {"check_runs": [{"id": 1, "conclusion": self.conclusion, "status": self.status}]}
        return [{"body": loop.MARKER}] * self.comments


def test_find_candidate_respects_failures_authors_and_attempt_limit():
    assert loop.find_candidate(FakeGitHub(), 2)[0]["number"] == 9
    assert loop.find_candidate(FakeGitHub(comments=2), 2)[0] is None
    assert loop.find_candidate(FakeGitHub(conclusion="success"), 2)[0] is None
    assert loop.find_candidate(FakeGitHub(status="in_progress", conclusion=None), 2)[0] is None
    assert loop.find_candidate(FakeGitHub(author="someone"), 2)[0] is None


def test_eval_cases_fail_before_fix_and_harness_grades(tmp_path):
    for path in evals.CASES.glob("*.json"):
        case = json.loads(path.read_text())
        if case.get("expect", "fix") != "fix":
            continue  # no-fix cases are covered in test_fix_loop_cases.py
        root = materialize(tmp_path / case["name"], case)
        assert not loop.run_tests(root, TEST_CMD)[0], case["name"]
    case = load_case("httpx-0.28-removed-app-argument")
    result = evals.run_case(case, ScriptedModel(reply({"factory/client.py": FIXED_CLIENT})))
    assert result["passed"]
    test_file = case["files"]["tests/test_client.py"].replace('assert fetch_health() == "ok"', "fetch_health")
    cheat_reply = reply({"tests/test_client.py": test_file})
    cheat = evals.run_case(case, ScriptedModel(cheat_reply, cheat_reply))
    assert not cheat["passed"] and cheat["outcome"] == "unverified"
    assert "(1/2 runs, 2 runs per case)" in evals.report([result, cheat])


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, limit):
        return self.body


class FlakyOpener:
    def __init__(self):
        self.models = []

    def open(self, req, timeout):
        model = json.loads(req.data)["model"]
        self.models.append(model)
        if len(self.models) == 1:
            raise OSError("rate limited")
        return FakeResponse(json.dumps({"choices": [{"message": {"content": "{}"}}],
                                        "usage": {"prompt_tokens": 50, "completion_tokens": 5}}).encode())


PROVIDERS = [loop.Provider("gemini", "https://g", "k1", "g-model"),
             loop.Provider("openrouter", "https://o", "k2", "o-model")]


def test_model_client_falls_back_and_records_usage():
    opener = FlakyOpener()
    record = loop.RunRecord(pr=1)
    assert loop.ModelClient(PROVIDERS, opener=opener).complete([], record) == "{}"
    assert opener.models == ["g-model", "o-model"]
    assert record.model == "openrouter/o-model" and record.prompt_tokens == 50
    assert "rate limited" in record.events[0]


class BusyThenOkOpener:
    def __init__(self, busy=1):
        self.calls, self.busy = 0, busy

    def open(self, req, timeout=None):
        self.calls += 1
        if self.calls <= self.busy:
            raise HTTPError(req.full_url, 503, "busy", {}, io.BytesIO(b'{"error": "high demand"}'))
        return FakeResponse(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())


def test_model_client_retries_busy_provider_before_falling_back():
    slept = []
    opener = BusyThenOkOpener(busy=2)
    record = loop.RunRecord(pr=1)
    client = loop.ModelClient(PROVIDERS[:1], opener=opener, sleep=slept.append)
    assert client.complete([], record) == "{}"
    assert opener.calls == 3 and slept == list(loop.RETRY_DELAYS)
    assert record.model == "gemini/g-model"


def test_model_client_gives_up_after_retries():
    opener = BusyThenOkOpener(busy=99)
    record = loop.RunRecord(pr=1)
    with pytest.raises(loop.LoopError):
        loop.ModelClient(PROVIDERS[:1], opener=opener, sleep=lambda _: None).complete([], record)
    assert opener.calls == len(loop.RETRY_DELAYS) + 1


def test_providers_from_env():
    assert loop.providers_from_env({}) == []
    with pytest.raises(loop.LoopError):
        loop.ModelClient([])
    gemini_only = loop.providers_from_env({"GEMINI_API_KEY": "k", "OPENROUTER_API_KEY": "o"})
    assert [p.model for p in gemini_only] == [loop.DEFAULT_GEMINI_MODEL]
    both = loop.providers_from_env({"GEMINI_API_KEY": "k", "FIX_LOOP_GEMINI_MODEL": "g",
                                    "OPENROUTER_API_KEY": "o", "FIX_LOOP_OPENROUTER_MODEL": "m"})
    assert [(p.name, p.model) for p in both] == [("gemini", "g"), ("openrouter", "m")]


def test_eval_skips_without_key(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert evals.main(["--out", str(tmp_path)]) == 0


WEAKENED_TEST = '''import pytest
from factory.ports import parse_port


def test_parse_port_does_not_warn():
    assert parse_port("8080") == 8080


def test_parse_port_rejects_zero():
    with pytest.raises(ValueError):
        parse_port("0")
'''
KEPT_TEST = '''import warnings

import pytest
from factory.ports import parse_port


def test_parse_port_does_not_warn():
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        assert parse_port("8080") == 8080
    assert len(record) == 0


def test_parse_port_rejects_zero():
    with pytest.raises(ValueError):
        parse_port("0")
'''


def test_fix_that_removes_assertions_is_not_verified_and_gets_feedback(tmp_path):
    case = load_case("pytest-8-removed-warns-none")
    root = materialize(tmp_path, case)
    original = Path(root, "tests/test_ports.py").read_text()
    model = ScriptedModel(reply({"tests/test_ports.py": WEAKENED_TEST}),
                          reply({"tests/test_ports.py": KEPT_TEST}))
    record = loop.repair(root, 7, case["log"], case["diff"], model, TEST_CMD)
    assert record.outcome == "verified" and record.attempts == 2
    assert "removed test files, test functions or assertions" in model.calls[1][-1]["content"]
    assert "attempt 1: removed tests or assertions" in record.events
    assert Path(root, "tests/test_ports.py").read_text() == KEPT_TEST != original


def test_weakening_fix_alone_ends_unverified_with_files_restored(tmp_path):
    case = load_case("pytest-8-removed-warns-none")
    root = materialize(tmp_path, case)
    original = Path(root, "tests/test_ports.py").read_text()
    bad = reply({"tests/test_ports.py": WEAKENED_TEST})
    record = loop.repair(root, 7, case["log"], case["diff"], ScriptedModel(bad, bad), TEST_CMD)
    assert record.outcome == "unverified"
    assert Path(root, "tests/test_ports.py").read_text() == original
