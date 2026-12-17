"""Time ordered read-only RPCs against the live iOS guest. No account or UI reads."""
from pathlib import Path
import statistics
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import phone


def benchmark():
    # Both arms check one profile and six fresh service replies. Only the
    # lifetime of the host-side Python/SSH process differs.
    old,new=phone.store_status.__wrapped__,phone.store_status
    samples={old:[], new:[]}
    for i in range(13):
        results=[]
        for check in ((old,new) if i%2==0 else (new,old)):
            t=time.monotonic()
            data=check()
            ms=1000*(time.monotonic()-t)
            if i:
                samples[check].append(ms)
            results.append(data)
        if results[0]!=results[1]:
            raise RuntimeError('Store service state changed during measurement')
    a,b=[statistics.median(samples[k]) for k in (old,new)]
    print(f'Live Store service checks (12 pairs) median {a:.1f} -> {b:.1f} ms, {100*(1-b/a):.1f}% less time')


if __name__=='__main__':
    benchmark()
