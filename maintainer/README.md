# Publish a tested release

This repository contains the distribution tool and public release metadata, not
the development history, world saves, machine configuration, or server credentials.

1. Finish native validation and deploy the reviewed artifact through the normal
   backed-up production workflow. Record its SHA-256 and exact version.
2. Run `python -m unittest discover -s tests -v` here.
3. Package an explicitly selected production-equivalent client installation:

   ```powershell
   python maintainer/build_release.py --instance "C:\path\to\Buried Kingdoms" --version 6.4.3 --verified-aura-sha256 HASH
   ```

   The builder copies only the three custom JARs, one reviewed shader, one
   allowlisted Aura config, and the updater. Dependency URLs come from installed
   CurseForge metadata and have exact size/SHA-256 checks. It does not copy saves,
   player data, launcher profiles, general configs, or local deployment receipts.
   Review new config keys, the manifest, dependency closure and public file list.
4. Test `plan`, an update, a second no-op update, and rollback in an isolated copy.
   Check upstream downloads. Check the source artifact matches production.
5. Commit reviewed distribution source and `releases/vVERSION.json`; tag the
   distribution commit `vVERSION` and push it. This tag belongs to this repository,
   separately from the development source tag.
6. Create a GitHub **draft** release for that tag. Upload every file in
   `dist/vVERSION` except `stable-candidate.json`. Verify downloaded draft assets
   against their local hashes. Publish the release, then check anonymous downloads.
7. Copy `dist/vVERSION/stable-candidate.json` to `stable.json`, commit and push.
   Mark this production release latest. Never promote stable before successful
   validation or automatically point it at development builds.

If no game content changed, do not rebuild or replace previously published JARs.
Keep published version assets immutable in practice: corrections should use a
new release version and manifest. Preserve older assets for rollback and pinned
clients. GitHub authentication is needed only for maintainers publishing releases.
