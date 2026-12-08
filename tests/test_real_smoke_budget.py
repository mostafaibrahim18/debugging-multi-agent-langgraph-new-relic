"""Pure pre-send guard checks: no OpenAI or New Relic traffic."""
from decimal import Decimal
import httpx
import pytest
import ssl
from experiments.real_integration_smoke import SmokeBudget,SmokeBudgetExceeded,MODEL,usage_cost,summarize,BudgetTransport


def request(**overrides):
    data=dict(model=MODEL,messages=[{'role':'user','content':'test'}],max_completion_tokens=512,
              service_tier='default',reasoning_effort='none',stream=False)
    data.update(overrides)
    return httpx.Request('POST','https://api.openai.com/v1/chat/completions',json=data)


def test_maximum_reservation_is_below_user_budget_and_eighth_call_blocked():
    budget=SmokeBudget()
    assert budget.per_call_reserve*7==Decimal('0.231168')<budget.limit
    for _ in range(7):
        budget.reserve(request())
    with pytest.raises(SmokeBudgetExceeded):
        budget.reserve(request())
    assert budget.attempts==7


def test_insufficient_budget_blocks_before_first_send():
    budget=SmokeBudget(limit=Decimal('0.001'))
    with pytest.raises(SmokeBudgetExceeded):
        budget.reserve(request())
    assert budget.attempts==0 and budget.reserved==0


@pytest.mark.parametrize('changes',[
    {'model':'other'}, {'max_completion_tokens':513}, {'n':2}, {'stream':True},
    {'service_tier':'priority'}, {'reasoning_effort':'high'},
    {'tools':[{'type':'web_search'}]}, {'messages':[{'role':'user','content':['image']}]},
    {'messages':[{'role':'user','content':'a'*40000}]},
])
def test_unbudgeted_request_rejected(changes):
    budget=SmokeBudget()
    with pytest.raises(SmokeBudgetExceeded):
        budget.reserve(request(**changes))
    assert budget.attempts==0


def test_failure_latch_prevents_further_paid_attempts():
    budget=SmokeBudget(failed=True)
    with pytest.raises(SmokeBudgetExceeded):
        budget.reserve(request())


def test_cost_counts_cached_input_once():
    assert usage_cost({'prompt_tokens':1000,'completion_tokens':100,
                       'prompt_tokens_details':{'cached_tokens':200}})==Decimal('0.001065')


def test_failed_completion_has_unknown_usage_and_cost():
    budget=SmokeBudget(attempts=1,reserved=Decimal('0.03153'),failed=True)
    row={'requestId':'test','traceId':'trace','error':'APIConnectionError','usageComplete':False,
         'mockToolCalls':0,'recursionFailure':False,'inputTokens':0,'outputTokens':0,'totalTokens':0}
    events=[{'eventType':'LlmChatCompletionSummary','error':True,'trace_id':'trace','span_id':'missing',
             'llm.agentName':'supervisor','llm.requestId':'test','llm.runId':'run'}]
    report=summarize([{'attempt':1,'errorClass':'ConnectError'}],events,[],row,'run',budget,None,{}, {})
    assert report['completedProviderCalls']==0
    assert report['inputTokens'] is None and report['outputTokens'] is None
    assert report['estimatedCostUsd'] is None
    assert not report['checks']['providerUsageKnown']
    assert not report['checks']['perAgentTokensReconciled']
    assert not report['checks']['oneSuccessfulRequest']
    assert report['checks']['budgetReservationWithinLimit']


def test_system_trust_keeps_certificate_verification_enabled():
    with BudgetTransport(SmokeBudget(),[]) as transport:
        assert transport._pool._ssl_context.verify_mode==ssl.CERT_REQUIRED
        assert transport._pool._ssl_context.check_hostname
