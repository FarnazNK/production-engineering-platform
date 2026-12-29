"""Generate a standalone service and optionally register it on loopback."""
import argparse
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")


def register(name: str, owner: str) -> None:
    url = urlsplit(os.getenv("FACTORY_CONTROL_URL", ""))
    token = os.getenv("FACTORY_CONTROL_TOKEN", "")
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1")
            or url.username is not None or url.password is not None or not url.port
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Set FACTORY_CONTROL_URL to a loopback HTTP URL with explicit port")
    if len(token) < 32 or not token.isascii() or not token.isprintable():
        raise ValueError("Set FACTORY_CONTROL_TOKEN to a valid control-plane token")
    # Direct connections ignore proxy settings and never follow redirects.
    connection = HTTPConnection(url.hostname, url.port, timeout=5)
    headers = {
        "Authorization": "Bearer " + token,
        "Idempotency-Key": uuid4().hex,
        "Content-Type": "application/json",
    }
    try:
        body = json.dumps({"name": name, "owner": owner})
        connection.request("POST", "/api/v1/services", body, headers)
        status = connection.getresponse().status
        if status != 201:
            raise ValueError(f"Control plane rejected registration (HTTP {status})")
    except (OSError, HTTPException):
        raise ValueError("Cannot reach the control plane at FACTORY_CONTROL_URL") from None
    finally:
        connection.close()


def workflow(name: str) -> str:
    text = (ROOT / ".github/workflows/ci.yml").read_text()
    sections = {
        "sample": "",
        "dependency": "    needs: &release-gates verify\n",
        "checks": "      - run: python -m pip check\n      - run: python -m pytest -q\n",
    }
    lines = text.splitlines(keepends=True)
    markers = [line.strip() for line in lines]
    for section, replacement in sections.items():
        start = f"# Begin platform {section}"
        end = f"# End platform {section}"
        for marker in (start, end):
            count = markers.count(marker)
            if count != 1:
                problem = "Missing" if count == 0 else "Duplicated"
                raise ValueError(f"{problem} workflow marker: {marker}")
        first, last = markers.index(start), markers.index(end)
        if first >= last:
            raise ValueError(f"Expected {start} before {end}")
        lines[first:last + 1] = [replacement] + [""] * (last - first)
    text = "".join(lines)
    return text.replace("reference-api", name)


def manifests(target: Path, name: str):
    # Leave room for the environment suffix in a 63-character namespace.
    prefix = name
    if len(name) > 52:
        prefix = name[:41] + "-" + sha256(name.encode()).hexdigest()[:10]
    replacements = {
        "factory-production": prefix + "-production",
        "factory-staging": prefix + "-staging",
        "canary-health": name + "-health",
        "factory-reference-api": "factory-" + name,
        "reference-api": json.dumps(name),  # Quote YAML booleans such as "yes".
    }
    tokens = re.compile("|".join(replacements))
    for folder in ("base", "staging", "production"):
        directory = Path("deploy") / folder
        (target / directory).mkdir(parents=True)
        for path in (ROOT / directory).glob("*.yaml"):
            text = tokens.sub(lambda match: replacements[match.group()], path.read_text())
            if path.name == "kustomization.yaml":
                text = re.sub(r"(?m)^    newName: .+$", f"    newName: ghcr.io/example/{name}", text)
                text = re.sub(r"(?m)^    digest: .+$", "    digest: sha256:" + "0" * 64, text)
            (target / directory / path.name).write_text(text)


def create_service(name: str, owner: str, destination: Path) -> Path:
    for field, value in (("service", name), ("owner", owner)):
        if not NAME.fullmatch(value) or len(value) > 63:
            raise ValueError(f"Use a lowercase DNS-style {field} name of at most 63 characters")
    pipeline = workflow(name)
    target = destination / name
    target.mkdir(parents=True, exist_ok=False)
    catalog = {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": "Component",
        "metadata": {"name": name},
        "spec": {"type": "service", "lifecycle": "experimental", "owner": owner},
    }
    templates = ROOT / "templates/service"
    readme = (templates / "README.md").read_text()
    development = (templates / "requirements-dev.txt").read_text()
    api = (ROOT / "factory/api.py").read_text()
    tests = (ROOT / "tests/test_api.py").read_text()
    dockerfile = (ROOT / "Dockerfile").read_text()
    files = {
        "main.py": api.replace("Production Engineering Platform", name),
        "test_main.py": tests.replace("from factory.api", "from main"),
        "requirements.txt": (ROOT / "requirements.txt").read_text(),
        "requirements-dev.txt": development.replace("../../requirements.txt", "requirements.txt"),
        "Dockerfile": dockerfile.replace(
            "COPY factory ./factory", "COPY main.py ."
        ).replace("factory.api:app", "main:app"),
        ".dockerignore": "**\n!main.py\n!requirements.txt\n",
        "catalog-info.json": json.dumps(catalog, indent=2) + "\n",
        "README.md": readme.replace("SERVICE_NAME", name).replace("SERVICE_OWNER", owner),
        ".github/workflows/ci.yml": pipeline,
    }
    for path, content in files.items():
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        (target / path).write_text(content, encoding="utf-8")
    for path in (".gitignore", "scripts/promote.py", "scripts/check_promotion.py",
                 "schemas/spdx-schema.json", "schemas/spdx.sha256",
                 ".github/actions/verify-image/action.yml"):
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, target / path)
    manifests(target, name)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scaffold = commands.add_parser("new-service", help="Generate a local Python service")
    scaffold.add_argument("name")
    scaffold.add_argument("--owner", required=True)
    scaffold.add_argument("--destination", type=Path, default=Path("services"))
    scaffold.add_argument("--register", action="store_true")
    args = parser.parse_args()
    try:
        print(create_service(args.name, args.owner, args.destination))
        if args.register:
            register(args.name, args.owner)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
