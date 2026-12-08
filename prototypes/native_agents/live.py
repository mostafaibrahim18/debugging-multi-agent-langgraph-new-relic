"""One synthetic prototype transaction with real New Relic collector delivery.

Only this entry point enables network delivery. It never invokes the experiment.
Collector observers forward requests unchanged and retain only safe metadata.
"""
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import socket
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
APP_NAME = 'Native Agent Prototype - Synthetic Live'


class LiveCapture:
    def __init__(self):
        self.started = datetime.now(timezone.utc).isoformat()
        self.http = []
        self.batches = []
        self.diagnostics = []
        self.registration = {}
        self.stack = ExitStack()

    @property
    def config_text(self):
        return ('[newrelic]\napp_name=' + APP_NAME + '\n'
                'developer_mode=false\nmonitor_mode=true\n'
                'distributed_tracing.enabled=true\nspan_events.enabled=true\n'
                'ai_monitoring.basic_telemetry.enabled=true\n'
                'ai_monitoring.record_content.enabled=true\n'
                'application_logging.enabled=false\nlog_level=warning\n'
                'audit_log_file=\nagent_limits.data_collector_timeout=15\n')

    def configure(self):
        from dotenv import load_dotenv
        # run.main cleared inherited NR settings before this. Read the root file
        # explicitly and retain only the ingest credential for this isolated app.
        load_dotenv(ROOT / '.env', override=False)
        credential = os.environ.get('NEW_RELIC_LICENSE_KEY')
        if not credential:
            raise RuntimeError('Root .env must configure NEW_RELIC_LICENSE_KEY')
        for key in list(os.environ):
            if key.startswith(('NEW_RELIC_', 'LANGSMITH_', 'LANGCHAIN_', 'OPENAI_')):
                os.environ.pop(key)
        os.environ['NEW_RELIC_LICENSE_KEY'] = credential
        os.environ['LANGSMITH_TRACING'] = 'false'
        # Never output raw SDK log messages, exception text, URLs, headers or
        # payloads: these can include authentication details on error paths.
        def diagnostic(logger, record):
            if record.levelno >= logging.WARNING:
                self.diagnostics.append({'logger': record.name, 'level': record.levelname})
        self.stack.enter_context(patch.object(logging.Logger, 'handle', diagnostic))
        original_dns = socket.getaddrinfo

        def resolve(host, *args, **kwargs):
            name = host.decode() if isinstance(host, bytes) else host
            if not isinstance(name, str) or not name.endswith('.newrelic.com'):
                raise RuntimeError('Non-New-Relic network destination blocked')
            return original_dns(host, *args, **kwargs)
        self.stack.enter_context(patch('socket.getaddrinfo', resolve))

        from newrelic.common.agent_http import HttpClient
        from newrelic.core.data_collector import Session
        original_request = HttpClient.send_request

        def send(client, *args, **kwargs):
            if not client._host.endswith('.newrelic.com'):
                raise RuntimeError('Non-New-Relic collector destination blocked')
            params = kwargs.get('params') or {}
            item = {'method': params.get('method', 'otlp'), 'host': client._host}
            self.http.append(item)
            try:
                status, body = original_request(client, *args, **kwargs)
                item['status'] = status
                # Keep no raw collector response. Flag OTLP partial rejection.
                if kwargs.get('path') == '/v1/logs' and body:
                    try:
                        decoded = json.loads(body)
                        partial = decoded.get('partialSuccess', decoded.get('partial_success', {}))
                        item['rejectedLogRecords'] = int(partial.get('rejectedLogRecords', partial.get('rejected_log_records', 0)))
                    except (ValueError, TypeError, AttributeError):
                        item['responseBodyNotJson'] = True
                return status, body
            except Exception as exc:
                item['errorClass'] = type(exc).__name__
                raise
        self.stack.enter_context(patch.object(HttpClient, 'send_request', send))

        def observe(method_name):
            original = getattr(Session, method_name)
            def wrapped(session, sampling_info, samples):
                item = {'method': method_name, 'count': len(samples), 'acknowledged': False}
                if method_name != 'send_span_events':
                    item['eventCounts'] = dict(Counter(s[0].get('type') for s in samples))
                else:
                    item['traceIds'] = sorted({s[0].get('traceId') for s in samples if s[0].get('traceId')})
                self.batches.append(item)
                try:
                    result = original(session, sampling_info, samples)
                    item['acknowledged'] = True
                    return result
                except Exception as exc:
                    item['errorClass'] = type(exc).__name__
                    raise
            return wrapped
        for name in ('send_custom_events', 'send_ml_events', 'send_span_events'):
            self.stack.enter_context(patch.object(Session, name, observe(name)))

    def registered(self, app):
        self.registration = {'active': bool(app.active), 'appName': APP_NAME,
                             'entityGuid': app.settings.entity_guid,
                             'accountId': app.settings.account_id}

    def summary(self):
        return dict(startedUtc=self.started, finishedUtc=datetime.now(timezone.utc).isoformat(),
                    registration=self.registration, collectorRequests=self.http,
                    submittedBatches=self.batches, diagnostics=self.diagnostics,
                    accountQueryVerified=False, agentsServiceMapVerified=False,
                    rawLogsSuppressed=True)


def main():
    from prototypes.native_agents.run import main as prototype
    capture = LiveCapture()
    destination = ROOT / 'prototypes/native_agents/live_submission.json'
    # Refuse accidental replacement of the first live run's delivery evidence.
    if destination.exists():
        raise SystemExit('Live submission evidence already exists; inspect it before another run.')
    error = None
    try:
        prototype(live=capture)
    except Exception as exc:
        error = type(exc).__name__
    finally:
        report = capture.summary()
        report['executionErrorClass'] = error
        destination.write_text(json.dumps(report, indent=2), encoding='utf-8')
        # Do not restore raw logging before process exit: agent shutdown hooks
        # may still run. This entry point is always used in its own process.
    print(json.dumps(report))
    if error:
        raise SystemExit('Prototype failed; see sanitized live_submission.json (no credentials).')


if __name__ == '__main__':
    main()
