"""Report native, serial Metal frame latency, excluding warm-up and readback."""
import math
import re
import statistics
import sys
from guest_probe import run_probe


def parse(text):
    lines=text.splitlines()
    if lines and re.fullmatch(r'failed [a-z]+ -?[0-9]+',lines[0]):
        raise ValueError('Native Metal check '+lines[0])
    if len(lines)!=3 or lines[-1]!='done' or not re.fullmatch('[a-f0-9]{16}',lines[0]):
        raise ValueError('No complete native Metal result')
    times=[float(t) for t in lines[1].split()]
    if len(times)!=48 or not all(math.isfinite(t) and t>0 for t in times):
        raise ValueError('Invalid native timing data')
    return lines[0],times


if __name__=='__main__':
    try:
        checksum,samples=parse(run_probe('MetalTiming'))
        print(f'iOS Metal, 860x1864, 48 frames, median {statistics.median(samples):.2f} ms, '
              f'p95 {sorted(samples)[45]:.2f} ms, final pixel checksum {checksum}')
    except (OSError,ValueError) as error:
        sys.exit(str(error)[:120])
