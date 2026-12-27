import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import update as u


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.instance = self.root / 'instance'
        (self.instance / 'mods').mkdir(parents=True)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        (self.instance / 'minecraftinstance.json').write_text(json.dumps({'gameVersion': '1.20.1', 'baseModLoader': {'forgeVersion': '47.4.21'}, 'javaArgsOverride': '-XX:+UseZGC', 'allocatedMemory': 6144, 'personal': 'preserve'}))
        self.item = self.artifact('bk_realms', '6.4.3', 'aura-6.4.3.jar')
        self.manifest = {'schema': 1, 'version': '6.4.3', 'minecraft': '1.20.1', 'forge_versions': ['47.4.21', '47.4.22'], 'files': [self.item]}
        self.write_jar(self.instance / 'mods/old-aura.jar', 'bk_realms', '6.3.0')
        self.write_jar(self.instance / 'mods/unrelated.jar', 'unrelated', '1.0.0')
        (self.instance / 'saves/world').mkdir(parents=True)
        (self.instance / 'saves/world/level.dat').write_bytes(b'valuable world progress')
        (self.instance / 'options.txt').write_bytes(b'personal graphics and keybindings')

    def write_jar(self, path, mod, version):
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr('META-INF/mods.toml', f'[[mods]]\nmodId="{mod}"\nversion="{version}"\n')
        return path

    def artifact(self, mod, version, name):
        path = self.write_jar(self.root / name, mod, version)
        digest = u.sha(path)
        (self.cache / digest).write_bytes(path.read_bytes())
        return {'path': 'mods/' + name, 'sha256': digest, 'size': path.stat().st_size, 'mod_ids': [mod], 'url': 'https://example.com/' + name}

    def snapshot(self):
        return {p.relative_to(self.instance).as_posix(): p.read_bytes() for p in self.instance.rglob('*') if p.is_file() and '.aura-updater' not in p.parts}

    def planned(self, **kw):
        return u.plan(self.instance, self.manifest, **kw)

    def install(self, **kw):
        return u.apply(self.instance, self.planned(**kw), self.cache, check_game=lambda: None)

    def test_update_preserves_saves_settings_and_unrelated_mods(self):
        before = self.snapshot()
        backup = self.install()
        self.assertTrue(backup.is_dir())
        self.assertFalse((self.instance / 'mods/old-aura.jar').exists())
        u.verify_artifact(self.instance / self.item['path'], self.item)
        after = self.snapshot()
        for path, data in before.items():
            if path != 'mods/old-aura.jar':
                self.assertEqual(after[path], data, path)

    def test_second_update_is_noop_including_mtimes(self):
        self.install()
        before = {p: p.stat().st_mtime_ns for p in self.instance.rglob('*') if p.is_file()}
        self.assertIsNone(self.install())
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.instance.rglob('*') if p.is_file()})

    def test_rollback_restores_byte_for_byte(self):
        before = self.snapshot()
        self.install()
        u.rollback(self.instance, check_game=lambda: None)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.instance / '.aura-updater/installed.json').exists())

    def test_duplicate_and_renamed_jar_removed_by_mod_id(self):
        self.write_jar(self.instance / 'mods/renamed-copy.jar', 'bk_realms', '6.2.0')
        self.install()
        found = [p for p in (self.instance / 'mods').glob('*.jar') if 'bk_realms' in u.jar_ids(p)]
        self.assertEqual([p.name for p in found], ['aura-6.4.3.jar'])

    def test_wrong_version_rejected_without_writes(self):
        before = self.snapshot()
        self.manifest['minecraft'] = '1.21.1'
        with self.assertRaises(u.UpdateError):
            self.planned()
        self.assertEqual(before, self.snapshot())

    def test_unknown_loader_rejected(self):
        self.manifest['forge_versions'] = ['47.4.99']
        with self.assertRaises(u.UpdateError):
            self.planned()

    def test_prism_metadata(self):
        (self.instance / 'minecraftinstance.json').unlink()
        (self.root / 'mmc-pack.json').write_text(json.dumps({'components': [{'uid': 'net.minecraft', 'version': '1.20.1'}, {'uid': 'net.minecraftforge', 'version': '47.4.21'}]}))
        self.assertEqual(u.detect_versions(self.instance), ('1.20.1', '47.4.21'))

    def test_missing_metadata_requires_explicit_versions(self):
        (self.instance / 'minecraftinstance.json').unlink()
        with self.assertRaises(u.UpdateError):
            self.planned()
        self.assertTrue(self.planned(minecraft='1.20.1', forge='47.4.21')['changes'])

    def test_game_running_stops_before_mutation(self):
        before = self.snapshot()
        def running():
            raise u.UpdateError('Minecraft is running')
        with self.assertRaises(u.UpdateError):
            u.apply(self.instance, self.planned(), self.cache, check_game=running)
        self.assertEqual(before, self.snapshot())

    def test_game_started_during_download_stops_before_mutation(self):
        before = self.snapshot()
        calls = []
        def check():
            calls.append(1)
            if len(calls) == 2:
                raise u.UpdateError('Minecraft was opened')
        with self.assertRaises(u.UpdateError):
            u.apply(self.instance, self.planned(), self.cache, check_game=check)
        self.assertEqual(before, self.snapshot())

    def test_bad_cache_and_failed_download_leave_game_unchanged(self):
        before = self.snapshot()
        (self.cache / self.item['sha256']).write_bytes(b'corrupt')
        with patch.object(u.urllib.request, 'urlopen', side_effect=OSError('offline')):
            with self.assertRaises(OSError):
                self.install()
        self.assertEqual(before, self.snapshot())

    def test_bad_download_never_installs(self):
        before = self.snapshot()
        (self.cache / self.item['sha256']).unlink()
        response = io.BytesIO(b'invalid jar')
        response.url = self.item['url']
        with patch.object(u.urllib.request, 'urlopen', return_value=response):
            with self.assertRaises(u.UpdateError):
                self.install()
        self.assertEqual(before, self.snapshot())

    def test_partial_transaction_failure_automatically_restores(self):
        before = self.snapshot()
        real = u.atomic_copy
        def fail_once(source, target):
            if target == self.instance / self.item['path']:
                raise OSError('simulated locked target')
            return real(source, target)
        with patch.object(u, 'atomic_copy', side_effect=fail_once):
            with self.assertRaises(OSError):
                self.install()
        self.assertEqual(before, self.snapshot())
        journals = list((self.instance / '.aura-updater/backups').glob('*/journal.json'))
        self.assertEqual(json.loads(journals[0].read_text())['status'], 'rolled-back')

    def test_interrupted_transaction_requires_recovery(self):
        backup = self.install()
        j = json.loads((backup / 'journal.json').read_text())
        j['status'] = 'applying'
        (backup / 'journal.json').write_bytes(u.json_bytes(j))
        with self.assertRaises(u.UpdateError):
            self.install()
        u.rollback(self.instance, backup.name, check_game=lambda: None)
        self.assertTrue((self.instance / 'mods/old-aura.jar').exists())

    def test_rollback_refuses_later_user_edits(self):
        self.install()
        (self.instance / self.item['path']).write_bytes(b'user changed this')
        before = self.snapshot()
        with self.assertRaises(u.UpdateError):
            u.rollback(self.instance, check_game=lambda: None)
        self.assertEqual(before, self.snapshot())

    def test_rollback_checks_backup_before_touching_files(self):
        backup = self.install()
        (backup / 'files/mods/old-aura.jar').write_bytes(b'corrupt backup')
        before = self.snapshot()
        with self.assertRaises(u.UpdateError):
            u.rollback(self.instance, check_game=lambda: None)
        self.assertEqual(before, self.snapshot())

    def test_configuration_create_only_preserves_user_values(self):
        (self.instance / 'config').mkdir()
        path = self.instance / 'config/aura.toml'
        path.write_bytes(b'customized=true')
        item = {'path': 'config/aura.toml', 'sha256': '0' * 64, 'size': 1, 'url': 'https://example.com/aura.toml', 'policy': 'create-only'}
        self.manifest['files'].append(item)
        self.install()
        self.assertEqual(path.read_bytes(), b'customized=true')

    def test_shader_opt_in_does_not_change_selection_or_enable(self):
        (self.instance / 'config').mkdir()
        oc = self.instance / 'config/oculus.properties'
        oc.write_bytes(b'shaderPack=MyOwnShader.zip\nenableShaders=false\n')
        self.install(recommended=True, with_shader=True)
        self.assertEqual(oc.read_bytes(), b'shaderPack=MyOwnShader.zip\nenableShaders=false\n')

    def test_recommended_settings_are_narrow_and_reversible(self):
        (self.instance / 'config').mkdir()
        oc = self.instance / 'config/oculus.properties'
        oc.write_bytes(b'shaderPack=ComplementaryReimagined_r5.8.1.zip\r\nenableShaders=false\r\n')
        before = self.snapshot()
        self.install(recommended=True, with_shader=True)
        profile = json.loads((self.instance / 'minecraftinstance.json').read_text())
        self.assertEqual(profile['javaArgsOverride'], '-XX:+UseG1GC')
        self.assertEqual(profile['allocatedMemory'], 6144)
        self.assertEqual(profile['personal'], 'preserve')
        self.assertIn(b'enableShaders=false\r\n', oc.read_bytes())
        self.assertIn(b'_Aura-1.20.1-r3.zip', oc.read_bytes())
        u.rollback(self.instance, check_game=lambda: None)
        self.assertEqual(before, self.snapshot())

    def test_arbitrary_jvm_settings_preserved(self):
        cf = self.instance / 'minecraftinstance.json'
        d = json.loads(cf.read_text())
        d['javaArgsOverride'] = '-XX:+UseZGC -Dmy.setting=1'
        cf.write_text(json.dumps(d))
        original = cf.read_bytes()
        self.install(recommended=True)
        self.assertEqual(cf.read_bytes(), original)

    def test_manifest_rejects_traversal_and_save_targets(self):
        for path in ['../saves/level.dat', 'C:/evil.jar', '/absolute.jar', 'mods/../../evil.jar', 'mods\\evil.jar', 'saves/level.dat']:
            with self.subTest(path=path):
                m = copy.deepcopy(self.manifest)
                m['files'][0]['path'] = path
                with self.assertRaises(u.UpdateError):
                    u.validate_manifest(m)

    def test_http_and_embedded_credentials_rejected(self):
        for url in ['http://example.com/mod.jar', 'https://user:secret@example.com/mod.jar', 'file:///tmp/mod.jar']:
            with self.assertRaises(u.UpdateError):
                u.https_request(url)

    def test_symlink_cannot_escape_instance(self):
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            (self.instance / 'config').symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest('Host does not permit symlinks')
        with self.assertRaises(u.UpdateError):
            u.safe_path(self.instance, 'config/aura.toml')

    def test_target_filename_owned_by_other_mod_is_preserved(self):
        self.write_jar(self.instance / self.item['path'], 'other_mod', '1.0')
        before = self.snapshot()
        with self.assertRaises(u.UpdateError):
            self.planned()
        self.assertEqual(before, self.snapshot())

    def test_mod_jar_identity_must_match_declared_checksum(self):
        wrong = self.artifact('different_mod', '1.0.0', 'different.jar')
        wrong['mod_ids'] = ['bk_realms']
        with self.assertRaises(u.UpdateError):
            u.verify_artifact(self.cache / wrong['sha256'], wrong)

    def test_change_during_preparation_is_preserved(self):
        p = self.planned()
        (self.instance / 'mods/old-aura.jar').write_bytes(b'edited after plan')
        before = self.snapshot()
        with self.assertRaises(u.UpdateError):
            u.apply(self.instance, p, self.cache, check_game=lambda: None)
        self.assertEqual(before, self.snapshot())

    def test_disk_space_guard(self):
        before = self.snapshot()
        with patch.object(u.shutil, 'disk_usage', return_value=type('Space', (), {'free': 1})()):
            with self.assertRaises(u.UpdateError):
                self.install()
        self.assertEqual(before, self.snapshot())

    def test_pinned_manifest_hash_is_verified(self):
        pointer = {'manifest_url': 'https://example.com/manifest.json', 'manifest_sha256': '0' * 64}
        with patch.object(u, 'fetch_json', side_effect=[u.json_bytes(pointer), u.json_bytes(self.manifest)]):
            with self.assertRaises(u.UpdateError):
                u.load_manifest()

    def test_lock_excludes_a_second_updater(self):
        with u.instance_lock(self.instance):
            with self.assertRaises(u.UpdateError):
                with u.instance_lock(self.instance):
                    self.fail('second lock acquired')

    def test_downgrade_requires_explicit_option(self):
        self.install()
        self.manifest['version'] = '6.3.0'
        with self.assertRaises(u.UpdateError):
            self.planned()
        self.planned(allow_downgrade=True)

    def test_newer_aura_is_detected_before_first_managed_update(self):
        self.write_jar(self.instance / 'mods/old-aura.jar', 'bk_realms', '6.5.0')
        with self.assertRaises(u.UpdateError):
            self.planned()
        self.planned(allow_downgrade=True)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows-specific junction')
    def test_windows_junction_is_not_followed(self):
        import subprocess
        outside = self.root / 'outside'
        outside.mkdir()
        junction = self.instance / 'config'
        command = "New-Item -ItemType Junction -Path '" + str(junction).replace("'", "''") + "' -Target '" + str(outside).replace("'", "''") + "' | Out-Null"
        result = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', command], capture_output=True, text=True)
        if result.returncode:
            self.skipTest('Host cannot create junctions')
        with self.assertRaises(u.UpdateError):
            u.safe_path(self.instance, 'config/aura.toml')


if __name__ == '__main__':
    unittest.main()
