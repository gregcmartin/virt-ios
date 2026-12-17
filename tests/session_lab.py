"""Operator-only test. Build an iPhoneOS client for one private, synthetic account."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import plistlib
import shlex
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from profiles import select_profile

APP='org.virtios.SessionCheck'


def service(verb,capture=False):
    code=(ROOT/'tests/session_service.py').read_text()
    # Avoid sending the enrollment grant to a terminal or a log.
    if verb=='config' and not capture:
        raise ValueError('Configuration is private.')
    command='test "$(hostname)" = vios && test "$(id -un)" = ubuntu && exec python3 -u -c '+shlex.quote(code)+' '+verb
    return subprocess.run(['scripts/linux-host','ssh',command],check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def build(directory):
    config=json.loads(service('config',True))
    info=dict(CFBundleIdentifier=APP,CFBundleName='SessionCheck',CFBundleExecutable='SessionCheck',
              CFBundleVersion='1',CFBundleShortVersionString='1.0',CFBundleSupportedPlatforms=['iPhoneOS'],
              CFBundlePackageType='APPL',UIDeviceFamily=[1],MinimumOSVersion='18.0',UILaunchScreen={},
              NSLocalNetworkUsageDescription='Connect only to the private Virt-IOS session test service.',
              UIApplicationSceneManifest=dict(UIApplicationSupportsMultipleScenes=False,
                  UISceneConfigurations=dict(UIWindowSceneSessionRoleApplication=[
                      dict(UISceneConfigurationName='Default',UISceneDelegateClassName='Scene')])))
    info.update({key:config[key] for key in ('Pin','Grant','Port')})
    folder=directory/'Payload/SessionCheck.app'
    folder.mkdir(parents=True)
    (folder/'Info.plist').write_bytes(plistlib.dumps(info))
    subprocess.run(['xcrun','--sdk','iphoneos','clang','-target','arm64-apple-ios18.0','-fobjc-arc',
                    '-O2','-Wall','-Werror','-framework','UIKit','-framework','Security','-framework','Foundation',
                    'examples/SessionCheck.m','-o',folder/'SessionCheck'],check=True)
    # A bare ad hoc signature lacks an app identifier. Request only this
    # sample's own default Keychain group, never a shared or system group.
    entitlements=directory/'SessionCheck.plist'
    entitlements.write_bytes(plistlib.dumps({'application-identifier':APP}))
    subprocess.run(['codesign','-fs','-','--entitlements',entitlements,folder],check=True)
    subprocess.run(['codesign','--verify',folder],check=True)
    signed=plistlib.loads(subprocess.check_output(['codesign','-d','--entitlements','-','--xml',folder],
                                                stderr=subprocess.DEVNULL))
    if signed!={'application-identifier':APP}:
        raise ValueError('Unexpected sample signing scope.')
    out=directory/'SessionCheck.ipa'
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED) as ipa:
        for path in (folder.parent,folder,*sorted(folder.rglob('*'))):
            ipa.write(path,path.relative_to(directory))
    return out


async def verify(action):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    env={k:v for k,v in os.environ.items() if k.startswith('VIRT_IOS_')}
    if APP not in env.get('VIRT_IOS_APPS',APP).split(','):
        raise ValueError('Scope excludes the test app.')
    env['VIRT_IOS_APPS']=APP
    spec=StdioServerParameters(command=str(ROOT/'scripts/mcp-server'),env=env)
    def status():
        return json.loads(service('status',True))
    before=status()
    if (before['expired'] or before['issued']!=(action!='login') or
            before['revoked']!=(action=='denied')):
        raise ValueError('Incompatible test phase. Inspect status first.')
    async with stdio_client(spec) as streams,ClientSession(*streams) as client:
        await client.initialize()
        async def call(name,**args):
            result=await client.call_tool(name,dict(bundle_id=APP,**args))
            if result.isError:
                raise RuntimeError('Test app MCP call failed. Inspect before retrying.')
            return result.structuredContent or json.loads(result.content[0].text)
        pid=None
        if action=='resume':
            if before['checks']<1 or not before['restarted']:
                raise ValueError('Expected a verified login and a different Ubuntu boot.')
            info=await call('app_status')
            if not info.get('registered') or info.get('foreground'):
                raise ValueError('Expected the installed, inactive test app after reboot.')
            # No sign-in action. Only the Keychain-backed launch path can check in.
            await call('launch_app')
        else:
            view=await call('ui_state')
            pid=view['pid']
            labels=[row.get('label') for row in view['changed']]
            expected='Sign in to test service' if action=='login' else 'Check session'
            if labels.count(expected)!=1 or labels.count('Virt-IOS session check')!=1:
                raise ValueError('Unexpected foreground. Verify the test app.')
            if action=='login' and labels.count('Signed out')!=1:
                raise ValueError('Expected a fresh installation.')
            sent=await call('tap_label',label=expected,state_id=view['state_id'])
            if sent.get('tapped') is not True:
                raise ValueError('Uncertain input. Check the test app manually.')
        key='rejected_after_revocation' if action=='denied' else 'checks'
        target=before[key]+1
        expected='Session revoked' if action=='denied' else 'Authenticated visit '+str(target)
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            current=status()
            if current[key]==target:
                now=await call('ui_state')
                if pid is not None and now['pid']!=pid:
                    raise ValueError('App restarted.')
                if sum(row.get('label')==expected for row in now['changed'])==1:
                    print(json.dumps(dict(verified=True,operation=action,**current)))
                    return
            if current[key]>target:
                raise ValueError('Unexpected extra request.')
            await asyncio.sleep(2)
        raise ValueError('Visit unconfirmed. Check the test service and UI before further actions.')


def main():
    os.umask(0o077)
    os.chdir(ROOT)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile')
    parser.add_argument('operation',choices=('init','install','serve','status','login','resume','check','revoke','denied','stop'))
    args=parser.parse_args()
    if args.profile=='default':
        parser.error('Select a disposable named phone.')
    state=select_profile(args.profile)
    if args.operation=='install':
        from channel import lease
        from native import installed
        from phone import guest
        with lease(),tempfile.TemporaryDirectory(dir=state) as tmp:
            if ((state/'verify-rollback').exists() or
                guest('test ! -e "$vm/checkout.pending" && echo clear').strip()!=b'clear' or installed(APP)):
                raise ValueError('Check pending operations or existing SessionCheck installation.')
            subprocess.run(['./virt-ios','install',build(Path(tmp))],check=True,stdout=subprocess.DEVNULL)
        print('Installed the private SessionCheck test client.')
    elif args.operation in ('login','resume','check','denied'):
        asyncio.run(verify(args.operation))
    else:
        service(args.operation)


if __name__=='__main__':
    main()
