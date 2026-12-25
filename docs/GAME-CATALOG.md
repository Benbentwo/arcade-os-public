# Arcade OS 0.1.5 game publishing

Use Python 3.11+, OpenSSL 3 and authenticated GitHub CLI from the OS checkout.
Only sign reviewed, original or cleared packages. The console trusts a game key
authorized by the OS key for this catalog only. Both signing keys stay local.

1. Run `python3 tools/catalog.py init` once on the trusted signer. Choose a separate
   encrypted game passphrase. The tool exports the game public key, asks the OS key
   to authorize it once and signs the initial Orbital Bastion catalog.
   Back up ~/.arcade-signing securely including the authorization and current catalog.
   Never upload that directory.
2. Run `python3 tools/catalog.py publish` to check hosted packages and upload only
   catalog.json to the catalog-v1 release in Benbentwo/arcade-games-public. The
   public envelope includes the delegated key, its authorization and catalog signature.
   No key is needed for this network step. Keep the release mutable. A failed asset
   replacement can leave the feed unavailable. Restore the latest signed catalog
   asset from the backup before retrying. Installed games remain playable.
3. On the Pi open Discover and refresh. Select Download or Update. My Games launches
   installed games offline. Refresh checks for updates, installation is manual.

## Next title or version

Build a ZIP with index.html at the root. Include all resources and licenses locally.
Use the Arcade input and settings messages, provide an arcade:heartbeat message at
least every 10 seconds, and honor the controller profile. Games run on dedicated
loopback ports with a restrictive CSP. No remote resources, inline scripts, service
workers, executable installers or dependencies outside the ZIP. Test offline and on Pi.
Up to 64 titles including Orbital, 64 MiB compressed, 192 MiB expanded, 2048 entries.
Use a permanent lowercase slug and numeric three-part versions. Example:

```sh
gh release create meteor-v1.0.0 meteor-1.0.0.zip -R Benbentwo/arcade-games-public --title Meteor --notes 'First build' --latest=false
python3 tools/catalog.py add meteor 1.0.0 Meteor meteor-1.0.0.zip
python3 tools/catalog.py publish
```

For updates reuse the slug, increase the version in all three places, and keep old
assets immutable. The helper preserves earlier entries and their storage origins.
Do not reuse a port or replace a published version. A signed package is trusted game
code. Review every update for safety and save compatibility. Use a single publishing
checkout and keep its latest catalog. Renew within 180 days using
`python3 tools/catalog.py renew` then `python3 tools/catalog.py publish`.
Key compromise requires an OS update to revoke authorization. The separate OS beta
manifest has its own expiry. Catalog publication does not renew it.
