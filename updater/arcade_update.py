"""Pull and stage signed Pi 4 updates. Only explicit activation may reboot."""
import contextlib
import fcntl
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

STATE = Path("/var/lib/arcade/ota")
STATUS = Path("/run/arcade-update/status.json")
LOCK = Path("/run/arcade-ota.lock")
VERSION = Path("/etc/arcade-version")
MIB = 1024**2
RAW = {"root": 6144 * MIB, "boot": 512 * MIB}
CHANNELS = ("stable", "beta")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def semver(version):
    """SemVer precedence without build metadata, restricted to URL-safe releases."""
    require(isinstance(version, str) and len(version) <= 64, "Invalid version")
    base, dash, prerelease = version.partition("-")
    parts = base.split(".")
    require(len(parts) == 3 and all(re.fullmatch(r"0|[1-9][0-9]*", n) for n in parts),
            "Invalid version")
    suffix = []
    if dash:
        for label in prerelease.split("."):
            require(re.fullmatch(r"[0-9A-Za-z-]+", label), "Invalid prerelease")
            if label.isdigit():
                require(str(int(label)) == label, "Invalid prerelease")
                suffix.append((0, int(label)))
            else:
                suffix.append((1, label))
    return (*map(int, parts), not dash, tuple(suffix))


def validate(manifest, channel):
    require(isinstance(manifest, dict) and set(manifest) == {
        "schema", "target", "channel", "version", "expires", "payloads"
    }, "Invalid manifest")
    require(type(manifest["schema"]) is int and manifest["schema"] == 1
            and manifest["target"] == "pi4" and channel in CHANNELS
            and manifest["channel"] == channel, "Incompatible release")
    version = semver(manifest["version"])
    require(channel != "stable" or version[3], "Prerelease on stable channel")
    now = time.time()
    require(type(manifest["expires"]) is int and now < manifest["expires"] <= now + 90 * 86400,
            "Expired metadata or incorrect clock")
    payloads = manifest["payloads"]
    require(isinstance(payloads, dict) and set(payloads) == set(RAW), "Missing payload")
    for name, length in RAW.items():
        spec = payloads[name]
        require(isinstance(spec, dict) and set(spec) == {
            "file", "size", "sha256", "raw_size", "raw_sha256"
        } and spec["file"] == name + ".img.xz" and type(spec["size"]) is int
            and 0 < spec["size"] < 2**31 and type(spec["raw_size"]) is int
            and spec["raw_size"] == length, "Invalid image size or name")
        for field in ("sha256", "raw_sha256"):
            require(isinstance(spec[field], str) and re.fullmatch("[0-9a-f]{64}", spec[field]),
                    "Invalid digest")


def verify(data, signature, key):
    require(len(signature) == 64, "Invalid signature")
    with tempfile.TemporaryDirectory() as tmp:
        msg, sig = Path(tmp) / "manifest", Path(tmp) / "sig"
        msg.write_bytes(data)
        sig.write_bytes(signature)
        result = subprocess.run([
            "openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(key),
            "-rawin", "-in", str(msg), "-sigfile", str(sig)
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        require(result.returncode == 0, "Signature verification failed")


def atomic(path, value, mode=0o600):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        os.fchmod(f.fileno(), mode)
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Redirect refused")


GITHUB_RELEASES = "https://github.com/Benbentwo/arcade-os-public/releases/download"


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    """Only public release assets may follow a single GitHub CDN redirect."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        require(req.full_url.startswith(GITHUB_RELEASES + "/")
                and req.get_method() == "GET" and code in (301, 302, 303, 307, 308)
                and url.scheme == "https" and url.netloc == "release-assets.githubusercontent.com"
                and not url.fragment, "Unexpected release redirect")
        return urllib.request.Request(newurl, headers={"User-Agent": "ArcadeOS/1"})


class Source:
    def __init__(self, base, channel):
        require(isinstance(base, str) and channel in CHANNELS, "Invalid source")
        url = urllib.parse.urlsplit(base)
        require(url.scheme == "https" and url.hostname and url.username is None
                and not url.query and not url.fragment and not re.search(r"[\s\\]", base),
                "HTTPS source required")
        self.base = base.rstrip("/") + "/" + channel + "/"
        self.headers = {"User-Agent": "ArcadeOS/1"}
        self.github = base.rstrip("/") == GITHUB_RELEASES
        if self.github:
            self.base = GITHUB_RELEASES + "/"
            self.channel = channel
            self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), ReleaseRedirect())
            return
        token = STATE / "token"
        if token.exists():
            info = token.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                    and not info.st_mode & 0o077 and info.st_size <= 4096, "Unsafe token file")
            secret = token.read_text().strip()
            require(re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", secret), "Invalid token")
            self.headers["Authorization"] = "Bearer " + secret
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def get(self, path, limit, output=None, progress=None):
        if self.github:
            if path in ("manifest.json", "manifest.json.sig"):
                path = "ota-" + self.channel + "/" + path
            else:
                version, filename = path.split("/", 1)
                semver(version)
                require(filename in ("boot.img.xz", "root.img.xz"), "Unexpected asset")
                path = "v" + path
        request = urllib.request.Request(self.base + path, headers=self.headers)
        with self.opener.open(request, timeout=30) as response:
            require(response.status == 200, "Unexpected server response")
            if output is None:
                data = response.read(limit + 1)
                require(len(data) <= limit, "Oversized metadata")
                return data
            count = 0
            digest = hashlib.sha256()
            with output.open("wb") as stream:
                while chunk := response.read(min(MIB, limit + 1 - count)):
                    count += len(chunk)
                    require(count <= limit, "Oversized image")
                    stream.write(chunk)
                    digest.update(chunk)
                    progress(count)
            require(count == limit, "Incomplete image")
            return digest.hexdigest()


def expand(source, destination, spec, progress):
    """Stream one XZ member, bounded in both decoder memory and bytes written."""
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 * MIB)
    digest = hashlib.sha256()
    count = 0
    while not decoder.eof:
        data = source.read(MIB) if decoder.needs_input else b""
        require(data or not decoder.needs_input, "Truncated image")
        chunk = decoder.decompress(data, max_length=MIB)
        count += len(chunk)
        require(count <= spec["raw_size"], "Oversized raw image")
        require(destination.write(chunk) == len(chunk), "Short write")
        digest.update(chunk)
        progress(count)
    require(not decoder.unused_data and not source.read(1) and count == spec["raw_size"]
            and digest.hexdigest() == spec["raw_sha256"], "Raw image mismatch")


def write_device(source, device, spec, progress):
    # Linux O_EXCL on a block device also refuses mounted targets.
    fd = os.open(device, os.O_RDWR | os.O_EXCL)
    with os.fdopen(fd, "r+b", buffering=0) as disk, source.open("rb") as image:
        require(stat.S_ISBLK(os.fstat(fd).st_mode)
                and disk.seek(0, os.SEEK_END) == spec["raw_size"], "Wrong device size")
        disk.seek(0)
        expand(image, disk, spec, progress)
        os.fsync(fd)
        disk.seek(0)
        digest = hashlib.sha256()
        remaining = spec["raw_size"]
        while remaining:
            chunk = disk.read(min(MIB, remaining))
            require(chunk, "Short read")
            digest.update(chunk)
            remaining -= len(chunk)
        require(digest.hexdigest() == spec["raw_sha256"], "Device verification failed")


@contextlib.contextmanager
def locked():
    with LOCK.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class StaleUpdate(ValueError):
    pass


class Update:
    def __init__(self):
        self.current = ""
        self.version = ""
        self.previous = None

    def report(self, state, message, progress=0):
        if (state, progress) == self.previous:
            return
        self.previous = state, progress
        atomic(STATUS, dict(state=state, message=message, current=self.current,
                            version=self.version, progress=progress), 0o644)

    def perform(self, command, boot):
        self.current = VERSION.read_text().strip()
        installed = semver(self.current)
        config = STATE / "config.json"
        key = STATE / "public.pem"
        if not config.exists() or not key.exists():
            self.report("disabled", "Update source not configured.")
            return
        cfg = json.loads(config.read_text())
        channel = cfg["channel"]
        require(cfg["target"] == "pi4" and channel in CHANNELS, "Invalid configuration")
        staged = STATE / "staged.json"
        result = STATE / "result"
        highest = STATE / "highest.json"
        rejected = STATE / "rollback.json"
        if result.exists():
            outcome = result.read_text().strip()
            require(outcome in ("confirmed", "rollback"), "Unknown boot outcome")
            if outcome == "rollback" and staged.exists():
                atomic(rejected, json.loads(staged.read_text())["version"])
            staged.unlink(missing_ok=True)
            if command == "status":
                self.report(outcome, "Update installed." if outcome == "confirmed"
                            else "Previous version restored.")
                return
        if staged.exists():
            pending = json.loads(staged.read_text())
            if (pending["expires"] <= time.time() or pending["channel"] != channel
                    or pending["key"] != hashlib.sha256(key.read_bytes()).hexdigest()):
                staged.unlink()
                if command == "activate":
                    raise StaleUpdate("Update expired or source changed. Check for updates again.")
        if staged.exists():
            self.version = pending["version"]
            require(pending["current"] == self.current and semver(self.version) > installed
                    and pending["channel"] == channel, "Mismatched staged release")
            if command == "activate":
                require(boot.inactive()[0] == pending["slot"], "Slot changed")
                self.report("activating", "Restarting for update…", 100)
                boot.arm(pending["slot"])
            else:
                self.report("ready", "Restart to install the update.", 100)
            return
        require(command != "activate", "No staged release")
        if command == "status":
            self.report("idle", "Ready to check for updates.")
            return

        self.report("checking", "Checking for updates…")
        source = Source(cfg["base_url"], channel)
        data = source.get("manifest.json", 65536)
        trust = hashlib.sha256(key.read_bytes()).hexdigest()
        verify(data, source.get("manifest.json.sig", 64), key)
        manifest = json.loads(data)
        validate(manifest, channel)
        self.version = manifest["version"]
        candidate = semver(self.version)
        require(candidate >= installed, "Older than installed version")
        payloads = manifest["payloads"]
        if highest.exists():
            last = json.loads(highest.read_text())
            previous = semver(last["version"])
            require(candidate > previous or (candidate == previous and payloads == last["payloads"]),
                    "Release replay or replacement")
            if rejected.exists() and self.version == json.loads(rejected.read_text()):
                self.report("rollback", "Waiting for a newer release after rollback.")
                return
        if candidate == installed:
            self.report("current", "Up to date.")
            return
        atomic(highest, manifest)
        if command == "check":
            self.report("available", "Update available.")
            return

        slot, boot_path, root_path = boot.inactive()
        devices = {"root": root_path, "boot": boot_path}
        require(slot in ("A", "B") and root_path != boot_path, "Invalid slot layout")
        result.unlink(missing_ok=True)
        self.stage(source, payloads, devices)
        boot.finalize(slot)
        validate(manifest, channel)
        atomic(staged, dict(slot=slot, current=self.current, channel=channel,
                            version=self.version, expires=manifest["expires"],
                            key=trust))
        self.report("ready", "Restart to install the update.", 100)

    def stage(self, source, payloads, devices):
        # Reclaim only updater-owned partial downloads left by a power cut.
        paths = {name: STATE / spec["file"] for name, spec in payloads.items()}
        for path in paths.values():
            path.unlink(missing_ok=True)
        total = sum(p["size"] for p in payloads.values())
        require(shutil.disk_usage(STATE).free >= total + 256 * MIB, "Insufficient storage")
        try:
            done = 0
            for name, spec in payloads.items():
                def downloaded(count):
                    self.report("downloading", "Downloading update…", 50 * (done + count) // total)
                digest = source.get(self.version + "/" + spec["file"], spec["size"],
                                    paths[name], downloaded)
                require(digest == spec["sha256"], "Download mismatch")
                done += spec["size"]
            done = 0
            for name, spec in payloads.items():
                def written(count):
                    self.report("staging", "Preparing update…",
                                50 + 49 * (done + count) // sum(RAW.values()))
                write_device(paths[name], devices[name], spec, written)
                done += spec["raw_size"]
        finally:
            for path in paths.values():
                path.unlink(missing_ok=True)


def main(command):
    import ab_boot
    require(command in ("status", "check", "stage", "activate"), "Invalid action")
    STATUS.parent.mkdir(mode=0o755, exist_ok=True)
    try:
        with locked():
            update = Update()
            try:
                update.perform(command, ab_boot)
            except StaleUpdate as exc:
                update.report("failed", str(exc))
                return 1
            except Exception as exc:
                # Never include remote responses, URLs or credentials in UI or journal.
                update.report("failed", "Update failed. Check network, clock and storage, then retry.")
                print(f"{command} failed ({type(exc).__name__})", file=sys.stderr)
                return 1
    except BlockingIOError:
        return 75
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
