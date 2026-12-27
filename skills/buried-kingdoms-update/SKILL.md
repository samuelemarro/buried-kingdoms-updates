---
name: buried-kingdoms-update
description: Install, update, inspect, or roll back the published Buried Kingdoms Aura client release using its public GitHub updater. Use for existing Buried Kingdoms instances, not development builds or remote server deployment.
---

Use the tested updater at `https://github.com/samuelemarro/buried-kingdoms-updates`.
The release repository is public; no GitHub login, SSH, or Tailscale is needed.

Fetch `https://github.com/samuelemarro/buried-kingdoms-updates/releases/latest/download/buried-kingdoms-updater.zip`
and the accompanying `SHA256SUMS.txt`. Verify the archive's SHA-256 against its
entry before extracting into a local tools directory. Read its `README.md` for
the command interface. Use Python 3.11+; no package installation or compilation is
needed. Keep the downloaded updater available for subsequent requests, refreshing
it from the published release when updating.

Determine the intended instance from the request and remembered updater settings.
Use `python update.py discover` if needed. If multiple instances are plausible,
ask which one; do not silently select Main or Dev. `configure --instance PATH`
remembers the chosen folder. Paths are machine-specific, never copy another
machine's `minecraftinstance.json` or updater settings.

Run `plan`, inspect the proposed paths/version, then `update` for an authorized
update request. The script enforces checksums, supported Minecraft/Forge,
closed-game checks, backups, duplicate-mod handling, and transaction recovery.
Do not bypass its checks or replace it with an improvised whole-folder copy.
If Minecraft is running, ask the user to close it normally; do not kill it.
The optional `--with-shader --recommended-settings` flags require the user to
want those visual/performance changes; ordinary updates preserve personal choices.

If a transfer fails, retry once. If it still fails, report the concrete missing
file or error and retain the current installation. Do not substitute mod versions
or fetch unofficial mirrors. Use `rollback` for failed/interrupted transactions;
preserve the reported backup. A post-update edit may require user input before
rollback can overwrite it. Never alter saves or automatically downgrade a world.

Stable is pinned by `stable.json`, not by the newest development commit. Report
the installed version and backup location (or that it was already current). This
skill does not authorize publishing releases, changing stable, modifying the base
launcher installation, or deploying to a server.
