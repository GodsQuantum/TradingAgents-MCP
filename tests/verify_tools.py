#!/usr/bin/env python3
import asyncio,hashlib,json
from pathlib import Path
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
base=Path('/contract')
expected=set(json.loads((base/'tools.json').read_text()))
digests=json.loads((base/'schema-sha256.json').read_text())
async def run():
 async with streamable_http_client('http://127.0.0.1:18770/mcp') as c:
  async with ClientSession(c[0],c[1]) as sess:
   await sess.initialize()
   tools=(await sess.list_tools()).tools
   actual={t.name for t in tools}
   assert actual==expected,('NINE_TOOL_NAMES_CHANGED',sorted(actual^expected))
   changed=[]
   for tool in tools:
    s=getattr(tool,'inputSchema',None) or getattr(tool,'input_schema')
    code=json.dumps(s,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    if hashlib.sha256(code).hexdigest()!=digests[tool.name]:changed.append(tool.name)
   assert not changed,('NINE_TOOL_SCHEMAS_CHANGED',changed)
   print('TRADINGAGENTS_NINE_MCP_NAMES_AND_INPUT_SCHEMAS_IDENTICAL',flush=True)
   status=await asyncio.wait_for(sess.call_tool('tradingagents_status',{}),timeout=18)
   assert not getattr(status,'isError',getattr(status,'is_error',False))
   content=' '.join(getattr(x,'text','') for x in status.content)
   assert 'real_money_execution' in content and 'false' in content.lower(),('UNSAFE_REAL_MONEY',content[-350:])
   print('TRADINGAGENTS_NO_REAL_BROKER_ORDERS_STATUS_PASS',flush=True)
   jobs=await asyncio.wait_for(sess.call_tool('tradingagents_list_jobs',{'limit':10}),timeout=18)
   assert not getattr(jobs,'isError',getattr(jobs,'is_error',False))
   print('TRADINGAGENTS_READ_ONLY_JOB_LIST_PASS',flush=True)
asyncio.run(run())
