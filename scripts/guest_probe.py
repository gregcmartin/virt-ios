"""Temporary, one-shot operator diagnostics in the isolated iPhoneOS VM."""
import base64
from contextlib import ExitStack
from pathlib import Path
import plistlib
import secrets
import time

from phone import rpc


def run_probe(name):
    # The guestbench launch protocol uses a one-shot launchd job. Register
    # cleanup only for the files created by this invocation.
    if name not in ('StoreTLS','MetalTiming'):
        raise ValueError('Unknown VIOS diagnostic')
    tag = 'org.vios.' + name.lower() + '.' + secrets.token_hex(10)
    path = '/var/root/Library/Caches/' + tag
    job, out = path+'.plist', path+'.out'
    plist = dict(Label=tag, ProgramArguments=[path], StandardOutPath=out,
                 RunAtLoad=True, LaunchOnlyOnce=True)
    binary = base64.b64encode((Path('build')/name).read_bytes()).decode()
    with ExitStack() as cleanup:
        for dest,content in ((path,binary), (out,''), (job,plistlib.dumps(plist).decode())):
            rpc('files.write',path=dest,content=content,encoding='base64' if dest==path else 'utf8')
            cleanup.callback(rpc,'files.remove',path=dest)
        rpc('files.chmod',path=path,mode='755')
        cleanup.callback(rpc,'services.unload',paths=[job],force=True)
        rpc('services.load',paths=[job])
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            time.sleep(1)
            text=rpc('files.read',path=out).get('content','')
            if text.endswith(('done\n','timeout\n')):
                return text
        raise ValueError('Timed out waiting for the native diagnostic')
