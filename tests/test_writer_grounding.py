"""Offline replay of the real truncation; no provider or collector traffic."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage
from src.config import Settings, PROMPTS
from src.experiment import load_fixture
from src.graph import Team
from src.models import Model
from src.monitoring import Monitor
from src.retrieval import Retriever, grounding
from experiments.real_integration_smoke import SmokeBudget

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def evidence():
    saved = json.loads((ROOT/'results/native_integration/real_smoke_attempt_2/request_result.json').read_text(encoding='utf-8'))
    manifest, corpus = load_fixture()
    request = next(r for r in manifest['requests'] if r['request_id'] == saved['requestId'])
    retriever = Retriever(corpus)
    docs = [{'id': d.metadata['document_id'], 'text': d.page_content[:2500]}
            for d in retriever.search(request['question'], 2, request['source_scope'])]
    return saved, request, retriever, docs


@pytest.mark.parametrize('mode', ['faulty', 'fixed'])
def test_truncated_writer_stays_unsupported_and_usage_is_preserved(evidence, mode):
    saved, request, retriever, docs = evidence
    class Client:
        def invoke(self, messages):
            assert messages[0].content == PROMPTS['writer']
            return AIMessage(content=saved['answer'],
                             response_metadata={'finish_reason': 'length'},
                             usage_metadata={'input_tokens': 637, 'output_tokens': 180, 'total_tokens': 817})
    monitor = Monitor(request, mode, 'live', 'offline-regression')
    team = Team(request, mode, Settings(), retriever, Model(Settings(), monitor, live=True, client=Client()), monitor)
    team.documents = docs
    answer = team.write()
    check = grounding(answer, docs)
    assert answer.endswith('[')
    assert check['lexicalSupport'] == saved['lexicalSupport'] > .65
    assert check['groundingFailure'] and check['groundingStatus'] == 'unsupported_heuristic'
    usage = next(e for e in monitor.events if e['eventType'] == 'TutorialLlmUsage')
    assert (usage['inputTokens'], usage['outputTokens'], usage['totalTokens']) == (637, 180, 817)


def test_complete_grounded_answer_requires_real_citation_and_support(evidence):
    saved, _, _, docs = evidence
    # A local completion fixture, not a claim about a new provider response.
    complete = saved['answer'] + docs[0]['id'] + '].\nMock operation: Unconfirmed operation; manual verification required.'
    assert not grounding(complete, docs)['groundingFailure']
    assert grounding(complete.replace(docs[0]['id'], 'unknown-document'), docs)['groundingFailure']
    assert grounding('Purple elephants orbit Jupiter. [' + docs[0]['id'] + ']', docs)['groundingFailure']
    assert grounding(complete, [])['groundingFailure']


def test_shared_cap_reaches_provider_and_smoke_guard():
    settings = Settings()
    assert settings.max_output_tokens == SmokeBudget().max_output_tokens == 512
    with patch('langchain_openai.ChatOpenAI') as client:
        Model(settings, monitor=None, live=True)
    assert client.call_args.kwargs['max_tokens'] == 512
    assert client.call_args.kwargs['max_retries'] == 0
