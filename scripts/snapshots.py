"""Host-only checkpoints. The outer VM owns all iOS volumes and device state."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import time


def name(value):
    if not re.fullmatch('[a-z][a-z0-9-]{0,39}', value):
        raise ValueError('Use a short lowercase name starting with a letter.')
    return value


def running(state):
    pidfile = state/'linux.pid'
    if not pidfile.exists():
        return False
    pid = int(pidfile.read_text())
    if pid < 2:
        raise ValueError('Invalid VM process file.')
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Monitor:
    """Private QMP connection to a running outer VM, never the iOS input socket."""
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(240)
        self.stream = self.sock.makefile('rb')
        try:
            self.sock.connect(str(self.path))
            if 'QMP' not in self.receive():
                raise ValueError('Unexpected VM monitor.')
            self.call('qmp_capabilities')
            if not self.call('query-status')['running']:
                raise ValueError('Outer VM is paused or unhealthy.')
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        self.stream.close()
        self.sock.close()

    def receive(self):
        line = self.stream.readline(2**20)
        if not line.endswith(b'\n'):
            raise ValueError('Monitor disconnected. Inspect VM before retrying.')
        return json.loads(line)

    def call(self, method, **args):
        self.sock.sendall(json.dumps(dict(execute=method, arguments=args)).encode()+b'\n')
        while True:
            reply = self.receive()
            if 'event' in reply:
                continue
            if 'return' not in reply:
                raise ValueError('Monitor rejected '+method)
            return reply['return']

    def inventory(self):
        disks = [item['inserted']['image'] for item in self.call('query-block')
                 if 'inserted' in item and not item['inserted']['ro']]
        if len(disks)!=1 or disks[0]['format']!='qcow2' or Path(disks[0]['filename']).name!='disk.qcow2':
            raise ValueError('Expected one writable project disk.')
        return index(disks[0])

    def apply(self, action, tag):
        text = self.call('human-monitor-command', **{'command-line':action+' '+name(tag)})
        if text.strip() or not self.call('query-status')['running']:
            raise ValueError(f'{action} was not confirmed. Inspect VM locally. '+text.strip()[:160])


def index(image):
    return {row['name']:row.get('vm-state-size',0) for row in image.get('snapshots',[])}


class Cold:
    def __init__(self, state):
        self.disk = state/'disk.qcow2'
        if self.disk.is_symlink() or not self.disk.is_file():
            raise ValueError('Missing or linked disk.')

    def inventory(self):
        result = subprocess.check_output(['qemu-img','info','-f','qcow2','--output=json',self.disk])
        return index(json.loads(result))

    def apply(self, action, tag):
        flag = {'savevm':'-c','loadvm':'-a'}[action]
        subprocess.run(['qemu-img','snapshot',flag,name(tag),self.disk],check=True)


def checkpoint(state, action, tag='', confirmed=False):
    from contextlib import nullcontext
    live = running(state)
    if action != 'snapshots':
        name(tag)
        if (state/'verify-rollback').exists():
            raise ValueError('Review the prior rollback before changing checkpoints.')
        if live:
            # A successful SSH return also verifies this profile's key and port.
            subprocess.run(['scripts/linux-host','ssh', '''
set -eu
test "$(hostname)" = vios
cd "$HOME/vphone-setup-work/devices/vios" 2>/dev/null || {
    test ! -e "$HOME/vphone-setup-work/devices/vios"
    cd "$HOME"
}
test ! -e checkout.pending
exec 8>display.lock
flock -nx 8
flock -nx "$HOME/vios-lifecycle.lock" true
sync
'''],check=True,timeout=45)
    with (Monitor(state/'control.sock') if live else nullcontext(Cold(state))) as machine:
        records = machine.inventory()
        if action == 'snapshots':
            return [dict(name=key, memory_bytes=size) for key,size in records.items()]
        if action == 'snapshot':
            if tag in records:
                raise ValueError('Checkpoint already exists.')
            save = tag
        elif action == 'rollback':
            if not confirmed or tag not in records:
                raise ValueError('Specify an existing checkpoint and --confirm.')
            if bool(records[tag]) != live:
                raise ValueError('Restore memory checkpoints while running and disk checkpoints while stopped.')
            save = 'before-'+secrets.token_hex(6)
        else:
            raise ValueError('Unknown operation.')
        if live and shutil.disk_usage(state).free < 35*1024**3:
            raise ValueError('Allow 35 GiB free for live VM memory and disk writes.')
        start = time.monotonic()
        machine.apply('savevm',save)
        updated = machine.inventory()
        if save not in updated or bool(updated[save]) != live:
            raise ValueError('Cannot verify checkpoint. No rollback attempted.')
        result = dict(checkpoint=save, live=live)
        if action=='rollback':
            # Survives the guest disk rewind. A restored receipt screen is not current evidence.
            with (state/'verify-rollback').open('x') as marker:
                marker.write(save+'\n')
                marker.flush()
                os.fsync(marker.fileno())
            epoch=state/'rollback-epoch'
            epoch.write_text(save)
            machine.apply('loadvm',tag)
            result.update(restored=tag, review_required=True)
        result['elapsed_s'] = round(time.monotonic()-start,3)
        return result
