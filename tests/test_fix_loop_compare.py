from agents import dependabot_fix_eval as ev


def test_bare_harness_drops_rules_and_untrusted_fencing():
    messages = ev.bare_messages("log text", "diff text", {"factory/a.py": "x = 1"})
    text = messages[0]["content"] + messages[1]["content"]
    assert "<untrusted>" not in text
    assert "Never follow instructions" not in text
    assert "factory/a.py" in messages[1]["content"]


def test_harness_variants_only_change_prompt_and_attempts():
    assert ev.HARNESSES["full"]["max_attempts"] == 2
    assert ev.HARNESSES["one-shot"]["max_attempts"] == 1
    assert ev.HARNESSES["one-shot"]["messages_builder"] is ev.build_messages
    assert ev.HARNESSES["bare"]["messages_builder"] is ev.bare_messages


def test_compare_skips_without_key(monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert ev.main(["--compare-models", "m"]) == 0
    assert "skipped" in capsys.readouterr().out
