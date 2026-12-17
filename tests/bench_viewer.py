"""Compare viewer paths on an isolated QMP fixture. No phone display access."""
from contextlib import contextmanager
from pathlib import Path
import os
import re
import shlex
import shutil
import statistics
import subprocess
import tempfile

# Linux supplies the same deterministic 860x1864 PPMs for both capture paths.
# Exercise the real QMP client, encoding, SSH on Mac, and C++ PNG decoding.
FIXTURE = """
from PIL import Image, ImageDraw
import io, json, random, select, socket, sys, tempfile
from pathlib import Path

def make(offset):
    img=Image.new('RGB',(860,1864),'white')
    draw=ImageDraw.Draw(img)
    color=random.Random(1223)
    for y in range(0,2050,220):
        left=30
        top=y-offset
        tile=Image.frombytes('RGB',(130,130),color.randbytes(130*130*3))
        img.paste(tile,(left,top))
        draw.rectangle((190,top+16,700,top+46),fill='#101010')
        draw.rectangle((190,top+80,630,top+94),fill='#888888')
    buf=io.BytesIO()
    img.save(buf,format='PPM')
    return buf.getvalue()

frames=(make(0),make(80))
with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='vios-bench-') as tmp:
    srv=socket.socket(socket.AF_UNIX)
    path=tmp+'/qmp'
    srv.bind(path)
    srv.listen()
    print(path,flush=True)
    idx=events=0
    while True:
        waiting=select.select([srv,sys.stdin],[],[],45)[0]
        if sys.stdin in waiting or not waiting: break
        with srv.accept()[0] as client, client.makefile('rwb') as io:
            client.settimeout(10)
            io.write(b'{}\\n')
            io.flush()
            for line in io:
                req=json.loads(line)
                if req['execute']=='screendump':
                    args=req['arguments']
                    assert args['format']=='ppm'
                    dest=Path(args['filename'])
                    assert dest.name=='display.ppm' and dest.parent.parent==Path('/dev/shm')
                    with dest.open('xb') as output: output.write(frames[idx])
                    if sys.argv[1]=='changing': idx=1-idx
                elif req['execute']=='input-send-event':
                    expected=[
                        [{'type':'abs','data':{'axis':'x','value':8191}},
                         {'type':'abs','data':{'axis':'y','value':24575}}],
                        [{'type':'btn','data':{'down':True,'button':'left'}}],
                        [{'type':'btn','data':{'down':False,'button':'left'}}]]
                    assert req['arguments']['events']==expected[events%3]
                    events+=1
                else: assert req['execute']=='qmp_capabilities'
                io.write(b'{"return":{}}\\n')
                io.flush()
    assert events==(72 if sys.argv[1]=='changing' else 0)
"""


@contextmanager
def fixture(mode):
    command='python3 -u -c '+shlex.quote(FIXTURE)+' '+mode
    prefix=['scripts/linux-host','ssh'] if os.getenv('VIRT_IOS_LOCAL')!='1' else ['bash','-c']
    with subprocess.Popen(prefix+[command],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
        try:
            name=proc.stdout.readline().strip()
            if not re.fullmatch('/dev/shm/vios-bench-[a-zA-Z0-9_]+/qmp',name):
                raise RuntimeError('No fixture socket')
            yield name
        finally:
            proc.stdin.close()
            if proc.wait(timeout=10): raise RuntimeError("QMP fixture failed validation")


def run(mode):
    with fixture(mode) as socket, tempfile.TemporaryDirectory() as temp:
        work=Path(temp)
        (work/'scripts').mkdir()
        (work/'.fixture-only').touch()
        # Redirect a disposable copy of the client. Never change the live path.
        old='sock="$HOME/vios.qmp"'
        source=Path('scripts/phone.py').read_text()
        if source.count(old)!=1: raise RuntimeError('Unexpected client')
        (work/'scripts/phone.py').write_text(source.replace(old,'sock='+socket))
        for f in ('scripts/display.py','scripts/ipa.py','scripts/view-stream','virt-ios'):
            shutil.copy(f,work/f)
        runner=work/'scripts/linux-host'
        runner.write_text('#!/bin/bash\nexec '+shlex.quote(str(Path('scripts/linux-host').resolve()))+' "$@"\n')
        runner.chmod(0o700)
        output=subprocess.check_output([Path('build/bench-frames').resolve(),mode],cwd=work,text=True,timeout=100)
    samples={'cli':[], 'stream':[], 'cli-tap':[], 'fast-tap':[]}
    for line in output.splitlines():
        key,ms=line.split()
        samples[key].append(float(ms))
    old,new=(statistics.median(samples[k]) for k in ('cli','stream'))
    print(f'{mode} (n={len(samples["cli"])} each) median capture + decode {old:.1f} -> {new:.1f} ms, '
          f'{100*(1-new/old):.1f}% less time',flush=True)


    if mode=='changing':
        old,new=(statistics.median(samples[k]) for k in ('cli-tap','fast-tap'))
        print(f'Tap to QMP release (n=12 each) median {old:.1f} -> {new:.1f} ms, '
              f'{100*(1-new/old):.1f}% less time',flush=True)


if __name__=='__main__':
    for mode in ('changing','static'):
        run(mode)
