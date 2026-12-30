# Create compatibility components in 6.4.8

- Create 6.0.8: Creators of Create; downloaded directly from Modrinth.
- Oculus/Flywheel compatibility 2.0.3: upstream project; downloaded directly from Modrinth.
- Veil 1.0.0.296 slim: FoundryMC; downloaded directly from its published Maven repository.
- Sable Forge 2.0.5-port.1: original Sable authors and the kokkas56 Forge port;
  downloaded from its upstream release. Its PolyForm Shield licence and required
  notices remain in the original JAR.
- Ars Nouveau 4.12.7 and Visuality 2.0.2: upstream authors. The updater reuses each installed upstream
  JAR when available and changes only `META-INF/jarjar/metadata.json`, unifying
  its legacy MixinExtras Maven group with the current group. All classes, artwork,
  recipes and notices are preserved. The modified JAR is assembled locally,
  not republished here.
- Create Aeronautics, Simulated and Offroad: The Simulated Team. Community
  Minecraft 1.20.1 Forge backport by kokkas56, based on NotAsher999's port.
  Source: https://github.com/kokkas56/Create-Aeronautics-1.20.1-Forge
  Commit: de310105fedf350f0fa08a85d60409475f95dcaf.

Aeronautics code is MIT-licensed. Its copyright and full licence accompany the
code archive and assembled JAR. The authors reserve rights to their artwork;
this release does not republish that artwork. The updater fetches exact resources
directly from the immutable upstream commit and verifies every digest before
assembling the locally installed JAR. Optional soundtrack assets and their
initializer are omitted. The local code patch also supports a separate build
output directory. No gameplay code was changed in the community backport.

The final JAR uses deterministic uncompressed ZIP entries; all 4,700 original
non-directory entries are preserved exactly, including nested JAR contents.
The only additional entry is the explicit Aeronautics licence notice.

This remains an experimental backport. The reviewed client can log one early
Sable snapshot warning while a saved flying contraption is loading; persistence
and resumed powered flight were checked separately. It is not a long multiplayer
soak-test guarantee. Keep world backups before building extensively with it.
