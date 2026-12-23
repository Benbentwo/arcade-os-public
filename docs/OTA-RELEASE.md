# Pi 4B release runbook

A candidate has two independent uses. The full image provisions a new drive. OTA replaces the boot and root slots only, keeping existing device configuration and data. Older single-slot drives need a separate first flash. Keep the original drive and a backup until saves, power interruption and rollback have been tested. The signed channel covers the OS, bundled runtime and built-in content together. It grants no independent game publishing authority.

## One-time setup

1. On a trusted offline Linux machine with Python 3.11+ and OpenSSL 3, generate a dedicated encrypted OS signing key **outside** the checkout. Keep a separate encrypted backup, test recovery and record the public key fingerprint independently.

   ```sh
   umask 077
   openssl genpkey -algorithm ED25519 -aes-256-cbc -out os-private.pem
   openssl pkey -in os-private.pem -pubout -out os-public.pem
   openssl pkey -pubin -in os-public.pem -outform DER | sha256sum
   ```

2. The public PEM is pinned in image-builder/ota-public.pem. The initial source push starts the 0.1.3-alpha beta candidate. Keep the private key offline. With ARCADE_OTA_URL unset, the workflow targets https://github.com/Benbentwo/arcade-os-public/releases/download. Anonymous GitHub downloads require a public repository. GitHub-hosted mode ignores any local private-origin token. Treat all Actions artifacts and logs as public before switching visibility.
3. For an alternative static host, choose an owner-controlled **private** static HTTPS origin, such as an existing LAN host with a publicly trusted certificate and split DNS. Keep it inaccessible from the public internet. It must serve files directly, including large XZ files, with no login page, redirects, URL credentials, query parameters or content transformations. Set repository Actions **variable** `ARCADE_OTA_URL` to the base URL without a channel suffix. These are visible in the provisioned image. Never put a private key, password or token there. GitHub's private artifact download page cannot serve as this origin.
4. For consoles outside the LAN, use an already approved HTTPS host with per-device read-only bearer authorization limited to the OTA directory. Provision each credential separately on the persistent data volume as `/var/lib/arcade/ota/token`, root-owned regular file mode 0600. Keep credentials out of access logs. Revoke individually on loss. No Pi inbound service or GitHub token is needed. If no approved origin exists, keep updates unprovisioned and use local image testing.

## Build a candidate

Review the exact main commit, dependencies, asset rights and configuration. After approval and merge, manually dispatch **Build Pi 4B candidate** on main with its full 40-character SHA, a fresh SemVer (e.g. `0.1.4-beta.1`, no leading v or build metadata), and the channel for newly flashed consoles. Stable accepts final versions only. The job is restricted to the reviewed main SHA in Benbentwo/arcade-os-public. The read-only workflow builds and uploads an Actions artifact for three days. No release, signing or deployment occurs. Check hosted ARM runner storage and artifact quota first. Plan for 30 GiB free, including Docker and pi-gen. The 24 GiB factory image is sparse before compression. Use the local route if insufficient.

For local reproduction use a clean reviewed native ARM64 Linux checkout, Docker, sudo, Python 3.11+, OpenSSL 3, xz, gdisk, dosfstools, rsync, e2fsprogs and util-linux. Use a fresh output directory for every build. Upstream packages and image-specific randomness can change image bytes between builds. Retain the exact tested candidate.

```sh
export ARCADE_VERSION=0.1.4-beta.1 ARCADE_OTA_CHANNEL=beta
export ARCADE_OTA_PUBLIC_KEY=/absolute/path/os-public.pem
export ARCADE_OTA_URL=https://updates.example.org/arcade
python3 tests/ota_release_test.py
bash image-builder/build.sh
python3 image-builder/ota_release.py package --source out --output candidate \
  --version "$ARCADE_VERSION" --commit "$(git rev-parse HEAD)" --public "$ARCADE_OTA_PUBLIC_KEY"
(cd out && sha256sum -c *.sha256)
```

## Review and sign

Download and extract the artifact on a trusted machine. Check the USB image digest against the reviewed job log and the accompanying checksum. The USB image itself is unsigned. Inspect its key fingerprint and source configuration before provisioning. Confirm the receipt's commit, version, key fingerprint and payload hashes against the build log. Inspect the images for secrets, regressions and licensing. Boot the tested image on a spare Pi 4B drive before approving a beta. A digest alone cannot establish that the builder or its inputs were safe.

Move only `candidate/` to the signer. Use an independently reviewed checkout of the tooling there. Enter the **approved** receipt digest recorded during review, independently of the transferred files. The command checks the receipt, compressed and expanded images and signature and creates a new local staging tree. The private key stays offline.

```sh
python3 image-builder/ota_release.py promote --source candidate --output staged \
  --channel beta --public /keys/os-public.pem --private /keys/os-private.pem \
  --approve-sha256 "$APPROVED_RECEIPT_SHA256"
```

## GitHub Releases after owner approval

For a beta console provisioned at 0.1.3-alpha, flash the factory image once. A later OTA test must use a higher version. Before releasing any binaries review licenses, distribution notices, corresponding source requirements, artifact digests and the exact reviewed commit. Check the content of the built image for provisioning data. Never attach the signing key or a device token.

1. Publish the reviewed factory image, checksum and signed-manifest-pinned boot.img.xz and root.img.xz under a version tag such as v0.1.3-alpha. Keep prereleases on beta. Each asset must be below 2 GiB.
2. Download the versioned payloads anonymously and compare their SHA-256 and lengths to the approved manifest. The updater accepts only the initial github.com URL and a single HTTPS redirect to release-assets.githubusercontent.com. A change in CDN host fails closed.
3. After separate channel approval, publish manifest.json and manifest.json.sig from the staged channel to the dedicated ota-beta or ota-stable channel release. The channel release must permit metadata refresh. Keep versioned assets immutable. Do not use latest. A partially refreshed pair fails signature verification until both files match. If immutable releases are mandatory, use the static host mode instead.
4. Verify anonymously from a Pi, test a later beta through both slots and failed boot recovery before stable promotion. The build workflow never publishes, signs or promotes.

## Alternative static-host promotion

After separate owner approval, copy the staged channel to the approved host. For example, the files relative to the configured base are:

```text
beta/0.1.4-beta.1/boot.img.xz
beta/0.1.4-beta.1/root.img.xz
beta/manifest.json
beta/manifest.json.sig
```

Install versioned files first with read-only web permissions. Preserve old versions. Never overwrite a version with different bytes. Switch both metadata files together via the host's atomic directory switch or equivalent. Disable caching for metadata. A mismatched pair fails verification. Check all four URLs from the device network and compare downloaded bytes against staging. Keep an audit record with owner, date, commit, receipt hash, artifact digest, channel and hardware results. For stable, test a final version on beta first, including interrupted writes and automatic rollback. After approval rerun promotion with the same receipt, a fresh output directory and `--channel stable`. No rebuild. Newly flashed consoles retain their provisioned channel.

To retain the old private USB prerelease option, only after explicit approval confirm the repository is private and manually run the following from the reviewed checkout with the original build outputs, matching version and exact reviewed SHA. Never reuse a tag. This does not promote OTA.

```sh
gh release create "v$ARCADE_VERSION" out/arcade-os-*.img.xz out/arcade-os-*.sha256 \
  --target "$REVIEWED_SHA" --prerelease --title "Arcade OS v$ARCADE_VERSION (Pi 4B)" \
  --notes-file "$REVIEWED_NOTES"
```

## Expiry and recovery

The detached Ed25519 signature covers the exact manifest bytes. Metadata expires 30 days after signing. Re-sign the same approved receipt into a fresh directory before expiry and replace only the metadata pair if the release is still current. An incorrect device clock can block updates. Existing installations work offline. Recover a bad release with a higher, tested version containing the corrected bits. Preserve the last working slot.

This alpha pins one public key. There is no delegated trust, threshold signing or online key revocation. If the key is lost or compromised, stop serving the channel, disconnect affected consoles, inspect for unauthorized changes, and reprovision the trust root from trusted physical media before resuming. Never accept a replacement key signed only by a compromised key. Keep saves backed up separately. Public distribution requires a separate security, licensing and recovery review.
