"""Real New Relic hooks, real create_agent, synthetic HTTP; no external traffic.

Run in a fresh process. Observers copy SDK output without creating native events.
"""
import argparse
from collections import Counter
from importlib.metadata import version
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch


def main(live=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--construction', choices=['inside', 'outside'], default='inside')
    parser.add_argument('--labels', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    for key in list(os.environ):
        if key.startswith(('NEW_RELIC_', 'LANGSMITH_', 'LANGCHAIN_')):
            os.environ.pop(key)
    if live is not None:
        live.configure()
    import newrelic.agent as nr
    with tempfile.TemporaryDirectory() as temporary:
        ini = Path(temporary) / 'newrelic.ini'
        ini.write_text(live.config_text if live is not None else '[newrelic]\napp_name=Native agent LOCAL prototype\n'
                       'developer_mode=true\nmonitor_mode=true\nlicense_key=local-placeholder\n'
                       'distributed_tracing.enabled=true\nai_monitoring.basic_telemetry.enabled=true\n'
                       'ai_monitoring.record_content.enabled=true\nlog_level=error\n')
        nr.initialize(str(ini))
        app = nr.register_application(timeout=30 if live is not None else 10)
        assert app.active
        if live is not None:
            live.registered(app)
        import httpx
        from langchain.agents import create_agent
        from langchain.agents.middleware import wrap_model_call
        from langchain_core.tools import StructuredTool
        from langchain_openai import ChatOpenAI
        from newrelic.api.transaction import Transaction
        from newrelic.api.application import Application

        events, spans, requests = [], [], []
        original_event = Transaction.record_custom_event
        original_transaction = Application.record_transaction

        def record(self, event_type, params, *a, **kw):
            events.append({'eventType': event_type, **params})
            return original_event(self, event_type, params, *a, **kw)

        def record_transaction(self, node):
            for intrinsics, user, agent in node.span_events(node.settings):
                spans.append({**intrinsics, **user, **agent})
            return original_transaction(self, node)

        workers = ['researcher', 'tool_worker', 'writer']

        def response(request):
            data = json.loads(request.content)
            name = data['messages'][0]['content']
            requests.append(name)
            completed = sum(m['role'] == 'tool' for m in data['messages'])
            target = (workers[completed] if name == 'supervisor' and completed < 3 else
                      'local_lookup' if name == 'tool_worker' and completed == 0 else None)
            message = {'role': 'assistant', 'content': name + ' completed'}
            if target:
                message = {'role': 'assistant', 'content': None, 'tool_calls': [{
                    'id': f'call-{len(requests)}', 'type': 'function',
                    'function': {'name': target, 'arguments': json.dumps({'query': 'synthetic task'})}}]}
            # Different fixture counts make worker attribution errors detectable.
            tokens = {'supervisor': 10, 'researcher': 20, 'tool_worker': 30, 'writer': 40}[name]
            return httpx.Response(200, json={
                'id': f'synthetic-{len(requests)}', 'object': 'chat.completion', 'created': 1,
                'model': 'gpt-4o-mini', 'choices': [{'index': 0, 'message': message,
                    'finish_reason': 'tool_calls' if target else 'stop'}],
                'usage': {'prompt_tokens': tokens, 'completion_tokens': 5, 'total_tokens': tokens + 5}},
                headers={'x-request-id': f'synthetic-{len(requests)}'})

        def middleware(name):
            @wrap_model_call
            def label(request, handler):
                # Scope only the model call; no nested or concurrent label contexts.
                with nr.WithLlmCustomAttributes({'agentName': name}):
                    return handler(request)
            return [label] if args.labels else []

        def build(model):
            lookup = StructuredTool.from_function(lambda query: 'local fixture result',
                                                  name='local_lookup', description='Read a local fixture.')
            specialists = {name: create_agent(model, tools=[lookup] if name == 'tool_worker' else [],
                            name=name, system_prompt=name, middleware=middleware(name)) for name in workers}

            def delegation(name):
                def invoke(query: str) -> str:
                    result = specialists[name].invoke({'messages': [{'role': 'user', 'content': query}]})
                    return result['messages'][-1].content
                return StructuredTool.from_function(invoke, name=name, description=f'Ask the {name} specialist.')

            return create_agent(model, tools=[delegation(n) for n in workers], name='supervisor',
                                system_prompt='supervisor', middleware=middleware('supervisor'))

        try:
            with patch.object(Transaction, 'record_custom_event', record), \
                 patch.object(Application, 'record_transaction', record_transaction), \
                 httpx.Client(transport=httpx.MockTransport(response)) as client:
                model = ChatOpenAI(model='gpt-4o-mini', api_key='synthetic-not-a-key',
                                   base_url='https://synthetic.invalid/v1', http_client=client,
                                   max_retries=0, temperature=0)
                graph = build(model) if args.construction == 'outside' else None
                with nr.BackgroundTask(app, name='native-agent-prototype'):
                    if graph is None:
                        graph = build(model)
                    result = graph.invoke({'messages': [{'role': 'user', 'content': 'Run all specialists.'}]},
                                          config={'max_concurrency': 1, 'recursion_limit': 20})
                    assert result['messages'][-1].content == 'supervisor completed'
        finally:
            nr.shutdown_agent(timeout=30 if live is not None else 10)

    by_id = {s['guid']: s for s in spans}

    def ancestors(span_id):
        chain, seen = [], set()
        while span_id in by_id and span_id not in seen:
            seen.add(span_id)
            span = by_id[span_id]
            chain.append(span)
            span_id = span.get('parentId')
        return chain

    def component(span):
        return json.loads(span.get('subcomponent', '{}'))

    agents = [s for s in spans if component(s).get('type') == 'APM-AI_AGENT']
    tools = [s for s in spans if component(s).get('type') == 'APM-AI_TOOL']
    summaries = [e for e in events if e['eventType'] == 'LlmChatCompletionSummary']
    links = []
    totals = Counter()
    for event in summaries:
        chain = ancestors(event['span_id'])
        nearest = next((component(s)['name'] for s in chain if s in agents), None)
        totals[nearest or 'UNATTRIBUTED'] += event['response.usage.total_tokens']
        links.append({'spanId': event['span_id'], 'nearestNativeAgent': nearest,
                      'customAgentLabel': event.get('llm.agentName'),
                      'tokens': event['response.usage.total_tokens']})
        assert chain and all(s['traceId'] == event['trace_id'] for s in chain)
    relationships = []
    for span in agents:
        relationships.append({'name': component(span)['name'], 'spanId': span['guid'],
                              'componentAncestors': [component(s) for s in ancestors(span.get('parentId'))
                                                     if component(s)]})
    counts = dict(Counter(e['eventType'] for e in events))
    assert len(summaries) == 8 and len(tools) == 4
    assert len({e['trace_id'] for e in events}) == 1
    assert {e['name']: e.get('agent_name') for e in events if e['eventType'] == 'LlmTool'} == {
        **{n: 'supervisor' for n in workers}, 'local_lookup': 'tool_worker'}
    if args.construction == 'inside':
        assert counts['LlmAgent'] == 4 and len(agents) == 4
        assert dict(totals) == {'supervisor': 60, 'researcher': 25, 'tool_worker': 70, 'writer': 45}
        for rel in relationships:
            if rel['name'] in workers:
                assert rel['componentAncestors'] == [
                    {'type': 'APM-AI_TOOL', 'name': rel['name']},
                    {'type': 'APM-AI_AGENT', 'name': 'supervisor'}]
        for event in (e for e in events if e['eventType'] == 'LlmAgent'):
            invocation = next(s for s in agents if component(s)['name'] == event['name'])
            # 14.3.0 captures event linkage before entering the invocation span.
            assert event['span_id'] == invocation['parentId']
        lookup_span = next(s for s in tools if component(s)['name'] == 'local_lookup')
        assert component(by_id[lookup_span['parentId']]) == {'type': 'APM-AI_AGENT', 'name': 'tool_worker'}
        if args.labels:
            assert all(link['customAgentLabel'] == link['nearestNativeAgent'] for link in links)
    else:
        assert not agents and counts.get('LlmAgent', 0) == 0
    if not args.labels:
        assert all(link['customAgentLabel'] is None for link in links)
    assert all('llm.agentName' not in e for e in events if e['eventType'] in ('LlmTool', 'LlmAgent'))
    report = dict(construction=args.construction, labels=args.labels, eventCounts=counts,
                  versions={p: version(p) for p in ['newrelic', 'langchain', 'langchain-core', 'langgraph', 'langchain-openai', 'openai']},
                  paidCalls=0, networkConnectionsBlocked=live is None, accountIngestionVerified=False,
                  agentsServiceMapVerified=False, requests=requests, relationships=relationships,
                  tokensByNearestNativeAgent=dict(totals), completionLinks=links, events=events, spans=spans)
    if live is not None:
        report['liveSubmission'] = live.summary()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ['construction', 'labels', 'eventCounts', 'tokensByNearestNativeAgent']}))


if __name__ == '__main__':
    with patch('socket.socket.connect', side_effect=AssertionError('Network forbidden')), \
         patch('socket.socket.connect_ex', side_effect=AssertionError('Network forbidden')):
        main()
