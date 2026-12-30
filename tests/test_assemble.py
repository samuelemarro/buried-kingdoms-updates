import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import assemble as a
import update as u

class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.cache=Path(self.tmp.name)
        self.code=b'[[mods]]\nmodId="reviewed"\nversion="1.0"\n'
        self.art=b'test upstream resource'
        self.cd=hashlib.sha256(self.code).hexdigest();self.ad=hashlib.sha256(self.art).hexdigest()
        bundle=a.archive({self.cd:self.code})
        self.bd=hashlib.sha256(bundle).hexdigest();(self.cache/self.bd).write_bytes(bundle);(self.cache/self.ad).write_bytes(self.art)
        self.recipe={'format':'aura-upstream-resources-1','code':{'url':'https://example.com/code.zip','sha256':self.bd,'size':len(bundle)},'resources':{self.ad:{'sha256':self.ad,'size':len(self.art),'url':'https://raw.githubusercontent.com/owner/repo/'+'a'*40+'/assets/test.png'}},'entries':{'META-INF/mods.toml':self.cd,'assets/test.bin':self.ad,'META-INF/jarjar/nested.jar':{'assets/test.bin':self.ad}}}
    def assemble(self):return a.assemble(self.recipe,self.cache,u.download,u.https_request,u.UpdateError)
    def test_exact_deterministic_nested_assembly(self):
        first=self.assemble();self.assertEqual(first,self.assemble())
        with zipfile.ZipFile(io.BytesIO(first)) as z:
            self.assertEqual(z.read('assets/test.bin'),self.art)
            with zipfile.ZipFile(io.BytesIO(z.read('META-INF/jarjar/nested.jar'))) as n:self.assertEqual(n.read('assets/test.bin'),self.art)
    def test_missing_blob_rejected(self):
        self.recipe['entries']['missing']='f'*64
        with self.assertRaises(u.UpdateError):self.assemble()
    def test_pinned_newline_conversion(self):
        raw=b'first\nsecond\n';assembled=b'first\r\nsecond\r\n'
        raw_digest=hashlib.sha256(raw).hexdigest();digest=hashlib.sha256(assembled).hexdigest()
        (self.cache/raw_digest).write_bytes(raw)
        self.recipe['resources']={digest:{'sha256':raw_digest,'size':len(raw),'url':'https://raw.githubusercontent.com/owner/repo/'+'a'*40+'/assets/test.json','line_endings':'crlf'}}
        self.recipe['entries']={'assets/test.json':digest}
        with zipfile.ZipFile(io.BytesIO(self.assemble())) as z:self.assertEqual(z.read('assets/test.json'),assembled)
    def test_modified_code_blob_rejected(self):
        bundle=a.archive({self.cd:b'tampered'})
        digest=hashlib.sha256(bundle).hexdigest();(self.cache/digest).write_bytes(bundle)
        self.recipe['code'].update(sha256=digest,size=len(bundle))
        with self.assertRaisesRegex(u.UpdateError,'checksum'):self.assemble()
    def test_unsafe_archive_paths_rejected(self):
        for name in ['../bad','/absolute','x\\bad','x/./bad','x//bad','c:bad']:
            with self.subTest(name=name):
                self.recipe['entries']={name:self.cd}
                with self.assertRaises(u.UpdateError):self.assemble()
    def test_optional_soundtrack_not_allowed(self):
        self.recipe['entries']['assets/example/sounds/music/track.ogg']=self.ad
        with self.assertRaises(u.UpdateError):self.assemble()
    def test_mutable_upstream_not_allowed(self):
        self.recipe['resources'][self.ad]['url']='https://raw.githubusercontent.com/owner/repo/main/assets/test.png'
        with self.assertRaises(u.UpdateError):self.assemble()
    def test_final_artifact_hash_checked(self):
        data=json.dumps(self.recipe).encode();digest=hashlib.sha256(data).hexdigest();(self.cache/digest).write_bytes(data)
        item={'path':'mods/test.jar','sha256':'e'*64,'size':1,'url':'https://example.com/recipe.json','assembly':{'url':'https://example.com/recipe.json','sha256':digest,'size':len(data)}}
        with self.assertRaisesRegex(u.UpdateError,'Assembled JAR checksum'):u.download(item,self.cache)
        self.assertFalse((self.cache/('e'*64)).exists())
if __name__=='__main__':unittest.main()
