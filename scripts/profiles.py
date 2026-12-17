"""Resolve operator-selected phones. Never select a device from an MCP request."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import socket
from snapshots import name

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'.work'


def state():
    return Path(os.environ.get('VIRT_IOS_STATE', WORK/'linux'))


def locks():
    # Keep compatibility with the original unnamed desktop viewer.
    return state() if 'VIRT_IOS_STATE' in os.environ else WORK


@contextmanager
def locked(file, exclusive=True):
    with file.open('a') as fd:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('This phone has another operation in progress.') from None
        yield


def select_profile(profile, create=False):
    name(profile)
    root = WORK/'phones'
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    directory = WORK/'linux' if profile=='default' else root/profile
    if directory.resolve()!=directory:
        raise ValueError('Linked profile directories are unsupported.')
    # Only allocation writes are exclusive. Simultaneous MCP startups share the registry.
    with (root/'allocation.lock').open('a') as registry:
        fcntl.flock(registry,fcntl.LOCK_EX if create else fcntl.LOCK_SH)
        if create:
            directory.mkdir(mode=0o700,exist_ok=True)
        if not directory.is_dir():
            raise ValueError('Unknown phone. Run ./quickstart --device NAME first.')
        if profile=='default':
            port=49381
        else:
            path=directory/'port'
            if not path.exists() and create:
                reserved = {int(p.read_text()) for p in root.glob('*/port')} | {49381}
                for _ in range(64):
                    with socket.socket() as sock:
                        sock.bind(('127.0.0.1',0))
                        port=sock.getsockname()[1]
                    if port not in reserved:
                        with path.open('x') as f:
                            f.write(f'{port}\n')
                        break
                else:
                    raise ValueError('No free port.')
            port=int(path.read_text())
            if not 1024<=port<=65535 or port==49381:
                raise ValueError('Invalid profile port.')
    os.environ.pop('VIRT_IOS_LOCAL',None)
    os.environ.update(VIRT_IOS_PORT=str(port),VIRT_IOS_STATE=str(directory))
    if profile=='default':
        os.environ.pop('VIRT_IOS_STATE')
    return directory
