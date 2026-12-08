from dataclasses import replace
import json
from pathlib import Path
import pytest
from langchain_core.messages import AIMessage
from src.config import Settings, ABSTENTION
from src.experiment import load_fixture, run_request, run
from src.models import Model, BudgetExceeded, message
from src.monitoring import Monitor
from src.retrieval import Retriever, grounding
from experiments.compare_results import compare


@pytest.fixture(scope='module')
def fixture():
    manifest, corpus = load_fixture()
    return manifest['requests'], Retriever(corpus)


def execute(fixture, scenario='normal', mode='faulty', answerable=True, **kwargs):
    requests, retriever = fixture
    request = next(r for r in requests if r['scenario']==scenario and r['answerable']==answerable)
    return run_request(request,mode,Settings(),retriever,**kwargs)


def test_manifest(fixture):
    rows, _ = fixture
    assert len(rows)==30
    assert {s:sum(r['scenario']==s for r in rows) for s in ('normal','looping_tool_worker','empty_retrieval')} == {
        'normal':20,'looping_tool_worker':5,'empty_retrieval':5}
    assert sum(not r['answerable'] for r in rows)==2


def test_normal_request(fixture):
    row, events=execute(fixture)
    assert row['error'] is None
    assert row['routes']==['researcher','writer']
    assert row['retrievedDocuments']>0
    assert row['groundingStatus']=='lexically_supported'
    assert row['totalTokens']==sum(row['tokensPerAgent'].values())
    assert all(e['localTraceId']==row['localTraceId'] for e in events)
    assert row['traceId'] is None


def test_loop_and_fix(fixture):
    bad, events = execute(fixture,'looping_tool_worker')
    good, _ = execute(fixture,'looping_tool_worker','fixed')
    assert bad['error'] is None and good['error'] is None
    assert bad['recursionFailure'] and not good['recursionFailure']
    assert bad['mockToolCalls']==Settings().worker_recursion_limit
    assert good['mockToolCalls']==Settings().fixed_tool_limit
    assert bad['tokensPerAgent']['tool_worker']>good['tokensPerAgent']['tool_worker']
    assert 'Unconfirmed operation' in good['answer']
    assert sum(e['eventType']=='TutorialFailure' for e in events)==1


def test_empty_retrieval_fault(fixture):
    bad, events=execute(fixture,'empty_retrieval')
    good, _=execute(fixture,'empty_retrieval','fixed')
    assert bad['emptyRetrieval'] and bad['groundingFailure']
    assert bad['tokensPerAgent']['writer']>0 and bad['answer']
    assert not good['emptyRetrieval'] and not good['groundingFailure']
    retrieval=next(e for e in events if e['eventType']=='TutorialRetrieval')
    assert retrieval['injected'] and retrieval['answerable']


def test_unanswerable_is_not_injected(fixture):
    bad, events=execute(fixture,answerable=False)
    good, _=execute(fixture,mode='fixed',answerable=False)
    retrieval=next(e for e in events if e['eventType']=='TutorialRetrieval')
    assert not retrieval['injected']
    assert retrieval['retrievalClass']=='genuinely_unanswerable'
    assert good['answer']==ABSTENTION
    assert good['tokensPerAgent']['writer']==0
    assert not good['groundingFailure']


def test_fixed_guard_for_natural_miss(fixture):
    class EmptyRetriever:
        def search(self,*args): return []
    row,_=run_request(fixture[0][0],'fixed',Settings(),EmptyRetriever())
    assert row['answer']==ABSTENTION and row['groundingStatus']=='abstained'


def test_budget_stops_before_paid_call(fixture):
    monitor=Monitor(fixture[0][0],'faulty','live','test')
    class NeverCall:
        def invoke(self,*args): raise AssertionError('Must stop before API')
    model=Model(replace(Settings(),max_llm_calls=1),monitor,True,NeverCall())
    monitor.calls=1
    with pytest.raises(BudgetExceeded): model.call('writer',{},message('x'))
    monitor.calls=0
    with pytest.raises(BudgetExceeded): model.call('writer',{'x':'a'*15000},message('x'))


def test_missing_usage_is_not_zero(fixture):
    class MissingUsage:
        def invoke(self,*args): return AIMessage(content='answer')
    monitor=Monitor(fixture[0][0],'faulty','live','test')
    with pytest.raises(RuntimeError,match='omitted usage'):
        Model(Settings(),monitor,True,MissingUsage()).call('writer',{},message('x'))
    assert not any(e['eventType']=='TutorialLlmUsage' for e in monitor.events)


def test_provider_usage_and_cached_accounting(fixture):
    class Client:
        def invoke(self,*args): return AIMessage(content='answer',usage_metadata={
            'input_tokens':100,'output_tokens':20,'total_tokens':120,
            'input_token_details':{'cache_read':30}})
    monitor=Monitor(fixture[0][0],'fixed','live','test')
    Model(Settings(),monitor,True,Client()).call('writer',{},message('x'))
    event=next(e for e in monitor.events if e['eventType']=='TutorialLlmUsage')
    assert (event['inputTokens'],event['outputTokens'],event['cachedInputTokens'])==(100,20,30)
    assert event['usageSource']=='provider'


def test_live_supervisor_routes_from_model(fixture):
    class Client:
        available=[]
        def bind_tools(self,tools,**kwargs):
            self.available=[t.name for t in tools]
            return self
        def invoke(self,messages):
            system=messages[0].content
            usage={'input_tokens':100,'output_tokens':20,'total_tokens':120}
            if system.startswith('You supervise'):
                # Deliberately select worker first, proving no hardcoded sequence.
                choice=next(n for n in ('tool_worker','researcher','writer') if n in self.available)
                return AIMessage(content='',tool_calls=[{'name':choice,'args':{},'id':'call-1'}],usage_metadata=usage)
            return AIMessage(content='technical answer',usage_metadata=usage)
    row,_=execute(fixture,live=True,client=Client())
    assert row['routes']==['tool_worker','researcher','writer']
    assert row['mockToolCalls']==1 and row['error'] is None


def test_recursion_and_absolute_budget(fixture):
    request=next(r for r in fixture[0] if r['scenario']=='looping_tool_worker')
    row,_=run_request(request,'faulty',replace(Settings(),tool_safety_limit=3),fixture[1])
    assert row['error']=='BudgetExceeded' and row['mockToolCalls']==3
    assert not row['usageComplete']
    assert row['groundingStatus']=='not_evaluated'


def test_grounding_is_only_a_heuristic():
    assert grounding('An unsupported claim',[])['groundingFailure']
    assert grounding(ABSTENTION,[],True)['groundingStatus']=='abstained'
    assert grounding('unrelated claim [d]',[{'id':'d','text':'technical documentation'}])['groundingFailure']
    assert not grounding('I cannot answer without documentation.',[])['groundingFailure']


def test_live_supervisor_cannot_skip_required_operation(fixture):
    class Client:
        def bind_tools(self,tools,**kwargs):
            self.names=[t.name for t in tools]
            return self
        def invoke(self,messages):
            usage={'input_tokens':100,'output_tokens':20,'total_tokens':120}
            if messages[0].content.startswith('You supervise'):
                choice=next(n for n in ('writer','researcher','tool_worker') if n in self.names)
                return AIMessage(content='',tool_calls=[{'name':choice,'args':{},'id':'c'}],usage_metadata=usage)
            return AIMessage(content='Check operation status.',usage_metadata=usage)
    row,_=execute(fixture,'looping_tool_worker','fixed',live=True,client=Client())
    assert row['error'] is None
    assert row['routes']==['researcher','tool_worker','writer']
    assert row['mockToolCalls']==2


def test_custom_query_schema_matches_emitted_events(fixture):
    _,events=execute(fixture,'empty_retrieval')
    expected={
        'TutorialLlmUsage': {'totalTokens','agentName','traceId','requestId'},
        'TutorialRequest': {'latencyMs','recursionFailure','usageComplete','totalTokens'},
        'TutorialRetrieval': {'documentCount','injected','answerable','retrievalClass'},
        'TutorialGrounding': {'groundingFailure','groundingStatus'},
        'TutorialToolCall': {'toolName','requestId'}}
    for event_type,fields in expected.items():
        event=next(e for e in events if e['eventType']==event_type)
        # Real traceId appears only inside a monitored transaction.
        assert fields-{'traceId'} <= set(event)
        assert {'backend','runId','localTraceId'} <= set(event)


def test_replay_and_comparison(tmp_path):
    first=run('faulty',tmp_path/'faulty')
    second=run('fixed',tmp_path/'fixed')
    replay=run('faulty',tmp_path/'replay')
    stable=('requestId','totalTokens','tokensPerAgent','mockToolCalls','recursionFailure','emptyRetrieval','groundingStatus','answer','routes')
    assert [{k:r[k] for k in stable} for r in first]==[{k:r[k] for k in stable} for r in replay]
    result=compare(tmp_path/'faulty',tmp_path/'fixed')
    assert result['faulty']['recursionFailures']==5
    assert result['fixed']['recursionFailures']==0
    assert result['faulty']['emptyRetrievals']==7
    assert result['fixed']['emptyRetrievals']==2
    assert result['fixed']['groundingFailures']==0
    assert result['faulty']['estimatedCostUsd'] is None
    assert len(second)==30
    path=tmp_path/'fixed/metadata.json'
    meta=json.loads(path.read_text())
    meta['settings']['temperature']=1
    path.write_text(json.dumps(meta))
    with pytest.raises(ValueError,match='settings'): compare(tmp_path/'faulty',tmp_path/'fixed')


def test_feedback_api_and_trace_link(fixture):
    class FakeNR:
        feedback=[]
        def record_custom_event(self,*args): pass
        def record_llm_feedback_event(self,*args,**kwargs): self.feedback.append((args,kwargs))
    nr=FakeNR()
    monitor=Monitor(fixture[0][0],'faulty','live','test',nr)
    monitor.trace_id='abc123'
    monitor.feedback(grounding('unsupported',[]))
    args,kwargs=nr.feedback[0]
    assert args==('abc123','negative')
    assert kwargs['category']=='application_grounding_heuristic'
    assert monitor.events[0]['traceId']=='abc123'


@pytest.mark.parametrize('limit,fixed_limit,mode,expected,recursion', [
    # The original graph also reports exhaustion when termination coincides
    # exactly with its last allowed step (verified against the backup).
    (1, 1, 'fixed', 1, True), (2, 2, 'fixed', 2, True), (3, 2, 'fixed', 2, False),
    (1, 2, 'faulty', 1, True), (3, 2, 'faulty', 3, True),
])
def test_native_worker_recursion_boundary(fixture, limit, fixed_limit, mode, expected, recursion):
    request = next(r for r in fixture[0] if r['scenario'] == 'looping_tool_worker')
    settings = replace(Settings(), worker_recursion_limit=limit, fixed_tool_limit=fixed_limit)
    row, _ = run_request(request, mode, settings, fixture[1])
    assert row['error'] is None
    assert row['mockToolCalls'] == expected
    assert row['recursionFailure'] is recursion


def test_confirmed_worker_stops_at_single_attempt_boundary(fixture):
    class Client:
        def bind_tools(self, tools, **kwargs):
            self.names = [t.name for t in tools]
            return self
        def invoke(self, messages):
            usage = {'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12}
            if messages[0].content.startswith('You supervise'):
                choice = next(n for n in ('tool_worker', 'researcher', 'writer') if n in self.names)
                return AIMessage(content='', tool_calls=[{'name': choice, 'args': {}, 'id': choice}], usage_metadata=usage)
            return AIMessage(content='Check status.', usage_metadata=usage)
    row, _ = run_request(fixture[0][0], 'faulty', replace(Settings(), worker_recursion_limit=1),
                         fixture[1], live=True, client=Client())
    assert row['error'] is None and row['mockToolCalls'] == 1
    assert row['recursionFailure']  # Same exact-boundary behavior as the original graph.
