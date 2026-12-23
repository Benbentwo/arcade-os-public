"""Build an unsigned candidate, then promote reviewed bytes on an offline signer."""
import argparse
import hashlib
import json
import lzma
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "updater"))
from arcade_update import RAW, expand, semver, validate, verify

BLOCK = 1024 * 1024


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def public_id(key):
    der = subprocess.check_output(["openssl", "pkey", "-pubin", "-in", key, "-outform", "DER"])
    # The DER SubjectPublicKeyInfo must contain a raw Ed25519 public key.
    if len(der) != 44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("expected an Ed25519 public key")
    return hashlib.sha256(der).hexdigest()


def metadata(version, payloads, channel):
    manifest = dict(schema=1, version=version, target="pi4", channel=channel,
                    expires=int(time.time()) + 30 * 86400, payloads=payloads)
    validate(manifest, channel)
    return manifest


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def image_version(raw):
    return subprocess.check_output(
        ["debugfs", "-R", "cat /etc/arcade-version", raw], text=True, timeout=30
    ).strip()


def package(source, output, version, commit, public):
    semver(version)
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("supply the full Git commit SHA")
    candidate = dict(version=version, commit=commit, public_id=public_id(public), payloads={})
    output.mkdir()
    for slot, expected in RAW.items():
        raw = source / f"{slot}.img"
        if raw.is_symlink() or not raw.is_file() or raw.stat().st_size != expected:
            raise ValueError(f"invalid {slot} slot")
        if slot == "root" and image_version(raw) != version:
            raise ValueError("version mismatch in root image")
        packed = output / f"{slot}.img.xz"
        with raw.open("rb") as src, lzma.open(packed, "xb", preset=3) as dst:
            shutil.copyfileobj(src, dst, BLOCK)
        with lzma.open(packed, "rb") as check:
            raw_sha = hashlib.file_digest(check, "sha256").hexdigest()
        if raw_sha != digest(raw):
            raise ValueError("slot round-trip failed")
        candidate["payloads"][slot] = dict(file=packed.name, size=packed.stat().st_size,
                                            sha256=digest(packed), raw_size=expected,
                                            raw_sha256=raw_sha)
    metadata(version, candidate["payloads"], "beta")
    receipt = output / "candidate.json"
    receipt.write_bytes(encode(candidate))
    print(receipt.read_text(), "Candidate SHA-256", digest(receipt))


def promote(source, output, channel, public, private, approve_sha256):
    receipt = source / "candidate.json"
    if receipt.stat().st_size > 16384:
        raise ValueError("oversized receipt")
    data = receipt.read_bytes()
    if hashlib.sha256(data).hexdigest() != approve_sha256:
        raise ValueError("candidate differs from approved digest")
    candidate = json.loads(data)
    if candidate["public_id"] != public_id(public):
        raise ValueError("candidate built for a different trust root")
    version = candidate["version"]
    manifest = metadata(version, candidate["payloads"], channel)
    if output.exists() or output.is_symlink():
        raise FileExistsError("choose a new staging directory")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tree = Path(tmp) / channel
        dest = tree / version
        dest.mkdir(parents=True)
        for slot in RAW:
            info = manifest["payloads"][slot]
            src = source / f"{slot}.img.xz"
            if src.is_symlink() or not src.is_file() or src.stat().st_size != info["size"]:
                raise ValueError("invalid slot file")
            target = dest / src.name
            shutil.copyfile(src, target)
            if digest(target) != info["sha256"]:
                raise ValueError("slot differs from approved bytes")
            with target.open("rb") as stream, open("/dev/null", "wb") as sink:
                expand(stream, sink, info, lambda _: None)
        doc = tree / "manifest.json"
        doc.write_bytes(encode(manifest))
        sig = tree / "manifest.json.sig"
        subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", private,
                        "-in", doc, "-out", sig], check=True)
        verify(doc.read_bytes(), sig.read_bytes(), public)
        Path(tmp).rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for cmd in (package, promote):
        p = commands.add_parser(cmd.__name__)
        p.set_defaults(fn=cmd)
        for arg in ("source", "output", "public"):
            p.add_argument("--" + arg, type=Path, required=True)
        if cmd is package:
            p.add_argument("--version", required=True)
            p.add_argument("--commit", required=True)
        else:
            p.add_argument("--channel", choices=["beta", "stable"], required=True)
            p.add_argument("--private", type=Path, required=True)
            p.add_argument("--approve-sha256", required=True)
    args = vars(parser.parse_args())
    args.pop("fn")(**args)


if __name__ == "__main__":
    main()
