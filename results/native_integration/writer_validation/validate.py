"""Offline validation only; blocks outbound socket connections."""
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
from src.experiment import run
from experiments.compare_results import compare

OUT = Path(__file__).resolve().parent

def blocked(*args, **kwargs):
    raise AssertionError('Network is forbidden for offline validation')

with patch('socket.socket.connect', blocked), patch('socket.create_connection', blocked):
    faulty = run('faulty', OUT/'faulty', live=False)
    fixed = run('fixed', OUT/'fixed', live=False)
    comparison = compare(OUT/'faulty', OUT/'fixed')
before = json.loads((OUT/'preserved_before.json').read_text(encoding='utf-8-sig'))
unchanged = all(hashlib.sha256(Path(item['path']).read_bytes()).hexdigest().upper() == item['sha256'] for item in before)
metas = [json.loads((OUT/mode/'metadata.json').read_text()) for mode in ('faulty','fixed')]
validation = dict(networkBlocked=True, previousResultsAndManifestUnchanged=unchanged,
                  identicalModelSettings=metas[0]['settings']==metas[1]['settings'],
                  identicalPrompts=metas[0]['promptsSha256']==metas[1]['promptsSha256'],
                  requestCounts=[len(faulty),len(fixed)],
                  requestErrors=[sum(r['error'] is not None for r in rows) for rows in (faulty,fixed)],
                  liveTelemetry=False, paidCalls=0)
for name, value in [('comparison.json',comparison),('validation.json',validation)]:
    with (OUT/name).open('x',encoding='utf-8') as handle:
        json.dump(value, handle, indent=2)
assert unchanged and validation['identicalModelSettings'] and validation['identicalPrompts']
assert validation['requestCounts']==[30,30] and validation['requestErrors']==[0,0]
print(json.dumps(validation))
print(json.dumps({mode:comparison[mode] for mode in ('faulty','fixed')}))
