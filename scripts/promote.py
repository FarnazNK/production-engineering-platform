"""Update local desired state without credentials or network calls."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
IMAGE = re.compile(r'ghcr\.io/[a-z0-9][a-z0-9._/-]*[a-z0-9]@sha256:[0-9a-f]{64}\Z')


def promote(root: Path, environment: str, image: str) -> None:
    if environment not in ('staging', 'production') or not IMAGE.fullmatch(image):
        raise ValueError('Expected staging or production and a lowercase GHCR image@sha256 digest')
    name, digest = image.split('@')
    if digest == 'sha256:' + '0' * 64:
        raise ValueError('Placeholder is not a valid release')
    if environment == 'production':
        stage = (root / 'deploy/staging/kustomization.yaml').read_text()
        if f'newName: {name}\n' not in stage or f'digest: {digest}\n' not in stage:
            raise ValueError('Production must use the exact staging image digest')
    path = root / f'deploy/{environment}/kustomization.yaml'
    text = path.read_text()
    text, n = re.subn(r'(?m)^    newName: .+$', f'    newName: {name}', text)
    text, m = re.subn(r'(?m)^    digest: .+$', f'    digest: {digest}', text)
    if n != 1 or m != 1:
        raise ValueError('Unexpected kustomization format')
    path.write_text(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('environment', choices=['staging', 'production'])
    parser.add_argument('image')
    parser.add_argument("--service-path", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        promote(args.service_path, args.environment, args.image)
    except ValueError as exc:
        parser.error(str(exc))
