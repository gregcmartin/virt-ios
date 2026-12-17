"""Virt-IOS agent benchmark v1. Only --live interacts with the UIKit counter."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import math
import os
from pathlib import Path
import statistics
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'src/agent')]
import semantic

APP='org.vios.Touch'


def stats(values):
    return dict(median=round(statistics.median(values),2),
                p95=round(sorted(values)[math.ceil(.95*len(values))-1],2))


def size(value):
    return len(semantic.encode(value))


def offline(rounds):
    tracker=semantic.Tracker()
    view=dict(app='org.example.list',pid=1,elements=[
        dict(label=f'Item {i}',role='button',enabled=True,identifier=f'row-{i}',
             value='0',bounds=dict(x=0,y=i*12,width=100,height=12)) for i in range(100)])
    state=tracker.update(view,None)
    latencies=[]
    sizes=[]
    for i in range(rounds):
        view['elements'][i%100]['value']=str(i+1)
        start=time.perf_counter()
        state=tracker.update(view,state['state_id'])
        latencies.append((time.perf_counter()-start)*1e3)
        assert len(state['changed'])==1 and state['changed'][0]['index']==i%100
        sizes.append(size(state))
    return dict(suite='virt-ios-agent-v1',mode='synthetic',rounds=rounds,rows=100,
                full_tree_bytes=size(view),delta_bytes=stats(sizes),diff_ms=stats(latencies))


def counter(rows):
    labels=[r.get('label') for r in rows]
    numbers=[int(v) for v in labels if isinstance(v,str) and v.isdecimal()]
    if len(numbers)!=1 or labels.count('Test touch')!=1:
        raise ValueError('Expected the unchanged native Touch sample. Stopping.')
    return numbers[0]


@asynccontextmanager
async def connect(profile=None,readonly=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    env={k:v for k,v in os.environ.items() if k.startswith('VIRT_IOS_')}
    if 'VIRT_IOS_APPS' in env and APP not in env['VIRT_IOS_APPS'].split(','):
        raise ValueError('The configured scope excludes the sample.')
    env['VIRT_IOS_APPS']=APP
    if readonly:
        env['VIRT_IOS_READ_ONLY']='1'
    args=['--device',profile] if profile else []
    spec=StdioServerParameters(command=str(ROOT/'scripts/mcp-server'),env=env,args=args)
    async with stdio_client(spec) as streams, ClientSession(*streams) as session:
        await session.initialize()

        async def call(tool,**kwargs):
            reply=await session.call_tool(tool,kwargs)
            if reply.isError:
                raise RuntimeError(tool+' failed. Stop and inspect the sample.')
            return reply.structuredContent or json.loads(reply.content[0].text)

        yield session,call


async def pair_trial(observe,act):
    """Issue only one tap. Any disagreement ends the test without a retry."""
    async def pair():
        screens=await asyncio.gather(*(call('ui_state',bundle_id=APP) for call in (observe,act)))
        if not all(s['app']==APP and s['full'] for s in screens):
            raise ValueError('Expected two complete Touch observations.')
        return [(s['pid'],counter(s['changed']),s['state_id']) for s in screens]

    reference,initial=await pair()
    start=time.perf_counter()
    result=await act('tap_label',bundle_id=APP,label='Test touch',state_id=initial[2])
    if result.get('tapped') is not True:
        raise ValueError('Unverified input. Inspect the target manually.')
    while True:
        other,current=await pair()
        if other!=reference or current[0]!=initial[0]:
            raise ValueError('Observer changed or target restarted.')
        elapsed=time.perf_counter()-start
        if current[1]==initial[1]+1 and current[2]!=initial[2]:
            return dict(suite='virt-ios-agent-v1',mode='two-phones',verified_increments=1,
                        observer_unchanged=True,tap_to_paired_read_ms=round(elapsed*1000,2))
        if current!=initial or elapsed>=45:
            raise ValueError('Unexpected paired readback. Do not retry the tap.')
        await asyncio.sleep(.25)


async def paired(profile):
    from profiles import WORK, state
    from snapshots import name
    target=WORK/'phones'/name(profile)
    if (profile=='default' or target.resolve()==state().resolve() or
            int((target/'port').read_text())==int(os.getenv('VIRT_IOS_PORT','49381'))):
        raise ValueError('Choose a different named phone for input.')
    async with connect(readonly=True) as (_,observe), connect(profile) as (_,act):
        return await pair_trial(observe,act)


async def live(rounds):
    full,small,latency,reads=[],[],[],[]
    async with connect() as (session,call):
        state=await call('ui_state',bundle_id=APP)
        pid=state['pid']
        rows={r['index']:r for r in state['changed']}
        count=counter(rows.values())
        first=count
        for _ in range(rounds):
            raw=await call('read_screen')
            if raw['app']!=APP or raw['pid']!=pid or counter(raw['tree']['elements'])!=count:
                raise ValueError('Initial state changed.')
            full.append(size(raw))
            args=dict(bundle_id=APP,label='Test touch',state_id=state['state_id'])
            start=time.perf_counter()
            result=await call('tap_label',**args)
            if result.get('tapped') is not True:
                raise ValueError('Unverified tap. Never retry.')
            while time.perf_counter()-start<30:
                t=time.perf_counter()
                state=await call('ui_state',bundle_id=APP,since=state['state_id'])
                reads.append((time.perf_counter()-t)*1e3)
                if state['pid']!=pid or state['full']:
                    raise ValueError('App restarted or observation lost.')
                for key in state['removed']:
                    rows.pop(key)
                rows.update((r['index'],r) for r in state['changed'])
                current=counter(rows.values())
                if current==count+1:
                    small.append(size(state))
                    latency.append((time.perf_counter()-start)*1e3)
                    count=current
                    break
                if current!=count:
                    raise ValueError('Unexpected counter change.')
                await asyncio.sleep(.2)
            else:
                raise ValueError('Input timed out. Never retry.')
            stale=await session.call_tool('tap_label',args)
            if not stale.isError or 'Stale semantic screen' not in stale.content[0].text:
                raise ValueError('Stale-action check failed.')
            final=await call('read_screen')
            if final['pid']!=pid or counter(final['tree']['elements'])!=count:
                raise ValueError('Unexpected extra input.')
    return dict(suite='virt-ios-agent-v1',mode='native-mcp',rounds=rounds,
                verified_increments=count-first,stale_rejections=rounds,full_tree_bytes=stats(full),
                delta_bytes=stats(small),delta_read_ms=stats(reads),tap_to_verified_ms=stats(latency))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--paired',metavar='TARGET',help='With --live, tap TARGET while observing the current phone read-only.')
    parser.add_argument('--rounds',type=int)
    args=parser.parse_args()
    if args.paired is not None:
        if not args.live or args.rounds is not None:
            parser.error('The paired test needs --live and performs one trial.')
        print(json.dumps(asyncio.run(paired(args.paired)),sort_keys=True))
        sys.exit(0)
    n=args.rounds if args.rounds is not None else (3 if args.live else 100)
    if not 1<=n<=(20 if args.live else 10000):
        parser.error('Use 1–20 live rounds or 1–10000 synthetic rounds.')
    print(json.dumps(asyncio.run(live(n)) if args.live else offline(n),sort_keys=True))
