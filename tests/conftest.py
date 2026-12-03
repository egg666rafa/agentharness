import copy
import json
from pathlib import Path
import shutil
import pytest
from agentharness.provider import Reply

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolate_private_config(monkeypatch, tmp_path):
    # Tests must never inspect real user credentials or accidentally use a Live key.
    import agentharness.config as config
    import agentharness.incident_traces as incidents
    monkeypatch.setattr(incidents, 'DEFAULT_ROOT', tmp_path/'incident-traces')
    monkeypatch.setattr(config, 'LOCAL_CONFIG_PATH', tmp_path/'isolated-config.local.json')
    monkeypatch.setattr(config, 'CHAT_CONFIG_PATH', tmp_path/'isolated-config.local.chat.json')
    monkeypatch.delenv('AGENTHARNESS_WIKI_DIR', raising=False)
    import agentharness.search as search
    monkeypatch.setattr(search, 'CONFIG_PATH', tmp_path/'config.local.search.json')
    for name in ('AGENTHARNESS_SEARCH_URL','AGENTHARNESS_SEARCH_PROVIDER'):
        monkeypatch.delenv(name, raising=False)
    for name in ('AGENTHARNESS_API_KEY','DEEPSEEK_API_KEY','AGENTHARNESS_RELAY_API_KEY',
                 'AGENTHARNESS_MODEL','AGENTHARNESS_BASE_URL'):
        monkeypatch.delenv(name, raising=False)


def source(path, line, quote):
    return {"path": 'inputs/' + path, "line": line, "quote": quote}


# Hand-authored test expectations, never called by production code or CLI.
GOLDEN_A = {
 "project": {"name": "Beacon Notes", "source": source('README.md', 2, 'Project: Beacon Notes')},
 "components": [
  {"name": "api", "path": "src/api.py", "language": "Python", "source": source('components.csv', 2, 'api,src/api.py,Python')},
  {"name": "web", "path": "src/web.ts", "language": "TypeScript", "source": source('components.csv', 3, 'web,src/web.ts,TypeScript')},
  {"name": "worker", "path": "src/worker.py", "language": "Python", "source": source('components.csv', 4, 'worker,src/worker.py,Python')}],
 "issues": [
  {"id": "ISSUE-101", "severity": "medium", "summary": "Search drops the final page when results equal the page size.", "source": source('issues.md', 3, 'ISSUE-101 | medium | Search drops the final page when results equal the page size.')},
  {"id": "ISSUE-102", "severity": "high", "summary": "Export accepts an empty title and creates an unnamed archive.", "source": source('issues.md', 4, 'ISSUE-102 | high | Export accepts an empty title and creates an unnamed archive.')},
  {"id": "ISSUE-103", "severity": "low", "summary": "The settings label does not explain the timezone.", "source": source('issues.md', 5, 'ISSUE-103 | low | The settings label does not explain the timezone.')}],
 "focus_issue": {"id": "ISSUE-102", "source": source('README.md', 6, 'Focus issue: ISSUE-102')},
}
GOLDEN_B = {
 "project": {"name": "Orchard Queue", "source": source('README.md', 2, 'Project: Orchard Queue')},
 "components": [
  {"name": "scheduler", "path": "queue/schedule.py", "language": "Python", "source": source('components.csv', 2, 'scheduler,queue/schedule.py,Python')},
  {"name": "dashboard", "path": "ui/board.js", "language": "JavaScript", "source": source('components.csv', 3, 'dashboard,ui/board.js,JavaScript')}],
 "issues": [
  {"id": "ISSUE-204", "severity": "low", "summary": "Queue statistics omit the display unit.", "source": source('issues.md', 3, 'ISSUE-204 | low | Queue statistics omit the display unit.')},
  {"id": "ISSUE-207", "severity": "critical", "summary": "Duplicate acknowledgements can decrement the remaining count twice.", "source": source('issues.md', 4, 'ISSUE-207 | critical | Duplicate acknowledgements can decrement the remaining count twice.')}],
 "focus_issue": {"id": "ISSUE-207", "source": source('README.md', 6, 'Focus issue: ISSUE-207')},
}


def markdown(report):
    lines = ['# ' + report['project']['name']]
    for rec in [report['project'], *report['components'], *report['issues'], report['focus_issue']]:
        s = rec['source']
        lines.append(' | '.join(str(v) for k, v in rec.items() if k != 'source') + f" [{s['path']}:{s['line']}]")
    return '\n'.join(lines) + '\n'


def call(id, name, **args):
    return {"id": id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def tool_reply(*calls, finish='tool_calls', usage=True):
    return Reply({"role": "assistant", "content": None, "tool_calls": list(calls)}, finish, 'offline-scripted-model',
                 {"prompt_tokens": 200, "completion_tokens": 100, "total_tokens": 300} if usage else None)


def final(text='Reports written and ready for independent checking.'):
    return Reply({"role": "assistant", "content": text}, 'stop', 'offline-scripted-model', {"prompt_tokens": 100, "completion_tokens": 30, "total_tokens": 130})


class ScriptedProvider:
    """A protocol test double. Does NOT count as any model/LLM validation."""
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    async def complete(self, messages, tools, max_tokens, timeout):
        # Ensure every assistant tool batch is completely paired before next request.
        pending = []
        for message in messages:
            if message['role'] == 'assistant':
                assert not pending
                pending = [c['id'] for c in message.get('tool_calls', [])]
            elif message['role'] == 'tool':
                assert message['tool_call_id'] in pending
                pending.remove(message['tool_call_id'])
            else:
                assert not pending
        assert not pending
        self.requests.append(copy.deepcopy(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def script(report):
    return [
      tool_reply(call('discover', 'list_directory', path='inputs'), call('search', 'search_text', query='issue')),
      tool_reply(*[call(f'read-{i}', 'read_file', path='inputs/'+name, start_line=1, max_lines=80)
                   for i, name in enumerate(('README.md', 'components.csv', 'issues.md'))]),
      tool_reply(call('json', 'write_file', path='outputs/report.json', content=json.dumps(report)),
                 call('markdown', 'write_file', path='outputs/report.md', content=markdown(report))),
      final(),
    ]


@pytest.fixture
def inputs(tmp_path):
    path = tmp_path/'inputs'
    shutil.copytree(ROOT/'demos/a/inputs', path)
    return path
