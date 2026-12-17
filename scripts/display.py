"""Run on the Linux host with the project's pinned QMP tools in PYTHONPATH."""
import fcntl
import io
import json
from pathlib import Path
import re
import socket
import struct
import sys
import tempfile
import time

import qmp


class CheckedQmp(qmp.Qmp):
    def cmd(self, name, **kwargs):
        response = super().cmd(name, **kwargs)
        if "return" not in response:
            raise RuntimeError(f"Guest rejected {name}")
        return response


def refresh_power(link):
    """Repeat the power notification once the guest has finished starting."""
    parent = '/machine/peripheral'
    if not any(dev['name']=='vios-battery'
               for dev in link.cmd('qom-list', path=parent)['return']):
        return  # An upstream QEMU build can start without the optional device.
    path = parent + '/vios-battery/virtio-backend'
    if any(prop['name']=='external-power'
           for prop in link.cmd('qom-list', path=path)['return']):
        link.cmd('qom-set', path=path, property='external-power', value=True)


def capture(endpoint, lock):
    # QMP has one monitor connection. Release it before encoding, and never
    # hold it while the client is idle, reading a frame or dispatching input.
    with tempfile.TemporaryDirectory(dir='/dev/shm') as directory:
        path = Path(directory)/'display.ppm'
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            link = CheckedQmp(endpoint)
            try:
                link.cmd('screendump', filename=str(path), format='ppm')
            finally:
                link.f.close()
                link.s.close()
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
        if path.stat().st_size > 4096*4096*3+1024:
            raise ValueError('Oversized framebuffer')
        return path.read_bytes()


def encode(raw, out):
    # Compression inside QEMU's screendump stalls all virtual cores.
    from PIL import Image
    with Image.open(io.BytesIO(raw), formats=['PPM']) as img:
        if not (1 <= img.width <= 4096 and 1 <= img.height <= 4096):
            raise ValueError('Unexpected framebuffer size')
        img.save(out, format='PNG', compress_level=1)


def gesture(endpoint, lock, args):
    # Keep the pinned QMP helper's press timings and coordinate conventions.
    saved, original = sys.argv, qmp.Qmp
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        qmp.Qmp = CheckedQmp
        sys.argv = [saved[0], endpoint, *args]
        qmp.main()
    finally:
        sys.argv, qmp.Qmp = saved, original
        fcntl.flock(lock, fcntl.LOCK_UN)


def pointer(line):
    if not line.endswith(b'\n') or len(line)>63:
        raise ValueError('Incomplete viewer command')
    op, *args = line[:-1].decode('ascii').split(' ')
    if len(args) != {'tap':2, 'swipe':4, 'home':0}.get(op):
        raise ValueError('Invalid viewer command')
    if any(not re.fullmatch(r'0(?:\.\d{1,6})?|1(?:\.0{1,6})?', x) for x in args):
        raise ValueError('Invalid viewer position')
    return [op] + [str(float(x)*(1290,2796)[i%2]) for i,x in enumerate(args)]


def stream(endpoint, lock, reader, writer):
    # One request in flight. Identical PPMs need no PNG encoding, transfer
    # or redraw. This cache belongs only to this viewer and dies on EOF.
    previous = None
    while True:
        line = reader.readline(64)
        if not line:
            return
        if line != b'frame\n':
            gesture(endpoint, lock, pointer(line))
            writer.write(b'OK\n')
            writer.flush()
            continue
        raw = capture(endpoint, lock)
        if raw == previous:
            writer.write(struct.pack('!I', 0))
        else:
            data = io.BytesIO()
            encode(raw, data)
            n = data.tell()
            if not 0 < n <= 32*1024*1024:
                raise ValueError('Invalid viewer frame length')
            writer.write(struct.pack('!I', n))
            writer.write(data.getbuffer())
            previous = raw
        writer.flush()


def main():
    socket.setdefaulttimeout(12)
    endpoint, op = sys.argv[1:3]
    with open(endpoint+'.lock','a') as lock:
        if op == 'stream':
            stream(endpoint, lock, sys.stdin.buffer, sys.stdout.buffer)
        elif op == 'shot':
            encode(capture(endpoint, lock), sys.stdout.buffer)
        elif op == 'refresh-power':
            fcntl.flock(lock, fcntl.LOCK_EX)
            refresh_power(CheckedQmp(endpoint))
        elif op == 'keyboard':
            fcntl.flock(lock, fcntl.LOCK_EX)
            link = CheckedQmp(endpoint)
            for chord in json.load(sys.stdin):
                link.cmd('send-key', keys=[dict(type='qcode', data=k) for k in chord],
                         **{'hold-time':75})
                time.sleep(0.16)
        elif op in ('tap','swipe','key','home'):
            gesture(endpoint, lock, sys.argv[2:])
        else:
            raise ValueError('Unknown display operation')


if __name__ == '__main__':
    main()
