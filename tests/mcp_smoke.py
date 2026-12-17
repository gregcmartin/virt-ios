"""Exercise the real stdio transport offline, including recipe discovery."""
import asyncio
import fcntl
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    spec = StdioServerParameters(command=str(Path('scripts/mcp-server').resolve()))
    async with stdio_client(spec) as streams, ClientSession(*streams) as client:
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        assert names == {'list_recipes','read_recipe','phone_status','device_status','list_apps',
                         'launch_app','foreground','screenshot','tap','swipe','key','home',
                         'read_screen','read_text','tap_label','type_text','wait_for_label',
                         'ui_state','record_workflow','finish_workflow','replay_step','app_status',
                         'review_action','confirm_action'}
        result = await client.call_tool('list_recipes',{})
        assert not result.isError and 'touch' in str(result.content)
        for recipe in ('touch','amazon','doordash','settings','uber-eats','instagram','linkedin'):
            assert not (await client.call_tool('read_recipe',{'name':recipe})).isError
            assert (await client.read_resource('virt-ios://recipes/'+recipe)).contents[0].text
            assert (await client.get_prompt('follow_recipe',{'name':recipe})).messages[0].content.text
        assert (await client.call_tool('read_recipe',{'name':'../scripts/phone.py'})).isError
        assert 'Test touch' in (await client.read_resource('virt-ios://recipes/touch')).contents[0].text
        prompt = await client.get_prompt('follow_recipe', {'name':'touch'})
        assert 'Test touch' in prompt.messages[0].content.text
        invalid = await client.call_tool('tap',dict(bundle_id='org.example.app',x=-1,y=.5,layout_id='0'*64))
        assert invalid.isError
        with open('.work/display.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            for name in ['list_apps','screenshot','home','phone_status','read_screen','foreground']:
                result = await client.call_tool(name,{})
                assert result.isError and 'Private viewer' in result.content[0].text
        print(f'{len(names)} tools, recipe tool/resource/prompt, input validation and private lock passed.')


if __name__ == '__main__':
    asyncio.run(run())
