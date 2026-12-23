"""End-to-end release contract with disposable keys and miniature slots."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "image-builder"))
import ota_release as release


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.candidate = self.base / "candidate"
        self.receipt = self.candidate / "candidate.json"
        self.tree = self.base / "staging"
        self.private = self.base / "key"
        self.public = self.base / "public"
        sizes = patch.dict(release.RAW, {"boot": 1024, "root": 4096})
        sizes.start()
        self.addCleanup(sizes.stop)
        for slot, size in release.RAW.items():
            (self.base / f"{slot}.img").write_bytes(b"X" * size)
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", self.private],
                       check=True)
        subprocess.run(["openssl", "pkey", "-in", self.private, "-pubout", "-out", self.public],
                       check=True)

    def build(self, version="1.0.0", installed=None):
        with contextlib.redirect_stdout(io.StringIO()), patch.object(
                release, "image_version", return_value=installed or version):
            release.package(self.base, self.candidate, version, "a" * 40, self.public)
        self.approved = release.digest(self.receipt)

    def promote(self, channel="beta"):
        release.promote(self.candidate, self.tree, channel, self.public, self.private, self.approved)

    def test_signed_tree(self):
        self.build()
        self.promote("stable")
        folder = self.tree / "stable"
        data = (folder / "manifest.json").read_bytes()
        signature = (folder / "manifest.json.sig").read_bytes()
        release.verify(data, signature, self.public)
        release.validate(json.loads(data), "stable")
        with self.assertRaises(ValueError):
            release.verify(data + b" ", signature, self.public)
        for slot in release.RAW:
            packed = folder / "1.0.0" / f"{slot}.img.xz"
            self.assertEqual(release.lzma.decompress(packed.read_bytes()),
                             (self.base / f"{slot}.img").read_bytes())
        with self.assertRaises(FileExistsError):
            self.promote("stable")

    def test_wrong_key(self):
        self.build()
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", self.private],
                       check=True)
        with self.assertRaises(ValueError):
            self.promote()
        self.assertFalse(self.tree.exists())

    def test_tamper(self):
        self.build()
        target = self.candidate / "root.img.xz"
        target.write_bytes(b"x" * target.stat().st_size)
        with self.assertRaisesRegex(ValueError, "approved bytes"):
            self.promote()
        self.receipt.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "approved digest"):
            self.promote()
        self.assertFalse(self.tree.exists())

    def test_beta_only(self):
        self.build("1.0.0-beta.1")
        with self.assertRaises(ValueError):
            self.promote("stable")
        self.promote()

    def test_mislabeled_image(self):
        with self.assertRaisesRegex(ValueError, "version mismatch"):
            self.build(installed="0.9.0")
        self.assertFalse(self.receipt.exists())

    def test_wrong_size(self):
        (self.base / "boot.img").write_bytes(b"")
        with self.assertRaises(ValueError):
            self.build()
        self.assertFalse(self.receipt.exists())


if __name__ == "__main__":
    unittest.main()
