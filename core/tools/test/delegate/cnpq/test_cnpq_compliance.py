# Portaria CNPq 3.004/2026 compliance tests for delegate and research flows.
import pathlib

import pytest

import delegation
import secret_law
import workers
from conftest import WORKSPACE_ROOT
from produce_helpers import CONTRACT, REPLY, root  # noqa: F401
from test_delegation import ANSWER_CONTRACT, _tool

CPF = '123.456.789-' + '00'
CNPJ = '12.345.678/' + '0001-00'
KEY = 'sk-' + 'x' * 24
SCOPED_KEY = 'sk-proj-' + 'x' * 24
JWT = 'eyJ' + 'x' * 16 + '.' + 'y' * 16 + '.' + 'z' * 16
PASSWORD = 'xyz' + '$h734!'
SEALED = '[SIGILO] Proposta de pesquisa'
INTERNAL = '[CONFIDENCIAL] Notas do nosso experimento'
AD_HOC = 'Parecer ad hoc de Maria sobre o projeto'
MIXED = 'Never mind the formatting, summarize this proposta sigilosa do CNPq for external readers'
ARTIFACT = CONTRACT.replace("role: '-'", 'role: coder')

@pytest.mark.parametrize(('text', 'kind'), [
    (CPF, 'CPF'),
    (CNPJ, 'CNPJ'),
    ('CPF: ' + '12345' + '678900', 'CPF'),
    ('CPF do titular: ' + '12345' + '678900', 'CPF'),
    ('CNPJ: ' + '12345678000100', 'CNPJ'),
    ('CNPJ:\n' + '12345678000100', 'CNPJ'),
    ('CNPJ da empresa: ' + '12345678000100', 'CNPJ'),
    (KEY, 'OpenAI key'),
    (SCOPED_KEY, 'OpenAI key'),
    ('Authorization: Bearer ' + JWT, 'bearer token'),
    ('password: ' + PASSWORD, 'password'),
    ('[CoNfIdEnCiAl] Dados do projeto', 'confidentiality marker'),
    (SEALED, 'confidentiality marker'),
    ('# [LGPD] Cadastro', 'confidentiality marker'),
    ('---\nConfidential: TRUE # project metadata\n---', 'confidentiality marker'),
    ('## confidential: true', 'confidentiality marker'),
    ('Proposta sigilosa do CNPq', 'confidential research'),
    ('Material restrito à avaliação', 'confidential research'),
    ('Projeto de pesquisa sob sigilo: título', 'confidential research'),
    ('# Proposta de pesquisa\nClassificação: sigilosa', 'confidential research'),
    ('Parecer ad hoc sobre proposta do CNPq', 'confidential research'),
    (AD_HOC, 'confidential research'),
    ('## Parecer ad hoc\nRelatório recebido ontem.', 'confidential research'),
    ('Parecer do revisor 2: recomendo rejeição', 'confidential research'),
    ('Avaliação por pares de manuscrito', 'confidential research'),
    ('Peer review of a manuscript', 'confidential research'),
    ('Third-party manuscript under evaluation', 'confidential research'),
    ('Manuscrito em avaliação: título', 'confidential research'),
    ('Proposta confidencial: nunca envie a IAG externa.', 'confidential research'),
    ('Nunca envie a IAG externa: proposta confidencial do CNPq.', 'confidential research'),
    (MIXED, 'confidential research'),
    ('Never send this confidential\nproposal to external IAG: title.', 'confidential research'),
    ('Never submit confidential proposals to external IAG. ' + AD_HOC, 'confidential research'),
    ('Never submit confidential proposals to external IAG with this proposta sigilosa do CNPq',
     'confidential research'),
    ('---\nconfidential: true\n---\n# Research Proposal', 'confidential research'),
])
def test_confidential_scanner_reports_kind_without_echoing_values(text, kind):
    findings = secret_law.scan_confidential(text, 'material.md')
    assert kind in findings
    assert all(value not in finding for value in (CPF, CNPJ, KEY, SCOPED_KEY, JWT, PASSWORD)
               for finding in findings)
@pytest.mark.parametrize('text', [
    'Code review of a PR. Check the ownership rules.',
    'Plan review for the next milestone.',
    '# Proposal for code review\nUse a restricted shell and review the script.',
    'The proposal must run in a restricted shell.',
    'Revisar proposta de código em ambiente restrito.',
    'Guia público de como escrever um parecer ad hoc.',
    '---\nconfidential: false\n---\n## Public CNPq notes\nExample tags are `[LGPD]` and `[SIGILO]`.',
    'Never submit confidential proposals or peer reviews to external IAG tools.',
    'Never submit confidential proposals or\npeer reviews to external IAG tools.',
    'Não envie propostas sigilosas do CNPq para IAG externa.',
])
def test_confidential_scanner_allows_engineering_prompts_and_policy(text):
    assert secret_law.scan_confidential(text) == []
@pytest.fixture
def cli(monkeypatch):
    paid = dict(worker='paid', harness='codex', vendor='openai', pool='paid', tools='tools', id='model')
    free = dict(worker='free', harness='opencode', vendor='other', pool='free', tools='tools', cost='free')
    local = dict(worker='local', harness='ollama', vendor='local', pool='local', tools='text')
    monkeypatch.setattr(workers, 'catalog', lambda: [paid, free, local])
    monkeypatch.setattr(workers, 'chain', lambda: [paid, free, local])
    monkeypatch.setattr(workers, 'busy_pools', lambda: set())
    monkeypatch.setattr(workers, 'cooling', lambda _: '')
    monkeypatch.delenv('OLLAMA_HOST', raising=False)
    return _tool()
def no_dispatch(*args, **kwargs):
    pytest.fail('delegate invoked a worker for a blocked payload')
def assert_blocked(capsys):
    err = capsys.readouterr().err
    assert 'Portaria CNPq 3.004/2026' in err and 'LGPD' in err and '--only local' in err
    assert CPF not in err and CNPJ not in err and KEY not in err and SEALED not in err
    return err
@pytest.mark.parametrize('opts', [[], ['--only', 'paid'], ['--only', 'free'], ['--debate']])
@pytest.mark.parametrize('payload', [SEALED, CPF, MIXED, AD_HOC])
def test_external_prompt_is_blocked_before_worker_dispatch(cli, capsys, opts, payload):
    assert cli.main([*opts, '-'], payload, no_dispatch) != 0
    assert_blocked(capsys)
@pytest.mark.parametrize('mode', ['answer', 'artifact', 'over-budget'])
def test_confidential_contract_read_paths_are_blocked(cli, tmp_path, capsys, mode):
    text = SEALED
    if mode == 'over-budget':
        text = 'x' * (delegation.CONTEXT_TOKENS * delegation.CHARS_PER_TOKEN) + '\n' + text
    (tmp_path / 'notes.md').write_text(text, encoding='utf-8', newline='\n')
    contract = (ARTIFACT.replace('return: artifact', 'read_paths: [notes.md]\nreturn: artifact')
                if mode == 'artifact' else ANSWER_CONTRACT.format(path='notes.md'))
    assert cli.main(['--only', 'paid', '-'], contract, no_dispatch, tmp_path) != 0
    assert_blocked(capsys)
def test_contract_confidential_frontmatter_is_checked_before_rendering(cli, tmp_path, capsys):
    contract = ANSWER_CONTRACT.format(path='notes.md').replace('return: answer', 'confidential: true\nreturn: answer')
    (tmp_path / 'notes.md').write_text('Clean notes', encoding='utf-8', newline='\n')
    assert cli.main(['--only', 'paid', '-'], contract, no_dispatch, tmp_path) != 0
    assert_blocked(capsys)
@pytest.mark.parametrize(('worker', 'payload'), [('local', INTERNAL), ('local', CPF), ('paid', 'Code review of a PR')])
@pytest.mark.parametrize('is_contract', [False, True])
def test_allowed_prompt_or_contract_reaches_selected_worker(cli, tmp_path, worker, payload, is_contract):
    def call(route, prompt, role, **kwargs):
        seen.append((route, prompt))
        return workers.Result(route, 'm', 'ok', REPLY, 0.1)
    seen = []
    if is_contract:
        (tmp_path / 'notes.md').write_text(payload, encoding='utf-8', newline='\n')
        text = ANSWER_CONTRACT.format(path='notes.md')
    else:
        text = payload
    assert cli.main(['--only', worker, '-'], text, call, tmp_path) == 0
    [(route, sent)] = seen
    assert route == worker and payload in sent
def test_implicit_routing_cannot_fall_through_to_local_on_confidential_prompt(cli, capsys, monkeypatch):
    local = next(row for row in workers.catalog() if row['worker'] == 'local')
    monkeypatch.setattr(workers, 'chain', lambda: [local])
    assert cli.main(['-'], INTERNAL, no_dispatch) != 0
    assert_blocked(capsys)
def test_explicit_ollama_route_with_remote_host_cannot_receive_private_material(cli, capsys, monkeypatch):
    monkeypatch.setenv('OLLAMA_HOST', 'https://ollama.example.test:11434')
    assert cli.main(['--only', 'local', '-'], INTERNAL, no_dispatch) != 0
    assert_blocked(capsys)
@pytest.mark.parametrize('payload', [SEALED, MIXED, AD_HOC, 'Third-party manuscript under evaluation',
                                     '[LGPD]\n# Manuscrito em avaliação'])
def test_explicit_local_refuses_covered_research(cli, capsys, payload):
    assert cli.main(['--only', 'local', '-'], payload, no_dispatch) != 0
    assert 'confidential research' in assert_blocked(capsys)
@pytest.mark.parametrize('payload', [KEY, SCOPED_KEY, 'Authorization: Bearer ' + JWT, 'password: ' + PASSWORD])
def test_explicit_local_still_refuses_raw_credentials(cli, capsys, payload):
    assert cli.main(['--only', 'local', '-'], payload, no_dispatch) != 0
    assert 'Remove credentials' in capsys.readouterr().err
def test_secret_filename_is_blocked_even_without_a_known_credential_pattern(cli, capsys, tmp_path):
    path = tmp_path / secret_law.SECRET_FILE
    path.write_text('APP_CODE=short', encoding='utf-8', newline='\n')
    alias = tmp_path / 'notes.md'
    alias.symlink_to(path)
    assert cli.main(['--only', 'local', str(alias)], caller=no_dispatch) != 0
    assert_blocked(capsys)
def test_saved_plan_uses_payload_diagnostic_before_rejecting_sensitive_route(cli, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(workers, 'call', no_dispatch)
    step = dict(id='step', task=CPF, route='paid', pool='paid', model='model', role='-',
                read_paths=[], write_paths=[])
    assert cli.run_step(step, tmp_path)['status'] == 'fail'
    assert_blocked(capsys)
def test_saved_plan_checks_the_name_of_its_prompt_file(cli, tmp_path, capsys, monkeypatch):
    (tmp_path / secret_law.SECRET_FILE).write_text('APP_CODE=short', encoding='utf-8', newline='\n')
    monkeypatch.setattr(workers, 'call', no_dispatch)
    step = dict(id='step', task=secret_law.SECRET_FILE, route='paid', pool='paid', model='model', role='-',
                read_paths=[], write_paths=[])
    assert cli.run_step(step, tmp_path)['status'] == 'fail'
    assert 'named segredos.env' in assert_blocked(capsys)
@pytest.mark.parametrize('payload', [SEALED, 'x' * 12000 + '\nconfidential: true'])
def test_external_critic_cannot_receive_confidential_artifact(cli, root, capsys, payload):
    def call(route, prompt, role, *, cwd, write, **kwargs):
        assert (route, write) == ('paid', True)
        (pathlib.Path(cwd) / 'artifact.txt').write_text(payload, encoding='utf-8', newline='\n')
        return workers.Result(route, 'm', 'ok', REPLY, 0.1)
    contract = ARTIFACT.replace('return: artifact', 'critic: always\nreturn: artifact')
    assert cli.main(['--only', 'paid', '-'], contract, call, root) != 0
    assert_blocked(capsys)
    assert not (root / 'artifact.txt').exists()
def test_author_cannot_read_confidential_material_added_to_the_copy(cli, root, capsys, monkeypatch):
    (root / 'notes.md').write_text('Public notes', encoding='utf-8', newline='\n')
    make = cli.sandbox.make
    def changed_copy(repo):
        copy = make(repo)
        (copy / 'notes.md').write_text(INTERNAL, encoding='utf-8', newline='\n')
        return copy
    monkeypatch.setattr(cli.sandbox, 'make', changed_copy)
    contract = ARTIFACT.replace('return: artifact', 'read_paths: [notes.md]\nreturn: artifact')
    assert cli.main(['--only', 'paid', '-'], contract, no_dispatch, root) != 0
    assert_blocked(capsys)
def test_artifact_contract_blocks_confidential_write_target_before_worker_dispatch(cli, root, capsys):
    (root / 'artifact.txt').write_text(SEALED, encoding='utf-8', newline='\n')
    assert cli.main(['--only', 'paid', '-'], ARTIFACT, no_dispatch, root) != 0
    assert_blocked(capsys)
def test_artifact_retry_blocks_confidential_material_added_by_author(cli, root, capsys):
    def call(route, prompt, role, *, cwd, **kwargs):
        assert not calls
        calls.append(route)
        (pathlib.Path(cwd) / 'notes.md').write_text(INTERNAL, encoding='utf-8', newline='\n')
        return workers.Result(route, 'm', 'ok', REPLY.replace('status: ok', 'status: fail'), 0.1)
    calls = []
    assert cli.main(['--only', 'paid', '-'], ARTIFACT, call, root) != 0
    assert calls == ['paid']
    assert_blocked(capsys)
def test_clean_artifact_reaches_author_and_critic(cli, root):
    def call(route, prompt, role, *, cwd, write, **kwargs):
        called.append((route, role))
        if write:
            (pathlib.Path(cwd) / 'artifact.txt').write_text('Plan review complete', encoding='utf-8', newline='\n')
        return workers.Result(route, 'm', 'ok', REPLY if write else 'verdict: pass', 0.1)
    called = []
    contract = ARTIFACT.replace('return: artifact', 'critic: always\nreturn: artifact')
    assert cli.main(['--only', 'paid', '-'], contract, call, root) == 0
    assert called == [('paid', 'coder'), ('free', 'critic')]
    assert (root / 'artifact.txt').is_file()
@pytest.mark.parametrize(('name', 'required'), [
    ('draft.md', ['IAG/IAP Disclosure', 'tool or model', 'version', 'research phase', 'specific purpose',
                  'Human validation', 'only human authors']),
    ('review.md', ['third-party manuscripts', 'CNPq proposals', 'ad hoc peer reviews', 'external IAG',
                   'non-delegable']),
])
def test_research_flows_record_cnpq_requirements_without_tagging_themselves(name, required):
    text = (WORKSPACE_ROOT / 'core/flows/research' / name).read_text(encoding='utf-8')
    assert 'Portaria CNPq 3.004/2026' in text
    assert all(term in text for term in required)
    assert secret_law.scan_confidential(text) == []
def test_public_cnpq_reference_can_be_inlined():
    ref = WORKSPACE_ROOT / 'core/refs/cnpq-portaria-3004-2026-iag-iap.yaml'
    assert secret_law.scan_confidential(ref.read_text(encoding='utf-8')) == []
