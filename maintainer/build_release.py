"""Package an explicitly selected, tested installation; never enumerate saves/configs."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tomllib
import urllib.parse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from update import REPO, sha, json_bytes, validate_manifest

CUSTOM = {'bk_realms', 'buriedkingdomssharedwaystones', 'buried_kingdoms_trades'}
SHADER = 'ComplementaryReimagined_r5.8.1_Aura-1.20.1-r3.zip'


def build(instance, version, expected_hash, include_shader=True, dependency_pins=None):
    out = ROOT / 'dist' / ('v' + version)
    out.mkdir(parents=True, exist_ok=True)
    profile = json.loads((instance / 'minecraftinstance.json').read_text(encoding='utf-8-sig'))
    pins = json.loads(dependency_pins.read_text()) if dependency_pins else {}
    upstream = {a.get('installedFile', {}).get('fileName'): a.get('installedFile', {}).get('downloadUrl') for a in profile['installedAddons']}
    inventory, mod_files, embedded_providers = {}, {}, {}
    baseline = []
    for jar in sorted((instance / 'mods').glob('*.jar')):
        with zipfile.ZipFile(jar) as z:
            if 'META-INF/mods.toml' not in z.namelist():
                continue
            data = tomllib.loads(z.read('META-INF/mods.toml').decode('utf-8-sig'))
            for entry in z.namelist():
                if entry.startswith('META-INF/jarjar/') and entry.endswith('.jar'):
                    with zipfile.ZipFile(io.BytesIO(z.read(entry))) as nested:
                        if 'META-INF/mods.toml' in nested.namelist():
                            embedded = tomllib.loads(nested.read('META-INF/mods.toml').decode('utf-8-sig'))
                            for provided in embedded.get('mods', []):
                                embedded_providers.setdefault(provided['modId'], jar.name)
                            data.setdefault('dependencies', {}).update(embedded.get('dependencies', {}))
        ids = sorted(m['modId'] for m in data['mods'])
        record = {'path': 'mods/' + jar.name, 'sha256': sha(jar), 'size': jar.stat().st_size, 'mod_ids': ids}
        inventory[jar.name] = (jar, data, record)
        baseline.append(record)
        for mod in ids:
            if mod in mod_files:
                raise ValueError(f'Duplicate mod ID in source: {mod}')
            mod_files[mod] = jar.name
    for mod, owner in embedded_providers.items():
        mod_files.setdefault(mod, owner)
    aura = inventory[mod_files['bk_realms']]
    if aura[2]['sha256'] != expected_hash:
        raise ValueError('Selected Aura differs from the verified release artifact')
    if next(m['version'] for m in aura[1]['mods'] if m['modId'] == 'bk_realms') != version:
        raise ValueError('Aura version differs from release version')
    # Include mandatory dependency closure and the reviewed optional tree integration.
    needed = set(CUSTOM) | {'dynamictrees', 'dtnatures_spirit'}
    for pinned in pins.values():
        needed.update(pinned['mod_ids'])
    queue = list(needed)
    while queue:
        mod = queue.pop()
        if mod in ('minecraft', 'forge', 'java'):
            continue
        if mod not in mod_files:
            raise ValueError(f'Missing dependency in source instance: {mod}')
        _, data, _ = inventory[mod_files[mod]]
        for dep in data.get('dependencies', {}).get(mod, []):
            dep_id = dep['modId']
            if dep.get('mandatory') and dep_id not in needed and dep_id not in ('minecraft', 'forge', 'java'):
                needed.add(dep_id)
                queue.append(dep_id)
    base = f'https://github.com/{REPO}/releases/download/v{version}/'
    files = []
    for name in sorted({mod_files[x] for x in needed}):
        jar, data, record = inventory[name]
        record = dict(record)
        if set(record['mod_ids']) & CUSTOM:
            shutil.copy2(jar, out / name)
            record['url'] = base + urllib.parse.quote(name)
            record['source'] = 'Aura release'
        elif name in pins:
            pin = pins[name]
            if any(pin[k] != record[k] for k in ('sha256', 'size', 'mod_ids')):
                raise ValueError(f'Reviewed dependency differs from source: {name}')
            record.update({k: pin[k] for k in ('url', 'source', 'assembly', 'normalize_mixinextras') if k in pin})
        else:
            if not upstream.get(name):
                raise ValueError(f'No upstream download URL recorded for {name}')
            link = urllib.parse.urlsplit(upstream[name])
            if link.scheme != 'https' or not link.hostname.endswith('.forgecdn.net') or link.username or link.password or link.query:
                raise ValueError(f'Review nonstandard upstream URL before publishing: {name}')
            record['url'] = upstream[name]
            record['source'] = 'CurseForge upstream'
        files.append(record)
    if include_shader:
        shader = instance / 'shaderpacks' / SHADER
        shutil.copy2(shader, out / SHADER)
        files.append({'path': 'shaderpacks/' + SHADER, 'sha256': sha(shader), 'size': shader.stat().st_size, 'url': base + SHADER, 'optional': 'shader', 'source': 'Aura shader companion'})
    # Only this allowlisted config is exported, and only installed when absent.
    config = instance / 'config/aura-expedition-common.toml'
    parsed = tomllib.loads(config.read_text())
    if set(parsed) != {'restrictAtlasSources', 'additionalAtlasSources', 'sameDimensionWaystones', 'hinterwinterExposure'}:
        raise ValueError('Review new Aura config keys before publishing')
    shutil.copy2(config, out / config.name)
    files.append({'path': 'config/' + config.name, 'sha256': sha(config), 'size': config.stat().st_size, 'url': base + config.name, 'policy': 'create-only', 'source': 'Aura defaults'})
    manifest = {'schema': 1, 'minimum_updater': 2 if any(f.get('assembly') or f.get('normalize_mixinextras') for f in files) else 1, 'version': version, 'minecraft': '1.20.1', 'forge_versions': ['47.4.21', '47.4.22'], 'base_pack': 'Existing Buried Kingdoms instance', 'files': files}
    validate_manifest(manifest)
    (out / 'manifest.json').write_bytes(json_bytes(manifest))
    (out / 'mod-baseline.json').write_bytes(json_bytes({'version': version, 'purpose': 'Read-only reference inventory; not an instruction to remove additional mods', 'files': baseline}))
    pointer = {'version': version, 'manifest_url': base + 'manifest.json', 'manifest_sha256': sha(out / 'manifest.json')}
    (ROOT / 'releases').mkdir(exist_ok=True)
    (ROOT / 'releases' / f'v{version}.json').write_bytes(json_bytes(pointer))
    # stable.json is promoted separately after the release downloads are verified.
    (out / 'stable-candidate.json').write_bytes(json_bytes(pointer))
    shutil.copy2(ROOT / 'update.py', out / 'update.py')
    shutil.copy2(ROOT / 'assemble.py', out / 'assemble.py')
    shutil.copy2(ROOT / 'jar_compat.py', out / 'jar_compat.py')
    shutil.copy2(ROOT / 'README.md', out / 'INSTALL.md')
    with zipfile.ZipFile(out / 'buried-kingdoms-updater.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in ['update.py', 'assemble.py', 'jar_compat.py', 'README.md', 'skills/buried-kingdoms-update/SKILL.md']:
            z.write(ROOT / rel, rel)
    allowed = {Path(x['path']).name for x in files if x['source'] != 'CurseForge upstream'} | {'manifest.json', 'mod-baseline.json', 'stable-candidate.json', 'update.py', 'assemble.py', 'jar_compat.py', 'INSTALL.md', 'buried-kingdoms-updater.zip', 'SHA256SUMS.txt', 'aeronautics-forge1201-code-bk75.zip', 'aeronautics-forge1201-assembly.json', 'THIRD-PARTY-NOTICES.md'}
    if {p.name for p in out.iterdir()} - allowed:
        raise ValueError('Unexpected files in release output; review before publishing')
    checks = ''.join(f'{sha(p)}  {p.name}\n' for p in sorted(out.iterdir()) if p.is_file() and p.name not in ['SHA256SUMS.txt', 'stable-candidate.json'])
    (out / 'SHA256SUMS.txt').write_text(checks, encoding='utf8')
    print(json.dumps({'output': str(out), 'managed_mods': len(files) - 1 - int(include_shader), 'release_assets': len(list(out.iterdir())) - 1, 'manifest_sha256': pointer['manifest_sha256']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--instance', required=True, type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--verified-aura-sha256', required=True)
    parser.add_argument('--dependency-pins', type=Path, help='Explicitly reviewed dependency URLs, hashes and assembly recipe')
    args = parser.parse_args()
    build(args.instance, args.version, args.verified_aura_sha256, dependency_pins=args.dependency_pins)
