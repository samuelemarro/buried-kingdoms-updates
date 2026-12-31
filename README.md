# Buried Kingdoms updates

Install the tested Aura release into an **existing Buried Kingdoms instance**.
Downloads are public: no GitHub account, Tailscale, SSH, or compilation needed.
The supported baseline is Minecraft **1.20.1**, Forge **47.4.21 or 47.4.22**.

Aura **6.4.9** enriches Porcelain Dominion with six woodland/shore treatments,
more groundcover and cave greenery, and habitat-specific passive wildlife.
New vegetation appears in newly explored chunks; small animal groups can also
populate visited wilderness. Existing builds, terrain and progress are preserved.
There is no dimension reset in this update.

## Use Codex

Give Codex this repository URL and say:

> Update my Buried Kingdoms instance to the stable release. Follow the repository's installation guide, preserve my saves and personal settings, and install its update skill for next time.

Codex should download the latest `buried-kingdoms-updater.zip`, read
`skills/buried-kingdoms-update/SKILL.md`, and run the included updater.
The skill can be copied to `~/.codex/skills/buried-kingdoms-update/SKILL.md`.
It fetches the updater when needed, so it does not depend on a particular clone path.

## Run it directly

Requires **Python 3.11 or later**, with no extra Python packages. Download and
extract [buried-kingdoms-updater.zip](https://github.com/samuelemarro/buried-kingdoms-updates/releases/latest/download/buried-kingdoms-updater.zip).
Use `py -3.12` on Windows if `python` points to an older installation; use `python3`
on macOS/Linux.

Close Minecraft, then run from the extracted directory:

```powershell
python update.py discover
python update.py configure --instance "C:\path\to\Buried Kingdoms"
python update.py plan
python update.py update
```

Use the folder containing `mods` and `minecraftinstance.json` for CurseForge.
For Prism Launcher, use the instance's `.minecraft` folder. Other launchers can
pass `--minecraft-version 1.20.1 --forge-version 47.4.21` explicitly.
Do not select the general Minecraft directory or the launcher installation.

`configure` remembers the instance on this machine. Future updates only need:

```powershell
python update.py update
```

`plan` is read-only. `update` obtains the version pinned in `stable.json`, verifies
its manifest and every downloaded file, and backs up affected files before
replacing anything. It identifies old/duplicate versions by their Forge mod IDs,
including renamed JARs. It checks Minecraft is closed both before downloading and
before installing. Running it again when current leaves game files unchanged.

The update includes Aura, Shared Waystones/Atlas, Trades, and their pinned
dependencies. Third-party dependencies download directly from upstream; the base
modpack is not republished here. `mod-baseline.json` in each release records the
tested full mod inventory for troubleshooting. Additional mods are preserved.
Release 6.4.8 also includes Create and an experimental community Forge backport
of Create: Aeronautics, with Sable, Veil and the Oculus/Flywheel bridge. This is
not an official Aeronautics release for Minecraft 1.20.1. The updater assembles
its reviewed JAR from licensed code and 1,366 separately verified resources
fetched directly from a pinned upstream commit. The first update takes longer;
subsequent updates reuse the verified cache. No compiler or Git is required.
Optional soundtrack files are excluded. Aura disables Veil's developer editor
before initialization to preserve compatibility with Oculus across launchers.
The updater also normalizes legacy MixinExtras dependency identifiers in
Ars Nouveau 4.12.7 and Visuality 2.0.2. Classes, recipes and artwork are unchanged. This prevents
Forge from loading two conflicting copies of the library, including on restart.

This is a client updater; server operators retain their normal stop/backup/deploy
workflow. It never connects to or restarts a server.

## Optional reviewed shader and settings

```powershell
python update.py update --with-shader --recommended-settings
```

`--with-shader` installs the reviewed Aura companion to Complementary Reimagined
5.8.1. It does not enable shaders or change the selected shader by itself.
`--recommended-settings` changes the exact CurseForge `-XX:+UseZGC` override to
`-XX:+UseG1GC`, preserving the heap setting. When used with `--with-shader`, it
selects the companion only if the original Complementary Reimagined 5.8.1 shader
was selected. Other shader choices and settings remain unchanged.

Existing Aura settings are preserved. The release defaults are only installed
when `config/aura-expedition-common.toml` is missing. Saves, progression, screenshots,
controls, server lists, and other personal settings are never update targets.

## Roll back or recover an interrupted update

```powershell
python update.py rollback
```

Backups and a transaction journal live in `.aura-updater/backups` inside the
instance. Rollback restores the most recent unrolled update. It verifies backup
files and refuses to overwrite a file edited after the update. A specific backup
can be selected with `--backup IDENTIFIER`. An interrupted install is detected on
the next run and must be rolled back before retrying. Do not remove its backup.

Rollback restores **mod/config files, not world history**. If you have played on
the newer release, restoring older mods may not be compatible with that world's
new content; retain your normal world backups. A deliberate version downgrade
requires `--release VERSION --allow-downgrade`.

## Release maintenance

See [maintainer/README.md](maintainer/README.md). Only promote `stable.json` after
the same release has been verified in production and its public downloads tested.
Do not make an untested development build the latest/stable release.

The updater and distribution metadata are separate from the development
repository. Game resources and third-party components retain their existing
licenses and attribution; this repository does not relicense those materials.
