"""No real time changes, system calls or private frames in this suite."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from guest_clock import Clock,allow_step,sample,synchronize
from channel import ClockWatch
from phone import renderer_env
from guest_probe import run_probe
from metal_timing import parse


class Clocks(unittest.TestCase):
    def test_common_mode_drift(self):
        # Ubuntu and iOS agree with each other. The independent RTC shows sleep.
        with patch('guest_clock.guest',return_value=b'100.15\n6562\n'), \
             patch('guest_clock.rpc',return_value={'time':100.25,'automatic':True}), \
             patch('guest_clock.time.time',side_effect=[100.1,100.2,100.3]):
            state=sample()
            self.assertAlmostEqual(state.linux,0)
            self.assertAlmostEqual(state.ios,0)
            self.assertFalse(state.synced)

    def test_step_requires_corroboration(self):
        state=Clock(-6462,-6462,True,.2)
        self.assertTrue(allow_step(state,6462,'Normal'))
        for offset,leap in [(6462,'Not synchronised'),(6466,'Normal'),(-6462,'Normal')]:
            self.assertFalse(allow_step(state,offset,leap))
        for rtc in (None,60):
            self.assertFalse(allow_step(Clock(-6462,0,True,rtc),6462,'Normal'))

    def test_slow_or_invalid_measurement(self):
        for ticks,clock in [([0,4,4],4),([0,0,0],float('nan'))]:
            with patch('guest_clock.guest',return_value=b'0\nabsent\n'), \
                 patch('guest_clock.time.time',side_effect=ticks), \
                 patch('guest_clock.rpc',return_value={'time':clock,'automatic':True}), \
                 self.assertRaises(ValueError):
                sample()

    def test_manual_and_correct_clocks_are_untouched(self):
        with patch('guest_clock.sample',return_value=Clock(.1,.2,True,.5)), \
             patch('guest_clock.guest') as host,patch('guest_clock.rpc') as send:
            self.assertTrue(synchronize().synced)
            host.assert_not_called()
            send.assert_not_called()
        with patch('guest_clock.sample',return_value=Clock(0,-300,False,0)), \
             patch('guest_clock.guest'),patch('guest_clock.rpc') as send:
            with self.assertRaisesRegex(ValueError,'manual'):
                synchronize()
            send.assert_not_called()

    def test_forward_recovery(self):
        before=Clock(-6462,-6462,True,.2)
        fixed=Clock(.01,.02,True,.2)
        with patch('guest_clock.sample',side_effect=[before,before,Clock(.01,-6462,True,.2),fixed]), \
             patch.dict(os.environ,VIRT_IOS_LOCAL='0'),patch('guest_clock.time.sleep'), \
             patch('guest_clock.guest',return_value=b'6462,Normal\n') as host, \
             patch('guest_clock.rpc') as send:
            self.assertEqual(synchronize(),fixed)
            self.assertTrue(any('chronyc makestep' in c.args[0] for c in host.call_args_list))
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args,('time.clock',))

    def test_watcher_bounded_and_read_only(self):
        watch=ClockWatch()
        with patch('channel.time.time',side_effect=[100,102,6564]), \
             patch('channel.subprocess.Popen') as spawn:
            spawn.return_value.poll.return_value=0
            for _ in range(3):
                watch.poll()
            watch.close()
            self.assertEqual(spawn.call_count,2)
            self.assertEqual(spawn.call_args.args[0][-1],'clock-status')


class Renderer(unittest.TestCase):
    def test_render_report(self):
        frame='3fc978dcf5747767\n'+'10.0 '*48+'\ndone\n'
        checksum,times=parse(frame)
        self.assertEqual(checksum,'3fc978dcf5747767')
        self.assertEqual(times,[10.0]*48)
        for malformed in (frame.replace('10.0','nan',1),frame.replace('10.0','',1),
                          frame.replace('done',''), 'failed pixels 0\ndone\n'):
            with self.assertRaises(ValueError):
                parse(malformed)

    def test_probe_allowlist(self):
        with patch('guest_probe.rpc') as send,self.assertRaises(ValueError):
            run_probe('unknown')
        send.assert_not_called()

    def test_launch_override(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(renderer_env(),'')
            for value in ('2','3','4','6'):
                os.environ['VIOS_RENDER_THREADS']=value
                self.assertEqual(renderer_env(),f'export LP_NUM_THREADS={value}\n')
            for value in ('-1','0','42','4; false'):
                os.environ['VIOS_RENDER_THREADS']=value
                with self.assertRaises(ValueError):
                    renderer_env()
