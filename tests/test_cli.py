import json
import subprocess
import sys
import pytest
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
