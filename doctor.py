import importlib.util
import json
import os
from pathlib import Path
import subprocess
import urllib.request
from local_backend import ROOT, CODEX, cli_env

print('Codex WeChat Station 1.1.0 diagnostics')
print('Python:', os.sys.version.split()[0])
for name in ('fastapi','uvicorn','psutil','pypdf','docx','openpyxl','fitz','wxauto4'):
    print(name, 'OK' if importlib.util.find_spec(name) else 'MISSING')
print('Codex executable:', 'OK' if CODEX.is_file() else 'MISSING')
if CODEX.is_file():
    subprocess.run([str(CODEX),'--version'],env=cli_env())
    subprocess.run([str(CODEX),'login','status'],env=cli_env())
try:
    url='http://127.0.0.1:'+os.environ.get('CODEX_BACKEND_PORT','3001')+'/health'
    print('Backend:',json.load(urllib.request.urlopen(url,timeout=3)).get('service'))
except Exception as error:
    print('Backend not reachable:',type(error).__name__)
if os.name=='nt':
    from wechat_driver import has_logged_in_wechat_window
    print('WeChat main window:',has_logged_in_wechat_window())
print('If sign-in is missing, run login.cmd. No credentials are printed by this script.')
