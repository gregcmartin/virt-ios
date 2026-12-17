"""Exercise a real iPhoneOS UI via a separate MCP process. Never operate on another app."""
import asyncio
import os
import base64
import json
from pathlib import Path
import struct
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    spec = StdioServerParameters(command=str(Path('scripts/mcp-server').resolve()),env={k:v for k,v in os.environ.items() if k.startswith('VIRT_IOS_')})
    async with stdio_client(spec) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **kwargs):
            reply = await client.call_tool(name, kwargs)
            if reply.isError:
                raise RuntimeError(reply.content[0].text[:300])
            if name == 'screenshot':
                png = base64.b64decode(reply.content[0].data, validate=True)
                assert png.startswith(b'\x89PNG\r\n\x1a\n')
                return png
            return reply.structuredContent or json.loads(reply.content[0].text)

        async def state():
            data = await call('read_screen')
            if data['app'] != 'org.vios.Touch':
                raise RuntimeError('Launch the VIOS Touch test app first. Input cancelled.')
            elements = data['tree']['elements']
            labels = [e.get('label') for e in elements]
            assert labels.count('Test touch') == 1, 'Test button missing'
            numbers = [int(s) for s in labels if s and s.isdecimal()]
            assert len(numbers) == 1, 'Expected exactly one counter'
            return data['pid'], numbers[0]

        pid, start = await state()
        before = await call('screenshot')
        assert (pid, start) == await state()
        started = time.monotonic()
        result = await call('tap_label', bundle_id='org.vios.Touch', label='Test touch')
        assert result['tapped']
        while True:
            proc, count = await state()
            assert proc == pid
            if count != start:
                assert count == start+1
                break
            if time.monotonic()-started > 45:
                raise TimeoutError('No counter change after a single tap')
            await asyncio.sleep(0.75)
        await asyncio.sleep(1)
        after = await call('screenshot')
        assert before != after and await state() == (pid, count)
        dimensions = struct.unpack_from('>II', after, 16)
        print(f'Guest {dimensions[0]}x{dimensions[1]}, org.vios.Touch, {start} -> {count}, '
              f'{time.monotonic()-started:.2f}s including readback. Two distinct PNGs.')


if __name__ == '__main__':
    asyncio.run(run())
