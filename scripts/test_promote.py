from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest
from promote import ROOT, promote


class PromotionTests(unittest.TestCase):
    def test_staged_digest_only(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / 'deploy', root / 'deploy')
            image = 'ghcr.io/example/factory/reference-api@sha256:' + 'a' * 64
            with self.assertRaises(ValueError):
                promote(root, 'production', image)
            promote(root, 'staging', image)
            promote(root, 'production', image)
            self.assertIn('a' * 64, (root / 'deploy/production/kustomization.yaml').read_text())
            with self.assertRaises(ValueError):
                promote(root, 'production', image[:-1] + 'b')
            with self.assertRaises(ValueError):
                promote(root, 'staging', 'ghcr.io/example/api:latest')
            with self.assertRaises(ValueError):
                promote(root, '../other', image)
