"""Generate local service files without remote side effects."""
import argparse
import json
import re
from pathlib import Path

NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")


def create_service(name: str, owner: str, destination: Path) -> Path:
    if not NAME.fullmatch(name) or len(name) > 63:
        raise ValueError("Use a lowercase DNS-style service name of at most 63 characters")
    if not NAME.fullmatch(owner) or len(owner) > 63:
        raise ValueError("Use a lowercase DNS-style owner name of at most 63 characters")
    target = destination / name
    target.mkdir(parents=True, exist_ok=False)
    files = {
        "main.py": 'from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get("/healthz")\ndef health():\n    return {"status": "ok"}\n',
        "test_main.py": 'from fastapi.testclient import TestClient\nfrom main import app\n\ndef test_health():\n    assert TestClient(app).get("/healthz").json() == {"status": "ok"}\n',
        "requirements.txt": "fastapi==0.165.2\nstarlette==1.10.0\nuvicorn==0.48.0\n",
        "requirements-dev.txt": "-r requirements.txt\npytest==9.0.2\nhttpx==0.28.1\n",
        "Dockerfile": 'FROM python:3.13-alpine\nWORKDIR /app\nENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\nCOPY requirements.txt .\nRUN apk upgrade --no-cache && pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip setuptools wheel\nCOPY main.py .\nUSER 65532:65532\nEXPOSE 8080\nCMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers"]\n',
        "catalog-info.json": json.dumps({"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": name}, "spec": {"type": "service", "lifecycle": "experimental", "owner": owner}}, indent=2) + "\n",
        ".gitignore": ".venv/\n__pycache__/\n.env\n.env.*\n",
        "README.md": f"# {name}\n\nOwner: {owner}\n\nInstall requirements-dev.txt, run python -m pytest, then uvicorn main:app.\nAdd reviewed CI and deployment configuration before release.\n",
    }
    for path, content in files.items():
        with (target / path).open("x", encoding="utf-8") as stream:
            stream.write(content)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scaffold = commands.add_parser("new-service", help="Generate a local Python service")
    scaffold.add_argument("name")
    scaffold.add_argument("--owner", required=True)
    scaffold.add_argument("--destination", type=Path, default=Path("services"))
    args = parser.parse_args()
    try:
        print(create_service(args.name, args.owner, args.destination))
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
