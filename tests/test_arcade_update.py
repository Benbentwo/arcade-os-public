import hashlib
import io
import json
import lzma
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "updater"))
import arcade_update as ota


def digest(data):
    return hashlib.sha256(data).hexdigest()


def manifest():
    return dict(schema=1, target="pi4", version="2.0.0", channel="beta",
                expires=int(time.time()) + 86400, payloads={
                    name: dict(file=name + ".img.xz", size=3, sha256=digest(b"abc"),
                               raw_size=size, raw_sha256="0" * 64)
                    for name, size in ota.RAW.items()
                })


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name)
        overrides = patch.multiple(ota, STATE=state, LOCK=state / "lock",
                                   STATUS=state / "status.json", VERSION=state / "version")
        overrides.start()
        self.addCleanup(overrides.stop)
        ota.VERSION.write_text("1.0.0")
        (state / "public.pem").touch()
        (state / "config.json").write_text(json.dumps(dict(
            target="pi4", channel="beta", base_url="https://example.invalid/ota")))
        self.boot = Mock()
        self.boot.inactive.return_value = ("B", "/dev/inactive-boot", "/dev/inactive-root")
        self.metadata = manifest()

    def test_semver(self):
        ordered = ["0.1.2-alpha", "0.1.2-alpha.2", "0.1.2-alpha.10", "0.1.2-beta",
                   "0.1.2", "0.1.10", "1.0.0"]
        self.assertEqual(ordered, sorted(reversed(ordered), key=ota.semver))
        for version in ("v1", "../", "1.2.3-01", "1.0.0-", "1.01.2", "1.0.0+meta"):
            with self.assertRaises(ValueError):
                ota.semver(version)

    def test_metadata_policy(self):
        ota.validate(self.metadata, "beta")
        for changes in (dict(channel="stable"), dict(target="pi5"), dict(expires=0),
                        dict(expires=int(time.time()) + 100 * 86400), dict(schema=True),
                        dict(unknown=True), dict(payloads={})):
            with self.assertRaises(ValueError):
                ota.validate(dict(self.metadata, **changes), "beta")
        with self.assertRaises(ValueError):
            ota.validate(dict(self.metadata, channel="stable", version="2.0.0-beta"), "stable")
        for changes in (dict(file="../root"), dict(size=0), dict(size=2**31),
                        dict(raw_size=1), dict(raw_sha256=None)):
            doc = manifest()
            doc["payloads"]["root"].update(changes)
            with self.assertRaises(ValueError):
                ota.validate(doc, "beta")

    def test_real_signature(self):
        private, public = ota.STATE / "secret", ota.STATE / "public.pem"
        doc = ota.STATE / "doc"
        doc.write_bytes(json.dumps(self.metadata).encode())
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", private], check=True)
        subprocess.run(["openssl", "pkey", "-in", private, "-pubout", "-out", public], check=True)
        sig = subprocess.check_output(["openssl", "pkeyutl", "-sign", "-inkey", private,
                                      "-rawin", "-in", doc])
        ota.verify(doc.read_bytes(), sig, public)
        with self.assertRaises(ValueError):
            ota.verify(doc.read_bytes() + b" ", sig, public)

    def test_transport(self):
        for base in ("http://example.org", "file:///tmp", "https://user:pwd@example.org",
                     "https://example.org?token=abc"):
            with self.assertRaises(ValueError):
                ota.Source(base, "beta")
        with self.assertRaises(ValueError):
            ota.NoRedirect().redirect_request(None)
        source = ota.Source("https://example.invalid", "beta")
        for data in (b"a", b"abcd"):
            stream = io.BytesIO(data)
            stream.status = 200
            source.opener = Mock()
            source.opener.open.return_value = stream
            with self.assertRaises(ValueError):
                source.get("root.img.xz", 3, ota.STATE / "tmp", Mock())

    def test_github_transport(self):
        (ota.STATE / "token").write_text("unrelated-private-token")
        source = ota.Source(ota.GITHUB_RELEASES, "beta")
        for name, expected in [("manifest.json", "ota-beta/manifest.json"),
                               ("manifest.json.sig", "ota-beta/manifest.json.sig"),
                               ("0.1.3-alpha/root.img.xz", "v0.1.3-alpha/root.img.xz")]:
            stream = io.BytesIO(b"ok")
            stream.status = 200
            source.opener = Mock()
            source.opener.open.return_value = stream
            self.assertEqual(source.get(name, 8), b"ok")
            req = source.opener.open.call_args.args[0]
            self.assertEqual(req.full_url, ota.GITHUB_RELEASES + "/" + expected)
            self.assertFalse(req.has_header("Authorization"))
        redirect = ota.ReleaseRedirect().redirect_request
        cdn = "https://release-assets.githubusercontent.com/download?temporary=1"
        req.add_header("Authorization", "test")
        dst = redirect(req, None, 302, None, None, cdn)
        self.assertFalse(dst.has_header("Authorization"))
        for url in [cdn.replace("https:", "http:"), cdn.replace(".com/", ".com.evil/"),
                    "https://evil.invalid/", "https://user@release-assets.githubusercontent.com/file"]:
            with self.assertRaises(ValueError):
                redirect(req, None, 302, None, None, url)
        with self.assertRaises(ValueError):
            redirect(dst, None, 302, None, None, cdn)
        with self.assertRaises(ValueError):
            source.get("../boot.img.xz", 3)

    def test_xz_bounds(self):
        source = lzma.compress(b"hello")
        spec = dict(raw_size=5, raw_sha256=digest(b"hello"))
        dst = io.BytesIO()
        ota.expand(io.BytesIO(source), dst, spec, Mock())
        self.assertEqual(dst.getvalue(), b"hello")
        for data in (source[:-2], source + source, lzma.compress(b"helloo"), lzma.compress(b"HELLO")):
            with self.assertRaises(ValueError):
                ota.expand(io.BytesIO(data), io.BytesIO(), spec, Mock())

    def test_exclusive(self):
        with ota.locked(), self.assertRaises(BlockingIOError):
            with ota.locked():
                self.fail()

    def fetch(self, path, limit, output=None, progress=None):
        if output is None:
            return json.dumps(self.metadata).encode() if path.endswith(".json") else b"s" * 64
        output.write_bytes(b"abc")
        progress(3)
        return digest(b"abc")

    def run_command(self, command):
        with patch.object(ota.Source, "get", self.fetch), patch.object(ota, "verify"):
            ota.Update().perform(command, self.boot)
        return json.loads(ota.STATUS.read_text())["state"]

    @patch.object(ota, "write_device")
    def test_stage_and_rollback(self, write):
        self.assertEqual(self.run_command("check"), "available")
        self.assertEqual(self.run_command("stage"), "ready")
        self.assertEqual([c.args[1] for c in write.call_args_list],
                         ["/dev/inactive-root", "/dev/inactive-boot"])
        self.boot.finalize.assert_called_once_with("B")
        self.boot.arm.assert_not_called()
        self.assertEqual(self.run_command("status"), "ready")
        self.assertEqual(self.run_command("activate"), "activating")
        self.boot.arm.assert_called_once_with("B")
        (ota.STATE / "result").write_text("rollback")
        self.assertEqual(self.run_command("status"), "rollback")
        self.assertEqual(self.run_command("stage"), "rollback")
        self.assertEqual(write.call_count, 2)
        self.metadata["version"] = "1.9.9"
        with self.assertRaises(ValueError):
            self.run_command("stage")

    @patch.object(ota, "write_device")
    def test_corrupt_download(self, write):
        self.metadata["payloads"]["boot"]["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.run_command("stage")
        write.assert_not_called()
        self.assertFalse(list(ota.STATE.glob("*.xz")))

    @patch.object(ota, "write_device", side_effect=OSError("power loss"))
    def test_interruption(self, write):
        with self.assertRaises(OSError):
            self.run_command("stage")
        self.assertFalse((ota.STATE / "staged.json").exists())
        self.boot.finalize.assert_not_called()
        self.boot.arm.assert_not_called()
        write.side_effect = None
        self.assertEqual(self.run_command("stage"), "ready")

    @patch.object(ota, "write_device")
    def test_expired_staging(self, write):
        self.assertEqual(self.run_command("stage"), "ready")
        with patch.object(ota.time, "time", return_value=self.metadata["expires"]):
            with self.assertRaises(ota.StaleUpdate):
                self.run_command("activate")
        self.boot.arm.assert_not_called()
        self.assertEqual(self.run_command("status"), "idle")

    def test_disabled_offline_and_storage_full(self):
        with patch.object(ota.Source, "get", side_effect=OSError("offline")), self.assertRaises(OSError):
            ota.Update().perform("stage", self.boot)
        with patch.object(ota.shutil, "disk_usage", return_value=Mock(free=0)), self.assertRaises(ValueError):
            self.run_command("stage")
        (ota.STATE / "public.pem").unlink()
        self.assertEqual(self.run_command("stage"), "disabled")
        self.boot.arm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
