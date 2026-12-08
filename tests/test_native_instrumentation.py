"""Run real SDK hooks with synthetic HTTP responses; no paid or collector traffic."""
import json
from pathlib import Path
import subprocess
import sys
import pytest


def test_native_instrumentation(tmp_path):
    output=tmp_path/'native.json'
    completed=subprocess.run([sys.executable,'-m','experiments.instrumentation_smoke','--output',str(output)],
                             capture_output=True,text=True,timeout=60)
    assert completed.returncode==0, completed.stdout+completed.stderr
    data=json.loads(output.read_text())
    assert data['status']=='verified_locally_with_synthetic_http'
    assert data['nativeCompletionCount']==data['customUsageCount']
    assert data['nativeCompletionCount']>0
    assert data['nativeFeedbackCount']==1
    assert data['traceRelationshipVerified']
    assert data['nativePerAgentAttributionVerified']
    assert data['labelsScopedToLlmCalls']
    assert data['nativeAgentCount']==3
    assert {s['name'] for s in data['agentSubcomponents']}=={'supervisor','researcher','writer'}
    assert data['nativeHierarchyVerified']
    assert data['nativeTokensByApplicationLabel']==data['customTokensByAgent']


@pytest.mark.parametrize('scenario,mode,attempts,recursion,empty',[
    ('looping_tool_worker','faulty',10,True,False),
    ('looping_tool_worker','fixed',2,False,False),
    ('empty_retrieval','faulty',0,False,True),
    ('empty_retrieval','fixed',0,False,False),
])
def test_service_map_evidence_for_existing_scenarios(tmp_path,scenario,mode,attempts,recursion,empty):
    output=tmp_path/'service_map.json'
    completed=subprocess.run([sys.executable,'-m','experiments.instrumentation_smoke',
                             '--scenario',scenario,'--mode',mode,'--output',str(output)],
                             capture_output=True,text=True,timeout=60)
    assert completed.returncode==0,completed.stdout+completed.stderr
    data=json.loads(output.read_text())
    assert data['networkConnectionsBlocked']
    assert data['nativeAgentCount']==(4 if attempts else 3)
    assert data['nativeHierarchyVerified']
    assert len(data['creationContexts'])==4
    assert all(c['activeTransaction'] for c in data['creationContexts'])
    assert data['agentsServiceMapVerified'] is False
    assert data['accountIngestionVerified'] is False
    assert data['applicationResult']['mockToolCalls']==attempts
    assert data['applicationResult']['recursionFailure']==recursion
    assert data['applicationResult']['emptyRetrieval']==empty
    assert data['nativePerAgentAttributionVerified'] and data['traceRelationshipVerified']
    assert data['nativeTokensByApplicationLabel']==data['customTokensByAgent']
    expected_agents={'supervisor','researcher','writer'} | ({'tool_worker'} if attempts else set())
    assert set(data['customTokensByAgent'])==expected_agents
    expected_tools=expected_agents-{'supervisor'}
    assert {s['name'] for s in data['toolSubcomponents']}==expected_tools | ({'local_lookup'} if attempts else set())
    assert sum(s['name']=='local_lookup' for s in data['toolSubcomponents'])==attempts
    assert all(s['type']=='APM-AI_TOOL' for s in data['toolSubcomponents'])
    assert {d['specialist'] for d in data['customDelegations']}==expected_tools
    spans={s['guid']:s for s in data['spans']}
    for link in data['completionSpanLinks']:
        assert link['nativeSpanId'] in spans
        assert link['traceId']==spans[link['nativeSpanId']]['traceId']
        assert link['nativeAgentLabel']==link['tutorialAgentSpan'].split('/')[-1]
        assert spans[link['nativeTutorialSpanId']]['name']=='TechQA/llm/'+link['nativeAgentLabel']
    for link in data['completionSpanLinks']:
        assert link['nearestNativeAgent']==link['nativeAgentLabel']
    for relation in data['nativeRelationships']:
        if relation['name']!='supervisor':
            assert relation['componentAncestors']==[
                {'type':'APM-AI_TOOL','name':relation['name']},
                {'type':'APM-AI_AGENT','name':'supervisor'}]
    worker=next((e for e in data['nativeAgentEvents'] if e['name']=='tool_worker'),None)
    if worker:
        assert bool(worker.get('error'))==recursion


def test_native_writer_guard_without_completion(tmp_path):
    output=tmp_path/'guard.json'
    completed=subprocess.run([sys.executable,'-m','experiments.instrumentation_smoke',
                             '--unanswerable','--output',str(output)],
                             capture_output=True,text=True,timeout=60)
    assert completed.returncode==0,completed.stdout+completed.stderr
    data=json.loads(output.read_text())
    assert data['nativeAgentCount']==3
    assert 'writer' in {e['name'] for e in data['nativeAgentEvents']}
    assert 'writer' not in data['nativeTokensByApplicationLabel']
    assert data['applicationResult']['groundingStatus']=='abstained'
    assert data['nativeHierarchyVerified']
