import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import profiles
import snapshots
import bench_agent


class Parallel(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def screen(count):
        return dict(app=bench_agent.APP,full=True,pid=3,state_id=str(count),
                    changed=[dict(label='Test touch'),dict(label=str(count))])

    async def test_independent_phones(self):
        observer=AsyncMock(return_value=self.screen(0))
        target=AsyncMock(side_effect=[self.screen(0),dict(tapped=True),self.screen(1)])
        result=await bench_agent.pair_trial(observer,target)
        self.assertTrue(result['observer_unchanged'])
        self.assertEqual([c.args[0] for c in observer.await_args_list],['ui_state','ui_state'])
        self.assertEqual([c.args[0] for c in target.await_args_list],['ui_state','tap_label','ui_state'])

    async def test_cross_talk_stops_trial(self):
        observer=AsyncMock(side_effect=[self.screen(0),self.screen(1)])
        target=AsyncMock(side_effect=[self.screen(0),dict(tapped=True),self.screen(1)])
        with self.assertRaisesRegex(ValueError,'Observer changed'):
            await bench_agent.pair_trial(observer,target)
        self.assertEqual(target.await_count,3)

    async def test_reject_same_phone(self):
        with self.assertRaisesRegex(ValueError,'different named phone'):
            await bench_agent.paired('default')


class Devices(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        for mock in (patch.object(profiles,'WORK',self.root),patch.dict(os.environ,{},clear=False)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_persistent(self):
        first=profiles.select_profile('first',create=True)
        original=os.environ['VIRT_IOS_PORT']
        (first/'private').touch()
        with profiles.locked(first/'operation.lock'):
            other=profiles.select_profile('second',create=True)
            self.assertNotEqual(os.environ['VIRT_IOS_PORT'],original)
            self.assertNotEqual(first,other)
            self.assertFalse((other/'private').exists())
            with profiles.locked(other/'operation.lock'):
                with self.assertRaises(ValueError),profiles.locked(first/'operation.lock',exclusive=False):
                    self.fail()
        self.assertEqual(profiles.select_profile('first'),first)
        self.assertEqual(os.environ['VIRT_IOS_PORT'],original)
        self.assertEqual(profiles.locks(),first)

    def test_names(self):
        for n in ('../outside','bad name','vm;quit','a'*41,'-v','0',''):
            with self.assertRaises(ValueError):
                profiles.select_profile(n,create=True)
        with self.assertRaises(ValueError):
            profiles.select_profile('missing')
        (self.root/'phones/linked').symlink_to(self.root)
        with self.assertRaises(ValueError):
            profiles.select_profile('linked',create=True)

    def test_failed_save_never_rewinds(self):
        with patch('snapshots.Cold') as cold:
            vm=cold.return_value
            vm.inventory.return_value={'previous':0}
            with self.assertRaisesRegex(ValueError,'No rollback'):
                snapshots.checkpoint(self.root,'rollback','previous',True)
            self.assertEqual(vm.apply.call_count,1)
            self.assertEqual(vm.apply.call_args.args[0],'savevm')

    def test_protection(self):
        with patch('snapshots.Cold') as cold:
            vm=cold.return_value
            vm.inventory.return_value={'test':0,'memory':42}
            for op,args in [('snapshot',('test',)),('rollback',('test',False)),
                            ('rollback',('missing',True)),('rollback',('memory',True))]:
                with self.assertRaises(ValueError):
                    snapshots.checkpoint(self.root,op,*args)
            (self.root/'verify-rollback').touch()
            with self.assertRaises(ValueError):
                snapshots.checkpoint(self.root,'snapshot','other')
            vm.apply.assert_not_called()

    @unittest.skipUnless(shutil.which('qemu-img') and shutil.which('qemu-io'),'Needs QEMU image tools')
    def test_qcow2_roundtrip(self):
        disk=self.root/'disk.qcow2'
        subprocess.run(['qemu-img','create','-q','-f','qcow2',disk,'8M'],check=True)

        def io(op):
            subprocess.run(['qemu-io','-f','qcow2','-c',op,disk],check=True,stdout=subprocess.DEVNULL)
        io('write -P 0x31 0 4096')
        snapshots.checkpoint(self.root,'snapshot','first')
        io('write -P 0x42 0 4096')
        result=snapshots.checkpoint(self.root,'rollback','first',True)
        self.assertTrue((self.root/'verify-rollback').exists())
        io('read -P 0x31 0 4096')
        self.assertIn(result['checkpoint'],snapshots.Cold(self.root).inventory())
        snapshots.Cold(self.root).apply('loadvm',result['checkpoint'])
        io('read -P 0x42 0 4096')
