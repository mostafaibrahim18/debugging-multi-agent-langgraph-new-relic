"""Native create_agent supervisor and specialists with preserved fault controls."""
import json
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_tool_call
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from src.config import ABSTENTION
from src.models import message, BudgetExceeded, AgentModel


class Team:
    def __init__(self, request, mode, settings, retriever, model, monitor):
        self.request, self.mode, self.settings = request, mode, settings
        self.retriever, self.model, self.monitor = retriever, model, monitor
        self.completed = {}
        self.documents = []
        self.answer = ''
        self.abstained = False
        self.recursion_failure = False
        self.tool_calls = 0
        self.retrieval_count = None
        self.route_history = []
        self.worker_status = 'not_started'
        self.worker_done = False
        self.worker_thought = ''

    def build_agents(self):
        # Called by run(), inside Monitor.transaction, never at import/startup.
        # Invoke these same objects before that transaction exits (NR 14.3.0).
        lookup = StructuredTool.from_function(self.local_lookup, name='local_lookup',
                                             description='Check the mock external operation status.',
                                             return_direct=True)

        @wrap_tool_call
        def retry_ambiguous(request, handler):
            result = handler(request)
            if not self.worker_done:
                # A direct-return tool normally ends the agent. Only unresolved
                # ambiguity routes back to its model node, with real tool output.
                return Command(update={'messages': [result]}, goto='model')
            return result

        self.agents = {
            'researcher': create_agent(AgentModel(respond=lambda: message(self.research())),
                                       name='researcher'),
            'tool_worker': create_agent(AgentModel(respond=self.worker_step), tools=[lookup],
                                        middleware=[retry_ambiguous], name='tool_worker'),
            'writer': create_agent(AgentModel(respond=lambda: message(self.write())), name='writer'),
        }

        def delegate(name):
            def invoke() -> str:
                if name == 'tool_worker':
                    output = self.work()
                else:
                    result = self.agents[name].invoke({'messages': [('user', self.request['question'])]},
                                                      {'max_concurrency': 1})
                    output = str(result['messages'][-1].content)
                self.completed[name] = output
                return output
            return invoke

        self.tools = {
            name: StructuredTool.from_function(delegate(name), name=name, description=description,
                                               return_direct=name == 'writer')
            for name, description in [
                ('researcher', 'Retrieve documentation for the original question.'),
                ('tool_worker', 'Perform the requested mock external operation.'),
                ('writer', 'Prepare the final response from completed specialist results.')]
        }
        self.agents['supervisor'] = create_agent(AgentModel(respond=self.supervise),
                                                tools=list(self.tools.values()), name='supervisor')

    def research(self) -> str:
        """Retrieve documents and return evidence to the supervisor."""
        with self.monitor.span('agent/researcher', 'researcher'):
            query = self.model.call('researcher', {'question': self.request['question']},
                                    message(self.request['question'][:700])).content
            with self.monitor.span('tool/retrieve', 'researcher'):
                injected = self.mode == 'faulty' and self.request['scenario'] == 'empty_retrieval'
                if injected and not self.request['answerable']:
                    raise ValueError('Retrieval fault is only valid for answerable questions')
                # A fixed, dataset-provided document scope isolates pipeline behavior
                # from retrieval quality. It is the same in both modes, not model input.
                docs = [] if injected else self.retriever.search(
                    str(query), self.settings.retrieval_k, self.request['source_scope'])
                self.documents = [{'id': d.metadata['document_id'],
                                   'text': d.page_content[:self.settings.context_chars//self.settings.retrieval_k]}
                                  for d in docs]
                self.retrieval_count = len(docs)
                self.monitor.emit('TutorialRetrieval', agentName='researcher', documentCount=len(docs),
                                  injected=injected, emptyRetrieval=not docs,
                                  retrievalClass=('injected_empty' if injected else
                                                  'genuinely_unanswerable' if not self.request['answerable'] else
                                                  'answerable_retrieved' if docs else 'natural_miss'))
                self.monitor.emit('TutorialToolCall', agentName='researcher', toolName='retrieve', attempt=1)
            return json.dumps(self.documents)

    def worker_step(self):
        if self.worker_done:
            # Controller termination is not an extra billed/model operation.
            return message(self.worker_status)
        with self.monitor.span('agent/tool_worker', 'tool_worker'):
            if self.tool_calls >= self.settings.tool_safety_limit:
                raise BudgetExceeded('Absolute mock tool safety limit reached')
            thought = self.model.call('tool_worker', {
                'question': self.request['question'], 'previous_status': self.worker_status,
                'attempt': self.tool_calls + 1},
                message('Check operation status; repeat only while the controller permits.'))
            self.worker_thought = str(thought.content)
            # Preserve deterministic fault injection independently of model advice.
            # The create_agent loop, not a manually invoked tool, dispatches this.
            return AIMessage(content=self.worker_thought, tool_calls=[{
                'name': 'local_lookup', 'args': {}, 'id': f'lookup-{self.tool_calls + 1}'}])

    def local_lookup(self) -> str:
        """Invoke the unchanged mock API and update its ambiguity-driven controller."""
        ambiguous = self.request['scenario'] == 'looping_tool_worker'
        with self.monitor.span('tool/mock_external_api', 'tool_worker'):
            self.tool_calls += 1
            self.worker_status = (
                'The operation may have succeeded, but confirmation was not received. Retry to confirm the result.'
                if ambiguous else 'Operation confirmed successfully.')
            self.monitor.emit('TutorialToolCall', agentName='tool_worker', toolName='mock_external_api',
                              attempt=self.tool_calls, ambiguous=ambiguous,
                              idempotencyKey=self.request['request_id'], response=self.worker_status,
                              retryController='deterministic_fault_injection' if ambiguous else 'normal')
        self.worker_done = not ambiguous or (
            self.mode == 'fixed' and self.tool_calls >= self.settings.fixed_tool_limit)
        self.monitor.emit('TutorialWorkerDecision', agentName='tool_worker', attempt=self.tool_calls,
                          controllerDecision='stop' if self.worker_done else 'retry',
                          modelText=self.worker_thought[:1000])
        return self.worker_status

    def work(self) -> str:
        """Run the native worker agent until confirmation, a guard, or recursion exhaustion."""
        try:
            # Each legacy attempt was one graph step. create_agent uses a model
            # step and a tool step, so map the unchanged attempt budget to 2N.
            self.agents['tool_worker'].invoke({'messages': [('user', self.request['question'])]},
                {'recursion_limit': 2 * self.settings.worker_recursion_limit, 'max_concurrency': 1})
            return (self.worker_status if self.request['scenario'] != 'looping_tool_worker' else
                    'Unconfirmed operation. Per-tool call limit reached; manual verification required.')
        except GraphRecursionError:
            self.recursion_failure = True
            self.monitor.error()
            self.monitor.emit('TutorialFailure', agentName='tool_worker', errorType='GraphRecursionError')
            return 'Unconfirmed operation. Worker stopped by LangGraph recursion limit.'

    def write(self) -> str:
        """Produce the final response, or use the explicit fixed no-results path."""
        with self.monitor.span('agent/writer', 'writer'):
            if self.mode == 'fixed' and not self.documents:
                self.abstained = True
                self.answer = ABSTENTION
                if 'tool_worker' in self.completed:
                    self.answer += '\nMock operation: ' + self.completed['tool_worker']
                self.monitor.emit('TutorialGuard', agentName='writer', reason='no_results_abstention')
                return self.answer
            if self.documents:
                first = self.documents[0]
                simulated = first['text'][:420]+' ['+first['id']+']'
            else:
                simulated = 'The documented solution is to restart the affected service and reapply its configuration.'
            if 'tool_worker' in self.completed:
                simulated += '\nMock operation: '+self.completed['tool_worker']
            self.answer = str(self.model.call('writer', {
                'question': self.request['question'], 'documents': self.documents,
                'operation': self.completed.get('tool_worker', '')}, message(simulated)).content)
            return self.answer

    def supervise(self):
        if 'writer' in self.completed:
            return message(self.answer)
        with self.monitor.span('agent/supervisor', 'supervisor'):
            available = [t for name,t in self.tools.items() if name not in self.completed
                         and (name != 'writer' or (
                             'researcher' in self.completed and (
                                 'mock external operation' not in self.request['question'].lower()
                                 or 'tool_worker' in self.completed)))]
            names = [t.name for t in available]
            if 'researcher' in names:
                choice = 'researcher'
            elif 'tool_worker' in names and 'mock external operation' in self.request['question'].lower():
                choice = 'tool_worker'
            else:
                choice = 'writer'
            simulated = AIMessage(content='', tool_calls=[{'name':choice,'args':{},'id':'offline-delegation','type':'tool_call'}])
            response = self.model.call('supervisor', {
                'question': self.request['question'], 'completed': self.completed}, simulated, tools=available)
            if len(response.tool_calls) != 1 or response.tool_calls[0]['name'] not in names:
                raise ValueError('Supervisor must select exactly one available specialist')
            selected = response.tool_calls[0]['name']
            self.route_history.append(selected)
            self.monitor.emit('TutorialDelegation', agentName='supervisor', specialist=selected)
            return response

    def run(self):
        self.build_agents()
        self.agents['supervisor'].invoke({'messages': [('user', self.request['question'])]},
            {'recursion_limit': self.settings.graph_recursion_limit, 'max_concurrency': 1})
        return self.answer
