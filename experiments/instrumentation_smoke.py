"""Local developer-mode agent + real ChatOpenAI + synthetic HTTP transport.

This verifies installed hooks, not account ingestion, LLM quality or real usage.
Run in a fresh process so New Relic initializes before LangChain imports.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile
from unittest.mock import patch


def main(live=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=Path('results/native_integration/instrumentation_smoke.json'))
    parser.add_argument('--scenario',choices=['normal','looping_tool_worker','empty_retrieval'],default='normal')
    parser.add_argument('--mode',choices=['faulty','fixed'],default='fixed')
    parser.add_argument('--unanswerable',action='store_true')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists; choose a new path to preserve evidence')
    import os
    # Isolate from any real collector credentials and external tracing settings.
    for key in list(os.environ):
        if key.startswith('NEW_RELIC_') or key.startswith('LANGSMITH_') or key.startswith('LANGCHAIN_'):
            os.environ.pop(key)
    if live is not None:
        live.configure()
    run_id=live.run_id if live is not None else 'local-synthetic'
    import newrelic.agent as nr
    with tempfile.TemporaryDirectory() as temporary:
        ini=Path(temporary)/'developer.ini'
        ini.write_text(live.config_text if live is not None else '[newrelic]\napp_name=TechQA LOCAL synthetic smoke\ndeveloper_mode=true\n'
                       'monitor_mode=true\nlicense_key=local-placeholder\n'
                       'distributed_tracing.enabled=true\nai_monitoring.basic_telemetry.enabled=true\n'
                       'ai_monitoring.record_content.enabled=true\nlog_level=error\n',encoding='utf-8')
        nr.initialize(str(ini))
        app=nr.register_application(timeout=30 if live is not None else 10)
        if not app.active:
            raise RuntimeError('New Relic agent did not activate')
        if live is not None:
            live.registered(app)
        import httpx
        from langchain_openai import ChatOpenAI
        from newrelic.api.transaction import Transaction
        from newrelic.api.application import Application
        from src.config import Settings
        from src.experiment import load_fixture, run_request
        from src.retrieval import Retriever
        import src.graph as graph_module
        events=[]
        spans=[]
        construction_contexts=[]
        original_factory=graph_module.create_agent

        def observe_creation(*a,**kw):
            construction_contexts.append({'name':kw.get('name'),
                                          'activeTransaction':nr.current_transaction() is not None})
            return original_factory(*a,**kw)
        original=Transaction.record_custom_event
        original_transaction=Application.record_transaction

        def record(self,event_type,params,*a,**kw):
            events.append({'eventType':event_type,**params})
            return original(self,event_type,params,*a,**kw)

        Transaction.record_custom_event=record

        def record_transaction(self, node):
            # Inspect the real SDK's serialized span tree before reservoir sampling.
            # This is a test observer only, not custom span/entity construction.
            for intrinsics, user_attrs, agent_attrs in node.span_events(node.settings):
                full={**intrinsics,**user_attrs,**agent_attrs}
                spans.append({k:full[k] for k in ('name','guid','parentId','traceId','subcomponent') if k in full})
            return original_transaction(self,node)

        Application.record_transaction=record_transaction

        
        def response(request):
            data = json.loads(request.content)
            assert data['temperature'] == Settings().temperature
            assert data['reasoning_effort'] == Settings().reasoning_effort
            assert data['max_completion_tokens'] == Settings().max_output_tokens

            messages = data['messages']
            system = messages[0]['content']

            # Find the most recent JSON payload, even after tool execution.
            payload = {}
            for message in reversed(messages):
                content = message.get('content')
                if isinstance(content, str):
                    try:
                        candidate = json.loads(content)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(candidate, dict):
                        payload = candidate
                        break

            result = {
                'role': 'assistant',
                'content': 'Search technical documentation'
            }
            finish = 'stop'

            if system.startswith('You supervise'):
                completed = payload.get('completed', [])
                question = payload.get('question', '').lower()

                choice = (
                    'researcher' if 'researcher' not in completed else
                    'tool_worker' if (
                        'mock external operation' in question
                        and 'tool_worker' not in completed
                    ) else 'writer'
                )

                result = {
                    'role': 'assistant',
                    'content': None,
                    'tool_calls': [{
                        'id': 'synthetic-call',
                        'type': 'function',
                        'function': {
                            'name': choice,
                            'arguments': '{}'
                        }
                    }]
                }
                finish = 'tool_calls'

            elif system.startswith('Review this mock operation'):
                lookup_returned = any(
                    message.get('role') == 'tool'
                    for message in messages
                )

                if not lookup_returned:
                    result = {
                        'role': 'assistant',
                        'content': None,
                        'tool_calls': [{
                            'id': 'synthetic-local-lookup',
                            'type': 'function',
                            'function': {
                                'name': 'local_lookup',
                                'arguments': '{}'
                            }
                        }]
                    }
                    finish = 'tool_calls'
                else:
                    tool_result = next(
                        message.get('content', '')
                        for message in reversed(messages)
                        if message.get('role') == 'tool'
                    )
                    result['content'] = (
                        'I inspected the local lookup result: '
                        + str(tool_result)
                    )

            elif system.startswith('Answer the technical'):
                if payload.get('documents'):
                    doc = payload['documents'][0]
                    result['content'] = (
                        doc['text'][:300] + ' [' + doc['id'] + ']'
                    )
                else:
                    result['content'] = (
                        'Restart the service and reapply its configuration.'
                    )

            return httpx.Response(
                200,
                json={
                    'id': 'synthetic-completion',
                    'object': 'chat.completion',
                    'created': 1,
                    'model': Settings().model,
                    'choices': [{
                        'index': 0,
                        'message': result,
                        'finish_reason': finish
                    }],
                    'usage': {
                        'prompt_tokens': 100,
                        'completion_tokens': 20,
                        'total_tokens': 120
                    }
                },
                headers={'x-request-id': 'synthetic-request'}
            )

        try:
            with patch.object(graph_module,'create_agent',observe_creation), \
                 httpx.Client(transport=httpx.MockTransport(response)) as http_client:
                client=ChatOpenAI(model=Settings().model,api_key='synthetic-not-a-key',
                                  base_url='https://synthetic.invalid/v1',http_client=http_client,
                                  temperature=0,reasoning_effort=Settings().reasoning_effort,
                                  max_tokens=Settings().max_output_tokens,max_retries=0)
                manifest,corpus=load_fixture()
                selected=next(r for r in manifest['requests'] if r['scenario']==args.scenario
                              and r['answerable'] != args.unanswerable)
                row,_=run_request(selected,args.mode,Settings(),Retriever(corpus),
                                  run_id=run_id,live=True,nr=nr,application=app,client=client)
                if row['error']:
                    raise RuntimeError('Instrumented graph failed: '+row['error'])
        finally:
            Transaction.record_custom_event=original
            Application.record_transaction=original_transaction
            nr.shutdown_agent(timeout=30 if live is not None else 10)
        counts=Counter(e['eventType'] for e in events)
        summaries=[e for e in events if e['eventType']=='LlmChatCompletionSummary']
        custom=[e for e in events if e['eventType']=='TutorialLlmUsage']
        if not summaries or len(summaries)!=len(custom):
            raise AssertionError(f'Native/custom completion mismatch: {counts}')
        assert all(e['response.usage.total_tokens']==120 for e in summaries)
        linked=all(e.get('trace_id')==row['traceId'] for e in summaries)
        assert linked and row['traceId']
        by_guid={s['guid']:s for s in spans}
        def component(span):
            return json.loads(span.get('subcomponent','{}'))

        def ancestry(span):
            chain=[]
            while span:
                chain.append(span)
                span=by_guid.get(span.get('parentId'))
            return chain

        links=[]
        for event in summaries:
            current=by_guid.get(event['span_id'])
            ancestors=[]
            seen=set()
            while current and current['guid'] not in seen:
                seen.add(current['guid'])
                ancestors.append(current)
                current=by_guid.get(current.get('parentId'))
            agent_span=next((s for s in ancestors if s['name'].startswith('TechQA/agent/')),None)
            llm_span=next((s for s in ancestors if s['name'].startswith('TechQA/llm/')),None)
            assert agent_span and llm_span, 'Completion must descend from its named agent and LLM spans'
            native_agent=next(s for s in ancestors if component(s).get('type')=='APM-AI_AGENT')
            assert component(native_agent)['name']==event.get('llm.agentName')
            links.append(dict(nativeSpanId=event['span_id'],traceId=event['trace_id'],
                              tutorialAgentSpan=agent_span['name'],tutorialLlmSpanId=llm_span['guid'],
                              nativeAgentLabel=event.get('llm.agentName'),
                              nearestNativeAgent=component(native_agent)['name'],
                              nativeRequestLabel=event.get('llm.requestId'),
                              nativeRunLabel=event.get('llm.runId'),
                              nativeTutorialSpanId=event.get('llm.tutorialSpanId'),
                              providerRequestId=event.get('request_id'),
                              totalTokens=event['response.usage.total_tokens']))
        subcomponents=[dict(spanId=s['guid'],**json.loads(s['subcomponent'])) for s in spans if s.get('subcomponent')]
        agent_subcomponents=[s for s in subcomponents if s['type']=='APM-AI_AGENT']
        tool_subcomponents=[s for s in subcomponents if s['type']=='APM-AI_TOOL']
        assert sum(tool['name'] == 'local_lookup' for tool in tool_subcomponents) == row['mockToolCalls'], \
            'Native local_lookup spans must match actual mock tool calls'
        native_agents=[e for e in events if e['eventType']=='LlmAgent']
        native_tools=[e for e in events if e['eventType']=='LlmTool']
        assert len(construction_contexts)==4 and all(c['activeTransaction'] for c in construction_contexts)
        expected={'supervisor',*row['routes']}
        assert {e['name'] for e in native_agents}==expected
        assert {s['name'] for s in agent_subcomponents}==expected
        assert all(e['trace_id']==row['traceId'] for e in native_agents+native_tools)
        relationships=[]
        for entity in agent_subcomponents:
            span=by_guid[entity['spanId']]
            parents=[component(s) for s in ancestry(by_guid.get(span.get('parentId'))) if component(s)]
            if entity['name']!='supervisor':
                assert parents==[{'type':'APM-AI_TOOL','name':entity['name']},
                                 {'type':'APM-AI_AGENT','name':'supervisor'}]
            event=next(e for e in native_agents if e['name']==entity['name'])
            assert event['span_id']==span['parentId']
            relationships.append(dict(name=entity['name'],spanId=span['guid'],componentAncestors=parents))
        for entity in tool_subcomponents:
            span=by_guid[entity['spanId']]
            owner=next(component(s)['name'] for s in ancestry(by_guid.get(span['parentId']))
                       if component(s).get('type')=='APM-AI_AGENT')
            expected_owner='tool_worker' if entity['name']=='local_lookup' else 'supervisor'
            assert owner==expected_owner
            event=next(e for e in native_tools if e['span_id']==span['guid'])
            assert event['agent_name']==owner
        custom_usage=[{k:e[k] for k in ('agentName','requestId','runId','traceId','totalTokens')} for e in custom]
        attributed=all(link['nativeAgentLabel']==link['tutorialAgentSpan'].split('/')[-1]
                       and link['nativeRequestLabel']==row['requestId']
                       and link['nativeRunLabel']==run_id
                       and link['nativeTutorialSpanId']==link['tutorialLlmSpanId'] for link in links)
        native_totals=Counter()
        custom_totals=Counter()
        for link in links:
            native_totals[link['nativeAgentLabel'] or 'UNLABELED']+=link['totalTokens']
        for event in custom_usage:
            custom_totals[event['agentName']]+=event['totalTokens']
        assert attributed and native_totals==custom_totals
        scope_cleared=all('llm.agentName' not in event for event in events
                          if event['eventType'] in ('LlmTool','LlmAgent','LlmFeedbackMessage'))
        assert scope_cleared
        report=dict(status='verified_locally_with_synthetic_http' if live is None else 'verified_sdk_live_synthetic_smoke',
                    accountIngestionVerified=False,paidCalls=0,
                    networkConnectionsBlocked=live is None,
                    runId=run_id,requestId=row['requestId'],traceId=row['traceId'],
                    scenario=args.scenario,mode=args.mode,
                    agentsServiceMapVerified=False,
                    nativeAgentCount=counts['LlmAgent'],
                    agentSubcomponents=agent_subcomponents,toolSubcomponents=tool_subcomponents,
                    nativeAgentEvents=native_agents,nativeToolEvents=native_tools,
                    creationContexts=construction_contexts,nativeRelationships=relationships,
                    nativeHierarchyVerified=True,
                    completionSpanLinks=links,customUsage=custom_usage,spans=spans,
                    nativePerAgentAttributionVerified=attributed,
                    nativeTokensByApplicationLabel=dict(native_totals),customTokensByAgent=dict(custom_totals),
                    labelsScopedToLlmCalls=scope_cleared,
                    customDelegations=[{k:e[k] for k in ('agentName','specialist','requestId','traceId')}
                                       for e in events if e['eventType']=='TutorialDelegation'],
                    applicationResult={k:row[k] for k in ('routes','mockToolCalls','recursionFailure','emptyRetrieval','groundingStatus')},
                    nativeCompletionCount=len(summaries),customUsageCount=len(custom),
                    nativeFeedbackCount=counts['LlmFeedbackMessage'],
                    traceRelationshipVerified=linked,eventCounts=dict(counts),
                    observedKeys={event_type:sorted(set().union(*(set(e) for e in events if e['eventType']==event_type))) for event_type in counts})
        if live is not None:
            report['events']=events
            report['requestResult']=row
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps({k:report[k] for k in ('status','scenario','mode','nativeCompletionCount',
                         'customUsageCount','nativeFeedbackCount','nativeAgentCount','traceRelationshipVerified')},indent=2))


if __name__=='__main__':
    # Fail closed if any library tries to open a network connection.
    with patch('socket.socket.connect',side_effect=AssertionError('Network forbidden in local SDK smoke')), \
         patch('socket.socket.connect_ex',side_effect=AssertionError('Network forbidden in local SDK smoke')):
        main()
