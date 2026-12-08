import csv
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import platform
import os
import time
import uuid
from src.config import Settings, PROMPTS
from src.graph import Team
from src.models import Model
from src.monitoring import Monitor
from src.retrieval import Retriever, grounding

ROOT = Path(__file__).resolve().parents[1]


def digest(value):
    return hashlib.sha256(value).hexdigest()


def load_fixture(manifest_path=ROOT/'experiments/request_manifest.json', corpus_path=ROOT/'data/corpus.json'):
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    raw = corpus_path.read_bytes()
    if digest(raw) != manifest['corpus_sha256']:
        raise ValueError('Corpus hash does not match the request manifest')
    requests = manifest['requests']
    if len({r['request_id'] for r in requests}) != len(requests):
        raise ValueError('Duplicate request IDs')
    for r in requests:
        if r['scenario'] not in {'normal','looping_tool_worker','empty_retrieval'}:
            raise ValueError('Unknown scenario')
        if r['scenario'] == 'empty_retrieval' and not r['answerable']:
            raise ValueError('Injected empty retrieval must be answerable')
    return manifest, json.loads(raw)


def run_request(request, mode, settings, retriever, run_id='test', live=False, nr=None, application=None, client=None):
    if mode not in ('faulty','fixed'):
        raise ValueError('Unknown experiment mode')
    monitor = Monitor(request, mode, 'live' if live else 'offline', run_id, nr, application)
    team = Team(request, mode, settings, retriever, Model(settings, monitor, live, client), monitor)
    start = time.perf_counter()
    error = None
    with monitor.transaction():
        try:
            team.run()
        except Exception as exc:
            # Save partial usage and diagnostics even when a request fails.
            error = type(exc).__name__
            monitor.error()
            monitor.emit('TutorialFailure', agentName='request', errorType=error)
            from langgraph.errors import GraphRecursionError
            team.recursion_failure |= isinstance(exc, GraphRecursionError)
        check = grounding(team.answer, team.documents, team.abstained, completed=bool(team.answer))
        monitor.feedback(check)
        usages = [e for e in monitor.events if e['eventType'] == 'TutorialLlmUsage']
        totals = {k: sum(e[k] for e in usages) for k in ('inputTokens','outputTokens','cachedInputTokens','totalTokens')}
        per_agent = {agent: sum(e['totalTokens'] for e in usages if e['agentName']==agent)
                     for agent in ('supervisor','researcher','tool_worker','writer')}
        row = dict(requestId=request['request_id'], scenario=request['scenario'], mode=mode,
                   backend=monitor.base['backend'], answerable=request['answerable'],
                   **totals, tokensPerAgent=per_agent, llmCalls=monitor.calls,
                   toolCalls=sum(e['eventType']=='TutorialToolCall' for e in monitor.events),
                   mockToolCalls=team.tool_calls, latencyMs=(time.perf_counter()-start)*1000,
                   recursionFailure=team.recursion_failure, emptyRetrieval=team.retrieval_count==0,
                   retrievedDocuments=team.retrieval_count, **check, error=error,
                   usageComplete=error is None, answer=team.answer, routes=team.route_history,
                   traceId=monitor.trace_id, localTraceId=monitor.local_trace_id)
        monitor.emit('TutorialRequest', **{k:v for k,v in row.items() if isinstance(v,(str,int,float,bool))})
    return row, monitor.events


def run(mode, output, settings=None, live=False, limit=30, nr=None, application=None):
    settings = settings or Settings()
    if not 1 <= limit <= settings.max_requests:
        raise ValueError(f'--limit must be between 1 and {settings.max_requests}')
    manifest, corpus = load_fixture()
    retriever = Retriever(corpus)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    run_id = str(uuid.uuid4())
    code_bytes = b''.join(p.relative_to(ROOT).as_posix().encode()+p.read_bytes()
                          for folder in ('src','experiments') for p in sorted((ROOT/folder).glob('*.py')))
    metadata = dict(runId=run_id, mode=mode, backend='live' if live else 'offline',
                    settings=asdict(settings), python=platform.python_version(),
                    manifestSha256=digest((ROOT/'experiments/request_manifest.json').read_bytes()),
                    corpusSha256=manifest['corpus_sha256'], datasetRevision=manifest['revision'],
                    promptsSha256=digest(json.dumps(PROMPTS,sort_keys=True).encode()),
                    codeSha256=digest(code_bytes), requirementsSha256=digest((ROOT/'requirements.txt').read_bytes()),
                    endpointSha256=digest(os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1').encode()),
                    limit=limit, newRelicEnabled=bool(nr),
                    measurement='provider_usage' if live else 'SIMULATION: character-based token estimates; no API spend')
    (output/'metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    rows = []
    with (output/'events.jsonl').open('w',encoding='utf-8') as event_file, (output/'requests.jsonl').open('w',encoding='utf-8') as request_file:
        for request in manifest['requests'][:limit]:
            row, events = run_request(request, mode, settings, retriever, run_id, live, nr, application)
            rows.append(row)
            for event in events:
                event_file.write(json.dumps(event,ensure_ascii=False)+'\n')
            request_file.write(json.dumps(row,ensure_ascii=False)+'\n')
            request_file.flush()
            event_file.flush()
            if row['error']:
                # Fail closed: avoid repeating failed paid calls across all requests.
                break
    (output/'results.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding='utf-8')
    with (output/'results.csv').open('w',newline='',encoding='utf-8') as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k:json.dumps(v) if isinstance(v,(dict,list)) else v for k,v in row.items()} for row in rows)
    if any(row['error'] for row in rows):
        raise RuntimeError(f'Run stopped on request error; partial results saved in {output}')
    return rows
