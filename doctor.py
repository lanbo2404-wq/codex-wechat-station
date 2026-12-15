import importlib.util
import json
import os
from pathlib import Path
import subprocess
import urllib.request
ROOT = Path(__file__).resolve().parent
cfg = json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig')) if (ROOT/'config.json').exists() else {}
mode = cfg.get('backendMode','external')

print('WeChat Station 1.1.1 diagnostics')
print('Backend mode:',mode)
print('Python:', os.sys.version.split()[0])
for name in ('fastapi','uvicorn','psutil','pypdf','docx','openpyxl','fitz','wxauto4'):
    print(name, 'OK' if importlib.util.find_spec(name) else 'MISSING')
if mode == 'bundled':
    from local_backend import CODEX,cli_env
    print('Optional Codex executable:', 'OK' if CODEX.is_file() else 'MISSING')
    if CODEX.is_file():
        subprocess.run([str(CODEX),'login','status'],env=cli_env())
else:
    print('Using the existing AI backend. No model key or new Codex login is required by the bridge.')
if os.name=='nt':
    from wechat_driver import has_logged_in_wechat_window
    print('WeChat main window:',has_logged_in_wechat_window())
print('Only optional bundled mode needs its own account login. No credentials are printed.')
