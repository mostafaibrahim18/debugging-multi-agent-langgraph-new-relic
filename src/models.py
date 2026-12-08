import json
import math
import os
from typing import Callable
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from src.config import PROMPTS


class BudgetExceeded(RuntimeError):
    pass


class AgentModel(BaseChatModel):
    """Adapt the existing bounded model calls to create_agent's model contract.

    The callback retains the frozen prompts/payloads and accounting in Model.call.
    This adapter does not emit telemetry or synthesize provider token usage.
    create_agent owns tool dispatch and the native agent invocation lifecycle.
    """
    respond: Callable[[], AIMessage]

    @property
    def _llm_type(self):
        return 'bounded-experiment-adapter'

    def bind_tools(self, tools, **kwargs):
        # Supervisor binds the currently available subset in Model.call; worker
        # tool choice follows the preserved deterministic ambiguity controller.
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.respond())])


class Model:
    def __init__(self, settings, monitor, live=False, client=None):
        self.settings, self.monitor, self.live = settings, monitor, live
        self.client = client
        if live and client is None:
            from langchain_openai import ChatOpenAI
            self.client = ChatOpenAI(model=settings.model, temperature=settings.temperature,
                                     reasoning_effort=settings.reasoning_effort,
                                     max_tokens=settings.max_output_tokens, max_retries=0,
                                     timeout=45, streaming=False,
                                     base_url=os.getenv('OPENAI_BASE_URL','https://api.openai.com/v1'))

    def call(self, agent, payload, simulated_response, tools=None):
        text = json.dumps(payload, ensure_ascii=False)
        if len(text) + len(PROMPTS[agent]) > self.settings.max_input_chars:
            raise BudgetExceeded('Input character budget exceeded before API call')
        if self.monitor.calls >= self.settings.max_llm_calls:
            raise BudgetExceeded('Per-request LLM call budget exceeded')
        self.monitor.calls += 1
        with self.monitor.span('llm/' + agent, agent):
            if self.live:
                client = self.client.bind_tools(tools, tool_choice='required', parallel_tool_calls=False) if tools else self.client
                with self.monitor.llm_attributes(agent):
                    response = client.invoke([SystemMessage(PROMPTS[agent]), HumanMessage(text)])
                usage = response.usage_metadata
                if not usage or not all(k in usage for k in ('input_tokens','output_tokens')):
                    self.monitor.emit('TutorialUsageMissing', agentName=agent)
                    raise RuntimeError('Provider omitted usage; billed tokens are unknown')
                source = 'provider'
            else:
                response = simulated_response
                # Offline proxy only; this is not a tokenizer or a provider measurement.
                usage = dict(input_tokens=math.ceil((len(text)+len(PROMPTS[agent]))/4),
                             output_tokens=math.ceil(len(json.dumps({'content':response.content,'tool_calls':response.tool_calls}))/4))
                source = 'simulated_char_estimate'
            inp, out = usage['input_tokens'], usage['output_tokens']
            cached = usage.get('input_token_details', {}).get('cache_read', 0)
            self.monitor.emit('TutorialLlmUsage', agentName=agent, inputTokens=inp,
                              outputTokens=out, cachedInputTokens=cached,
                              totalTokens=inp+out, usageSource=source, model=self.settings.model)
            return response


def message(text):
    return AIMessage(content=text)
