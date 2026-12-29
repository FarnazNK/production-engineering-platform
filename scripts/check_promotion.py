"""Require production changes to match previously merged staging state."""
import argparse
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def image(text):
    return tuple(re.findall(r'(?m)^    (?:newName|digest): (.+)$', text))


def check(base: str, service: Path):
    if not re.fullmatch(r'[0-9a-f]{40}', base):
        raise SystemExit('Expected base commit SHA')
    root = Path(subprocess.check_output(
        ['git', 'rev-parse', '--show-toplevel'], cwd=service, text=True
    ).strip())

    def previous(path):
        relative = path.resolve().relative_to(root)
        return subprocess.check_output(['git', 'show', f'{base}:{relative}'], cwd=root, text=True)

    production = service / 'deploy/production/kustomization.yaml'
    proposed = image(production.read_text())
    if proposed == image(previous(production)):
        return
    staging = service / 'deploy/staging/kustomization.yaml'
    if len(proposed) != 2 or proposed != image(staging.read_text()) or proposed != image(previous(staging)):
        raise SystemExit('Production image must match previously merged staging desired state')
    print('Desired state matches; reviewer must verify staging deployment evidence.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base')
    parser.add_argument('--service-path', type=Path, default=ROOT)
    args = parser.parse_args()
    check(args.base, args.service_path)
