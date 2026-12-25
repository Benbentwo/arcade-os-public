"""Wait for the pinned build, check the downloads and sign beta locally."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile
import time
from ota_release import digest, promote, public_id

REPO = "Benbentwo/arcade-os-public"
RUN = "51704033188"
SHA = "6b162a85c62444fc0826ca63cf8f4a153cb5d496"
VERSION = "0.1.5-alpha"
IMAGE = f"arcade-os-v{VERSION}-pi4b-arm64.img.xz"
KEY = Path(__file__).with_name("ota-public.pem")
KEY_ID = "b6db78c9312a432f6bdf62c4d8862250ae643de7da618e17ed5ba1bae09aec86"


def gh(command, *args):
    return subprocess.check_output(["gh","run",command,RUN,"-R",REPO,*args], text=True)


def check(folder, log):
    candidate = folder/"candidate"
    receipt = candidate/"candidate.json"
    doc = json.loads(receipt.read_bytes())
    if (doc["commit"],doc["version"],doc["public_id"]) != (SHA,VERSION,KEY_ID) or public_id(KEY)!=KEY_ID:
        raise SystemExit("Unexpected candidate or key")
    image = folder/"out"/IMAGE
    image_sha = digest(image)
    approved = digest(receipt)
    if (Path(str(image)+".sha256").read_text().split() != [image_sha,IMAGE]
            or re.findall(r"Candidate SHA-256 ([a-f0-9]{64})",log) != [approved]
            or re.findall(r"([a-f0-9]{64})  "+re.escape(IMAGE),log) != [image_sha]):
        raise SystemExit("Build log or checksum mismatch")
    print("Verified factory SHA-256",image_sha)
    print("Verified receipt SHA-256",approved)
    return approved


def main():
    folder = Path("release015").resolve()
    print(f"Checking https://github.com/{REPO}/actions/runs/{RUN}",flush=True)
    for _ in range(250):
        run = json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/actions/runs/{RUN}"]))
        if run["head_sha"] != SHA or run["run_attempt"] != 1:
            raise SystemExit("Unexpected build or retry. Review the new run first.")
        if run["status"] == "completed":
            break
        print("Build still running. Checking again in 30 seconds.",flush=True)
        time.sleep(30)
    if run["conclusion"]!="success":
        raise SystemExit("Build has not succeeded.")
    if not folder.exists():
        print("Downloading Pi image and update files…",flush=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
            dest=Path(tmp)/"download"
            gh("download","-n",f"pi4-{SHA}-1","-D",str(dest))
            dest.rename(folder)
    approved=check(folder,gh("view","--log"))
    if input("After reviewing the build, type SIGN to sign the beta locally: ")!="SIGN":
        return
    promote(folder/"candidate",folder/"signed-beta","beta",KEY,
            Path.home()/".arcade-signing/private.pem",approved)
    print("Verified signed-beta. Nothing uploaded.")


if __name__=="__main__":
    main()
