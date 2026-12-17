"""Small line-oriented CLI for agents without a native MCP transport."""
import asyncio
import base64
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def dispatch(session, request):
    name = request['name']
    if name == 'list':
        return {'tools': [t.name for t in (await session.list_tools()).tools]}
    args = request.get('arguments', {})
    if name == 'screenshot' and not request.get('save_png'):
        raise ValueError('Pass a new file name in save_png for screenshot')
    reply = await session.call_tool(name, args)
    if reply.isError:
        raise RuntimeError(reply.content[0].text)
    if name == 'screenshot':
        path = Path(request['save_png'])
        if path.suffix.lower() != '.png':
            raise ValueError('Expected PNG output path')
        data = base64.b64decode(reply.content[0].data, validate=True)
        if not data.startswith(b'\x89PNG\r\n\x1a\n'):
            raise ValueError('Missing screenshot')
        with path.open('xb') as f:
            f.write(data)
        return {'saved': str(path)}
    if reply.structuredContent is not None:
        return reply.structuredContent
    if len(reply.content) == 1:
        try:
            return json.loads(reply.content[0].text)
        except ValueError:
            return reply.content[0].text
    return [item.text for item in reply.content]


async def demonstrate(session,mode,name,bundle):
    """Operator demonstration through the same guarded path as every other agent."""
    async def invoke(tool,**args):
        return await dispatch(session,dict(name=tool,arguments=args))

    if mode=='--teach':
        await invoke('record_workflow',name=name,bundle_id=bundle)
    for step in range(32):
        view=await invoke('ui_state',bundle_id=bundle)
        if mode=='--play':
            result=await invoke('replay_step',name=name,bundle_id=bundle,
                                state_id=view['state_id'],step=step)
            print(f'Verified step {step+1}.')
            if result['complete']:
                return
        else:
            labels={str(row['index']):row['label'] for row in view['changed']
                    if row.get('label') and row.get('enabled',True)}
            for index,label in labels.items():
                print(index,ascii(label))
            choice=input('Control number, save or discard > ').strip()
            if choice in ('save','discard'):
                print(await invoke('finish_workflow',save=choice=='save'))
                return
            if choice not in labels:
                raise ValueError('Invalid selection. Recording discarded.')
            await invoke('tap_label',bundle_id=bundle,label=labels[choice],state_id=view['state_id'])
    if mode=='--teach':
        print(await invoke('finish_workflow',save=input('Type save to finish > ').strip()=='save'))


async def run():
    os.umask(0o077)
    args=sys.argv[1:]
    if args:
        if len(args)!=3 or args[0] not in ('--teach','--play') or not sys.stdin.isatty():
            sys.exit('Use --teach NAME BUNDLE or --play NAME BUNDLE at a local terminal.')
        os.environ['VIRT_IOS_WORKFLOWS']='1'
    spec = StdioServerParameters(command=str(Path('scripts/mcp-server').resolve()),env={k:v for k,v in os.environ.items() if k in ("VIRT_IOS_PORT","VIRT_IOS_STATE","VIRT_IOS_LOCAL","VIRT_IOS_APPS","VIRT_IOS_READ_ONLY","VIRT_IOS_WORKFLOWS","DISPLAY","WAYLAND_DISPLAY","XDG_RUNTIME_DIR")})
    failed = False
    async with stdio_client(spec) as streams, ClientSession(*streams) as session:
        await session.initialize()
        if args:
            try:
                await demonstrate(session,*args)
                return 0
            except (ValueError,RuntimeError,EOFError) as error:
                print(str(error),file=sys.stderr)
                return 1
        # Stay in this session so review and approval share one single-use token.
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                response = {'ok': True, 'result': await dispatch(session, json.loads(line))}
            except Exception as exc:
                failed = True
                response = {'ok': False, 'error': str(exc)[:400]}
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return int(failed)


if __name__ == '__main__':
    sys.exit(asyncio.run(run()))
