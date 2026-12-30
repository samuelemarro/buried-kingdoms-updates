#!/usr/bin/env python3
"""Install pinned Buried Kingdoms releases. Python 3.11+, standard library only."""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse
import urllib.request
import uuid
import zipfile

REPO = 'samuelemarro/buried-kingdoms-updates'
RAW = f'https://raw.githubusercontent.com/{REPO}/main'
SETTINGS = Path.home() / '.config/buried-kingdoms-updater/settings.json'
VERSION = '1.0.0'


class UpdateError(Exception):
    pass


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + '\n').encode()


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.aura-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.aura-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as dst, Path(source).open('rb') as src:
            shutil.copyfileobj(src, dst, 1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def safe_path(root, relative):
    if not isinstance(relative, str) or not relative or '\\' in relative or ':' in relative:
        raise UpdateError(f'Invalid relative path: {relative!r}')
    p = PurePosixPath(relative)
    if p.is_absolute() or any(x in ('..', '.') for x in relative.split('/')):
        raise UpdateError(f'Unsafe relative path: {relative!r}')
    target = root.joinpath(*p.parts)
    for candidate in [target, *target.parents]:
        if candidate == root:
            break
        if candidate.is_symlink() or (hasattr(candidate, 'is_junction') and candidate.is_junction()):
            raise UpdateError(f'Refusing linked path: {candidate}')
        if os.name == 'nt' and candidate.exists() and getattr(candidate.stat(), 'st_file_attributes', 0) & 0x400:
            raise UpdateError(f'Refusing Windows reparse point: {candidate}')
    if not target.resolve().is_relative_to(root.resolve()):
        raise UpdateError('Path leaves instance')
    return target


def https_request(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise UpdateError('Downloads require an HTTPS URL without embedded credentials')
    return urllib.request.Request(url, headers={'User-Agent': f'Buried-Kingdoms-Updater/{VERSION}'})


def fetch_json(url):
    with urllib.request.urlopen(https_request(url), timeout=60) as response:
        if urllib.parse.urlsplit(response.url).scheme != 'https':
            raise UpdateError('Refusing non-HTTPS redirect')
        data = response.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise UpdateError('Manifest is unexpectedly large')
    return data


def load_manifest(local=None, release=None):
    if local:
        data = Path(local).read_bytes()
    else:
        if release:
            if not re.fullmatch(r'v?\d+\.\d+\.\d+(?:[-.][A-Za-z0-9]+)*', release):
                raise UpdateError('Invalid release version')
            tag = release if release.startswith('v') else 'v' + release
            pointer = json.loads(fetch_json(f'{RAW}/releases/{tag}.json'))
        else:
            pointer = json.loads(fetch_json(f'{RAW}/stable.json'))
        data = fetch_json(pointer['manifest_url'])
        if hashlib.sha256(data).hexdigest() != pointer['manifest_sha256']:
            raise UpdateError('Release manifest checksum mismatch; no files changed')
    manifest = json.loads(data)
    validate_manifest(manifest)
    return manifest


def validate_manifest(m):
    if m.get('schema') != 1 or m.get('minimum_updater', 1) > 2:
        raise UpdateError('Unsupported manifest; download the current updater')
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:[-.][A-Za-z0-9]+)*', m.get('version', '')):
        raise UpdateError('Invalid release version')
    paths, mod_ids = set(), set()
    for item in m['files']:
        path = item['path']
        safe_path(Path.cwd(), path)
        if not path.startswith(('mods/', 'shaderpacks/', 'config/')):
            raise UpdateError(f'Unmanaged destination: {path}')
        if path.lower() in paths:
            raise UpdateError('Duplicate release destination')
        paths.add(path.lower())
        if not re.fullmatch('[a-f0-9]{64}', item.get('sha256', '')) or item.get('size', -1) < 0:
            raise UpdateError('Invalid file checksum or size')
        https_request(item['url'])
        if item.get('assembly'):
            a = item['assembly']
            https_request(a['url'])
            if not re.fullmatch('[a-f0-9]{64}', a.get('sha256', '')) or not 0 <= a.get('size', -1) <= 8 * 1024 * 1024:
                raise UpdateError('Invalid assembly recipe checksum or size')
        if item.get('normalize_mixinextras'):
            source=item['normalize_mixinextras'];https_request(source['url'])
            if not re.fullmatch('[a-f0-9]{64}',source.get('sha256','')) or source.get('size',-1)<0:
                raise UpdateError('Invalid dependency-normalization source')
        ids = set(item.get('mod_ids', []))
        if mod_ids & ids:
            raise UpdateError('Duplicate managed mod identity')
        mod_ids |= ids
        if path.startswith('mods/') and (not ids or not path.endswith('.jar')):
            raise UpdateError('Mod artifacts must declare their identities')
        if path.startswith('config/') and item.get('policy') != 'create-only':
            raise UpdateError('Configuration files must preserve existing settings')


def jar_ids(path):
    try:
        with zipfile.ZipFile(path) as z:
            if 'META-INF/mods.toml' not in z.namelist():
                return set()
            t = tomllib.loads(z.read('META-INF/mods.toml').decode('utf-8-sig'))
            return {mod['modId'] for mod in t.get('mods', [])}
    except (OSError, zipfile.BadZipFile, ValueError, KeyError) as e:
        raise UpdateError(f'Cannot inspect mod {path.name}: {e}') from e


def verify_artifact(path, item):
    if not path.is_file() or path.stat().st_size != item['size'] or sha(path) != item['sha256']:
        raise UpdateError(f'Checksum or size mismatch: {item["path"]}')
    if item.get('mod_ids') and jar_ids(path) != set(item['mod_ids']):
        raise UpdateError(f'Mod identity mismatch: {item["path"]}')


def download(item, cache):
    target = safe_path(cache, item['sha256'])
    if target.exists():
        try:
            verify_artifact(target, item)
            return target
        except UpdateError:
            target.unlink()
    cache.mkdir(parents=True, exist_ok=True)
    if item.get('normalize_mixinextras'):
        from jar_compat import normalize_mixinextras
        source=download(dict(item['normalize_mixinextras'],path='original-dependency.jar'),cache)
        result=normalize_mixinextras(source.read_bytes())
        if len(result)!=item['size'] or hashlib.sha256(result).hexdigest()!=item['sha256']:
            raise UpdateError('Normalized dependency checksum mismatch')
        atomic_bytes(target,result);verify_artifact(target,item);return target
    if item.get('assembly'):
        from assemble import assemble
        recipe_path = download(dict(item['assembly'], path='assembly-recipe.json'), cache)
        recipe = json.loads(recipe_path.read_text())
        result = assemble(recipe, cache, download, https_request, UpdateError)
        if len(result) != item['size'] or hashlib.sha256(result).hexdigest() != item['sha256']:
            raise UpdateError('Assembled JAR checksum mismatch; no game files changed')
        atomic_bytes(target, result)
        verify_artifact(target, item)
        return target
    fd, temporary = tempfile.mkstemp(prefix='download-', dir=cache)
    try:
        with os.fdopen(fd, 'wb') as out, urllib.request.urlopen(https_request(item['url']), timeout=90) as response:
            if urllib.parse.urlsplit(response.url).scheme != 'https':
                raise UpdateError('Refusing non-HTTPS redirect')
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > item['size']:
                    raise UpdateError(f'Download exceeded declared size: {item["path"]}')
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        verify_artifact(Path(temporary), item)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return target


def detect_versions(instance, minecraft=None, forge=None):
    cf = instance / 'minecraftinstance.json'
    prism = instance.parent / 'mmc-pack.json'
    if cf.is_file():
        d = json.loads(cf.read_text(encoding='utf-8-sig'))
        return d['gameVersion'], d['baseModLoader']['forgeVersion']
    if prism.is_file():
        d = {c['uid']: c['version'] for c in json.loads(prism.read_text())['components']}
        return d.get('net.minecraft'), d.get('net.minecraftforge')
    if minecraft and forge:
        return minecraft, forge
    raise UpdateError('Cannot identify Minecraft/Forge. Select the CurseForge instance or Prism .minecraft folder, or supply --minecraft-version and --forge-version.')


def game_closed():
    if os.name == 'nt':
        script = "@(Get-CimInstance Win32_Process -Filter \"Name='java.exe' OR Name='javaw.exe'\" -ErrorAction Stop | Where-Object { $_.CommandLine -match 'minecraft|forge|bootstraplauncher|cpw.mods' }).Count"
        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True, timeout=30, creationflags=0x08000000)
        if r.returncode or not r.stdout.strip().isdigit():
            raise UpdateError('Could not verify that Minecraft is closed')
        running = int(r.stdout.strip()) > 0
    else:
        r = subprocess.run(['ps', '-axo', 'comm=,args='], capture_output=True, text=True, timeout=15)
        if r.returncode:
            raise UpdateError('Could not inspect running Minecraft processes')
        running = any('java' in line.split(None, 1)[0].lower() and re.search(r'minecraft|forge|bootstraplauncher|cpw.mods', line, re.I) for line in r.stdout.splitlines() if line.strip())
    if running:
        raise UpdateError('Close Minecraft before updating or rolling back; no game files changed')


@contextlib.contextmanager
def instance_lock(instance):
    path = safe_path(instance, '.aura-updater/lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as f:
        if not path.stat().st_size:
            f.write(b'0')
            f.flush()
        f.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise UpdateError('Another updater is using this instance') from e
        try:
            yield
        finally:
            f.seek(0)
            if os.name == 'nt':
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def plan(instance, m, with_shader=False, recommended=False, minecraft=None, forge=None, allow_downgrade=False):
    if not instance.is_dir() or not (instance / 'mods').is_dir():
        raise UpdateError('Select an existing Buried Kingdoms instance containing a mods directory')
    safe_path(instance, 'mods')
    mc, fv = detect_versions(instance, minecraft, forge)
    if mc != m['minecraft'] or fv not in m['forge_versions']:
        raise UpdateError(f'Expected Minecraft {m["minecraft"]}, Forge {m["forge_versions"]}; found {mc}, {fv}')
    state = safe_path(instance, '.aura-updater/installed.json')
    if state.exists() and not allow_downgrade:
        old = json.loads(state.read_text())['version']
        if tuple(map(int, old.split('.')[:3])) > tuple(map(int, m['version'].split('.')[:3])):
            raise UpdateError('This is a downgrade. Use rollback, or explicitly pass --allow-downgrade after backing up worlds.')
    jars = {}
    for path in sorted((instance / 'mods').glob('*.jar')):
        safe_path(instance, path.relative_to(instance).as_posix())
        jars[path] = jar_ids(path)
        if 'bk_realms' in jars[path] and not allow_downgrade:
            with zipfile.ZipFile(path) as archive:
                metadata = tomllib.loads(archive.read('META-INF/mods.toml').decode('utf-8-sig'))
            old = next(mod.get('version', '') for mod in metadata['mods'] if mod['modId'] == 'bk_realms')
            old_numbers = re.match(r'^(\d+)\.(\d+)\.(\d+)', old)
            if old_numbers and tuple(map(int, old_numbers.groups())) > tuple(map(int, m['version'].split('.')[:3])):
                raise UpdateError('Installed Aura is newer than this release. A downgrade requires --allow-downgrade and a compatible world backup.')
    changes, artifacts = {}, {}
    for item in m['files']:
        if item.get('optional') == 'shader' and not with_shader:
            continue
        dest = safe_path(instance, item['path'])
        if dest.exists() and item.get('policy') == 'create-only':
            continue
        wanted = set(item.get('mod_ids', []))
        for path, ids in jars.items():
            if ids & wanted:
                if not ids <= wanted:
                    raise UpdateError(f'{path.name} bundles additional mods; refusing to remove it')
                if path != dest:
                    changes[path.relative_to(instance).as_posix()] = None
        if dest.exists() and wanted and jars.get(dest) != wanted:
            raise UpdateError(f'Target filename belongs to a different mod: {dest.name}')
        if not dest.exists() or sha(dest) != item['sha256']:
            changes[item['path']] = item['sha256']
            artifacts[item['path']] = item
    inline = {}
    if recommended:
        cf = safe_path(instance, 'minecraftinstance.json')
        if cf.exists():
            d = json.loads(cf.read_text(encoding='utf-8-sig'))
            if d.get('javaArgsOverride') == '-XX:+UseZGC':
                d['javaArgsOverride'] = '-XX:+UseG1GC'
                inline['minecraftinstance.json'] = json_bytes(d)
        oc = safe_path(instance, 'config/oculus.properties')
        if with_shader and oc.exists():
            original = oc.read_bytes()
            updated = re.sub(rb'(?m)^shaderPack=ComplementaryReimagined_r5\.8\.1\.zip(?=\r?$)', b'shaderPack=ComplementaryReimagined_r5.8.1_Aura-1.20.1-r3.zip', original)
            if updated != original:
                inline['config/oculus.properties'] = updated
    for rel, data in inline.items():
        changes[rel] = hashlib.sha256(data).hexdigest()
    before = {rel: sha(safe_path(instance, rel)) if safe_path(instance, rel).is_file() else None for rel in changes}
    return {'version': m['version'], 'changes': changes, 'before': before, 'artifacts': artifacts, 'inline': inline}


def pending_transaction(instance):
    root = safe_path(instance, '.aura-updater/backups')
    if root.exists():
        for path in sorted(root.glob('*/journal.json')):
            journal = json.loads(path.read_text())
            if journal['status'] in ('prepared', 'applying'):
                raise UpdateError(f'Interrupted update found. Run rollback --backup {path.parent.name} before continuing.')


def restore(instance, backup, journal):
    if Path(journal['instance']).resolve() != instance.resolve():
        raise UpdateError('Backup belongs to a different instance')
    # Validate every input before restoring anything. Do not overwrite later edits.
    for rel, old in journal['before'].items():
        target = safe_path(instance, rel)
        current = sha(target) if target.is_file() else None
        if current not in (old, journal['after'][rel]):
            raise UpdateError(f'{rel} changed after the update; preserve that edit before rolling back')
        if old is not None and sha(safe_path(backup / 'files', rel)) != old:
            raise UpdateError(f'Backup verification failed: {rel}')
    for rel, old in journal['before'].items():
        target = safe_path(instance, rel)
        if old is None:
            if target.exists():
                target.unlink()
        else:
            atomic_copy(safe_path(backup / 'files', rel), target)
    journal['status'] = 'rolled-back'
    atomic_bytes(backup / 'journal.json', json_bytes(journal))


def apply(instance, p, cache, check_game=game_closed):
    check_game()
    with instance_lock(instance):
        pending_transaction(instance)
        if not p['changes']:
            print(f'Already current: Aura {p["version"]}. No game files changed.')
            return None
        sources = {}
        required = sum(x['size'] for x in p['artifacts'].values())
        required += sum(safe_path(instance, rel).stat().st_size for rel, old in p['before'].items() if old)
        if shutil.disk_usage(instance).free < required + 256 * 1024 * 1024:
            raise UpdateError('Not enough space for downloads, staging, and verified backups')
        cache.mkdir(parents=True, exist_ok=True)
        for rel, item in p['artifacts'].items():
            print(f'Preparing {rel}', flush=True)
            if item.get('normalize_mixinextras'):
                source=item['normalize_mixinextras'];base_cache=cache/source['sha256']
                if not base_cache.exists():
                    for existing in (instance/'mods').glob('*.jar'):
                        if existing.stat().st_size==source['size'] and sha(existing)==source['sha256']:
                            atomic_copy(existing,base_cache);break
            # Reuse an identical installed JAR even when its filename differs.
            cached = cache / item['sha256']
            if not cached.exists():
                for existing in (instance / 'mods').glob('*.jar'):
                    if existing.stat().st_size == item['size'] and sha(existing) == item['sha256']:
                        atomic_copy(existing, cached)
                        break
            sources[rel] = download(item, cache)
        for rel, data in p['inline'].items():
            target = cache / hashlib.sha256(data).hexdigest()
            atomic_bytes(target, data)
            sources[rel] = target
        check_game()
        for rel, old in p['before'].items():
            target = safe_path(instance, rel)
            now = sha(target) if target.is_file() else None
            if now != old:
                raise UpdateError(f'{rel} changed while preparing the update; try again')
        stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
        backup = safe_path(instance, '.aura-updater/backups/' + stamp)
        backup.mkdir(parents=True)
        state_rel = '.aura-updater/installed.json'
        state = safe_path(instance, state_rel)
        before = dict(p['before'])
        before[state_rel] = sha(state) if state.exists() else None
        installed = json_bytes({'version': p['version'], 'installed_utc': stamp, 'backup': stamp})
        state_source = cache / hashlib.sha256(installed).hexdigest()
        atomic_bytes(state_source, installed)
        sources[state_rel] = state_source
        after = dict(p['changes'], **{state_rel: sha(state_source)})
        for rel, old in before.items():
            if old:
                target = safe_path(backup / 'files', rel)
                atomic_copy(safe_path(instance, rel), target)
                if sha(target) != old:
                    raise UpdateError('Backup checksum verification failed')
        journal = {'schema': 1, 'instance': str(instance.resolve()), 'version': p['version'], 'status': 'prepared', 'before': before, 'after': after}
        atomic_bytes(backup / 'journal.json', json_bytes(journal))
        try:
            journal['status'] = 'applying'
            atomic_bytes(backup / 'journal.json', json_bytes(journal))
            for rel, expected in after.items():
                target = safe_path(instance, rel)
                if expected is None:
                    target.unlink()
                else:
                    atomic_copy(sources[rel], target)
                    if sha(target) != expected:
                        raise UpdateError(f'Installed file did not verify: {rel}')
            journal['status'] = 'complete'
            atomic_bytes(backup / 'journal.json', json_bytes(journal))
        except BaseException:
            restore(instance, backup, journal)
            raise
        print(f'Installed Aura {p["version"]}. Backup: {backup}')
        return backup


def rollback(instance, name=None, check_game=game_closed):
    check_game()
    with instance_lock(instance):
        root = safe_path(instance, '.aura-updater/backups')
        candidates = sorted(root.glob('*/journal.json'), reverse=True)
        if name:
            candidates = [safe_path(root, name + '/journal.json')]
        for path in candidates:
            journal = json.loads(path.read_text())
            if journal['status'] != 'rolled-back':
                restore(instance, path.parent, journal)
                print(f'Restored files from {path.parent.name}. Saves were not modified.')
                return
        raise UpdateError('No update backup available')


def discover():
    roots = [Path.home() / 'curseforge/minecraft/Instances', Path.home() / 'Documents/Curse/Minecraft/Instances', Path.home() / 'Documents/CurseForge/Minecraft/Instances']
    if os.environ.get('APPDATA'):
        roots += [Path(os.environ['APPDATA']) / 'PrismLauncher/instances']
    roots += [Path.home() / '.local/share/PrismLauncher/instances', Path.home() / 'Library/Application Support/PrismLauncher/instances']
    found = []
    for root in roots:
        if root.is_dir():
            for folder in root.iterdir():
                for target in [folder, folder / '.minecraft', folder / 'minecraft']:
                    if (target / 'mods').is_dir():
                        found.append(str(target))
    print(json.dumps(sorted(set(found)), indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan', 'update', 'rollback', 'configure', 'discover'])
    parser.add_argument('--instance', type=Path)
    parser.add_argument('--manifest', type=Path, help='Use a local release manifest (offline/testing)')
    parser.add_argument('--release', help='Pin a published version instead of stable')
    parser.add_argument('--with-shader', action='store_true', help='Install the optional reviewed shader companion')
    parser.add_argument('--recommended-settings', action='store_true', help='Migrate the known ZGC override to G1; select the companion only if the original shader was selected')
    parser.add_argument('--allow-downgrade', action='store_true')
    parser.add_argument('--minecraft-version')
    parser.add_argument('--forge-version')
    parser.add_argument('--cache-dir', type=Path)
    parser.add_argument('--backup', help='Specific rollback backup identifier')
    args = parser.parse_args(argv)
    try:
        if args.command == 'discover':
            discover()
            return 0
        settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
        instance = args.instance or (Path(settings['instance']) if settings.get('instance') else None)
        if instance is None:
            raise UpdateError('Supply --instance once, or run discover then configure --instance PATH')
        instance = instance.expanduser().resolve()
        if args.command == 'configure':
            if not (instance / 'mods').is_dir():
                raise UpdateError('Instance must contain a mods directory')
            atomic_bytes(SETTINGS, json_bytes({'instance': str(instance)}))
            print(f'Remembered instance: {instance}')
            return 0
        if args.command == 'rollback':
            rollback(instance, args.backup)
            return 0
        manifest = load_manifest(args.manifest, args.release)
        p = plan(instance, manifest, args.with_shader, args.recommended_settings, args.minecraft_version, args.forge_version, args.allow_downgrade)
        print(json.dumps({'version': p['version'], 'instance': str(instance), 'install_or_replace': [x for x,v in p['changes'].items() if v], 'remove_old_versions': [x for x,v in p['changes'].items() if v is None], 'download_bytes': sum(x['size'] for x in p['artifacts'].values())}, indent=2))
        if args.command == 'update':
            apply(instance, p, (args.cache_dir or safe_path(instance, '.aura-updater/cache')).resolve())
        return 0
    except (UpdateError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print(f'Update stopped: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
