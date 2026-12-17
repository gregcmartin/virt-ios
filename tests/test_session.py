"""No guest, HTTP listener or Apple credentials required."""
import hashlib
import json
import unittest
from unittest.mock import patch

from session_service import Session


class Authentication(unittest.TestCase):
    def test_cold_start_and_revocation(self):
        grant='one use test invitation'
        account=Session(grant)
        self.assertEqual(account.handle('/login','invalid')[0],403)
        status,data=account.handle('/login',grant,'boot1')
        self.assertEqual(status,201)
        token=data['session']
        self.assertEqual(account.accepted,hashlib.sha256(token.encode()).hexdigest())
        self.assertEqual(account.handle('/check',token),(200,dict(visit=1)))
        saved=json.dumps(vars(account))
        self.assertNotIn(grant,saved)
        self.assertNotIn(token,saved)
        fresh=Session('')
        vars(fresh).update(json.loads(saved))
        self.assertFalse(fresh.restarted('boot1'))
        self.assertTrue(fresh.restarted('boot2'))
        self.assertEqual(fresh.handle('/login',grant),(403,{}))
        self.assertEqual(fresh.handle('/check',grant),(403,{}))
        self.assertEqual(fresh.handle('/check',token),(200,dict(visit=2)))
        fresh.revoked=True
        self.assertEqual(fresh.handle('/check','invalid'),(403,{}))
        self.assertEqual(fresh.denied,0)
        self.assertEqual(fresh.handle('/check',token),(401,dict(revoked=True)))
        self.assertEqual(fresh.denied,1)
        self.assertEqual(fresh.checks,2)

    def test_no_false_reboot_before_login(self):
        account=Session('invitation')
        self.assertFalse(account.restarted('boot1'))
        self.assertEqual(account.handle('/login','wrong','boot1'),(403,{}))
        self.assertFalse(account.restarted('boot2'))

    def test_expiry(self):
        account=Session('invitation')
        _,data=account.handle('/login','invitation')
        with patch('session_service.time.time',return_value=account.expiry):
            self.assertEqual(account.handle('/check',data['session']),(410,{}))
            self.assertEqual(account.checks,0)
