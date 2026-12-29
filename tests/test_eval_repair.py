import json
import sys
from pathlib import Path

import pytest

from agents import eval_repair as loop
from agents.dependabot_fix import LoopError


class ScriptedModel:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def complete(self, messages, record):
        self.calls.append([dict(m) for m in messages])
        record.model = "scripted"
        return self.replies.pop(0)


def edits(*items, diagnosis="fix"):
    return json.dumps({"diagnosis": diagnosis, "confidence": "high",
                       "edits": [{"path": p, "find": f, "replace": r} for p, f, r in items]})


def target(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "app" / "shape.py").write_text("def describe(short):\n    return {'short': short}\n")
    (tmp_path / "tests" / "test_shape.py").write_text(
        "import sys; sys.path.insert(0, '.')\nfrom app.shape import describe\n\n"
        "def test_says_if_caused():\n    assert describe('payroll')['caused'] is False\n")
    return {"editable": ["app/shape.py"], "context": ["tests/test_shape.py"], "tests_dir": "tests",
            "test_command": f"{sys.executable} -m pytest -q -p no:cacheprovider tests", "rules": ["Never add amounts."]}


FIND = "    return {'short': short}\n"
GOOD = "    return {'short': short, 'caused': False}\n"


def test_finvision_target_is_limited_to_one_agent_file():
    config = loop.load_target("finvision")
    assert config["editable"] == ["ai-service/app/way_out.py"]
    assert all(".github" not in path for path in config["editable"] + config["context"])
    with pytest.raises(LoopError):
        loop.load_target("../secrets")


def test_verified_edit_passes_the_failing_test(tmp_path):
    config = target(tmp_path)
    model = ScriptedModel(edits(("app/shape.py", FIND, GOOD)))
    record = loop.repair(tmp_path, config, model, "FAILED tests/test_shape.py::test_says_if_caused")
    assert record.outcome == "verified" and record.attempts == 1
    assert "'caused': False" in (tmp_path / "app" / "shape.py").read_text()
    system, user = model.calls[0]
    assert "Never add amounts." in system["content"]
    assert "Tests and eval cases (read-only)" in user["content"] and "<untrusted>" in user["content"]


def test_edits_to_tests_are_refused_and_files_restored(tmp_path):
    config = target(tmp_path)
    before = (tmp_path / "tests" / "test_shape.py").read_text()
    model = ScriptedModel(edits(("tests/test_shape.py", "is False", "is None")), edits(("app/shape.py", FIND, GOOD)))
    record = loop.repair(tmp_path, config, model, "FAILED")
    assert (tmp_path / "tests" / "test_shape.py").read_text() == before
    assert record.outcome == "verified" and record.attempts == 2
    assert "may not edit" in record.events[0]
    assert "rejected" in model.calls[1][-1]["content"]


def test_wrong_fix_gets_test_output_then_gives_up_restored(tmp_path):
    config = target(tmp_path)
    original = (tmp_path / "app" / "shape.py").read_text()
    bad = edits(("app/shape.py", FIND, "    return {'short': short, 'caused': True}\n"))
    model = ScriptedModel(bad, bad)
    record = loop.repair(tmp_path, config, model, "FAILED")
    assert record.outcome == "unverified" and record.attempts == 2
    assert (tmp_path / "app" / "shape.py").read_text() == original
    assert "The tests still fail" in model.calls[1][-1]["content"]
    assert "caused': True" in model.calls[1][-2]["content"]  # the model sees what it tried
    assert any("test output" in event for event in record.events) and any("edits" in event for event in record.events)


def test_find_text_must_occur_exactly_once():
    sources = {"a.py": "x = 1\nx = 1\n"}
    with pytest.raises(LoopError, match="2 times"):
        loop.parse_edits(edits(("a.py", "x = 1\n", "x = 2\n")), sources)
    with pytest.raises(LoopError, match="0 times"):
        loop.parse_edits(edits(("a.py", "y", "z")), sources)


def test_declines_without_editing(tmp_path):
    config = target(tmp_path)
    record = loop.repair(tmp_path, config, ScriptedModel(edits(diagnosis="unsafe")), "FAILED")
    assert record.outcome == "declined"


def test_main_reports_nothing_to_fix_when_tests_pass(tmp_path, monkeypatch):
    config = target(tmp_path)
    (tmp_path / "app" / "shape.py").write_text("def describe(short):\n" + GOOD)
    monkeypatch.setattr(loop, "load_target", lambda name: config)
    out = tmp_path / "out"
    assert loop.main(["--target", "x", "--root", str(tmp_path), "--out", str(out)]) == 0
    assert json.loads((out / "record.json").read_text())["outcome"] == "nothing-to-fix"
