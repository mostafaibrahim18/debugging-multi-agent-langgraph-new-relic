"""One real-account smoke of src.experiment.run_request with synthetic HTTP.

Reuses only the prototype's sanitized collector observer, never its agent graph.
The main application's real create_agent implementation is exercised by the
existing instrumentation_smoke harness. No experiment or prototype run is called.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
from unittest.mock import patch

from prototypes.native_agents.live import LiveCapture, APP_NAME as PROTOTYPE_NAME

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'results/native_integration/live_smoke'
APP_NAME='TechQA Integrated Main - Synthetic Live Smoke'


class IntegratedCapture(LiveCapture):
    def __init__(self):
        super().__init__()
        from dotenv import load_dotenv
        load_dotenv(ROOT/'.env', override=False)
        self._credential=os.environ.get('NEW_RELIC_LICENSE_KEY')
        if not self._credential:
            raise RuntimeError('NEW_RELIC_LICENSE_KEY is required')
        self.run_id='integrated-synthetic-'+str(uuid.uuid4())

    def configure(self):
        # Preserve process-over-dotenv precedence across the offline harness's
        # environment isolation, then enable only the actual collector path.
        os.environ['NEW_RELIC_LICENSE_KEY']=self._credential
        super().configure()

    @property
    def config_text(self):
        return super().config_text.replace(PROTOTYPE_NAME,APP_NAME)

    def registered(self, app):
        super().registered(app)
        self.registration['appName']=APP_NAME


def main():
    # Fail before any account traffic if evidence already exists.
    OUTPUT.mkdir(parents=True,exist_ok=False)
    protected=[p for folder in ('src','prototypes/native_agents','results')
               for p in (ROOT/folder).rglob('*') if p.is_file()
               and '__pycache__' not in p.parts and OUTPUT not in p.parents]
    protected.append(ROOT/'experiments/request_manifest.json')
    before={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    capture=None
    error=None
    try:
        capture=IntegratedCapture()
        # This import does not initialize NR or import the application's graph.
        from experiments.instrumentation_smoke import main as integrated_smoke
        argv=['integrated-smoke','--scenario','looping_tool_worker','--mode','fixed',
              '--output',str(OUTPUT/'sdk_evidence.json')]
        with patch.object(sys,'argv',argv):
            integrated_smoke(live=capture)
    except Exception as exc:
        # Never print raw exceptions or tracebacks that may contain credentials.
        error=type(exc).__name__
    finally:
        report=capture.summary() if capture else {}
        report.update(executionErrorClass=error,applicationEntryPoint='src.experiment.run_request',
                      prototypeGraphExecuted=False,paidLlmCalls=0,
                      runId=capture.run_id if capture else None)
        report['preservedHashes']=before
        report['protectedFilesUnchanged']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h
                                             for p,h in before.items())
        (OUTPUT/'submission.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='preservedHashes'}))
    if error:
        raise SystemExit('Integrated smoke failed; inspect sanitized submission.json before changing anything.')


if __name__=='__main__':
    main()
