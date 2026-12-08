"""Exactly one paid, fixed main-application request with a $0.25 estimate guard.

No prototype graph, mocked model responses, workload run, or paid retries.
Existing source and evidence files are fingerprinted and never overwritten.
"""
from collections import Counter
from dataclasses import asdict, dataclass
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import tempfile
import uuid
from unittest.mock import patch

import httpx

from prototypes.native_agents.live import LiveCapture, APP_NAME as PROTOTYPE_APP
from src.config import Settings

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'results/native_integration/real_smoke'
MODEL='gpt-5.4-mini-2026-03-17'
APP_NAME='TechQA Integrated Main - Real GPT-5.4 Mini Smoke'
PRICING={'model':MODEL, 'input_per_million':0.75, 'cached_input_per_million':0.075,
         'output_per_million':4.50, 'currency':'USD', 'serviceTier':'default',
         'verifiedDate':'2026-12-08',
         'source':'https://developers.openai.com/api/docs/models/gpt-5.4-mini',
         'basis':'Standard text tokens; excludes taxes and New Relic fees. No hosted tools.'}


class SmokeBudgetExceeded(RuntimeError):
    pass


@dataclass
class SmokeBudget:
    limit: Decimal = Decimal('0.25')
    max_calls: int = 7
    max_body_bytes: int = 32768
    framing_token_allowance: int = 8192
    max_output_tokens: int = Settings().max_output_tokens
    attempts: int = 0
    reserved: Decimal = Decimal('0')
    failed: bool = False

    @property
    def per_call_reserve(self):
        # Entire serialized JSON bounds text bytes including function schemas.
        # One token/byte plus a generous formatting allowance deliberately
        # overestimates normal text input; no cached discount is assumed.
        return ((self.max_body_bytes+self.framing_token_allowance)*Decimal('0.75')+
                self.max_output_tokens*Decimal('4.50'))/Decimal(1_000_000)

    def reserve(self, request):
        if self.failed:
            raise SmokeBudgetExceeded('Prior transport failure; no further paid calls permitted')
        if request.method!='POST' or str(request.url)!='https://api.openai.com/v1/chat/completions':
            raise SmokeBudgetExceeded('Only the authorized OpenAI endpoint is allowed')
        data=json.loads(request.content)
        if len(request.content)>self.max_body_bytes:
            raise SmokeBudgetExceeded('Serialized input exceeds the reserved estimate')
        if (data.get('model')!=MODEL or data.get('max_completion_tokens')!=self.max_output_tokens
                or data.get('n',1)!=1 or data.get('stream',False)
                or data.get('service_tier')!='default' or data.get('reasoning_effort')!='none'):
            raise SmokeBudgetExceeded('Request settings do not match the cost guard')
        if any(t.get('type')!='function' for t in data.get('tools',[])):
            raise SmokeBudgetExceeded('Hosted tools are not authorized')
        messages=data.get('messages',[])
        if not messages or any(not isinstance(m.get('content'),str) for m in messages):
            raise SmokeBudgetExceeded('Only text messages are authorized')
        if self.attempts>=self.max_calls or self.reserved+self.per_call_reserve>self.limit:
            raise SmokeBudgetExceeded('Estimated cost or completion count budget exhausted')
        self.reserved+=self.per_call_reserve
        self.attempts+=1  # Reserve before network I/O; never release on failures.
        return data


def usage_cost(usage):
    inp=usage['prompt_tokens']; out=usage['completion_tokens']
    cached=usage.get('prompt_tokens_details',{}).get('cached_tokens',0)
    if not (0<=cached<=inp and out>=0):
        raise ValueError('Invalid provider usage')
    return (Decimal(inp-cached)*Decimal('0.75')+Decimal(cached)*Decimal('0.075')+
            Decimal(out)*Decimal('4.50'))/Decimal(1_000_000)


class BudgetTransport(httpx.HTTPTransport):
    """Real TLS transport: validates/reserves every completion before sending."""
    def __init__(self, budget, evidence):
        # Credential-free TLS diagnostics confirmed the system trust store works
        # on this Windows host; certifi could not build the issuer chain.
        # Keep hostname/certificate verification enabled. Never use verify=False.
        super().__init__(retries=0,verify=ssl.create_default_context())
        self.budget=budget
        self.evidence=evidence

    def handle_request(self, request):
        self.budget.reserve(request)
        item={'attempt':self.budget.attempts,'requestBytes':len(request.content),
              'reservedCostUsd':str(self.budget.per_call_reserve)}
        self.evidence.append(item)
        try:
            response=super().handle_request(request)
            response.read()
            item['httpStatus']=response.status_code
            item['providerRequestId']=response.headers.get('x-request-id')
            if response.status_code!=200:
                self.budget.failed=True
                body=response.json()
                item['providerErrorType']=body.get('error',{}).get('type')
                item['providerErrorCode']=body.get('error',{}).get('code')
                return response
            body=response.json()
            usage=body.get('usage')
            if not usage or not all(k in usage for k in ('prompt_tokens','completion_tokens','total_tokens')):
                raise RuntimeError('Provider usage missing; stop without retry')
            if (usage['prompt_tokens']>self.budget.max_body_bytes+self.budget.framing_token_allowance
                    or usage['completion_tokens']>self.budget.max_output_tokens):
                raise RuntimeError('Provider usage exceeded reserved bounds')
            item.update(model=body.get('model'),completionId=body.get('id'),usage=usage,
                        finishReasons=[c.get('finish_reason') for c in body.get('choices',[])],
                        serviceTier=body.get('service_tier'),estimatedCostUsd=str(usage_cost(usage)))
            return response
        except Exception as exc:
            self.budget.failed=True
            item['errorClass']=type(exc).__name__
            raise


class RealCapture(LiveCapture):
    @property
    def config_text(self):
        return super().config_text.replace(PROTOTYPE_APP,APP_NAME)

    def configure(self):
        original_dns=socket.getaddrinfo
        # The base observer clears model credentials and permits NR traffic only.
        # Use explicit in-memory API-key injection for the single real client.
        super().configure()
        def resolve(host,*a,**kw):
            name=host.decode() if isinstance(host,bytes) else host
            if not isinstance(name,str) or not (name=='api.openai.com' or name.endswith('.newrelic.com')):
                raise RuntimeError('Unexpected network destination blocked')
            return original_dns(host,*a,**kw)
        self.stack.enter_context(patch('socket.getaddrinfo',resolve))

    def registered(self,app):
        super().registered(app)
        self.registration['appName']=APP_NAME


def main():
    # Refuse any second execution or replacement of a failed/partial first run.
    if OUTPUT.exists():
        raise SystemExit('real_smoke already exists; no additional request will be made.')
    from dotenv import load_dotenv, dotenv_values
    load_dotenv(ROOT/'.env',override=False)
    openai_key=os.environ.get('OPENAI_API_KEY')
    nr_key=os.environ.get('NEW_RELIC_LICENSE_KEY')
    file_values=dotenv_values(ROOT/'.env')
    preflight={'rootEnvLoaded':True,'openaiKeyInRootEnv':bool(file_values.get('OPENAI_API_KEY')),
               'openaiKeyConfigured':bool(openai_key),'newRelicKeyConfigured':bool(nr_key),
               'model':os.getenv('LLM_MODEL',MODEL),
               'officialOpenAIEndpoint':os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1').rstrip('/')=='https://api.openai.com/v1',
               'mode':'fixed','scenario':'looping_tool_worker','applicationRequestLimit':1,
               'modelValidatedAgainstOfficialDocs':True,'pricing':PRICING}
    budget=SmokeBudget()
    if not all((preflight['openaiKeyInRootEnv'],openai_key,nr_key,preflight['officialOpenAIEndpoint'],
                preflight['model']==MODEL,budget.per_call_reserve*budget.max_calls<=budget.limit)):
        raise SystemExit('Preflight or enforceable budget requirements failed; no request executed.')
    OUTPUT.mkdir(parents=True,exist_ok=False)
    protected=[p for folder in ('src','results','prototypes/native_agents')
               for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts
               and OUTPUT not in p.parents]
    protected.extend([ROOT/'experiments/request_manifest.json',ROOT/'experiments/pricing.json'])
    before={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    secrets=[openai_key,nr_key]
    def save(name,data):
        text=json.dumps(data,indent=2,ensure_ascii=False,default=str)
        for secret in secrets:
            text=text.replace(secret,'[REDACTED]')
        with (OUTPUT/name).open('x',encoding='utf-8') as f:
            f.write(text)
    preflight.update(budgetLimitUsd=str(budget.limit),maxCompletionAttempts=budget.max_calls,
                     maxOutputTokensPerCall=budget.max_output_tokens,maxSerializedRequestBytes=budget.max_body_bytes,
                     inputFramingAllowanceTokens=budget.framing_token_allowance,
                     maximumReservedEstimateUsd=str(budget.per_call_reserve*budget.max_calls),
                     reservationMethod='Full-body bytes + framing allowance, uncached input, capped output; reserve before each network call',
                     automaticOpenAIRetries=0,protectedHashes=before)
    save('preflight.json',preflight)
    capture=RealCapture(); provider=[]; events=[]; spans=[]; row=None; error=None; nr=None
    run_id='real-smoke-'+str(uuid.uuid4())
    try:
        capture.configure()
        import newrelic.agent as nr
        with tempfile.TemporaryDirectory() as temporary:
            ini=Path(temporary)/'real-smoke.ini'; ini.write_text(capture.config_text,encoding='utf-8')
            nr.initialize(str(ini))
            app=nr.register_application(timeout=30)
            if not app or not app.active:
                raise RuntimeError('New Relic registration failed before paid calls')
            capture.registered(app)
            # Imports follow agent initialization, exactly as in the main CLI.
            from dataclasses import replace
            from langchain_openai import ChatOpenAI
            from newrelic.api.transaction import Transaction
            from newrelic.api.application import Application
            from src.config import Settings
            from src.experiment import load_fixture,run_request
            from src.retrieval import Retriever
            settings=replace(Settings(),max_llm_calls=budget.max_calls)
            original_event=Transaction.record_custom_event
            original_transaction=Application.record_transaction
            def record(self,event_type,params,*a,**kw):
                events.append({'eventType':event_type,**params})
                return original_event(self,event_type,params,*a,**kw)
            def record_transaction(self,node):
                for intrinsics,user,agent in node.span_events(node.settings):
                    full={**intrinsics,**user,**agent}
                    spans.append({k:full[k] for k in ('name','guid','parentId','traceId','subcomponent') if k in full})
                return original_transaction(self,node)
            manifest,corpus=load_fixture()
            selected=next(r for r in manifest['requests'] if r['scenario']=='looping_tool_worker')
            with patch.object(Transaction,'record_custom_event',record), \
                 patch.object(Application,'record_transaction',record_transaction), \
                 httpx.Client(transport=BudgetTransport(budget,provider),timeout=45,
                              follow_redirects=False,trust_env=False) as http_client:
                client=ChatOpenAI(model=MODEL,api_key=openai_key,base_url='https://api.openai.com/v1',
                                  http_client=http_client,max_retries=0,timeout=45,streaming=False,
                                  temperature=settings.temperature,reasoning_effort=settings.reasoning_effort,
                                  max_tokens=settings.max_output_tokens,service_tier='default')
                # Exactly one main-application invocation. No batch loop or retry.
                row,_=run_request(selected,'fixed',settings,Retriever(corpus),run_id=run_id,
                                  live=True,nr=nr,application=app,client=client)
    except Exception as exc:
        error=type(exc).__name__
    finally:
        if nr is not None:
            try:
                nr.shutdown_agent(timeout=30)
            except Exception as exc:
                error=error or type(exc).__name__
        save('provider_calls.json',provider)
        save('native_and_custom_events.json',events)
        save('spans.json',spans)
        save('request_result.json',row)
        save('collector_submission.json',capture.summary())

    report=summarize(provider,events,spans,row,run_id,budget,error,capture.summary(),before)
    save('summary.json',report)
    print(json.dumps({k:report[k] for k in ('appName','requestId','traceId','modelsReported','completedProviderCalls',
        'inputTokens','outputTokens','cachedInputTokens','estimatedCostUsd','eventCounts','checks','executionErrorClass','applicationError')}))
    if not report['checks'] or not all(report['checks'].values()):
        raise SystemExit('Real smoke did not satisfy all checks; saved partial evidence. No retry will run.')


def summarize(provider,events,spans,row,run_id,budget,error,collector,before):
    """Build a report from captured evidence only; never sends a request."""
    counts=dict(Counter(e['eventType'] for e in events))
    usage=[e for e in events if e['eventType']=='TutorialLlmUsage']
    native=[e for e in events if e['eventType']=='LlmChatCompletionSummary']
    per_agent={}
    for e in usage:
        target=per_agent.setdefault(e['agentName'],dict(completions=0,inputTokens=0,outputTokens=0,cachedInputTokens=0,totalTokens=0))
        target['completions']+=1
        for key in ('inputTokens','outputTokens','cachedInputTokens','totalTokens'):
            target[key]+=e[key]
    for target in per_agent.values():
        target['estimatedCostUsd']=str(usage_cost({'prompt_tokens':target['inputTokens'],
            'completion_tokens':target['outputTokens'],
            'prompt_tokens_details':{'cached_tokens':target['cachedInputTokens']}}))
    actual=sum((Decimal(p['estimatedCostUsd']) for p in provider if 'estimatedCostUsd' in p),Decimal(0))
    trace_id=row.get('traceId') if row else None
    by_id={s['guid']:s for s in spans}
    def component(span):
        return json.loads(span.get('subcomponent','{}'))
    def ancestors(span_id):
        result=[]; seen=set()
        while span_id in by_id and span_id not in seen:
            seen.add(span_id); span=by_id[span_id]; result.append(span); span_id=span.get('parentId')
        return result
    agent_spans=[s for s in spans if component(s).get('type')=='APM-AI_AGENT']
    relationships=[dict(name=component(s)['name'],spanId=s['guid'],componentAncestors=[component(p)
                    for p in ancestors(s.get('parentId')) if component(p)]) for s in agent_spans]
    checks={}
    if row:
        checks['oneSuccessfulRequest']=row['error'] is None and error is None
        checks['fourNativeAgents']={e['name'] for e in events if e['eventType']=='LlmAgent'}=={'supervisor','researcher','tool_worker','writer'} and counts.get('LlmAgent')==4
        checks['fixedWorkerTwoCalls']=row['mockToolCalls']==2 and not row['recursionFailure']
        checks['sevenProviderCompletions']=len(provider)==len(native)==len(usage)==7 and all(p.get('httpStatus')==200 for p in provider)
        checks['providerUsageReconciled']=bool(usage) and (sum(p.get('usage',{}).get('prompt_tokens',0) for p in provider)==row['inputTokens']
            and sum(p.get('usage',{}).get('completion_tokens',0) for p in provider)==row['outputTokens']
            and sum(e.get('response.usage.total_tokens',0) for e in native)==row['totalTokens'])
        checks['requestAndRunLabels']=all(e.get('llm.requestId')==row['requestId'] and e.get('llm.runId')==run_id for e in native)
        checks['nativeTraceCorrelation']=all(e.get('trace_id')==trace_id for e in events if e['eventType'].startswith('Llm'))
        checks['perAgentTokensReconciled']=bool(per_agent) and all(sum(e.get('response.usage.total_tokens',0) for e in native if e.get('llm.agentName')==name)==u['totalTokens'] for name,u in per_agent.items())
        checks['completionAncestry']=all(next((component(s).get('name') for s in ancestors(e['span_id']) if component(s).get('type')=='APM-AI_AGENT'),None)==e.get('llm.agentName') for e in native)
        checks['supervisorWorkerHierarchy']=len(relationships)==4 and all(r['componentAncestors']==[
            {'type':'APM-AI_TOOL','name':r['name']},{'type':'APM-AI_AGENT','name':'supervisor'}]
            for r in relationships if r['name']!='supervisor')
        checks['nativeToolOwnership']=counts.get('LlmTool')==5 and all(e.get('agent_name')==('tool_worker' if e['name']=='local_lookup' else 'supervisor') for e in events if e['eventType']=='LlmTool')
    checks['budgetReservationWithinLimit']=budget.reserved<=budget.limit
    checks['providerUsageKnown']=bool(provider) and all('usage' in p for p in provider)
    usage_known=checks['providerUsageKnown']
    checks['originalFilesUnchanged']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in before.items())
    report=dict(appName=APP_NAME,runId=run_id,requestId=row.get('requestId') if row else None,
                traceId=trace_id,modelRequested=MODEL,modelsReported=sorted({p['model'] for p in provider if p.get('model')}),
                completionAttempts=budget.attempts,completedProviderCalls=sum('usage' in p for p in provider),
                inputTokens=sum(p.get('usage',{}).get('prompt_tokens',0) for p in provider) if usage_known else None,
                outputTokens=sum(p.get('usage',{}).get('completion_tokens',0) for p in provider) if usage_known else None,
                cachedInputTokens=sum(p.get('usage',{}).get('prompt_tokens_details',{}).get('cached_tokens',0) for p in provider) if usage_known else None,
                estimatedCostUsd=str(actual) if usage_known else None,knownUsageCostSubtotalUsd=str(actual),usageComplete=bool(row and row['usageComplete']) and not budget.failed,
                budgetLimitUsd=str(budget.limit),reservedMaximumEstimateUsd=str(budget.reserved),
                pricing=PRICING,perAgent=per_agent,eventCounts=counts,spanCount=len(spans),checks=checks,
                relationships=relationships,executionErrorClass=error,applicationError=row.get('error') if row else None,
                accountQueryableIngestionVerified=False,agentsServiceMapVerified=False,
                collector=collector)
    return report


if __name__=='__main__':
    main()
