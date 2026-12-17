"""Run a temporary, screenless TLS check inside the VIOS guest. No login or account reads."""
import re
import sys

from guest_probe import run_probe
from phone import rpc, store_status
from guest_clock import sample

HOSTS = ('account.apple.com', 'appleid.cdn-apple.com', 'idmsa.apple.com', 'gsa.apple.com',
         'apps.apple.com', 'bag.itunes.apple.com', 'fpinit.itunes.apple.com')


def results(output):
    lines = output.splitlines()
    if not lines or lines[-1] not in ('done', 'timeout'):
        raise ValueError('No completed iOS network report')
    report = {}
    for line in lines[:-1]:
        host, _, status = line.partition(' ')
        if (host not in HOSTS or (host in report and not report[host].startswith('waiting '))
                or not re.fullmatch(r'ok|(?:error|waiting) \d+ -?\d+', status)):
            raise ValueError('Invalid network report')
        report[host] = status
    complete = len(report)==len(HOSTS) and all(not s.startswith('waiting ') for s in report.values())
    if (lines[-1]=='done') != complete:
        raise ValueError('Inconsistent network report')
    return {h:report.get(h, 'timeout') for h in HOSTS}


def probe():
    return results(run_probe('StoreTLS'))


def main():
    clock=sample()
    print(clock.summary())
    if not clock.synced:
        raise ValueError('Clock drift detected. Run ./virt-ios phone sync-clock on the Mac.')
    status=store_status()
    print('Store jobs enabled and loaded:',status['all_enabled_and_loaded'])
    healthy=status['all_enabled_and_loaded'] and status['reboot_required'] is False
    for host in HOSTS:
        dns=rpc('network.resolve',host=host)
        resolved=dns.get('host')==host and bool(dns.get('addresses'))
        healthy=healthy and resolved
        print(host, 'DNS ok' if resolved else 'DNS unresolved',flush=True)
    report=probe()
    for host, status in report.items():
        print(host, 'TLS', status)
    print('Store launch authorization remains unverified.')
    return int(not healthy or any(s!='ok' for s in report.values()))


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError) as e:
        sys.exit('Store network diagnostic failed: '+str(e)[:160])
