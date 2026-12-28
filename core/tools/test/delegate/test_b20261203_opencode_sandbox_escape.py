# T1 regression b20261203-opencode-sandbox-escape: opencode runs with the copy as its cwd, project
# config loading disabled, and a wos agent whose permissions deny edits (read) and external
# directories (both); produce() rejects any write into the real repo outside the copy.
# Rewritten 2026-12-28 for opencode v2.6.7: --pure and --dir are gone, OPENCODE_PERMISSION is dead,
# and the same guarantees moved to OPENCODE_CONFIG_PROJECT_DISABLE, the process cwd and the
# ~/.config/opencode/agents/wos-{read,write}.md files.
import pathlib
import subprocess
import sys

import pytest

_TOOLS = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_TOOLS))
sys.path.insert(0, str(_TOOLS / 'delegate'))
import produce  # noqa: E402
import workers  # noqa: E402

CONTRACT = '''---
goal: write safely inside copy
work: test
role: '-'
write_paths: [artifact.txt]
checks: [test -f artifact.txt]
attempt: 1/2
return: artifact
---
'''
REPLY = 'status: ok\n## Answer\ndone\n## Assumptions\nnone\n## Unverified\nnone\n## Left untouched\nnone\n'


@pytest.fixture(autouse=True)
def _admission_reads_no_machine(monkeypatch, tmp_path):
    import worker_guard
    monkeypatch.setattr(worker_guard, 'memory', lambda: None)
    monkeypatch.setattr(worker_guard, 'SLOTS', tmp_path / 'slots')


def test_opencode_adapter_pins_cwd_disables_project_config_and_selects_the_wos_agent(monkeypatch):
    seen = []
    monkeypatch.setattr(workers, 'run', lambda cmd, cwd=None, timeout=0: seen.append((cmd, cwd, timeout)) or (0, '{"type":"text","part":{"text":"ok"}}\n'))
    workers._opencode('/bin/opencode', 'm', 'hi', '/var/tmp/copy', 30, write=True)
    cmd_w, cwd_w, _ = seen[-1]
    assert cwd_w == '/var/tmp/copy'
    assert 'OPENCODE_CONFIG_PROJECT_DISABLE=1' in cmd_w
    assert '--standalone' in cmd_w
    assert '--agent' in cmd_w and cmd_w[cmd_w.index('--agent') + 1] == 'wos-write'
    assert '--auto' in cmd_w
    assert not any(x.startswith('OPENCODE_PERMISSION=') for x in cmd_w)
    assert '--pure' not in cmd_w and '--dir' not in cmd_w

    workers._opencode('/bin/opencode', 'm', 'hi', '/var/tmp/ro', 30, write=False)
    cmd_r, _, _ = seen[-1]
    assert '--auto' not in cmd_r
    assert cmd_r[cmd_r.index('--agent') + 1] == 'wos-read'


def test_the_wos_agents_exist_with_the_denies_the_adapter_assumes():
    # Machine canary, the gitwrap precedent: the adapter's --agent only protects when these
    # files exist with the rules; a fresh machine fails here until SETUP installs them.
    agents = pathlib.Path.home() / '.config' / 'opencode' / 'agents'
    for name, edit_denied in (('wos-read', True), ('wos-write', False)):
        path = agents / f'{name}.md'
        assert path.is_file(), f'{path} is missing; opencode workers would run unprotected'
        text = path.read_text(encoding='utf-8')
        assert 'mode: primary' in text, f'{name}: --agent cannot select a subagent-mode file'
        assert 'hidden' not in text, f'{name}: hidden agents are not selectable by --agent (2026-12-28 live check)'
        assert '- action: external_directory' in text and 'effect: deny' in text
        assert ('- action: edit' in text) is edit_denied


def test_produced_rejects_worker_that_writes_to_real_repo_outside_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(produce, 'RUNS', tmp_path / 'delegations.tsv')
    repo = tmp_path / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q'], cwd=repo, check=True)
    (repo / 'base.txt').write_text('committed\n', encoding='utf-8', newline='\n')
    (repo / 'dirty.txt').write_text('pre-existing\n', encoding='utf-8', newline='\n')
    subprocess.run(['git', 'add', 'base.txt'], cwd=repo, check=True)
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t',
                    '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null',
                    'commit', '-qm', 'base'], cwd=repo, check=True)

    def escaping_caller(worker, prompt, role, *, cwd, write, judge):
        (repo / 'artifact.txt').write_text('escaped into real repo\n', encoding='utf-8', newline='\n')
        return workers.Result(worker, 'm', 'ok', REPLY, 0.1)

    status, report = produce.produced(CONTRACT, works={'test'}, roles={'-': ''},
                                      rows=[{'worker': 'deepseek'}], caller=escaping_caller, root=repo)
    assert status == 'fail'
    assert 'sandbox escape' in report
    assert 'artifact.txt' in report
    assert (repo / 'dirty.txt').read_text(encoding='utf-8') == 'pre-existing\n'
