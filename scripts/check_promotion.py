"""Require production image changes to match previously merged staging state."""
from pathlib import Path
import re
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
production = 'deploy/production/kustomization.yaml'
base = sys.argv[1]
if not re.fullmatch(r'[0-9a-f]{40}', base):
    raise SystemExit('Expected base commit SHA')
old = subprocess.check_output(['git', 'show', f'{base}:{production}'], cwd=root, text=True)
new = (root / production).read_text()
if old != new:
    def image(text):
        return tuple(re.findall(r'(?m)^    (?:newName|digest): (.+)$', text))
    if image(old) != image(new):
        stage = 'deploy/staging/kustomization.yaml'
        staging = (root / stage).read_text()
        base_staging = subprocess.check_output(['git', 'show', f'{base}:{stage}'], cwd=root, text=True)
        if len(image(new)) != 2 or image(new) != image(staging) or image(new) != image(base_staging):
            raise SystemExit('Production image must match previously merged staging desired state')
        print('Desired state matches; reviewer must verify staging deployment evidence.')
