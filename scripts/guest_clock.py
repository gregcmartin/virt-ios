"""Compare the real host, Linux VM and virtual iPhone clocks without account or UI access."""
from __future__ import annotations
from dataclasses import dataclass
import math
import os
import time

from phone import guest, rpc


@dataclass(frozen=True)
class Clock:
    linux: float
    ios: float
    automatic: bool
    rtc: float | None

    @property
    def synced(self):
        return max(abs(self.linux),abs(self.ios),abs(self.rtc or 0)) <= 3

    def summary(self):
        rtc = 'unknown' if self.rtc is None else f'{self.rtc:+.1f}s'
        return (f'Clock offsets from this host, Linux {self.linux:+.2f}s, iOS {self.ios:+.2f}s, '
                f'Linux RTC {rtc}, automatic iOS time {self.automatic}')


def sample():
    before=time.time()
    linux,rtc=guest('date +%s.%N; cat /sys/class/rtc/rtc0/since_epoch 2>/dev/null || echo absent').split()
    mid=time.time()
    reply=rpc('time.clock')
    after=time.time()
    if not (0<=mid-before<=2 and 0<=after-mid<=2):
        raise ValueError('Clock sampling too slow or host resumed while sampling')
    if type(reply.get('automatic')) is not bool:
        raise ValueError('Guest clock mode unknown')
    host=(before+mid)/2
    state=Clock(float(linux)-host,float(reply['time'])-(mid+after)/2,reply['automatic'],
                None if rtc==b'absent' else float(rtc)-host)
    if not all(math.isfinite(x) for x in (state.linux,state.ios,state.rtc or 0)):
        raise ValueError('Invalid clock reading')
    return state


def allow_step(state, adjustment, leap):
    # Only correct a lagging project VM when the client and its virtual RTC
    # agree with a fresh NTP correction. Never take an arbitrary timestamp.
    return (state.linux < -3 and state.rtc is not None and abs(state.rtc)<=3
            and leap=='Normal' and adjustment>0 and abs(adjustment+state.linux)<=2)


def synchronize():
    state=sample()
    if state.synced:
        return state
    if state.rtc is not None and abs(state.rtc)>3:
        raise ValueError('RTC differs from host. Verify the host time first.')
    guard='''test ! -e "$vm/checkout.pending" && test -S "$sock" || exit 1
test "$(hostname)" = vios && test "$(id -un)" = ubuntu || exit 1
flock -ns -o "$HOME/vios-lifecycle.lock" true || exit 1
'''
    guest(guard)
    if abs(state.linux)>3:
        if os.getenv('VIRT_IOS_LOCAL')=='1' or state.linux>0 or state.rtc is None:
            raise ValueError('Restore Linux host time first')
        guest(guard+'sudo -n chronyc reset sources && sudo -n chronyc burst 4/6')
        for _ in range(10):
            time.sleep(2)
            fields=guest('chronyc -c tracking | cut -d, -f5,14').decode().strip().split(',')
            if len(fields)==2 and fields[1]=='Normal':
                break
        else:
            raise ValueError('No fresh NTP time for the project VM')
        state=sample()
        if abs(state.linux)>3:
            if not allow_step(state,float(fields[0]),fields[1]):
                raise ValueError('NTP correction differs from the expected offset')
            guest(guard+'sudo -n chronyc makestep')
            state=sample()
    if abs(state.linux)>3 or abs(state.rtc or 0)>3:
        raise ValueError('Linux clock still differs from host')
    if abs(state.ios)>3:
        if not state.automatic:
            raise ValueError('Leaving manual iOS clock unchanged')
        guest(guard)
        rpc('time.clock',time=time.time())
        state=sample()
    if not state.synced:
        raise ValueError('Clock synchronization not confirmed')
    return state
