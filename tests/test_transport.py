"""Offline checks for the viewer stream, bounded guest reads and TLS diagnostic."""
import io
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, call, patch

scripts=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(scripts))
import phone
import store_network

spec=importlib.util.spec_from_file_location('display',scripts/'display.py')
display=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,qmp=types.SimpleNamespace(Qmp=object)):
    spec.loader.exec_module(display)


class Viewer(unittest.TestCase):
    def test_power_notification_after_guest_start(self):
        model={'return':[{'name':'vios-battery'}]}
        path='/machine/peripheral/vios-battery/virtio-backend'
        for replies in ([{'return':[]}], [model,{'return':[]}]):
            link=Mock()
            link.cmd.side_effect=replies
            display.refresh_power(link)
            self.assertTrue(all(item.args[0]=='qom-list' for item in link.cmd.call_args_list))
        link=Mock()
        link.cmd.side_effect=[model,{'return':[{'name':'external-power'}]}, {'return':{}}]
        display.refresh_power(link)
        self.assertEqual(link.cmd.call_args_list,[
            call('qom-list',path='/machine/peripheral'),
            call('qom-list',path=path),
            call('qom-set',path=path,property='external-power',value=True)])

    def render(self,requests,frames):
        output=io.BytesIO()
        def encode(frame,out):
            out.write(frame)
        with patch.object(display,'capture',side_effect=frames), \
             patch.object(display,'encode',side_effect=encode):
            display.stream(None,None,io.BytesIO(requests),output)
        return output.getvalue()

    def test_duplicate_then_change(self):
        expected=struct.pack('!I',2)+b'ab'+struct.pack('!II',0,2)+b'cd'
        self.assertEqual(self.render(b'frame\n'*3,[b'ab',b'ab',b'cd']),expected)
        # A new connection must resend even if the frame is identical.
        self.assertEqual(self.render(b'frame\n',[b'cd']),expected[-6:])

    def test_reject_invalid_input(self):
        for cmd in [b'tap -1 0\n',b'tap nan 0\n',b'swipe 0 1 0 1.1\n',b'home',
                    b'tap 1 0 1\n',b'keyboard\n',b'frame x\n',b'home '+b'0'*70+b'\n']:
            with self.assertRaises(ValueError),patch.object(display,'gesture') as send:
                self.render(cmd,[])
            send.assert_not_called()

    def test_gesture_ack_once(self):
        with patch.object(display,'gesture') as send:
            self.assertEqual(self.render(b'swipe 0 1 0.500000 0.250000\n',[]),b'OK\n')
            send.assert_called_once_with(None,None,['swipe','0.0','2796.0','645.0','699.0'])
        with patch.object(display,'gesture',side_effect=RuntimeError) as send:
            with self.assertRaises(RuntimeError):
                self.render(b'home\nhome\n',[])
            self.assertEqual(send.call_count,1)


class Provision(unittest.TestCase):
    def test_progress_shows_only_phase_descriptions(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            folder=root/'scripts'
            folder.mkdir()
            (folder/'provision').write_bytes((scripts/'provision').read_bytes())
            (folder/'guest-create').touch()
            (folder/'phone.py').write_text('def display(_): pass')
            (folder/'sleep').write_text('#!/bin/sh\nexit 0\n')
            # Return deterministic phases to the launcher without contacting a guest.
            (folder/'linux-host').write_text("""#!/bin/bash
case "$2" in
    *"echo partial"*) echo partial ;;
    *"kill -0"*) test -s phases || exit 2; head -1 phases; tail -n +2 phases >rest; mv rest phases ;;
    *) echo private-build-log >&2 ;;
esac
""")
            for path in ('sleep','linux-host'):
                (folder/path).chmod(0o700)
            (root/'phases').write_text('private-stage\npatch\nrestore\ncfw\ncfw\ncomplete\n')
            env=dict(os.environ,VIRT_IOS_RESUME='1',PATH=str(folder)+os.pathsep+os.environ['PATH'])
            result=subprocess.run(['bash','-c','bash scripts/provision --report 3>&1 >setup.log 2>&1'],
                                  capture_output=True,check=True,cwd=root,env=env,timeout=10,text=True)
            self.assertNotIn('private',result.stdout)
            self.assertIn('private-build-log',(root/'setup.log').read_text())
            self.assertIn('Restoring iOS',result.stdout)
            self.assertEqual(result.stdout.count('first boot'),1)
            self.assertIn('provisioning completed',result.stdout)


class Reads(unittest.TestCase):
    def test_first_boot_status(self):
        data=b'{"result":{"data_migration_done":true,"setup_done":false,"other":"private"}}'
        with patch.object(phone,'bridge',return_value=data) as read:
            self.assertEqual(phone.first_boot_status(40),
                             'Guest services: responding\nData migration: complete\nSetup Assistant: pending')
            self.assertIn(b'setup.status',read.call_args.args[1])
        with patch.object(phone,'bridge',return_value=b'{"result":{"setup_done":"false"}}'):
            self.assertEqual(phone.first_boot_status(40).count('unknown'),2)
        with patch.object(phone,'bridge',return_value=b'{"error":"unexpected"}'),self.assertRaises(ValueError):
            phone.first_boot_status(40)

    def test_fresh_and_ordered(self):
        worker="""import json,sys
for n,line in enumerate(sys.stdin):
    print(json.dumps({'result':{'order':n,'method':json.loads(line)['method']}}),flush=True)
"""
        with patch.object(phone,'guest_command',return_value=[sys.executable,'-c',worker]) as spawn:
            with phone.read_group():
                self.assertEqual(phone.rpc('apps.foreground')['order'],0)
                self.assertEqual(phone.rpc('ui.tree')['order'],1)
                self.assertEqual(phone.rpc('apps.foreground')['order'],2)
            spawn.assert_called_once()
        self.assertIsNone(phone._reader.get())

    def test_truncated_response_not_replayed(self):
        command=[sys.executable,'-c','import sys; sys.stdin.readline(); sys.stdout.write("{}")']
        with patch.object(phone,'guest_command',return_value=command) as spawn:
            with self.assertRaisesRegex(ValueError,'interrupted'),phone.read_group():
                phone.rpc('services.profile')
            spawn.assert_called_once()
        self.assertIsNone(phone._reader.get())

    def test_worker_rejects_mutating_method(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'tools').mkdir()
            (root/'tools/install-ipa.py').write_text('def request(*args): raise AssertionError("unexpected RPC")')
            result=subprocess.run([sys.executable,str(scripts/'bridge.py'),'reads'],cwd=d,
                                  input=b'{"method":"input.tap"}\n',capture_output=True,timeout=4)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(b'AssertionError',result.stderr)
            self.assertEqual(result.stdout,b'')


class TLS(unittest.TestCase):
    def test_results(self):
        hosts=store_network.HOSTS
        good=''.join(h+' ok\n' for h in hosts)
        self.assertTrue(all(v=='ok' for v in store_network.results(good+'done\n').values()))
        self.assertEqual(store_network.results('timeout\n')[hosts[0]],'timeout')
        for data in ('done\n',good+'timeout\n',good+good+'done\n','unknown ok\ntimeout\n'):
            with self.assertRaises(ValueError):
                store_network.results(data)

    def test_cleanup_on_failure(self):
        def reply(method,**params):
            if method=='services.load':
                raise ValueError('load failed')
        with patch('guest_probe.rpc',side_effect=reply) as calls, \
             patch('pathlib.Path.read_bytes',return_value=b'sample'):
            with self.assertRaisesRegex(ValueError,'load failed'):
                store_network.probe()
        actions=calls.call_args_list
        written={c.kwargs['path'] for c in actions if c.args[0]=='files.write'}
        removed={c.kwargs['path'] for c in actions if c.args[0]=='files.remove'}
        self.assertEqual(len(written),3)
        self.assertEqual(written,removed)
        self.assertEqual(actions[-4].args[0],'services.unload')
