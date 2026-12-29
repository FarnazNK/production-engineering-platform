import json
import subprocess
import sys
import pytest
import yaml
from factory.cli import create_service


def test_scaffold(tmp_path):
    target = create_service("orders-api", "platform", tmp_path)
    assert (target / "Dockerfile").exists()
    assert json.loads((target / "catalog-info.json").read_text())["spec"]["owner"] == "platform"
    subprocess.run([sys.executable, "-m", "pytest", "-q", "test_main.py"], cwd=target, check=True)
    with pytest.raises(FileExistsError):
        create_service("orders-api", "platform", tmp_path)


@pytest.mark.parametrize("name", ["../escape", "A", "bad/name", "-bad", "a" * 64])
def test_invalid_name(tmp_path, name):
    with pytest.raises(ValueError):
        create_service(name, "platform", tmp_path)


def test_invalid_owner(tmp_path):
    with pytest.raises(ValueError):
        create_service("orders-api", "../escape", tmp_path)


@pytest.mark.parametrize("url", [
    "http://example.org:8081", "http://127.0.0.1:8081/path",
    "http://user@127.0.0.1:8081", "http://127.0.0.1", "https://127.0.0.1:8081",
])
def test_reject_nonlocal_registration(monkeypatch, url):
    from factory.cli import register

    monkeypatch.setenv("FACTORY_CONTROL_URL", url)
    with pytest.raises(ValueError, match="loopback"):
        register("demo", "platform")


def test_optional_registration(monkeypatch, tmp_path):
    from unittest.mock import Mock
    from factory.cli import main

    connection = Mock()
    connection.getresponse.return_value.status = 201
    connect = Mock(return_value=connection)
    monkeypatch.setattr("factory.cli.HTTPConnection", connect)
    monkeypatch.setenv("FACTORY_CONTROL_URL", "http://127.0.0.1:8081")
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "t" * 32)
    args = ["cli", "new-service", "local", "--owner", "platform", "--destination", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", args)
    main()
    connect.assert_not_called()
    args[2] = "demo"
    args.append("--register")
    main()
    connect.assert_called_once_with("127.0.0.1", 8081, timeout=5)
    method, path, body, headers = connection.request.call_args.args
    assert (method, path) == ("POST", "/api/v1/services")
    assert json.loads(body) == {"name": "demo", "owner": "platform"}
    assert headers["Authorization"] == "Bearer " + "t" * 32
    assert len(headers["Idempotency-Key"]) == 32


def test_registration_errors(monkeypatch):
    from unittest.mock import Mock
    from factory.cli import register

    connection = Mock()
    monkeypatch.setattr("factory.cli.HTTPConnection", Mock(return_value=connection))
    monkeypatch.setenv("FACTORY_CONTROL_URL", "http://[::1]:8081")
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "short")
    with pytest.raises(ValueError, match="TOKEN"):
        register("demo", "platform")
    monkeypatch.setenv("FACTORY_CONTROL_TOKEN", "t" * 32)
    connection.getresponse.return_value.status = 302
    with pytest.raises(ValueError, match="HTTP 302"):
        register("demo", "platform")
    connection.request.side_effect = ConnectionRefusedError
    with pytest.raises(ValueError, match="Cannot reach"):
        register("demo", "platform")


def test_generated_drain_window(tmp_path):
    service = create_service("demo-api", "platform", tmp_path)
    for path in ("production/rollout.yaml", "staging/deployment.yaml"):
        manifest = yaml.safe_load((service / "deploy" / path).read_text())
        container = manifest["spec"]["template"]["spec"]["containers"][0]
        probe = container["readinessProbe"]
        assert probe["timeoutSeconds"] == 1
        assert probe["failureThreshold"] == 2
        assert probe["periodSeconds"] == 2
        command = container["lifecycle"]["preStop"]["exec"]["command"]
        assert command[-1] == "kill -USR1 1 && sleep 10"
        assert probe["failureThreshold"] * probe["periodSeconds"] < 10


def test_generated_workflow_jobs(tmp_path):
    service = create_service("demo-api", "platform", tmp_path)
    workflow = (service / ".github/workflows/ci.yml").read_text()
    assert "sample" not in workflow
    for marker in ("# Begin platform", "# End platform", "Used by factory/cli.py"):
        assert marker not in workflow
    jobs = yaml.safe_load(workflow)["jobs"]
    assert set(jobs) == {"verify", "publish", "dry-run-publish"}
    assert "needs" not in jobs["verify"]
    assert jobs["publish"]["needs"] == "verify"
    dry_run = jobs["dry-run-publish"]
    assert dry_run["needs"] == "verify"
    assert dry_run["permissions"] == {"contents": "read"}
    assert dry_run["steps"] == jobs["publish"]["steps"][:-1]


@pytest.mark.parametrize("copies,problem", [(0, "Missing"), (2, "Duplicated")])
def test_invalid_workflow_marker(tmp_path, monkeypatch, copies, problem):
    from factory import cli

    path = ".github/workflows/ci.yml"
    workflow = (cli.ROOT / path).read_text()
    marker = "# End platform checks"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text(workflow.replace(marker, "\n".join([marker] * copies)))
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    with pytest.raises(ValueError, match=f"{problem} workflow marker: {marker}"):
        create_service("demo-api", "platform", tmp_path)
    assert not (tmp_path / "demo-api").exists()
