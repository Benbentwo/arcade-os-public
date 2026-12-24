"""Sign a reviewed 0.1.4-alpha artifact locally. No network or uploads."""
from pathlib import Path
import sys
import json
from ota_release import digest, promote

def main():
    if len(sys.argv) != 2:
        raise SystemExit("Pass the directory containing candidate/ and out/")
    folder = Path(sys.argv[1]).resolve()
    source = folder / "candidate"
    receipt = source / "candidate.json"
    release = json.loads(receipt.read_bytes())
    if release["version"] != "0.1.4-alpha" or release["commit"] != "b1c12b2850dc3f0178cd0e2bd822f7625382a3be":
        raise SystemExit("Unexpected build. Use the reviewed Pi 4B run 51660628422.")
    image = folder / "out/arcade-os-v0.1.4-alpha-pi4b-arm64.img.xz"
    checksum = digest(image)
    if Path(str(image)+".sha256").read_text().split() != [checksum, image.name]:
        raise SystemExit("Factory checksum mismatch")
    print("Check the tested factory image and candidate against run 51660628422.")
    print("Factory SHA-256", checksum)
    approved = input("Paste Candidate SHA-256 from the reviewed build log to sign beta: ").strip()
    promote(source, folder / "signed-beta", "beta", Path(__file__).with_name("ota-public.pem"),
            Path.home()/".arcade-signing/private.pem", approved)
    print("Verified signed-beta. Nothing uploaded.")

if __name__ == "__main__":
    main()
