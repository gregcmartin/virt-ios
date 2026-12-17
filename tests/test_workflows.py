"""Isolated tests of screen changes, operator gates and authenticated trace storage."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'src/agent')]
import native
import policy
import semantic
import server
import workflow

APP='org.example.demo'
VIEW=dict(app=APP,pid=51,elements=[
    dict(label='Catalog',role='text',bounds={'x':1}),
    dict(label='Show products',role='button',enabled=True)])
NEXT=dict(app=APP,pid=51,elements=[dict(label='Available',role='text')])


class State(unittest.TestCase):
    def test_diff(self):
        tracker=semantic.Tracker()
        v=copy.deepcopy(VIEW)
        first=tracker.update(v,None)
        self.assertTrue(first['full'])
        v['elements'][0]['bounds']['x']=9
        self.assertEqual(tracker.update(v,first['state_id'])['changed'],[])
        second=tracker.update(NEXT,first['state_id'])
        self.assertEqual(second['removed'],[1])
        self.assertEqual(second['changed'][0]['label'],'Available')
        self.assertFalse(second['full'])
        self.assertTrue(tracker.update(dict(NEXT,pid=52),second['state_id'])['full'])
        self.assertTrue(tracker.update(NEXT,'wrong')['full'])

    def test_secure_redaction(self):
        row=dict(role='AXSecureTextField',label='private',value='hidden')
        result=semantic.Tracker().update(dict(VIEW,elements=[row]),None)
        self.assertEqual(result['changed'],[dict(index=0,secure=True)])

    def test_stale_never_sent(self):
        with patch('server.navigate',return_value=VIEW),patch('server.send_label') as send:
            with self.assertRaisesRegex(ValueError,'Stale'):
                server.tap_label.__wrapped__(APP,'Show products',state_id=semantic.fingerprint(NEXT))
            send.assert_not_called()

    def test_social_review(self):
        for value in ('Connect','Follow','Share','Submit application','Send invitation','Post','Reply'):
            with self.assertRaises(ValueError):
                policy.navigation_text([value])
        policy.navigation_text(['Connect','Jobs'],'Jobs')


class Demonstration(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for mock in (patch.dict(os.environ,VIRT_IOS_STATE=tmp.name,VIRT_IOS_WORKFLOWS='1',
                                VIRT_IOS_READ_ONLY='0'),patch('policy.pending',return_value=False),
                     patch('policy.snapshot',return_value=VIEW),patch('policy.active',return_value=(APP,51))):
            mock.start()
            self.addCleanup(mock.stop)
        self.rec=workflow.Recorder()
        self.send=Mock(return_value=dict(tapped=True))

    def teach(self):
        self.rec.begin('catalog',APP)
        with patch('policy.snapshot',return_value=NEXT),patch('workflow.time.sleep'):
            self.rec.tap(VIEW,'Show products',False,self.send)
        self.rec.finish(True)
        self.send.reset_mock()

    def play(self,view=VIEW):
        return workflow.replay('catalog',0,view,semantic.fingerprint(view),self.send)

    def test_record_replay_private(self):
        self.teach()
        path=self.root/'workflows/catalog.json'
        for label in ['Catalog','Show products','Available']:
            self.assertNotIn(label,path.read_text())
        with patch('policy.snapshot',return_value=NEXT),patch('workflow.time.sleep'):
            self.assertTrue(self.play()['complete'])
        self.send.assert_called_once_with('Show products',False)
        with self.assertRaises(ValueError):
            self.rec.begin('catalog',APP)

    def test_tamper(self):
        self.teach()
        path=self.root/'workflows/catalog.json'
        record=json.loads(path.read_text())
        record['data']['steps'][0]['clickable']=True
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,'Untrusted'):
            self.play()
        self.send.assert_not_called()

    def test_other_app_or_changed_view(self):
        self.teach()
        for v in (NEXT,dict(VIEW,app='other'),dict(VIEW,elements=[dict(label='Buy now')])):
            with self.assertRaises(ValueError):
                self.play(v)
        self.send.assert_not_called()

    def test_private_and_untrusted(self):
        for row in [dict(label='Connect'),dict(secure=True,label='Secret'),dict(label='Place order')]:
            with patch('policy.snapshot',return_value=dict(VIEW,elements=[row])),self.assertRaises(ValueError):
                self.rec.begin('demo',APP)
        with patch.dict(os.environ,VIRT_IOS_WORKFLOWS='0'), self.assertRaises(ValueError):
            self.rec.begin('demo',APP)
        with self.assertRaises(ValueError):
            self.rec.begin('../x',APP)

    def test_uncertain_discards(self):
        self.rec.begin('demo',APP)
        self.send.side_effect=TimeoutError
        with self.assertRaises(TimeoutError):
            self.rec.tap(VIEW,'Show products',False,self.send)
        self.assertIsNone(self.rec.recording)
        self.send.assert_called_once()
        self.assertFalse((self.root/'workflows/demo.json').exists())


class Launch(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,VIRT_IOS_STATE=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_existing_agent_invalidated_by_rollback(self):
        from contextlib import nullcontext
        root=Path(os.environ['VIRT_IOS_STATE'])
        (root/'rollback-epoch').write_text('changed')
        with patch('server.lease',return_value=nullcontext()),patch('server.call') as send, \
             patch('server.started_epoch',None),self.assertRaisesRegex(ValueError,'Reconnect'):
            server.home()
        send.assert_not_called()

    def test_rollback_blocks_new_input(self):
        (Path(os.environ['VIRT_IOS_STATE'])/'verify-rollback').touch()
        with patch('policy.guest') as guest:
            self.assertTrue(policy.pending())
            guest.assert_not_called()

    def test_store_gate(self):
        self.assertEqual(native.classify(['Sign In to App Store','Apple Account that purchased it.']),
                         'purchase_authorization_required')
        self.assertIsNone(native.classify(['Sign in to app']))
        self.assertFalse(native.matched(dict(bundle_id=APP,pid=7,verified=False),APP))
        with patch('native.installed',return_value=True),patch('native.guest',return_value=b'clear'), \
                patch('native.sample',return_value=Mock(synced=True)),patch('native.prompt',return_value='store_sign_in_required'), \
                patch('native.rpc',return_value=dict(bundle_id=APP,verified=False)) as rpc:
            self.assertEqual(native.verify(APP),'store_sign_in_required')
            rpc.assert_called_once_with('apps.foreground')

    def test_launch_once_and_verify_twice(self):
        fg=dict(bundle_id=APP,pid=3,verified=True)
        with patch('native.installed',return_value=True),patch('native.guest',return_value=b'clear'), \
                patch('native.sample',return_value=Mock(synced=True)),patch('native.prompt',return_value=None), \
                patch('native.rpc',side_effect=[{}, {}, fg]) as rpc,patch('native.time.sleep'), \
                patch('native.readable',return_value=True) as read:
            self.assertEqual(native.verify(APP),'verified_native_ui')
            self.assertEqual([i.args[0] for i in rpc.call_args_list].count('apps.launch'),1)
            self.assertEqual(read.call_count,2)

    def test_saved_cue(self):
        fg=dict(bundle_id=APP,pid=3,verified=True)
        tree=dict(elements=[dict(label='Example dashboard')])
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,VIRT_IOS_STATE=tmp), \
                patch('native.os.isatty',return_value=True),patch('getpass.getpass',return_value='Example dashboard'), \
                patch('native.rpc',side_effect=[fg,tree,fg,fg,tree,fg,fg,{},fg]):
            native.cue(APP,True)
            self.assertNotIn(b'Example dashboard',(Path(tmp)/'session-cues'/APP).read_bytes())
            self.assertEqual(native.cue(APP,False),'cue_visible')
            with self.assertRaises(ValueError):
                native.cue(APP,False)
