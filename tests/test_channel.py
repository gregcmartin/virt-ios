"""Exercise the Linux-side lease with private temporary files and no phone."""
import fcntl
import os
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from channel import lease


@unittest.skipUnless(platform.system()=='Linux','Remote Linux flock runs in the Linux test suite')
class Leases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.vm=self.root/'vphone-setup-work/devices/vios'
        self.vm.mkdir(parents=True)
        env=patch.dict(os.environ,HOME=tmp.name,VIRT_IOS_LOCAL="1")
        env.start()
        self.addCleanup(env.stop)

    def test_panic(self):
        (self.vm/'serial.log').write_bytes(b'normal boot\nDebugger message: panic\r\n')
        with self.assertRaisesRegex(ValueError,'panic'), lease():
            self.fail()
        (self.vm/'serial.log').write_bytes(b'boot after reboot\n')
        with lease() as proc:
            self.assertIsNone(proc.poll())

    def test_provisioning(self):
        with (self.root/'vios-lifecycle.lock').open('w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError,'starting or stopping'), lease():
                self.fail()

    def test_private(self):
        with lease(viewer=True,private=True):
            with self.assertRaisesRegex(ValueError,'Cannot acquire'), lease():
                self.fail()
