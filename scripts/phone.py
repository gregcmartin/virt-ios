"""Cross-platform client for the Virt-IOS guest. Keep the Store and developer routes separate."""
from contextlib import contextmanager
from contextvars import ContextVar
import argparse
import hashlib
import json
from pathlib import Path
import os

import plistlib
import select
import shlex
import struct
import subprocess
import sys
import time
import zipfile
from ipa import inspect_ipa, safe_id, check

STORE_SERVICES = ('appstored', 'itunesstored', 'appstorecomponentsd', 'akd', 'amsaccountsd', 'appleaccountd')
# The interactive profile keeps its own disk set and QMP socket inside Linux.
PREFIX = '''set -eu
cd "$HOME/vphone-linux"
export PATH="$HOME/.cargo/bin:$PATH"
vm="$HOME/vphone-setup-work/devices/vios"
sock="$HOME/vios.qmp"
export LP_NUM_THREADS=4 VPHONED_TIMEOUT=30
if test -e "$HOME/vios-lvp/local.json" && test "$(hostname)" = vios; then
    export VIOS_LVP_MSAA=1 LP_NUM_THREADS=2
    export VK_DRIVER_FILES="$HOME/vios-lvp/local.json"
fi
'''


def guest_command(cmd):
    target = ['scripts/linux-host', 'ssh'] if os.getenv('VIRT_IOS_LOCAL')!='1' else ['bash', '-c']
    return target + [PREFIX + cmd]


def guest(cmd, stream=None, timeout=60, payload=None):
    p = subprocess.run(guest_command(cmd), check=True, stdin=stream or (None if payload else subprocess.DEVNULL), input=payload,
                       stdout=subprocess.PIPE, timeout=timeout)
    return p.stdout


def display_command(op, *args):
    code = Path('scripts/display.py').read_text()
    command = ('test -S "$sock" || { echo "No virtual display" >&2; exit 1; }\n'
               'PYTHONPATH=tools python3 -c ' + shlex.quote(code) +
               ' "$sock" ' + shlex.join([op,*args]))
    return command


def display(op, *args, payload=None):
    return guest(display_command(op, *args), payload=payload)


def bridge_command(seconds):
    # One deadline on the Linux side prevents a timed-out SSH client leaving
    # a daemon request blocked in the VM for a further ten minutes.
    source=Path('scripts/bridge.py').read_text()
    cmd=('test -S "$sock" || { echo "Virt-IOS phone is offline" >&2; exit 1; }\n'
         f'timeout {seconds} python3 -c '+shlex.quote(source))
    return cmd


def bridge(seconds,body=None):
    return guest(bridge_command(seconds),timeout=seconds+5,payload=body)


_reader = ContextVar('vios_reader',default=None)


@contextmanager
def read_group():
    """Amortize SSH and Python startup within one bounded series of observations."""
    proc=None

    def read(body):
        nonlocal proc
        if proc is None:
            proc=subprocess.Popen(guest_command(bridge_command(55)+' reads'),
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        proc.stdin.write(body+b'\n')
        proc.stdin.flush()
        deadline=time.monotonic()+60
        data=bytearray()
        while not data.endswith(b'\n'):
            seconds=deadline-time.monotonic()
            check(seconds>0 and select.select([proc.stdout],[],[],seconds)[0],
                  'Guest read timed out. Discard this observation.')
            chunk=os.read(proc.stdout.fileno(),65536)
            check(chunk and len(data)+len(chunk)<=8*1024*1024,
                  'Guest read interrupted. Discard this observation.')
            data.extend(chunk)
        return data

    token=_reader.set(read)
    try:
        yield
    finally:
        _reader.reset(token)
        if proc is not None:
            proc.stdin.close()
            proc.stdout.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


class AccessibilityUnavailable(ValueError):
    """The guest explicitly declined this UI tree request."""


def rpc(method, **params):
    body=json.dumps(dict(method=method, params=params, id=1)).encode()
    try:
        read=_reader.get()
        data=read(body) if read else bridge(50,body)
    except (OSError,subprocess.SubprocessError):
        raise ValueError('Guest request did not return. Inspect state before retrying.') from None
    reply = json.loads(data)
    if method == 'ui.tree' and 'AX element query failed' in str(reply.get('error', '')):
        raise AccessibilityUnavailable('Accessibility tree unavailable.')
    check('result' in reply and 'error' not in reply, method+' failed. Check the guest locally.')
    return reply['result']


def battery_status():
    """Return only the battery readings reported by iOS, never board defaults."""
    data=rpc('device.snapshot').get('battery')
    check(isinstance(data,dict),'iOS did not return battery information')
    level,state=data.get('fraction'),data.get('state')
    check(type(level) in (int,float) and (level==-1 or 0<=level<=1) and
          type(state) is int and 0<=state<=3,'Invalid iOS battery response')
    return dict(level_percent=None if level==-1 else round(level*100,2),
                state=('unknown','unplugged','charging','full')[state])


@read_group()
def store_status():
    """Report guest service configuration without accessing an account or starting a download."""
    profile=rpc('services.profile')
    services={}
    for name in STORE_SERVICES:
        label='com.apple.'+name
        reply=rpc('services.status',label=label)
        check(reply.get('label')==label, 'Unexpected service response')
        services[name]={key:reply.get(key) if isinstance(reply.get(key),bool) else None
                        for key in ('enabled','loaded','running')}
    return dict(profile=profile.get('profile'),reboot_required=profile.get('reboot_required'),
                services=services,
                all_enabled_and_loaded=all(s['enabled'] is True and s['loaded'] is True
                                           for s in services.values()),
                store_authorization='unverified')


def install_store(path):
    """Send the original download through the isolated guest's regular installation service."""
    from channel import lease
    with path.open('rb') as ipa:
        meta=inspect_ipa(ipa)
        check(meta['encrypted']>0, 'Expected the original Store archive')
        with zipfile.ZipFile(ipa) as archive:
            check('iTunesMetadata.plist' in archive.namelist() and
                  any(n.endswith('.sinf') for n in archive.namelist()),'Store metadata missing')
        bundle=safe_id(meta['bundle'])
        ipa.seek(0)
        digest=hashlib.sha256()
        for block in iter(lambda:ipa.read(1<<20),b''):
            digest.update(block)
        ipa.seek(0)
        with lease():
            guest('"$HOME/vios-usb/client" install-store '+digest.hexdigest()+' '+bundle,ipa,1080)
            matches=rpc('apps.search',query=bundle)['apps']
            check(any(a.get('bundle_id')==bundle for a in matches),
                  'No native registration confirmed. Inspect guest state before retrying.')
    print('Native registration confirmed. Verify the foreground after launch.')


def install(path):
    meta = inspect_ipa(path)
    print(json.dumps(meta, indent=2), flush=True)
    bundle = meta['bundle']
    check(not meta['encrypted'], 'Store-encrypted executable. The developer installer cannot '
          'authorize this IPA. No upload or signing attempted. Use a vendor test build '
          'or launch an already authorized guest installation with ./virt-ios phone launch ' + bundle)
    check(tuple(int(n) for n in meta['minimum'].split('.')) <= (27,0,1), 'Requires newer iOS')
    with open(path, 'rb') as ipa:
        output = guest('''test -S "$sock" || { echo 'Phone is offline' >&2; exit 1; }
tmp=$(mktemp -d)
trap 'unlink "$tmp/app.ipa" && rmdir "$tmp"' EXIT
cat >"$tmp/app.ipa"
python3 tools/install-ipa.py "$tmp/app.ipa" --launch ''' + shlex.quote(bundle), ipa, 750)
    print(output.decode().strip())


def renderer_env():
    value=os.environ.get('VIOS_RENDER_THREADS')
    if value is None:
        return ''
    check(value in ('2','3','4','6'),'VIOS_RENDER_THREADS must be 2, 3, 4 or 6')
    return f'export LP_NUM_THREADS={value}\n'


def first_boot_status(budget):
    """Expose only completion flags. Never forward raw guest replies over MCP."""
    payload=json.dumps(dict(method='setup.status',params={},id=1)).encode()
    reply=json.loads(bridge(budget,payload))
    if not isinstance(reply,dict) or 'error' in reply or not isinstance(reply.get('result'),dict):
        raise ValueError('No setup information.')

    def phase(key):
        value=reply['result'].get(key)
        return ('complete' if value else 'pending') if type(value) is bool else 'unknown'

    return ('Guest services: responding\nData migration: '+phase('data_migration_done')+
            '\nSetup Assistant: '+phase('setup_done'))


def phone(args):
    op, v = args.operation, args.values
    if op == 'status' and not v:
        status=guest(Path('scripts/guest-status').read_text()).decode().strip()
        print(status,flush=True)
        if 'Display socket: present' in status and 'kernel panic' not in status:
            first_boot='step: cfw' in status
            budget=40 if first_boot else 12
            try:
                print(first_boot_status(budget) if first_boot else bridge(budget).decode().strip())
            except (subprocess.SubprocessError,ValueError):
                print(f'Guest services: no health reply within {budget} seconds')
    elif op in ('start','start-usb','stop') and not v:
        # QEMU is an upstream environment override. Only the final phone process needs QMP.
        cmd = '''test -f "$vm/.create-state" && grep -qx booted "$vm/.create-state" || {
    echo "Phone creation has not finished" >&2; exit 1; }
export QEMU="$HOME/vios-qemu"
test -x "$QEMU"
flock -n -o "$HOME/vios-lifecycle.lock" ./setup/start-vm.sh '''
        if op!='stop':
            cmd=renderer_env()+cmd
        if op=='start-usb':
            cmd='export VIOS_VIRTUAL_USB=1\n'+cmd
        result=guest(cmd + ('--stop' if op=='stop' else '--no-window') + ' vios',
                     timeout=1350).decode().strip()
        print(result,flush=True)
        if op!='stop' and 'is already running' not in result:
            try:
                display('refresh-power')
            except (OSError,subprocess.SubprocessError):
                print('Phone started. Check virtual power with ./virt-ios phone battery.',file=sys.stderr)
    elif op == 'shot' and len(v)==1:
        out = Path(v[0])
        check(out.suffix.lower()=='.png' or v[0]=='-', 'Use an output path ending in .png')
        data = display('shot')
        check(data.startswith(b'\x89PNG\r\n\x1a\n'), 'Expected a guest PNG')
        if v[0]=='-':
            sys.stdout.buffer.write(data)
            return
        with os.fdopen(os.open(out,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb') as f:
            f.write(data)
        print(out, *struct.unpack_from('>II', data, 16))
    elif op in ('tap','swipe','home') and len(v)=={'tap':2,'swipe':4,'home':0}[op]:
        # qmp.py uses a 1290x2796 reference grid internally.
        values = [float(n) for n in v]
        check(all(0 <= t <= 1 for t in values), 'Coordinates must be fractions in [0, 1]')
        coords = [str(t*(1290,2796)[i%2]) for i,t in enumerate(values)]
        display(op,*coords)
    elif op == 'launch' and len(v)==1:
        print(json.dumps(rpc('apps.launch',bundle_id=safe_id(v[0]))))
    elif op in ('clock-status','sync-clock') and not v:
        from guest_clock import sample, synchronize
        state=synchronize() if op=='sync-clock' else sample()
        print(state.summary())
        check(state.synced,'Clock drift detected. Run ./virt-ios phone sync-clock on the host.')
    elif op == 'battery' and not v:
        print(json.dumps(battery_status()))
    elif op in ('verify-app','verify-store','session-bind','session-check') and len(v)==1:
        import native
        from channel import lease
        os.umask(0o077)
        with lease():
            if op.startswith('session-'):
                outcome = native.cue(v[0],op=='session-bind')
            else:
                outcome = native.verify(v[0],op=='verify-store')
        print(json.dumps(dict(app=v[0],status=outcome,account_verified=False)))
        if outcome not in ('verified_native_ui','cue_visible'):
            raise SystemExit(1)
    elif op == 'store-status' and not v:
        print(json.dumps(store_status(),indent=2))
    elif op == 'store-install' and len(v)==1:
        install_store(Path(v[0]))
    elif op in ('foreground','tree','ocr') and not v:
        method,params = {
            'foreground': ('apps.foreground',{}),
            'tree': ('ui.tree',{'visible_only':True,'max_elements':500}),
            'ocr': ('ui.ocr',{}),
        }[op]
        print(json.dumps(rpc(method,**params)))
    elif op == 'keyboard' and not v:
        from keyboard import chords
        data = json.dumps(chords(sys.stdin.buffer.read(129).decode('utf-8'))).encode()
        display('keyboard', payload=data)
    elif op == 'key' and len(v)==1:
        display('key',safe_id(v[0]))
    else:
        raise ValueError('Use status, start, stop, shot FILE.png, tap X Y, swipe X Y X Y, home or launch BUNDLE')


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='action', required=True)
    for name in ('inspect','install'):
        p = sub.add_parser(name)
        p.add_argument('path', type=Path)
    p = sub.add_parser('phone')
    p.add_argument('operation')
    p.add_argument('values', nargs='*')
    args = parser.parse_args()
    if args.action == 'phone':
        phone(args)
    elif args.action == 'inspect':
        print(json.dumps(inspect_ipa(args.path), indent=2))
    else:
        install(args.path)


if __name__ == '__main__':
    try:
        main()
    except subprocess.SubprocessError:
        sys.exit('virt-ios: guest operation failed. Check the Linux host and ./virt-ios phone status')
    except (OSError, ValueError, KeyError, TypeError, struct.error, plistlib.InvalidFileException,
            zipfile.BadZipFile) as exc:
        sys.exit('virt-ios: ' + str(exc))
