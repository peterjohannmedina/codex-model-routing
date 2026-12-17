"""Exercise the built plugin over real MCP stdio, isolated from user state and inference."""
import asyncio
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import os
from pathlib import Path
import sys
import tempfile
import uuid

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class Worker(BaseHTTPRequestHandler):
    def send(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        assert self.path == '/v1/models'
        self.send({'data':[{'id':'fixture'}]})

    def do_POST(self):
        assert self.path == '/v1/chat/completions'
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert body['model'] == 'fixture' and not body['stream']
        self.send({'model':'fixture','choices':[{'message':{'content':'checked'},'finish_reason':'stop'}],
                   'usage':{'prompt_tokens':5,'completion_tokens':1}})


async def main(base, home):
    server = json.loads((base/'mcp.json').read_text())['mcpServers']['hybrid-routing']
    args = [a.replace('${PLUGIN_ROOT}',str(base)) for a in server['args']]
    params = StdioServerParameters(command=server['command'], args=args, cwd=str(base),
        env={'PATH':os.environ['PATH'], 'CODEX_HOME':str(home), 'UV_PROJECT_ENVIRONMENT':str(home/'env')})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        tools = [t.name for t in (await client.list_tools()).tools]
        print('Tools', tools)
        async def call(name, **kwargs):
            reply = await client.call_tool('routing_'+name, kwargs)
            if reply.isError:
                raise RuntimeError(reply.content)
            return json.loads(reply.content[0].text)
        status = await call('status')
        print('Host', status['switching'])
        assert not status['local_enabled']
        packet = json.loads((base/'skills/codex-model-routing/assets/routing-packet.example.json').read_text())
        first = await call('recommend',packet=packet)
        assert first['recommendation']['id'] == packet['fallback_id'] and first['logged']
        assert (await call('history'))['events'][0]['request_id'] == first['run_id']
        assert (await call('explain',run_id=first['run_id']))['model'] == first['recommendation']['model']
        budget_packet = dict(packet, ceilings={'tokens':100})
        budget_packet['candidates'] = [dict(c,token_budget=100 if i==1 else 500) for i,c in enumerate(packet['candidates'])]
        assert (await call('budget', packet=budget_packet))['recommendation']['id']=='luna_high'
        suite = dict(schema_version=1,suite_id='smoke',synthetic=True,
                     cases=[dict(id='one',split='development',check_id='ok',packet=packet)])
        assert (await call('benchmark',suite=suite))['provider_calls']==0
        blocked = await client.call_tool('routing_local_execute',dict(packet=packet,authorized=False))
        assert blocked.isError
        labels = dict(workload='example',check='fixture')
        for c, elapsed in zip(packet['candidates'], [100,30]):
            for _ in range(5):
                await call('record_outcome', **labels, run_id=str(uuid.uuid4()), adapter='native',
                           model=c['model'],effort=c['effort'],passed=True,elapsed_ms=elapsed)
        assert len((await call('compare', **labels))['routes']) == 2
        assert (await call('recommend', packet=packet, adaptive=True, **labels))['recommendation']['id']=='luna_high'
        assert (await call('recommend', packet=packet, **labels))['recommendation']['id']==packet['fallback_id']
        with HTTPServer(('127.0.0.1',0), Worker) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                config = dict(schema_version=1, local=dict(enabled=True, model='fixture',
                              base_url=f'http://127.0.0.1:{http.server_port}/v1'))
                (home/'routing/config.json').write_text(json.dumps(config))
                local = dict(id='worker',model='fixture',adapter='local',action='delegate',effort='default')
                task = dict(packet, local_work_eligible=True,candidates=packet['candidates']+[local])
                answer = await call('local_execute', packet=task, authorized=True)
                assert answer['execution']['text']=='checked'
                assert answer['observations']['downstream_usage']['input_tokens']==5
                assert 'checked' not in json.dumps(await call('history'))
            finally:
                http.shutdown()
        (home/'state').mkdir(exist_ok=True)
        (home/'state/codex-routing-usage.json').write_text('{"conservation_mode":true}')
        assert (await client.call_tool('routing_recommend',dict(packet=packet))).isError
        print('Isolated recommendation, policy, telemetry and adaptive checks passed')

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as home:
        asyncio.run(main(Path(sys.argv[1]).resolve(), Path(home)))
