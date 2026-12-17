"""Compare CPU Vulkan frame timings with a concurrent, read-only iOS service probe."""
import collections
import math
import os
from pathlib import Path
import statistics as stats
import subprocess
import sys
import time

sys.path.insert(0,'scripts')
from phone import read_group, rpc


def percentile(samples, q):
    return sorted(samples)[math.ceil(q*len(samples))-1]


def pressure():
    rows=Path('/proc/pressure/memory').read_text().splitlines()
    return [int(row.split('total=')[-1]) for row in rows]


def service():
    start=time.monotonic()
    reply=rpc('services.status',label='com.apple.akd')
    duration=1000*(time.monotonic()-start)
    if reply.get('label')!='com.apple.akd' or reply.get('loaded') is not True:
        raise RuntimeError('Guest service unavailable')
    return duration


def compare():
    frames=collections.defaultdict(list)
    services=collections.defaultdict(list)
    runs=collections.defaultdict(list)
    hashes=set()
    start=pressure()
    # Balance positions and neighbors. Include 3 as a lower-contention option.
    orders=[(2,3,6,4),(3,4,2,6),(4,6,3,2),(6,2,4,3)]
    for order in orders+orders[::-1]:
        for n in order:
            with read_group():
                service()
                with subprocess.Popen(['./bench'],cwd='build/vk',stdout=subprocess.PIPE,
                                      text=True,env=dict(os.environ,LP_NUM_THREADS=str(n))) as p:
                    while p.poll() is None:
                        elapsed=service()
                        if p.poll() is None:
                            services[n].append(elapsed)
                        time.sleep(.012)
                    output=p.stdout.read()
                    if p.returncode:
                        raise RuntimeError('Renderer test failed')
            measurements,checksum=output.splitlines()
            hashes.add(checksum)
            run=[float(t) for t in measurements.split()]
            if len(run)!=48 or len(hashes)!=1 or not all(math.isfinite(x) and x>0 for x in run):
                raise RuntimeError('Frame timing or checksum mismatch')
            frames[n].extend(run)
            runs[n].append(stats.median(run))
    print('Identical final pixel checksum',hashes.pop())
    for n in (2,3,4,6):
        f,r=frames[n],services[n]
        print(f'{n} threads, {len(f)} frames, median {stats.median(f):.2f} ms, '
              f'p95 {percentile(f,.95):.2f} ms, worst run median {max(runs[n]):.2f} ms, '
              f'{len(r)} iOS queries, median {stats.median(r):.2f} ms, p95 {percentile(r,.95):.2f} ms')
    print('Memory pressure stall time (some, full) in us', [b-a for a,b in zip(start,pressure())])


if __name__=='__main__':
    compare()
