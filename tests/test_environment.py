"""Credential loading tests use synthetic values and never contact New Relic."""
import os
import sys
from types import SimpleNamespace

import pytest

from src import monitoring


@pytest.mark.parametrize('existing', [None, 'synthetic-process-value'])
def test_root_dotenv_loaded_before_agent_initialization(tmp_path, monkeypatch, capsys, existing):
    root = tmp_path / 'project'
    (root / 'src').mkdir(parents=True)
    (root / '.env').write_text('NEW_RELIC_LICENSE_KEY=synthetic-file-value\n', encoding='utf-8')
    monkeypatch.setattr(monitoring, '__file__', str(root / 'src' / 'monitoring.py'))
    monkeypatch.chdir(tmp_path)  # Loading must not depend on the current directory.
    monkeypatch.delenv('PYTHON_DOTENV_DISABLED', raising=False)
    monkeypatch.delenv('NEW_RELIC_LICENSE_KEY', raising=False)
    if existing is not None:
        monkeypatch.setenv('NEW_RELIC_LICENSE_KEY', existing)
    expected = existing or 'synthetic-file-value'
    calls = []

    def initialize(config_file):
        assert os.environ.get('NEW_RELIC_LICENSE_KEY') == expected
        calls.append(config_file)

    app = SimpleNamespace(active=True)
    agent = SimpleNamespace(initialize=initialize, register_application=lambda timeout: app)
    monkeypatch.setitem(sys.modules, 'newrelic', SimpleNamespace(agent=agent))
    monkeypatch.setitem(sys.modules, 'newrelic.agent', agent)
    config = root / 'newrelic.ini'
    assert monitoring.initialize(True, config) == (agent, app)
    assert calls == [str(config)]
    captured = capsys.readouterr()
    assert not captured.out and not captured.err
