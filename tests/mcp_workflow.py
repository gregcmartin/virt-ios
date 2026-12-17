"""Record and replay one sample tap across two different app and MCP processes."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from channel import lease
from phone import guest,rpc
from profiles import state

APP='org.vios.Touch'


def restart():
    with lease():
        fg=rpc('apps.foreground')
        if (fg.get('bundle_id')!=APP or fg.get('verified') is not True or
                (state()/'verify-rollback').exists() or
                guest('test ! -e "$vm/checkout.pending" && echo clear || echo pending').strip()!=b'clear'):
            raise RuntimeError('Expected Touch in front and no pending actions.')
        rpc('apps.terminate',bundle_id=APP)
        time.sleep(2)
        rpc('apps.launch',bundle_id=APP)
        for _ in range(30):
            time.sleep(2)
            new=rpc('apps.foreground')
            if new.get('bundle_id')==APP and new.get('verified') and new.get('pid')!=fg.get('pid'):
                return new['pid']
        raise RuntimeError('Sample restart unverified.')


async def run():
    if os.getenv('VIRT_IOS_READ_ONLY','0')!='0' or APP not in os.getenv('VIRT_IOS_APPS',APP).split(','):
        raise RuntimeError('This session does not allow input to Touch.')
    name='touch-'+secrets.token_hex(5)
    env={k:v for k,v in os.environ.items() if k.startswith('VIRT_IOS_')}
    env.update(VIRT_IOS_APPS=APP,VIRT_IOS_WORKFLOWS='1')
    spec=StdioServerParameters(command=str(Path('scripts/mcp-server').resolve()),env=env)
    for phase in ('record','replay'):
        pid=await asyncio.to_thread(restart)
        async with stdio_client(spec) as streams,ClientSession(*streams) as client:
            await client.initialize()

            async def invoke(tool,**args):
                result=await client.call_tool(tool,args)
                if result.isError:
                    raise RuntimeError(result.content[0].text[:200])
                return result.structuredContent or json.loads(result.content[0].text)

            async def observe(expected):
                data=await invoke('ui_state',bundle_id=APP)
                labels=[r.get('label') for r in data['changed']]
                if data['pid']!=pid or labels.count('Test touch')!=1 or labels.count(str(expected))!=1:
                    raise RuntimeError('Unexpected sample state.')
                return data['state_id']

            token=await observe(0)
            if phase=='record':
                await invoke('record_workflow',name=name,bundle_id=APP)
                await invoke('tap_label',bundle_id=APP,label='Test touch',state_id=token)
                result=await invoke('finish_workflow',save=True)
                assert result['saved'] and result['steps']==1
            else:
                result=await invoke('replay_step',name=name,bundle_id=APP,state_id=token,step=0)
                assert result['verified'] and result['complete']
            await observe(1)
            print(f'{phase} verified 0 -> 1',flush=True)


if __name__=='__main__':
    asyncio.run(run())
