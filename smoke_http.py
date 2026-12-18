"""End-to-end HTTP smoke test on an isolated demo database."""
import json, socket, subprocess, sys, tempfile, time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
with tempfile.TemporaryDirectory() as tmp:
    p=subprocess.Popen([sys.executable,'app.py','--port',str(port),'--db',tmp+'/test.db'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    base=f'http://127.0.0.1:{port}'
    def get(path):
        with urlopen(base+path,timeout=2) as r:return r.read()
    def post(body):
        req=Request(base+'/api/action',json.dumps(body).encode(),{'Content-Type':'application/json'})
        with urlopen(req,timeout=2) as r:return json.load(r)
    try:
        for _ in range(35):
            try: assert b'FlowStock' in get('/'); break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('HTTP server did not start')
        assert b'function render' in get('/client.js')
        before=json.loads(get('/api/snapshot'))
        model={'action':'order','party':'HTTP demo','lines':[{'sku':'CAB-01','site':'North','qty':2}],'token':'smoke-request-01'}
        created=post(model); assert post(model)==created
        assert post({'action':'ship','id':created['id'],'token':'smoke-request-02'})['status']=='shipped'
        try:post({'action':'ship','id':created['id'],'token':'smoke-request-03'})
        except HTTPError as err: assert err.code==400
        else: raise AssertionError('Duplicate shipment was accepted')
        after=json.loads(get('/api/snapshot'))
        assert after['kpis']['in_stock']==before['kpis']['in_stock']-2
        assert not after['reconciliation']
        print('HTTP smoke test passed: page, asset, reservation, replay, shipment, duplicate rejection and reconciliation')
    finally:
        p.terminate();p.wait(timeout=5)
