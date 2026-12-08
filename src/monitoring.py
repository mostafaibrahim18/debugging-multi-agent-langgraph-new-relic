"""Explicit custom events; no assumptions about native agent attribution."""
from contextlib import contextmanager, nullcontext
import time
import uuid


class Monitor:
    def __init__(self, request, mode, backend, run_id, nr=None, application=None):
        self.nr, self.application = nr, application
        self.request = request
        self.base = dict(requestId=request['request_id'], scenario=request['scenario'],
                         mode=mode, backend=backend, runId=run_id,
                         answerable=request['answerable'])
        self.trace_id = None
        self.local_trace_id = str(uuid.uuid4())
        self.events = []
        self.calls = 0

    @contextmanager
    def transaction(self):
        ctx = self.nr.BackgroundTask(self.application, name='TechQA/request', group='Experiment') if self.nr else nullcontext()
        with ctx:
            self.trace_id = self.nr.current_trace_id() if self.nr else None
            if self.nr:
                for key, value in self.base.items():
                    self.nr.add_custom_attribute(key, value)
            yield

    def emit(self, event_type, **attrs):
        event = {**self.base, 'localTraceId': self.local_trace_id, **attrs}
        if self.trace_id:
            event['traceId'] = self.trace_id
        self.events.append({'eventType': event_type, **event})
        if self.nr:
            self.nr.record_custom_event(event_type, event)

    def llm_attributes(self, agent):
        """Label native completion events using the supported public API.

        These are application attributes, not native agent entities. Keep the
        scope to one synchronous LLM invocation; 14.3 stores it on the transaction.
        """
        if not self.nr:
            return nullcontext()
        attrs = {**self.base, 'agentName': agent}
        span_id = self.nr.get_linking_metadata().get('span.id')
        if span_id:
            attrs['tutorialSpanId'] = span_id
        return self.nr.WithLlmCustomAttributes(attrs)

    @contextmanager
    def span(self, name, agent):
        start = time.perf_counter()
        ctx = self.nr.FunctionTrace(name=name, group='TechQA') if self.nr else nullcontext()
        with ctx:
            status = 'ok'
            try:
                yield
            except Exception:
                status = 'error'
                raise
            finally:
                self.emit('TutorialActivity', agentName=agent, activity=name,
                          durationMs=(time.perf_counter()-start)*1000, status=status)

    def feedback(self, result):
        self.emit('TutorialGrounding', **result)
        if self.nr and self.trace_id and result['groundingStatus'] != 'not_evaluated':
            self.nr.record_llm_feedback_event(
                self.trace_id, 'negative' if result['groundingFailure'] else 'positive',
                category='application_grounding_heuristic',
                message=result['groundingStatus'],
                metadata={'requestId': self.request['request_id'], 'evaluator': 'lexical_v1'})

    def error(self):
        if self.nr:
            self.nr.notice_error()


def initialize(enabled, config_file):
    if not enabled:
        return None, None
    import os
    from pathlib import Path
    from dotenv import load_dotenv
    # Resolve from this module, not the caller's working directory. Existing
    # process variables take precedence; never expose credential values.
    load_dotenv(Path(__file__).resolve().parents[1] / '.env', override=False)
    if not os.getenv('NEW_RELIC_LICENSE_KEY'):
        raise ValueError('--new-relic requires NEW_RELIC_LICENSE_KEY')
    import newrelic.agent as nr
    nr.initialize(str(config_file))  # Must run before LangChain/OpenAI imports.
    app = nr.register_application(timeout=15)
    if app is None or not app.active:
        raise RuntimeError('New Relic application registration failed; check agent log')
    return nr, app
