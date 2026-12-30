import io,json,hashlib,sys,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import update as u
from assemble import archive
from jar_compat import normalize_mixinextras

class CompatibilityTests(unittest.TestCase):
    def fixture(self):
        return archive({'META-INF/mods.toml':b'[[mods]]\nmodId="ars_nouveau"\nversion="4.12.7"\n','assets/example.png':b'unchanged texture','Example.class':b'unchanged bytecode','META-INF/jarjar/metadata.json':json.dumps({'jars':[{'identifier':{'group':'com.github.llamalad7.mixinextras','artifact':'mixinextras-forge'},'version':{'range':'[0.2.0-beta.8,)','artifactVersion':'0.2.0-beta.8'},'path':'META-INF/jarjar/mixinextras-forge-0.2.0-beta.8.jar'}]}).encode()})
    def test_only_dependency_identity_changes(self):
        old=self.fixture();new=normalize_mixinextras(old)
        with zipfile.ZipFile(io.BytesIO(old)) as a,zipfile.ZipFile(io.BytesIO(new)) as b:
            self.assertEqual(a.namelist(),b.namelist())
            self.assertEqual([x for x in a.namelist() if a.read(x)!=b.read(x)],['META-INF/jarjar/metadata.json'])
            entry=json.loads(b.read('META-INF/jarjar/metadata.json'))['jars'][0]
            self.assertEqual(entry['identifier']['group'],'io.github.llamalad7')
            self.assertEqual(entry['version']['range'],'[0.2.0-beta.8,)')
        self.assertEqual(new,normalize_mixinextras(old))
    def test_unexpected_source_is_rejected(self):
        with self.assertRaises(ValueError):normalize_mixinextras(normalize_mixinextras(self.fixture()))
    def test_reuses_installed_source_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'instance';(root/'mods').mkdir(parents=True)
            (root/'minecraftinstance.json').write_text(json.dumps({'gameVersion':'1.20.1','baseModLoader':{'forgeVersion':'47.4.21'}}))
            old=self.fixture();new=normalize_mixinextras(old);original=root/'mods/ars-original.jar';original.write_bytes(old)
            record={'path':'mods/ars-reviewed.jar','url':'https://example.com/ars.jar','sha256':hashlib.sha256(new).hexdigest(),'size':len(new),'mod_ids':['ars_nouveau'],'normalize_mixinextras':{'url':'https://example.com/ars.jar','sha256':hashlib.sha256(old).hexdigest(),'size':len(old)}}
            manifest={'schema':1,'minimum_updater':2,'version':'6.4.8','minecraft':'1.20.1','forge_versions':['47.4.21'],'files':[record]}
            u.validate_manifest(manifest)
            with patch('urllib.request.urlopen',side_effect=AssertionError('Should reuse installed source')):
                u.apply(root,u.plan(root,manifest),Path(tmp)/'cache',check_game=lambda:None)
            self.assertEqual((root/record['path']).read_bytes(),new)
            self.assertFalse(u.plan(root,manifest)['changes'])
            u.rollback(root,check_game=lambda:None)
            self.assertEqual(original.read_bytes(),old);self.assertFalse((root/record['path']).exists())
if __name__=='__main__':unittest.main()
