import plistlib
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from ipa import inspect_ipa
import phone


def executable(cryptid=0, platform=2):
    cmd = struct.pack('<6I', 0x32,24,platform,18<<16,26<<16,0)
    cmd += struct.pack('<6I', 0x2c,24,0,0,cryptid,0)
    return struct.pack('<8I',0xfeedfacf,0x100000c,0,2,2,len(cmd),0,0)+cmd


class App(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'app.ipa'

    def build(self, code, bundle='org.vios.App', extension=None):
        root = 'Payload/Sample.app/'
        with zipfile.ZipFile(self.path,'w') as z:
            z.writestr(root+'Info.plist',plistlib.dumps(dict(CFBundleIdentifier=bundle,
                CFBundleExecutable='Sample', CFBundleSupportedPlatforms=['iPhoneOS'],
                CFBundleShortVersionString='1.0',MinimumOSVersion='18.0'),fmt=plistlib.FMT_BINARY))
            z.writestr(root+'Sample',code)
            if extension:
                z.writestr(root+'Frameworks/Library.dylib',extension)

    def test_arm64(self):
        self.build(executable())
        result = inspect_ipa(self.path)
        self.assertEqual(result['encrypted'], 0)
        self.assertEqual(result['binaries'], 1)

    def test_fat(self):
        inner = executable()
        hdr = struct.pack('>7I',0xcafebabe,1,0x100000c,0,32,len(inner),2)
        self.build(hdr+b'\0'*4+inner)
        self.assertEqual(inspect_ipa(self.path)['slices'][0]['arch'],'arm64')

    def test_wrong_platform(self):
        self.build(executable(platform=7))
        with self.assertRaisesRegex(ValueError,'platform'):
            inspect_ipa(self.path)

    def test_bad_command(self):
        self.build(executable()[:36]+b'\0'*4+executable()[40:])
        with self.assertRaisesRegex(ValueError,'command'):
            inspect_ipa(self.path)

    def test_unsafe_id(self):
        self.build(executable(),bundle='test; whoami')
        with self.assertRaises(ValueError):
            inspect_ipa(self.path)

    @mock.patch('phone.guest')
    @mock.patch('builtins.print')
    def test_block_before_upload(self, _, guest):
        self.build(executable(),extension=executable(1))
        with self.assertRaisesRegex(ValueError,'encrypted'):
            phone.install(self.path)
        self.build(executable(1),bundle='org.demo.Any')
        with self.assertRaisesRegex(ValueError,'encrypted'):
            phone.install(self.path)
        self.build(executable())
        guest.assert_not_called()

    @mock.patch('phone.guest')
    def test_original_store_only(self,guest):
        for encrypted,app in [(1,'org.vios.App'), (0,'org.demo.Any')]:
            self.build(executable(encrypted),bundle=app)
            with self.assertRaises(ValueError):
                phone.install_store(self.path)
        guest.assert_not_called()

    @mock.patch('channel.lease')
    @mock.patch('phone.rpc')
    @mock.patch('phone.guest')
    @mock.patch('builtins.print')
    def test_store_exact_upload_and_registration(self,_,guest,rpc,lease):
        self.build(executable(1),bundle='org.demo.Any')
        with zipfile.ZipFile(self.path,'a') as archive:
            archive.writestr('iTunesMetadata.plist',b'example')
            archive.writestr('Payload/Sample.app/SC_Info/Sample.sinf',b'example')
        original=self.path.read_bytes()
        def receive(cmd, data, timeout):
            self.assertEqual(cmd,'"$HOME/vios-usb/client" install-store '+hashlib.sha256(original).hexdigest()+' org.demo.Any')
            self.assertEqual(data.read(),original)
        guest.side_effect=receive
        rpc.return_value={'apps':[]}
        with self.assertRaisesRegex(ValueError,'No native registration'):
            phone.install_store(self.path)
        guest.assert_called_once()
        lease.assert_called_once()
        rpc.return_value={'apps':[{'bundle_id':'org.demo.Any'}]}
        phone.install_store(self.path)
        self.assertEqual(self.path.read_bytes(),original)


class Board(unittest.TestCase):
    def test_malformed(self):
        for b in (b'',b'\xff'*8,struct.pack('<II',1,0)+b'\x00'*32+b'\xff'*4):
            with tempfile.NamedTemporaryFile() as f:
                f.write(b)
                f.flush()
                p = subprocess.run(['./virt-ios','board',f.name],capture_output=True)
                self.assertEqual(p.returncode,1)
                self.assertIn(b'virt-ios:',p.stderr)

    @unittest.skipUnless(Path('.work/pro/firmware/dtree').exists(),'requires prepared firmware')
    def test_d93(self):
        p = subprocess.check_output(['./virt-ios','board'])
        self.assertIn(b'iPhone17,1 arm-io,t8140',p)
        self.assertIn(b'uart0 0x385200000',p)

if __name__ == '__main__':
    unittest.main()
