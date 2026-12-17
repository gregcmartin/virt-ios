"""Local operator interface to isolated, persistent phones."""
import json
import os
import subprocess
import sys
import time
from profiles import WORK, locked, select_profile
from snapshots import checkpoint, running

HELP = """./quickstart --device NAME [--headless | --vm-only]
./virt-ios device list
./virt-ios device NAME status | up | down | mcp | client | view [--private]
./virt-ios device NAME phone OPERATION [ARGS] | install IPA | benchmark [ARGS]
./virt-ios device NAME snapshots | snapshot TAG | rollback TAG --confirm
./virt-ios device NAME acknowledge --confirm"""


def provisioned(status=False):
    flag=subprocess.check_output(['scripts/linux-host','ssh',"""
set -eu
test "$(hostname)" = vios
vm="$HOME/vphone-setup-work/devices/vios"
if grep -qxs booted "$vm/.create-state"; then echo yes
elif test -f "$vm/.create-state" || test -e "$vm/Disk.img"; then echo partial
else echo no; fi
"""],timeout=12).strip()
    if status and flag==b'partial':
        return True
    if flag not in (b'yes',b'no'):
        raise ValueError('Partial install. Inspect the logs before resuming or stopping the VM.')
    return flag==b'yes'


def invoke(argv):
    if not argv or argv[-1] in ('-h','--help'):
        print(HELP)
        return
    if argv==['list']:
        profiles = sorted(p.parent.name for p in (WORK/'phones').glob('*/port'))
        if (WORK/'linux').is_dir():
            profiles.insert(0,'default')
        print(json.dumps([dict(name=p,running=running(select_profile(p))) for p in profiles]))
        return
    if len(argv)<2:
        raise ValueError(HELP)
    profile, op, *args = argv
    state = select_profile(profile,create=op=='setup')
    if op=='client' or (op=='mcp' and not args):
        cmd = 'scripts/mcp-server' if op=='mcp' else 'scripts/mcp-client'
        os.execv(cmd,[cmd,*args])
    if op=='benchmark':
        os.execv('.work/mcp/bin/python',['python','tests/bench_agent.py',*args])
    if op in ('phone','install','inspect','view') or (op=='status' and not args):
        if op=='status':
            if not running(state):
                print('Ubuntu VM stopped.')
                return
            if not provisioned(status=True):
                print('Ubuntu running. iOS is not provisioned.')
                return
            op,args='phone',['status']
        os.execv('./virt-ios',['./virt-ios',op,*args])
    if op=='setup':
        os.environ['VIRT_IOS_SELECTED']=profile
    with locked(state/'operation.lock'):
        if op=='setup':
            subprocess.run(['./quickstart',*args],check=True)
        elif op=='up' and not args:
            if not (state/'disk.qcow2').is_file():
                raise ValueError('Missing disk. Use quickstart.')
            subprocess.run(['scripts/linux-host','up'],check=True)
            for _ in range(100):
                if subprocess.run(['scripts/linux-host','ssh','test "$(hostname)" = vios'],
                                  stderr=subprocess.DEVNULL).returncode==0:
                    break
                time.sleep(3)
            else:
                raise ValueError('SSH unavailable.')
            if provisioned():
                subprocess.run(['./virt-ios','phone','start'],check=True)
            else:
                print('Ubuntu ready. Use quickstart to provision iOS.')
        elif op=='down' and not args:
            if not running(state):
                return
            if provisioned():
                subprocess.run(['./virt-ios','phone','stop'],check=True)
            subprocess.run(['scripts/linux-host','down'],check=True)
            for _ in range(120):
                if not running(state):
                    return
                time.sleep(1)
            raise ValueError('Waiting for shutdown timed out.')
        elif op=='acknowledge' and args==['--confirm']:
            (state/'verify-rollback').unlink()
            print('Rollback acknowledged. Guest pending actions remain protected.')
        elif ((op=='snapshot' and len(args)==1) or (op=='snapshots' and not args)
              or (op=='rollback' and len(args)==2 and args[1]=='--confirm')):
            result=checkpoint(state,op,args[0] if args else '',op=='rollback')
            print(json.dumps(result))
        else:
            raise ValueError(HELP)
    if op=='setup' and not set(args).intersection({'--vm-only','--client-only','--check','--headless'}):
        os.execv('./virt-ios',['./virt-ios','view'])


if __name__=='__main__':
    os.umask(0o077)
    try:
        invoke(sys.argv[1:])
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as exc:
        sys.exit('virt-ios device: '+str(exc))
