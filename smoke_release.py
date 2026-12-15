"""Exercise only this release's services on spare loopback ports. No model login."""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from local_backend import prepare, TOKEN

root=Path(__file__).resolve().parent
prepare()
children=[]
try:
    for module,port in [('local_backend:app',13001),('app:app',18793)]:
        children.append(subprocess.Popen([sys.executable,'-m','uvicorn',module,'--host','127.0.0.1','--port',str(port)],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
    def get(url):
        for _ in range(40):
            try:return json.load(urllib.request.urlopen(url,timeout=2))
            except OSError:time.sleep(.25)
        raise RuntimeError('Service did not become ready: '+url)
    assert get('http://127.0.0.1:13001/health')['service']=='codex-wechat-bundled-backend'
    assert get('http://127.0.0.1:18793/api/status')['config']['enabled'] is False
    page=urllib.request.urlopen('http://127.0.0.1:18793/settings').read().decode('utf-8')
    assert '办公文件' in page and 'monitoredSessions' in page
    request=urllib.request.Request('http://127.0.0.1:13001/api/chat',data=b'{"message":"hello"}',headers={'Content-Type':'application/json'})
    try:
        urllib.request.urlopen(request)
        raise AssertionError('Missing token was accepted')
    except urllib.error.HTTPError as error:
        assert error.code==401
    print('PASS live packaged backend, settings HTTP, disabled-by-default collection, token rejection')
finally:
    for child in children:
        child.terminate()
        child.wait(timeout=10)
