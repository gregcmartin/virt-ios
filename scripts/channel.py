"""Coordinate MCP and private display access on the Linux machine hosting this guest."""
from contextlib import contextmanager
import os
import select
import subprocess
import sys
import time
from profiles import locked, state


@contextmanager
def lease(viewer=False, private=False):
    if os.getenv('VIRT_IOS_LOCAL')=='1' or not state().is_dir():
        with remote_lease(viewer,private) as proc:
            yield proc
    else:
        with locked(state()/'operation.lock',exclusive=False), remote_lease(viewer,private) as proc:
            yield proc


@contextmanager
def remote_lease(viewer, private):
    # Keep this fd on the Linux side of SSH. A second client running inside
    # Ubuntu must also honor a private session opened by the Mac.
    command = '''set -eu
umask 077
cd "$HOME/vphone-setup-work/devices/vios"
exec 8>display.lock
flock -n ''' + ('-x' if private else '-s') + ''' 8
'''
    if not viewer:
        command += r'''exec 9>agent.lock
flock -nx 9
exec 7>"$HOME/vios-lifecycle.lock"
flock -ns 7 || { echo provisioning; exit 1; }
if test -f serial.log && tail -c 65536 serial.log | grep -aE '(^panic\(cpu [0-9]+ |Nested panic detected|Debugger message: panic)' >/dev/null; then
    echo panic
    exit 1
fi
'''
    command += '''echo ready
cat >/dev/null
'''
    target = ['scripts/linux-host','ssh'] if os.getenv('VIRT_IOS_LOCAL')!='1' else ['bash','-c']
    proc = subprocess.Popen(target+[command], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        state=proc.stdout.readline() if select.select([proc.stdout], [], [], 8)[0] else b''
        if state==b'panic\n':
            raise ValueError('Guest kernel panic. Do not act on the last frame or repeat an order.')
        if state==b'provisioning\n':
            raise ValueError('Guest is starting or stopping. Wait for phone_status to report idle.')
        if state != b'ready\n':
            raise ValueError('Cannot acquire display. Check the VM, private viewer and active MCP calls.')
        yield proc
    finally:
        proc.stdin.close()
        proc.stdout.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


class ClockWatch:
    """Warn on the console after resume. Never set clocks from a viewer."""
    def __init__(self):
        self.last=0
        self.process=None
        self.warned=False

    def poll(self):
        if self.process is not None:
            result=self.process.poll()
            if result is None:
                return
            if result and not self.warned:
                print('Check emulator time with ./virt-ios phone clock-status before signing in.',file=sys.stderr)
            self.warned=bool(result)
            self.process=None
        now=time.time()
        if abs(now-self.last)>=60:
            self.last=now
            self.process=subprocess.Popen([sys.executable,'scripts/phone.py','phone','clock-status'],
                      stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            self.process.wait()


def display():
    try:
        with lease(viewer=True, private='--private' in sys.argv) as lock:
            watch=ClockWatch()
            with subprocess.Popen(['./build/viewer',*sys.argv[1:]]) as proc:
                try:
                    while True:
                        try:
                            return proc.wait(timeout=0.3)
                        except subprocess.TimeoutExpired:
                            if lock.poll() is not None:
                                proc.terminate()
                                raise ValueError('Connection lost. Display closed.')
                            watch.poll()
                finally:
                    watch.close()
                    if proc.poll() is None:
                        proc.terminate()
    except (OSError, ValueError) as e:
        print(e,file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(display())
