# Buried Kingdoms release distribution

For client updates, use `skills/buried-kingdoms-update/SKILL.md` and the deterministic
`update.py` tool. Read `README.md` for installation and recovery commands.

For publishing, follow `maintainer/README.md`. This public repository must contain
only reviewed distribution source, documentation and release pointers. Exclude
saves, logs, launcher profiles, local usernames/paths, credentials and development
archives. Release binaries belong in GitHub Releases, not Git history.

Run `python -m unittest discover -s tests -v` after updater changes. Test in an
isolated fixture; never use a player's actual instance for mutation tests.
