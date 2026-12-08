"""Instrumentation must not change the preserved experiment's outcomes."""
import json
from pathlib import Path
from src.experiment import run

ROOT = Path(__file__).resolve().parents[1]


def test_offline_results_match_preserved_original_workload(tmp_path):
    # Latency and generated trace IDs vary. Everything else must still match
    # the original 30-request artifact, not a freshly rewritten expectation.
    volatile = {'latencyMs', 'localTraceId', 'traceId'}
    for mode in ('faulty', 'fixed'):
        saved = json.loads((ROOT/'results'/f'offline_{mode}'/'results.json').read_text(encoding='utf-8'))
        current = run(mode, tmp_path/mode)
        assert len(saved) == len(current) == 30
        assert [{k:v for k,v in row.items() if k not in volatile} for row in current] == [
            {k:v for k,v in row.items() if k not in volatile} for row in saved]
