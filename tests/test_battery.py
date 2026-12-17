"""Validate the iOS reading independently of the virtual hardware setting."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from phone import battery_status, phone


class Battery(unittest.TestCase):
    def test_power_refresh_only_on_new_boot(self):
        for op,result,expected in [('start',b'up and unlocked',True),
                                   ('start-usb',b'up and unlocked',True),
                                   ('start',b'vios is already running',False),
                                   ('stop',b'stopped',False)]:
            with self.subTest(op=op,result=result),patch('phone.guest',return_value=result), \
                 patch('phone.display') as send,patch('builtins.print'):
                phone(SimpleNamespace(operation=op,values=[]))
                if expected:
                    send.assert_called_once_with('refresh-power')
                else:
                    send.assert_not_called()

    def test_native_readings(self):
        for value,mode,percent,label in [(-1,0,None,'unknown'),(0,1,0,'unplugged'),
                                        (0.5,2,50,'charging'),(1.0,3,100,'full')]:
            with patch('phone.rpc',return_value=dict(battery={'fraction':value,'state':mode},
                                                      other='discard')) as rpc:
                self.assertEqual(battery_status(),dict(level_percent=percent,state=label))
                rpc.assert_called_once_with('device.snapshot')

    def test_no_fallback_to_full(self):
        for payload in ({}, {'fraction':True,'state':3},{'fraction':1,'state':False},
                        {'fraction':1.1,'state':3},{'fraction':1,'state':4}):
            with self.assertRaises(ValueError),patch('phone.rpc',return_value={'battery':payload}):
                battery_status()
