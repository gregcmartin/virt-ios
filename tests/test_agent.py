"""Synthetic app data only. No guest service, UI or purchase calls."""
from contextlib import contextmanager
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'),str(ROOT/'src/agent')]
import policy
import recipes
import server
from phone import AccessibilityUnavailable

APP = 'org.example.demo'
ROW = dict(label='Publish',enabled=True,role='button')
VIEW = dict(app=APP,pid=42,elements=[dict(label='Title',value='Example'),ROW])


class Navigation(unittest.TestCase):
    def test_selection(self):
        for bundle in ['com.example.New','org.other.New','com.apple.Preferences']:
            with patch.dict(os.environ,{},clear=True):
                self.assertEqual(policy.target(bundle),bundle)
        for bundle in ['org.other.New','invalid id','com.apple.mobilesafari','../env']:
            with patch.dict(os.environ,VIRT_IOS_APPS=APP),self.assertRaises(ValueError):
                policy.target(bundle)

    def test_redacted_second_page(self):
        pages = [dict(truncated=True,apps=[],next_cursor='more'),
                 dict(truncated=False,apps=[dict(bundle_id=APP,data_path='ignored',signer='ignored')])]
        with patch('server.rpc',side_effect=pages) as rpc,patch.dict(os.environ,VIRT_IOS_APPS=APP):
            out = server.list_apps.__wrapped__('demo')
            self.assertEqual(out['apps'],[dict(bundle_id=APP)])
            rpc.assert_called_with('apps.list',filter='all',cursor='more')

    def test_looping_cursor(self):
        with patch('server.rpc',return_value=dict(apps=[],next_cursor='same',truncated=True)),self.assertRaises(ValueError):
            list(server.installed('all'))

    def test_foreground_changed(self):
        with patch('policy.active',side_effect=[(APP,42),(APP,43)]),patch('policy.rpc',return_value={}),self.assertRaises(ValueError):
            policy.snapshot(APP)

    def test_truncated(self):
        with patch('policy.active',return_value=(APP,42)),patch('policy.rpc',return_value=dict(truncated=True)),self.assertRaises(ValueError):
            policy.snapshot(APP)

    def test_role_collision(self):
        rows = [dict(label='Menu',clickable=True),dict(label='Menu',clickable=False)]
        self.assertEqual(policy.unique(rows,'Menu',True),rows[0])
        with self.assertRaises(ValueError):
            policy.unique(rows,'Menu')
        rows[1] = dict(value='Menu')
        with self.assertRaises(ValueError):
            policy.unique(rows,'Menu')

    def test_fallback(self):
        with patch('server.active',return_value=(APP,42)),patch('server.rpc',side_effect=AccessibilityUnavailable),patch('server.pixels',return_value=dict(ocr={})):
            self.assertIsNone(server.read_screen.__wrapped__()['tree'])

    def test_read_only(self):
        with patch.dict(os.environ,VIRT_IOS_READ_ONLY='1'),patch('server.call') as call:
            for action in [server.home.__wrapped__,policy.ready]:
                with self.assertRaises(ValueError):
                    action()
            call.assert_not_called()

    def test_block_commit(self):
        for lines in [['Place','your order'],['Pay with card'],['Send'],['delete account']]:
            with self.assertRaises(ValueError):
                policy.navigation_text(lines)

    def test_layout_race(self):
        view = dict(app=APP,pid=42,elements=[dict(label='Menu')])
        with patch('policy.snapshot',return_value=view),patch('policy.ready'),patch('server.call'), \
                patch('ocr.recognize',return_value=dict(lines=[dict(text='Menu')])), \
                patch('ocr.layout_id',side_effect=['a'*64,'b'*64]),self.assertRaisesRegex(ValueError,'moving'):
            server.navigate(APP,'a'*64)

    def test_no_symlink_or_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(recipes,'ROOT',Path(tmp)):
            path = Path(tmp)/'touch'
            path.mkdir()
            (path/'SKILL.md').symlink_to(ROOT/'recipes/touch/SKILL.md')
            self.assertEqual(recipes.catalog(),{})
            with self.assertRaises(ValueError):
                recipes.load('../../README.md')


class Reviews(unittest.TestCase):
    def setUp(self):
        self.reviews = policy.Reviews()
        self.view = copy.deepcopy(VIEW)
        for name, value in [('pending',False),('snapshot',self.view),('guest',None),
                            ('approve',True),('rpc',dict(tapped=True))]:
            mock = patch.object(policy,name,return_value=value)
            setattr(self,name,mock.start())
            self.addCleanup(mock.stop)

    def prepare(self):
        return self.reviews.prepare(APP,'Publish','Example',['Title Example'])['review_id']

    def test_one_attempt(self):
        token = self.prepare()
        self.assertFalse(self.reviews.commit(token)['outcome_verified'])
        with self.assertRaises(ValueError):
            self.reviews.commit(token)
        self.rpc.assert_called_once()
        self.guest.assert_called_once()

    def test_expiry(self):
        with patch('policy.time.monotonic',side_effect=[0,181]),self.assertRaises(ValueError):
            self.reviews.commit(self.prepare())
        self.rpc.assert_not_called()

    def test_changed_during_prompt(self):
        def change(*args):
            self.view['pid'] += 1
            return True
        self.approve.side_effect = change
        with self.assertRaises(ValueError):
            self.reviews.commit(self.prepare())
        self.rpc.assert_not_called()

    def test_decline(self):
        self.approve.return_value = False
        with self.assertRaises(ValueError):
            self.reviews.commit(self.prepare())
        self.rpc.assert_not_called()

    def test_unresolved(self):
        self.pending.return_value = True
        with self.assertRaises(ValueError):
            self.prepare()

    def test_missing_detail(self):
        self.view['elements'][0]['value'] = 'Different'
        with self.assertRaises(ValueError):
            self.prepare()

    def test_uncertain(self):
        self.rpc.side_effect = TimeoutError
        token = self.prepare()
        with self.assertRaises(RuntimeError):
            self.reviews.commit(token)
        self.guest.assert_called_once()
        self.rpc.assert_called_once()
        with self.assertRaises(ValueError):
            self.reviews.commit(token)
