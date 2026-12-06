"""Embed the current SAO firmware in the standalone USB updater."""
import base64
import hashlib
import json
from pathlib import Path

here = Path(__file__).resolve().parent
firmware = here.parents[1] / 'firmware'
files = []
for name in ('eye-textures-v1.bin', 'eye.py', 'main.py'):
    content = (firmware / name).read_bytes()
    files.append({
        'name': name,
        'sha': hashlib.sha256(content).hexdigest(),
        'data': base64.b64encode(content).decode('ascii'),
    })
device_code = (here / 'on_device.py').read_text(encoding='utf-8')
payload = json.dumps({'files': files, 'deviceCode': device_code},
                     separators=(',', ':')).replace('<', '\\u003c')
page = (here / 'page.html').read_text(encoding='utf-8')
updater = (here / 'updater.js').read_text(encoding='utf-8')
output = here / 'SAO_EYE_A3_HAL9000_UPDATER.html'
output.write_text(page.replace('__PAYLOAD__', payload).replace('__CODE__', updater),
                  encoding='utf-8', newline='\n')
print(output)
